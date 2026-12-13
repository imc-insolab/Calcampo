"""Detección de inconsistencias en las mediciones.

Cada comprobación devuelve `Hallazgo`s. Un hallazgo de gravedad "error"
invalida la verificación (el resultado pasa a "no concluyente"); uno de
gravedad "advertencia" se informa pero no la invalida.

Se detecta:
- que no llega luz (lámpara apagada, fibra desconectada);
- una fuente de espectro continuo (halógena, LED, luz ambiente) en vez de, o
  además de, la lámpara de líneas;
- una lámpara equivocada (los picos no corresponden a la lámpara elegida, y
  si parecen de otra lámpara conocida se dice cuál), o una lámpara de dos
  gases (Hg-Ar) a la que le falta una de sus familias de líneas;
- un oscuro mal tomado (con la lámpara encendida, o con distinta luz ambiente);
- una lámpara que cambió de intensidad durante la medición (sin estabilizar);
- errores de calibración demasiado grandes o muy pocas líneas.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import percentile_filter, uniform_filter1d

from .espectro import evaluar_polinomio
from .lineas import LAMPARAS, LINEAS_HG_AR, NOMBRES_ELEMENTOS, cargar_lineas
from .picos import NORMAL, detectar_picos, estimar_ruido, quitar_pixeles_calientes

ERROR = "error"
ADVERTENCIA = "advertencia"


@dataclass
class Hallazgo:
    codigo: str
    gravedad: str
    mensaje: str


def _componentes(y: np.ndarray, fwhm_pixeles: float = 3.0):
    """Separa el espectro en fondo continuo y líneas.

    El fondo es el percentil 20 en una ventana ancha (suavizado): las líneas,
    aunque estén juntas, ocupan una fracción pequeña de cada ventana.
    """
    ventana = int(max(61, 20 * fwhm_pixeles)) | 1
    continuo = percentile_filter(y, 20, size=ventana, mode="nearest")
    continuo = uniform_filter1d(continuo, ventana // 2 | 1, mode="nearest")
    return continuo, y - continuo


def revisar_luz(y: np.ndarray, saturacion: float, restado_oscuro: bool) -> list[Hallazgo]:
    """Comprueba que llega luz y que es de líneas, no un espectro continuo.

    `restado_oscuro`: si `y` ya tiene restado el oscuro (entonces el fondo
    debería ser ~0); si no, se toma como piso el percentil 2.
    """
    hallazgos = []
    y = quitar_pixeles_calientes(y)
    ruido = estimar_ruido(y)
    piso = 0.0 if restado_oscuro else float(np.percentile(y, 2))
    continuo, lineas = _componentes(y)
    amplitud_continuo = float(np.percentile(continuo - piso, 98))
    amplitud_lineas = float(lineas.max())
    umbral = 30 * ruido if restado_oscuro else max(30 * ruido, 0.05 * saturacion)
    hay_lineas = amplitud_lineas > 20 * ruido and bool(detectar_picos(y, snr_minimo=20))
    hay_continuo = amplitud_continuo > umbral

    if not hay_lineas and not hay_continuo:
        hallazgos.append(Hallazgo(
            "sin_luz", ERROR,
            "No llega luz al espectrómetro: revise que la lámpara esté encendida y la fibra conectada "
            "en ambos extremos.",
        ))
    elif hay_continuo and not hay_lineas:
        hallazgos.append(Hallazgo(
            "fuente_continua", ERROR,
            "La luz que llega es de espectro continuo (halógena, LED, luz del día), no de una lámpara de "
            "líneas. Conecte la lámpara de calibración.",
        ))
    elif hay_continuo and amplitud_continuo > 0.1 * amplitud_lineas:
        hallazgos.append(Hallazgo(
            "fondo_continuo", ADVERTENCIA,
            f"Además de las líneas hay un fondo continuo importante ({amplitud_continuo:.0f} cuentas): "
            "puede entrar luz ambiente u otra fuente. Aísle la conexión de la fibra.",
        ))
    return hallazgos


CAUSAS_SIN_ELEMENTO = {
    "Hg": "la lámpara está fría (el mercurio tarda unos minutos en evaporarse) o no tiene mercurio",
    "Ar": "la lámpara no tiene argón",
    "Xe": "la lámpara no tiene xenón",
}


def _fraccion_coincidentes(lambdas, lineas, radio) -> int:
    referencias = np.array([l.longitud_onda for l in lineas])
    if not len(referencias):
        return 0
    return int(sum(np.abs(referencias - lam).min() <= radio for lam in lambdas))


def revisar_fuente(resultado, picos, coeficientes, rango_nm) -> list[Hallazgo]:
    """Comprueba que los picos intensos sean líneas de la lámpara elegida."""
    hallazgos = []
    fuertes = sorted((p for p in picos if p.estado == NORMAL and p.snr >= 30), key=lambda p: -p.snr)[:12]
    if len(fuertes) < 3:
        return hallazgos
    lampara = getattr(resultado, "lampara", "Hg-Ar")
    lineas_lampara = getattr(resultado, "lineas_referencia", ()) or LINEAS_HG_AR
    coef = resultado.coeficientes_recomendados if resultado.coeficientes_recomendados is not None else coeficientes
    resolucion = resultado.resolucion_medida_nm or 1.0
    radio = max(resolucion, 0.5)
    lambdas = evaluar_polinomio(coef, np.array([p.pixel for p in fuertes]))
    coinciden = _fraccion_coincidentes(lambdas, lineas_lampara, radio)
    fraccion = coinciden / len(fuertes)

    if fraccion < 0.5:
        # ¿Corresponden a otra de las lámparas conocidas? (con los coeficientes del equipo,
        # porque los recomendados se ajustaron a la lámpara equivocada)
        lambdas_eq = evaluar_polinomio(coeficientes, np.array([p.pixel for p in fuertes]))
        otras = sorted(
            ((_fraccion_coincidentes(lambdas_eq, cargar_lineas(o), radio), o) for o in LAMPARAS if o != lampara),
            reverse=True,
        )
        sugerencia = ""
        if otras and otras[0][0] >= 0.7 * len(fuertes) and otras[0][0] > coinciden:
            sugerencia = f" Los picos parecen de una lámpara {otras[0][1]}: revise la lámpara elegida."
        hallazgos.append(Hallazgo(
            "fuente_equivocada", ERROR,
            f"Solo {coinciden} de los {len(fuertes)} picos más intensos corresponden a líneas de {lampara}: "
            "la lámpara conectada parece ser otra o los coeficientes del equipo están muy "
            "desajustados." + sugerencia,
        ))
        return hallazgos

    # ¿Hay picos intensos que no son de la lámpara elegida pero sí de otro gas conocido? Entonces la
    # lámpara conectada es otra (p. ej. Hg-Ar cuando se eligió Ar), y las líneas de ese gas, que no
    # están en la base de la lámpara elegida, pueden mezclarse sin que se detecte.
    # Con los coeficientes del equipo: los recomendados se ajustaron solo a las líneas de la lámpara
    # elegida y pueden ser muy malos fuera de su rango.
    referencias = np.array([l.longitud_onda for l in lineas_lampara])
    lambdas_eq = evaluar_polinomio(coeficientes, np.array([p.pixel for p in fuertes]))
    ajenos = [lam for lam in lambdas_eq if np.abs(referencias - lam).min() > radio]
    propios = {l.elemento for l in lineas_lampara}
    # Solo si los coeficientes del equipo son razonables (la mayoría de los picos son de la lámpara
    # elegida); si no, coincidencias al azar con otro gas no dicen nada.
    for elemento, nombre in NOMBRES_ELEMENTOS.items():
        if elemento in propios or len(ajenos) > len(fuertes) / 2:
            continue
        suyas = np.array([l.longitud_onda for l in cargar_lineas(elemento) if l.util])
        vistos = sorted(float(lam) for lam in ajenos if np.abs(suyas - lam).min() <= radio)
        if len(vistos) >= 2:
            candidatas = [k for k, els in LAMPARAS.items() if set(els) == propios | {elemento}]
            sugerencia = f" ¿La lámpara es {candidatas[0]}?" if candidatas else ""
            hallazgos.append(Hallazgo(
                "lampara_distinta", ERROR,
                f"Se ven líneas de {nombre} ({', '.join(f'{v:.1f}' for v in vistos)} nm) que la lámpara elegida "
                f"({lampara}) no tiene: revise qué lámpara está conectada y elíjala antes de medir.{sugerencia}",
            ))
    if hallazgos:
        return hallazgos

    # En una lámpara de dos gases, ¿falta la familia de líneas de alguno?
    elementos = sorted({l.elemento for l in lineas_lampara if l.util})
    if len(elementos) < 2:
        return hallazgos
    minimo, maximo = rango_nm
    en_rango = [l for l in lineas_lampara if l.util and minimo <= l.longitud_onda <= maximo]
    vistas = {round(c.referencia_nm, 3) for c in resultado.comparaciones}
    for elemento in elementos:
        esperadas = [l for l in en_rango if l.elemento == elemento]
        otras_c = [c for c in resultado.comparaciones if c.elemento != elemento]
        if len(esperadas) >= 2 and len(otras_c) >= 2 and not any(round(l.longitud_onda, 3) in vistas for l in esperadas):
            nombre = NOMBRES_ELEMENTOS.get(elemento, elemento)
            causa = CAUSAS_SIN_ELEMENTO.get(elemento, f"la lámpara no tiene {nombre}")
            hallazgos.append(Hallazgo(
                f"sin_{elemento.lower()}", ADVERTENCIA,
                f"No se ven las líneas de {nombre}: {causa}.",
            ))
    return hallazgos


def revisar_oscuro(lampara: np.ndarray, oscuro: np.ndarray, tiempo_us: int) -> list[Hallazgo]:
    hallazgos = []
    ruido = max(estimar_ruido(oscuro), estimar_ruido(lampara))
    neto = lampara - oscuro
    picos_oscuro = [p for p in detectar_picos(oscuro, snr_minimo=20)]
    picos_lampara = detectar_picos(lampara, snr_minimo=20)
    if picos_oscuro:
        # ¿Son las mismas líneas de la lámpara?
        coinciden = sum(any(abs(p.pixel - q.pixel) < 2 for q in picos_lampara) for p in picos_oscuro)
        if coinciden >= max(1, len(picos_oscuro) // 2):
            relacion = np.median([
                oscuro[int(round(p.pixel))] / max(lampara[int(round(p.pixel))], 1e-9) for p in picos_oscuro
            ])
            hallazgos.append(Hallazgo(
                "oscuro_con_lampara", ERROR,
                f"El oscuro de {tiempo_us / 1000:g} ms tiene las líneas de la lámpara "
                f"(≈{relacion:.0%} de su intensidad): la lámpara no estaba apagada o la tapa deja pasar luz.",
            ))
        else:
            hallazgos.append(Hallazgo(
                "oscuro_con_picos", ADVERTENCIA,
                f"El oscuro de {tiempo_us / 1000:g} ms tiene picos que no son de la lámpara: "
                "posible luz ambiente o píxeles defectuosos.",
            ))
    _, lineas_neto = _componentes(neto)
    fondo_neto = float(np.median(neto - lineas_neto))
    if abs(fondo_neto) > 30 * ruido:
        signo = "más" if fondo_neto < 0 else "menos"
        hallazgos.append(Hallazgo(
            "fondo_cambio", ADVERTENCIA,
            f"El fondo cambió entre la medición de la lámpara y la del oscuro (el oscuro tiene {signo} "
            f"señal de fondo, {abs(fondo_neto):.0f} cuentas): cambió la luz ambiente o la temperatura.",
        ))
    return hallazgos


def revisar_estabilidad(exploracion: np.ndarray, t_exploracion_us: int, lampara: np.ndarray,
                        oscuro: np.ndarray, t_lampara_us: int, saturacion: float) -> list[Hallazgo]:
    """Compara la intensidad de los picos al inicio (exploración) y al medir."""
    neto = lampara - oscuro
    base_exp = np.median(exploracion)
    picos = [p for p in detectar_picos(neto, snr_minimo=30) if p.estado == NORMAL]
    razones = []
    for p in picos:
        i = int(round(p.pixel))
        a = exploracion[i] - base_exp
        if exploracion[i] < 0.95 * saturacion and lampara[i] < 0.95 * saturacion and a > 50 * estimar_ruido(exploracion):
            razones.append((neto[i] / t_lampara_us) / (a / t_exploracion_us))
    if len(razones) < 2:
        return []
    cambio = float(np.median(razones)) - 1
    if abs(cambio) > 0.25:
        return [Hallazgo(
            "lampara_inestable", ADVERTENCIA,
            f"La intensidad de la lámpara cambió un {cambio:+.0%} durante la medición: probablemente no "
            "estaba estabilizada. Déjela encendida unos 5 minutos y repita.",
        )]
    return []


def revisar_resultado(resultado) -> list[Hallazgo]:
    hallazgos = []
    evaluadas = [c for c in resultado.comparaciones if c.pasa is not None]
    if 0 < len(evaluadas) < 3:
        hallazgos.append(Hallazgo(
            "pocas_lineas", ADVERTENCIA,
            f"Solo se pudieron usar {len(evaluadas)} líneas: la verificación es poco representativa.",
        ))
    r2 = getattr(resultado, "r2", None)
    # Umbral de Calcampo: Ocean solo pide R² «muy cercano a 1» (ver fundamentos.py).
    if r2 is not None and len([c for c in resultado.comparaciones if c.usada_en_ajuste]) >= 4 and r2 < 0.9999:
        hallazgos.append(Hallazgo(
            "r2_bajo", ADVERTENCIA,
            f"El ajuste tiene R² = {r2:.6f}, por debajo de 0,9999: probablemente una línea quedó "
            "mal asignada (Ocean pide R² muy cercano a 1; el umbral 0,9999 es de Calcampo). Revise la tabla "
            "de desviaciones.",
        ))
    if evaluadas:
        mediana = float(np.median([abs(c.desviacion_nm) for c in evaluadas]))
        if mediana > 3.0:
            hallazgos.append(Hallazgo(
                "desviacion_grande", ADVERTENCIA,
                f"La desviación típica es de {mediana:.1f} nm: compruebe que los coeficientes leídos sean "
                "los de este equipo antes de cambiarlos.",
            ))
    return hallazgos


def aplicar(resultado, hallazgos: list[Hallazgo]):
    """Añade los hallazgos al resultado; un error lo deja como no concluyente."""
    resultado.hallazgos = list(getattr(resultado, "hallazgos", [])) + hallazgos
    if any(h.gravedad == ERROR for h in hallazgos):
        resultado.veredicto = "no_concluyente"
    return resultado


def analizar_archivo(espectro, config=None):
    """Análisis de un espectro guardado (sin acceso al equipo) con diagnóstico."""
    from .calibracion import analizar
    from .picos import detectar_picos as _detectar

    resultado = analizar(espectro, config)
    y = espectro.intensidades
    restado = float(np.percentile(y, 2)) < 3 * estimar_ruido(y)
    saturacion = espectro.saturacion or float(y.max())
    hallazgos = revisar_luz(y, saturacion, restado_oscuro=restado)
    if not any(h.gravedad == ERROR for h in hallazgos):
        picos = _detectar(y, espectro.saturacion)
        lam = espectro.longitudes_onda
        hallazgos += revisar_fuente(resultado, picos, espectro.coeficientes, (float(lam.min()), float(lam.max())))
        hallazgos += revisar_resultado(resultado)
    return aplicar(resultado, hallazgos)


def revisar_calentamiento(antes: np.ndarray, despues: np.ndarray, saturacion: float,
                          umbral: float = 0.05) -> list[Hallazgo]:
    """Compara dos lecturas iguales tomadas al inicio y al final de la exploración.

    Ocean indica ~1 minuto de estabilización para una HG-1 y Newport ~2 minutos
    para que el mercurio domine en una Hg(Ar); si la intensidad de los picos aún
    cambia, la lámpara se está calentando. El umbral (5 %) es criterio propio.
    """
    base_a, base_d = np.median(antes), np.median(despues)
    picos = [p for p in detectar_picos(antes, saturacion, snr_minimo=50) if p.estado == NORMAL]
    razones = []
    for p in sorted(picos, key=lambda p: -p.snr)[:8]:
        i = int(round(p.pixel))
        if despues[i] < 0.98 * saturacion:
            razones.append((despues[i] - base_d) / max(antes[i] - base_a, 1e-9))
    if len(razones) < 2:
        return []
    cambio = float(np.median(razones)) - 1
    if abs(cambio) > umbral:
        return [Hallazgo(
            "lampara_calentando", ADVERTENCIA,
            f"La intensidad de la lámpara cambió un {cambio:+.0%} en pocos segundos: aún se está "
            "calentando. Déjela encendida unos 5 minutos (Ocean indica ≈ 1 minuto para la HG-1; en otras "
            "lámparas Hg-Ar el mercurio tarda ≈ 2 minutos en dominar) y repita.",
        )]
    return []
