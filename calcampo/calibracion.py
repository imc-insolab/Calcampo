"""Verificación de la calibración en longitud de onda y cálculo de coeficientes nuevos.

Flujo:
1. Detectar picos en el espectro de la lámpara (en píxeles).
2. Emparejar cada pico con una línea de referencia de la lámpara elegida.
3. Desviación de cada línea = λ que da el equipo − λ de referencia.
4. Tolerancia = factor × resolución, con la resolución medida del FWHM de
   los propios picos (y comparada con la que se espera del equipo).
5. Coeficientes recomendados: se ajusta una corrección polinómica sobre los
   coeficientes vigentes, con un orden que depende de cuántas líneas hay y de
   qué fracción del detector cubren (fuera de ese tramo la corrección es una
   extrapolación: un orden alto puede desviarse varios nm en los extremos).
6. Error del instrumento e incertidumbre (GUM, JCGM 100:2008): ver `estimar_incertidumbre`.
   Con la regla de decisión "banda_guarda" (ILAC G8) una línea es conforme solo si
   |desviación| + U ≤ tolerancia.
7. Rango: tramo del detector calibrado (interpolación) frente al rango total
   del equipo, y cuánto cambian los coeficientes nuevos la λ de cada píxel,
   sobre todo en las zonas sin líneas, donde no se puede comprobar.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .espectro import Espectro, evaluar_polinomio
from .lineas import LAMPARA_POR_DEFECTO, LineaReferencia, cargar_lineas, lineas_en_rango, normalizar_lampara
from .picos import NORMAL, SATURADO_DESCARTADO, SATURADO_ESTIMADO, Pico, detectar_picos

ORDEN_MAXIMO = 3  # los equipos Ocean usan un polinomio de orden 3

# Orden máximo de la corrección según la fracción del detector que cubren las
# líneas usadas: (cobertura mínima, orden). Con poca cobertura una corrección
# cúbica se ajusta bien dentro del tramo pero se dispara fuera de él.
# Criterio propio, elegido con simulación (ver fundamentos.py).
ORDEN_POR_COBERTURA = ((0.70, 3), (0.50, 2), (0.0, 1))
PUNTOS_CURVA_CAMBIO = 300  # puntos de la curva "cambio de λ por píxel" que se guardan

# Incertidumbre (ver `estimar_incertidumbre`)
K_COBERTURA = 2.0  # U = k · u, ≈ 95 % (GUM 6.2–6.3)
U_REF_POR_DEFECTO = 0.001  # nm, si NIST no da la incertidumbre de la línea (criterio propio)
FRACCION_MUESTREO = 0.05  # semiancho en píxeles, rectangular u = a/√3 (GUM 4.3.7); el valor es criterio propio
REPETICIONES_TABLA = (1, 2, 3, 5, 10, 20)
BANDA_GUARDA = "banda_guarda"  # conforme si |desviación| + U ≤ tolerancia (ILAC G8)
SIMPLE = "simple"  # conforme si |desviación| ≤ tolerancia; la U es solo informativa
REGLAS_DECISION = {
    BANDA_GUARDA: "Con banda de guarda: conforme si |desviación| + U ≤ tolerancia (ILAC G8)",
    SIMPLE: "Simple: conforme si |desviación| ≤ tolerancia; la incertidumbre solo se informa",
}


@dataclass
class Configuracion:
    factor_tolerancia: float = 0.5  # tolerancia = factor × resolución (FWHM); criterio propio, ver fundamentos.py
    resolucion_esperada_nm: float | None = None  # de la hoja de datos o del usuario
    radio_busqueda_nm: float | None = None  # None: max(1 nm, 3 × resolución)
    snr_minimo: float = 10.0
    orden_maximo: int = ORDEN_MAXIMO
    lampara: str = LAMPARA_POR_DEFECTO  # lámpara que tiene el cliente (ver lineas.LAMPARAS)
    lineas: tuple[LineaReferencia, ...] | None = None  # None: las de `lampara`
    regla_decision: str = BANDA_GUARDA  # ver REGLAS_DECISION

    def lineas_referencia(self) -> tuple[LineaReferencia, ...]:
        """Solo las líneas de los elementos de la lámpara elegida."""
        return self.lineas if self.lineas is not None else cargar_lineas(normalizar_lampara(self.lampara))


@dataclass
class ComparacionLinea:
    referencia_nm: float
    elemento: str
    pixel: float
    medida_nm: float  # con los coeficientes vigentes
    desviacion_nm: float  # medida − referencia
    fwhm_nm: float
    snr: float
    estado: str  # normal / saturado_estimado / saturado_descartado
    pasa: bool | None = None  # None: no se evalúa (descartada)
    medida_nueva_nm: float | None = None  # con los coeficientes recomendados
    desviacion_nueva_nm: float | None = None
    usada_en_ajuste: bool = False
    # Incertidumbre de la desviación medida en esta línea (1σ, nm) y expandida (k = 2)
    u_ref_nm: float = 0.0  # valor de referencia (NIST)
    u_rep_nm: float = 0.0  # repetibilidad del centro (tipo A) o, con una lectura, la del ajuste del pico
    u_res_nm: float = 0.0  # muestreo del detector
    repeticiones: int = 1
    desv_una_lectura_nm: float | None = None  # dispersión del centro entre lecturas (una sola lectura)
    incertidumbre_nm: float | None = None  # U = k · √(u_ref² + u_rep² + u_res²)
    conformidad: str | None = None  # "conforme" / "sin_margen" / "no_conforme" (None: no se evalúa)
    fuente: str | None = None  # lámpara con que se midió la línea (cuando hay varias fuentes)


@dataclass
class Resultado:
    numero_serie: str
    coeficientes_actuales: np.ndarray
    resolucion_medida_nm: float | None
    resolucion_esperada_nm: float | None
    tolerancia_nm: float | None
    comparaciones: list[ComparacionLinea]
    coeficientes_recomendados: np.ndarray | None
    orden_correccion: int | None
    rms_actual_nm: float | None
    rms_nuevo_nm: float | None
    cobertura: float  # fracción del detector entre la primera y la última línea usada
    veredicto: str  # "calibrado" / "fuera_de_tolerancia" / "no_concluyente"
    avisos: list[str] = field(default_factory=list)
    hallazgos: list = field(default_factory=list)  # diagnostico.Hallazgo
    r2: float | None = None  # del ajuste λ_ref vs píxel con los coeficientes recomendados (criterio de Ocean)
    error_estandar_nm: float | None = None  # del ajuste, con los grados de libertad
    lampara: str = LAMPARA_POR_DEFECTO  # lámpara con la que se midió
    lineas_referencia: tuple = field(default=(), repr=False)  # líneas de esa lámpara (útiles y vecinas)
    rango: dict | None = None  # ver `analizar_rango`
    incertidumbre: dict | None = None  # ver `estimar_incertidumbre`
    regla_decision: str = BANDA_GUARDA


def _dispersion_local(coeficientes, pixel):
    """dλ/dp en nm/píxel."""
    derivada = np.polynomial.polynomial.polyder(np.asarray(coeficientes, float))
    return float(abs(evaluar_polinomio(derivada, pixel)))


def orden_para(n_lineas: int, orden_maximo: int = ORDEN_MAXIMO) -> int | None:
    """Orden de la corrección según el número de líneas confiables.

    Se deja al menos un grado de libertad cuando hay 3 líneas o más, para que
    el residuo diga algo sobre la calidad del ajuste.
    1 línea → solo desplazamiento; 2-3 → lineal; 4 → cuadrática; 5+ → cúbica.
    """
    if n_lineas <= 0:
        return None
    if n_lineas <= 2:
        orden = n_lineas - 1
    else:
        orden = n_lineas - 2
    return min(orden, orden_maximo)


def _componentes_linea(linea: LineaReferencia, pico: Pico, dispersion: float) -> dict:
    """Incertidumbre (1σ, nm) de la desviación medida en una línea."""
    u_ref = float(linea.incertidumbre_nm) if linea.incertidumbre_nm else U_REF_POR_DEFECTO
    n = max(int(getattr(pico, "repeticiones", 1) or 1), 1)
    desv = getattr(pico, "desv_repeticion_pixel", None)
    if desv is not None and n >= 2:
        una = desv * dispersion  # dispersión de una lectura
        u_rep = una / np.sqrt(n)
    else:
        # Con una sola lectura: la incertidumbre del ajuste gaussiano del centro (ya es la de esa lectura).
        una = None
        u_rep = float(pico.incertidumbre_pixel) * dispersion
    u_res = FRACCION_MUESTREO * dispersion / np.sqrt(3)
    u = float(np.sqrt(u_ref**2 + u_rep**2 + u_res**2))
    return {"u_ref_nm": u_ref, "u_rep_nm": float(u_rep), "u_res_nm": float(u_res), "repeticiones": n,
            "desv_una_lectura_nm": None if una is None else float(una), "incertidumbre_nm": K_COBERTURA * u}


def _error_modelo(p, delta, pesos, orden, n_pix, orden_maximo) -> tuple[float | None, str]:
    """Incertidumbre del polinomio entre líneas: validación dejando una fuera.

    Se repite el ajuste sin cada línea interior (las de los extremos quedarían en
    extrapolación) y se mide cuánto falla al predecirla. Incluye el residuo del
    ajuste y el error de interpolación entre líneas.
    """
    p, delta, pesos = (np.asarray(v, float) for v in (p, delta, pesos))
    orden_ = np.argsort(p)
    p, delta, pesos = p[orden_], delta[orden_], pesos[orden_]
    errores = []
    for i in range(1, len(p) - 1):
        resto = np.ones(len(p), bool)
        resto[i] = False
        o = orden_correccion(p[resto], n_pix, orden_maximo)
        o = min(o, orden) if o is not None else None
        if o is None or resto.sum() < o + 2:  # sin grados de libertad no se puede validar
            continue
        corr = _ajustar_correccion(p[resto], delta[resto], pesos[resto], o, n_pix)
        errores.append(float(evaluar_polinomio(corr, p[i])) - delta[i])
    if len(errores) >= 3:
        return float(np.sqrt(np.mean(np.square(errores)))), f"validación dejando una fuera ({len(errores)} líneas)"
    return None, "sin líneas suficientes para la validación dejando una fuera"


def estimar_incertidumbre(comparaciones, u_modelo, metodo_modelo, error_estandar, rango, tiempo_lectura_s=None):
    """Error del instrumento e incertidumbre expandida, válidos en el tramo con líneas.

    Componentes (1σ, nm), sumadas en cuadratura según la GUM:
    - u_ref: valor de la línea en NIST ASD (tipo B).
    - u_rep: repetibilidad del centro del pico, desviación estándar de N lecturas / √N (tipo A).
    - u_modelo: polinomio e interpolación entre líneas (validación dejando una fuera; si no se
      puede, el error estándar del ajuste).
    - u_res: muestreo del detector, FRACCION_MUESTREO píxel con distribución rectangular (tipo B).
    """
    usadas = [c for c in comparaciones if c.pasa is not None and c.usada_en_ajuste]
    if not usadas:
        return None
    if u_modelo is None:
        u_modelo = error_estandar if error_estandar is not None else 0.0
        if error_estandar is not None:
            metodo_modelo += "; se usa el error estándar del ajuste"
    u_lineas = [c.incertidumbre_nm / K_COBERTURA for c in usadas]
    peor = max(usadas, key=lambda c: c.incertidumbre_nm)
    u_inst = float(np.sqrt(max(u_lineas) ** 2 + u_modelo**2))
    n = max(c.repeticiones for c in usadas)

    def mediana(clave):
        return float(np.median([getattr(c, clave) for c in usadas]))

    # Repetibilidad de una sola lectura: la medida entre repeticiones o, si no hay, la del ajuste del pico.
    una = [c.desv_una_lectura_nm for c in usadas if c.desv_una_lectura_nm is not None]
    s1 = float(np.median(una)) if una else mediana("u_rep_nm")
    otras = float(np.sqrt(peor.u_ref_nm**2 + peor.u_res_nm**2 + u_modelo**2))
    s1_peor = peor.desv_una_lectura_nm if peor.desv_una_lectura_nm is not None else peor.u_rep_nm
    tabla = []
    for m in REPETICIONES_TABLA:
        u_rep_m = s1_peor / np.sqrt(m)
        tabla.append({
            "repeticiones": m,
            "factor": float(1 / np.sqrt(m)),
            "u_rep_nm": float(s1 / np.sqrt(m)),
            "incertidumbre_nm": float(K_COBERTURA * np.sqrt(u_rep_m**2 + otras**2)),
            "tiempo_s": None if tiempo_lectura_s is None else float(tiempo_lectura_s * m),
        })
    cal = (rango or {}).get("calibrado")
    return {
        "k": K_COBERTURA,
        "repeticiones": n,
        "u_ref_nm": mediana("u_ref_nm"),
        "u_rep_nm": mediana("u_rep_nm"),
        "u_res_nm": mediana("u_res_nm"),
        "u_modelo_nm": float(u_modelo),
        "metodo_modelo": metodo_modelo,
        "u_combinada_nm": u_inst,
        "incertidumbre_nm": K_COBERTURA * u_inst,
        "error_nm": float(max(abs(c.desviacion_nm) for c in usadas)),
        "error_previsto_nm": (None if any(c.desviacion_nueva_nm is None for c in usadas)
                              else float(max(abs(c.desviacion_nueva_nm) for c in usadas))),
        "valido_nm": None if not cal else list(cal["nm"]),
        "tabla_repeticiones": tabla,
        "tiempo_lectura_s": tiempo_lectura_s,
    }


def cobertura_de(pixeles, n_pix: int) -> float:
    """Fracción del detector entre el primer y el último píxel de `pixeles`."""
    pixeles = np.asarray(list(pixeles), float)
    if len(pixeles) < 2 or n_pix < 2:
        return 0.0
    return float((pixeles.max() - pixeles.min()) / (n_pix - 1))


def orden_por_cobertura(cobertura: float) -> int:
    """Orden máximo de la corrección para una cobertura dada (ver ORDEN_POR_COBERTURA)."""
    for minimo, orden in ORDEN_POR_COBERTURA:
        if cobertura >= minimo:
            return orden
    return 1


def orden_correccion(pixeles, n_pix: int, orden_maximo: int = ORDEN_MAXIMO) -> int | None:
    """Orden de la corrección: el menor entre el que permite el número de líneas y la cobertura."""
    pixeles = list(pixeles)
    orden = orden_para(len(pixeles), orden_maximo)
    if orden is None or len(pixeles) < 2:
        return orden
    return min(orden, orden_por_cobertura(cobertura_de(pixeles, n_pix)))


def analizar_rango(coef_actuales, coef_nuevos, pixeles_lineas, lambdas_lineas, n_pix: int,
                   tolerancia_nm: float | None) -> dict:
    """Rango total del equipo frente al tramo calibrado, y cambio de λ por píxel.

    El tramo calibrado va de la primera a la última línea usada en el ajuste:
    ahí la λ está comprobada (interpolación). Fuera de él no hay líneas y la λ
    no se puede comprobar (extrapolación). `cambio` es λ(nuevos) − λ(actuales)
    en cada píxel: dentro del tramo está confirmado por las líneas; fuera, no.
    """
    p = np.arange(n_pix, dtype=float)
    lam = evaluar_polinomio(coef_actuales, p)
    lam_nueva = lam if coef_nuevos is None else evaluar_polinomio(coef_nuevos, p)
    eje = lam_nueva  # el eje que tendrá el equipo si se graban los coeficientes
    datos = {
        "n_pixeles": int(n_pix),
        "equipo_nm": [float(eje[0]), float(eje[-1])],
        "calibrado": None,
        "zonas_sin_lineas": [],
        "cambio_max_calibrado_nm": None,
        "cambio_primer_pixel_nm": None,
        "cambio_ultimo_pixel_nm": None,
        "extrapolacion_supera_tolerancia": False,
        "curva_cambio": None,
    }
    if coef_nuevos is not None:
        cambio = lam_nueva - lam
        datos["cambio_primer_pixel_nm"] = float(cambio[0])
        datos["cambio_ultimo_pixel_nm"] = float(cambio[-1])
        paso = max(1, n_pix // PUNTOS_CURVA_CAMBIO)
        idx = np.unique(np.r_[np.arange(0, n_pix, paso), n_pix - 1])
        datos["curva_cambio"] = {
            "pixel": [int(i) for i in idx],
            "lambda_nm": [round(float(eje[i]), 3) for i in idx],
            "cambio_nm": [round(float(cambio[i]), 4) for i in idx],
        }
    else:
        cambio = None

    pix = np.asarray(list(pixeles_lineas), float)
    if len(pix) == 0:
        datos["zonas_sin_lineas"] = [_zona(0, n_pix - 1, eje, cambio, n_pix)]
        return datos
    p0, p1 = float(pix.min()), float(pix.max())
    lam_lineas = np.asarray(list(lambdas_lineas), float)
    datos["calibrado"] = {
        "pixel": [p0, p1],
        "nm": [float(lam_lineas.min()), float(lam_lineas.max())],
        "fraccion": cobertura_de(pix, n_pix),
        "lineas": int(len(pix)),
    }
    dentro = (p >= p0) & (p <= p1)
    if cambio is not None and dentro.any():
        datos["cambio_max_calibrado_nm"] = float(np.max(np.abs(cambio[dentro])))
    zonas = []
    if p0 > 0:
        zonas.append(_zona(0, int(np.floor(p0)), eje, cambio, n_pix))
    if p1 < n_pix - 1:
        zonas.append(_zona(int(np.ceil(p1)), n_pix - 1, eje, cambio, n_pix))
    datos["zonas_sin_lineas"] = zonas
    if tolerancia_nm is not None:
        datos["extrapolacion_supera_tolerancia"] = any(
            z["cambio_max_nm"] is not None and z["cambio_max_nm"] > tolerancia_nm for z in zonas
        )
    return datos


def _zona(i0: int, i1: int, eje, cambio, n_pix: int) -> dict:
    tramo = slice(i0, i1 + 1)
    return {
        "pixel": [int(i0), int(i1)],
        "nm": [float(eje[i0]), float(eje[i1])],
        "fraccion": float((i1 - i0) / max(n_pix - 1, 1)),
        "cambio_max_nm": None if cambio is None else float(np.max(np.abs(cambio[tramo]))),
    }


def _ventana_mezcla(linea: LineaReferencia, otra: LineaReferencia) -> float:
    """Distancia (en resoluciones) a la que `otra` puede contaminar el pico de `linea`."""
    if (linea.intensidad_relativa and otra.intensidad_relativa
            and otra.intensidad_relativa >= FACTOR_VECINA_INTENSA * linea.intensidad_relativa):
        return 2.5
    return 1.5


FACTOR_VECINA_INTENSA = 3.0


def emparejar(
    picos: list[Pico],
    coeficientes,
    lineas: list[LineaReferencia],
    radio_nm: float,
    resolucion_nm: float,
    exigir_unico: bool = False,
):
    """Empareja líneas de referencia con picos, uno a uno, por cercanía.

    Se descarta una línea si otra línea de la lista (de cualquier elemento de
    la lámpara) está a menos de 1,5 × resolución (el pico sería una mezcla de
    las dos), o a menos de 2,5 × resolución si esa otra es mucho más intensa
    (el pico débil queda en el flanco del intenso y no se puede medir bien). Con
    `exigir_unico`, también si hay más de un pico o más de una línea útil
    dentro del radio (emparejamiento ambiguo).
    """
    if not picos:
        return []
    lambdas_picos = evaluar_polinomio(coeficientes, np.array([p.pixel for p in picos]))
    candidatos = []
    for linea in lineas:
        if not linea.util:
            continue
        vecinas = [
            o for o in lineas
            if o is not linea and abs(o.longitud_onda - linea.longitud_onda) < _ventana_mezcla(linea, o) * resolucion_nm
        ]
        if vecinas:
            continue
        distancias = np.abs(lambdas_picos - linea.longitud_onda)
        j = int(np.argmin(distancias))
        if exigir_unico:
            otras_utiles = [
                o for o in lineas
                if o.util and o is not linea and abs(o.longitud_onda - linea.longitud_onda) <= 2 * radio_nm
            ]
            if np.count_nonzero(distancias <= radio_nm) > 1 or otras_utiles:
                continue
        if distancias[j] <= radio_nm:
            candidatos.append((distancias[j], linea, j))

    usados_picos, pares = set(), []
    for _, linea, j in sorted(candidatos, key=lambda c: c[0]):
        if j in usados_picos:
            continue
        usados_picos.add(j)
        pares.append((linea, picos[j]))
    return sorted(pares, key=lambda par: par[0].longitud_onda)


def emparejar_iterativo(picos, coeficientes, lineas, radio_nm, resolucion_nm, n_pix, orden_maximo=ORDEN_MAXIMO):
    """Emparejamiento robusto ante errores grandes de calibración.

    1. Primero solo las líneas sin ambigüedad dentro de un radio amplio.
    2. Con ellas se ajusta una corrección provisional de los coeficientes.
    3. Con los coeficientes corregidos se empareja de nuevo, con un radio
       estrecho, el resto de líneas. Se repite hasta que no cambie.
    """
    # Primero solo las líneas prominentes de Ocean (si hay suficientes en el
    # rango); las vecinas no útiles se mantienen para detectar mezclas.
    prioritarias = [l for l in lineas if l.prioritaria or not l.util]
    pares = []
    if sum(l.prioritaria for l in lineas) >= 3:
        pares = emparejar(picos, coeficientes, prioritarias, radio_nm, resolucion_nm, exigir_unico=True)
    if len(pares) < 2:
        pares = emparejar(picos, coeficientes, lineas, radio_nm, resolucion_nm, exigir_unico=True)
    radio_fino = max(2 * resolucion_nm, 0.3)
    for _ in range(4):
        if not pares:
            break
        p = np.array([pk.pixel for _, pk in pares])
        delta = np.array([l.longitud_onda for l, _ in pares]) - evaluar_polinomio(coeficientes, p)
        orden = orden_correccion(p, n_pix, orden_maximo)
        coef_prov = _sumar(coeficientes, _ajustar_correccion(p, delta, np.ones_like(p), orden, n_pix))
        nuevos = emparejar(picos, coef_prov, lineas, radio_fino, resolucion_nm)
        if [l for l, _ in nuevos] == [l for l, _ in pares]:
            break
        pares = nuevos
    return pares


def _ajustar_correccion(p, delta, pesos, orden, n_pix):
    """Ajuste ponderado de la corrección Δλ(p); devuelve coeficientes en píxeles."""
    centro = escala = max(n_pix / 2, 1.0)
    corr_norm = np.polynomial.polynomial.polyfit((p - centro) / escala, delta, orden, w=pesos)
    # Pasa de la variable normalizada q = (p − centro)/escala a píxeles.
    corr = np.polynomial.Polynomial(corr_norm)(np.polynomial.Polynomial([-centro / escala, 1 / escala]))
    salida = np.zeros(ORDEN_MAXIMO + 1)
    salida[: len(corr.coef)] = corr.coef
    return salida


def _sumar(coeficientes, correccion):
    coef = np.zeros(max(len(coeficientes), ORDEN_MAXIMO + 1))
    coef[: len(coeficientes)] = coeficientes
    coef[: len(correccion)] += correccion
    return coef


def analizar(espectro: Espectro, config: Configuracion | None = None, picos: list[Pico] | None = None,
             fuentes: list[tuple[str, list[Pico]]] | None = None) -> Resultado:
    """Verifica la calibración de `espectro`.

    `picos` permite pasar picos ya medidos (por ejemplo, cada uno con su
    propio tiempo de integración); si no se dan, se detectan en el espectro.
    `fuentes` (lámpara, picos) permite combinar varias fuentes de luz medidas con
    el mismo equipo: los picos de cada una se emparejan solo con las líneas de su
    lámpara, y todas las líneas entran en un único ajuste.
    """
    config = config or Configuracion()
    if fuentes:
        fuentes = [(normalizar_lampara(l), list(ps)) for l, ps in fuentes]
        picos = [p for _, ps in fuentes for p in ps]
    avisos: list[str] = []
    coef = np.asarray(espectro.coeficientes, float)
    n_pix = len(espectro.intensidades)
    lambdas = espectro.longitudes_onda
    rango = (float(lambdas.min()), float(lambdas.max()))

    if picos is None:
        picos = detectar_picos(espectro.intensidades, espectro.saturacion, config.snr_minimo)

    # Resolución medida: mediana del FWHM (en nm) de los picos no saturados más intensos.
    normales = sorted((p for p in picos if p.estado == NORMAL), key=lambda p: -p.snr)[:10]
    if normales:
        resolucion_medida = float(np.median(
            [p.fwhm_pixeles * _dispersion_local(coef, p.pixel) for p in normales]
        ))
    else:
        estimados = [p for p in picos if p.estado == SATURADO_ESTIMADO]
        if estimados:
            resolucion_medida = float(np.median(
                [p.fwhm_pixeles * _dispersion_local(coef, p.pixel) for p in estimados]
            ))
            avisos.append(
                "Todos los picos están saturados: la resolución se estimó desde sus flancos. "
                "Atenúe la luz y repita la medición."
            )
        else:
            resolucion_medida = None

    resolucion = resolucion_medida or config.resolucion_esperada_nm
    if resolucion_medida and config.resolucion_esperada_nm:
        relacion = resolucion_medida / config.resolucion_esperada_nm
        if relacion > 1.3:
            avisos.append(
                f"La resolución medida ({resolucion_medida:.3f} nm) es {relacion:.1f} veces la "
                f"esperada ({config.resolucion_esperada_nm:.3f} nm): revisar enfoque, rendija o fibra."
            )
    if resolucion is None:
        return Resultado(
            espectro.numero_serie, coef, None, config.resolucion_esperada_nm, None, [], None, None,
            None, None, 0.0, "no_concluyente",
            avisos + ["No se encontraron picos utilizables y no se indicó la resolución esperada."],
            lampara=normalizar_lampara(config.lampara), lineas_referencia=config.lineas_referencia(),
        )

    tolerancia = config.factor_tolerancia * resolucion
    radio = config.radio_busqueda_nm or max(1.0, 3 * resolucion)
    fuente_de: dict[int, str] = {}
    if fuentes:
        pares = []
        for lamp, ps in fuentes:
            lineas_l = lineas_en_rango(*rango, cargar_lineas(lamp))
            for linea, pico in emparejar_iterativo(ps, coef, lineas_l, radio, resolucion, n_pix, config.orden_maximo):
                pares.append((linea, pico))
                fuente_de[id(pico)] = lamp
        # Una misma línea medida con dos fuentes (p. ej. Hg en Hg-Ar y en Hg): se queda la más precisa.
        mejores: dict[float, tuple] = {}
        for linea, pico in pares:
            otra = mejores.get(linea.longitud_onda)
            if otra is None or (pico.estado == NORMAL, -pico.incertidumbre_pixel) > (otra[1].estado == NORMAL,
                                                                                      -otra[1].incertidumbre_pixel):
                mejores[linea.longitud_onda] = (linea, pico)
        pares = sorted(mejores.values(), key=lambda lp: lp[1].pixel)
    else:
        lineas = lineas_en_rango(*rango, config.lineas_referencia())
        pares = emparejar_iterativo(picos, coef, lineas, radio, resolucion, n_pix, config.orden_maximo)

    comparaciones = []
    for linea, pico in pares:
        medida = float(evaluar_polinomio(coef, pico.pixel))
        desviacion = medida - linea.longitud_onda
        comparaciones.append(ComparacionLinea(
            referencia_nm=linea.longitud_onda,
            elemento=linea.elemento,
            pixel=pico.pixel,
            medida_nm=medida,
            desviacion_nm=desviacion,
            fwhm_nm=pico.fwhm_pixeles * _dispersion_local(coef, pico.pixel),
            snr=pico.snr,
            estado=pico.estado,
            pasa=None if pico.estado == SATURADO_DESCARTADO else abs(desviacion) <= tolerancia,
            fuente=fuente_de.get(id(pico)),
            **_componentes_linea(linea, pico, _dispersion_local(coef, pico.pixel)),
        ))

    for c in comparaciones:
        if c.estado == SATURADO_DESCARTADO:
            avisos.append(
                f"Línea {c.referencia_nm:.3f} nm saturada sin flancos suficientes: excluida. "
                "Atenúe la luz (aleje la fibra o use un filtro) y repita."
            )
        elif c.estado != NORMAL:
            avisos.append(
                f"Línea {c.referencia_nm:.3f} nm saturada: centro estimado desde los flancos, "
                "con menos peso en el ajuste."
            )

    # Ajuste de la corrección
    para_ajuste = [c for c in comparaciones if c.estado != SATURADO_DESCARTADO]
    pares_ajuste = [(c, p) for (l, p), c in zip(pares, comparaciones) if c in para_ajuste]
    n_confiables = sum(1 for c in para_ajuste if c.estado == NORMAL)
    orden_lineas = orden_para(len(para_ajuste), config.orden_maximo)
    orden = orden_correccion([c.pixel for c in para_ajuste], n_pix, config.orden_maximo)
    coef_nuevos = None
    u_modelo, metodo_modelo = None, "sin ajuste"
    cobertura = cobertura_de([c.pixel for c in para_ajuste], n_pix)

    if orden is not None and n_confiables >= 1:
        p = np.array([c.pixel for c in para_ajuste])
        delta = np.array([-c.desviacion_nm for c in para_ajuste])  # referencia − medida
        incert = np.array([
            max(pk.incertidumbre_pixel, 0.02) * _dispersion_local(coef, pk.pixel)
            for c, pk in pares_ajuste
        ])
        pesos = 1.0 / incert
        coef_nuevos = _sumar(coef, _ajustar_correccion(p, delta, pesos, orden, n_pix))
        u_modelo, metodo_modelo = _error_modelo(p, delta, pesos, orden, n_pix, config.orden_maximo)

        for c in para_ajuste:
            c.usada_en_ajuste = True
        for c in comparaciones:
            c.medida_nueva_nm = float(evaluar_polinomio(coef_nuevos, c.pixel))
            c.desviacion_nueva_nm = c.medida_nueva_nm - c.referencia_nm

        if orden == 0:
            avisos.append("Solo hay una línea utilizable: la corrección es un desplazamiento constante.")
        if cobertura < 0.5:
            avisos.append(
                f"Las líneas usadas cubren solo el {cobertura:.0%} del detector: fuera de ese "
                "intervalo la corrección es una extrapolación."
            )
        if orden_lineas is not None and orden < orden_lineas:
            avisos.append(
                f"Las líneas cubren el {cobertura:.0%} del detector: la corrección se limita a orden {orden} "
                f"(con {len(para_ajuste)} líneas podría ser de orden {orden_lineas}) para no desviar la λ "
                "fuera del tramo con líneas; se conserva la curvatura de los coeficientes vigentes."
            )
        elif orden < ORDEN_MAXIMO:
            avisos.append(
                f"Con {len(para_ajuste)} líneas la corrección es de orden {orden}; "
                "se conserva la curvatura de los coeficientes vigentes."
            )

    evaluadas = [c for c in comparaciones if c.pasa is not None]

    def rms(valores):
        valores = [v for v in valores if v is not None]
        return float(np.sqrt(np.mean(np.square(valores)))) if valores else None

    rms_actual = rms([c.desviacion_nm for c in evaluadas])
    rms_nuevo = rms([c.desviacion_nueva_nm for c in evaluadas]) if coef_nuevos is not None else None

    regla = config.regla_decision if config.regla_decision in REGLAS_DECISION else BANDA_GUARDA
    for c in evaluadas:
        if not c.pasa:
            c.conformidad = "no_conforme"
        elif abs(c.desviacion_nm) + (c.incertidumbre_nm or 0.0) <= tolerancia:
            c.conformidad = "conforme"
        else:
            c.conformidad = "sin_margen"

    if n_confiables == 0:
        veredicto = "no_concluyente"
        avisos.append("Ninguna línea de referencia se midió de forma confiable.")
    elif not all(c.pasa for c in evaluadas):
        veredicto = "fuera_de_tolerancia"
    elif regla == BANDA_GUARDA and any(c.conformidad == "sin_margen" for c in evaluadas):
        veredicto = "calibrado_sin_margen"
        avisos.append(
            "Todas las líneas están dentro de la tolerancia, pero en alguna la desviación más la "
            "incertidumbre la supera: no se puede asegurar la conformidad (regla con banda de guarda)."
        )
    else:
        veredicto = "calibrado"

    r2 = error_estandar = None
    usadas = [c for c in comparaciones if c.usada_en_ajuste and c.desviacion_nueva_nm is not None]
    if coef_nuevos is not None and len(usadas) >= 2:
        ref = np.array([c.referencia_nm for c in usadas])
        res = np.array([c.desviacion_nueva_nm for c in usadas])
        ss_tot = float(np.sum((ref - ref.mean()) ** 2))
        r2 = 1 - float(np.sum(res**2)) / ss_tot if ss_tot > 0 else None
        gl = len(usadas) - (orden + 1)
        if gl > 0:
            error_estandar = float(np.sqrt(np.sum(res**2) / gl))

    usadas_rango = [c for c in comparaciones if c.usada_en_ajuste]
    rango = analizar_rango(
        coef, coef_nuevos, [c.pixel for c in usadas_rango], [c.referencia_nm for c in usadas_rango],
        n_pix, tolerancia,
    )
    if rango["extrapolacion_supera_tolerancia"]:
        cal = rango["calibrado"]
        for z in rango["zonas_sin_lineas"]:
            if z["cambio_max_nm"] is not None and z["cambio_max_nm"] > tolerancia:
                avisos.append(
                    f"Los coeficientes nuevos corrigen {cal['nm'][0]:.1f}–{cal['nm'][1]:.1f} nm, donde hay líneas. "
                    f"Entre {z['nm'][0]:.1f} y {z['nm'][1]:.1f} nm no hay líneas y mueven la λ hasta "
                    f"{z['cambio_max_nm']:.2f} nm (más que la tolerancia de {tolerancia:.2f} nm) sin poder "
                    "comprobarlo. Si va a medir en ese tramo, verifíquelo con una lámpara que tenga líneas ahí."
                )

    incertidumbre = estimar_incertidumbre(comparaciones, u_modelo, metodo_modelo, error_estandar, rango,
                                          config_tiempo_lectura(espectro))

    return Resultado(
        incertidumbre=incertidumbre,
        regla_decision=regla,
        rango=rango,
        r2=r2,
        error_estandar_nm=error_estandar,
        numero_serie=espectro.numero_serie,
        coeficientes_actuales=coef,
        resolucion_medida_nm=resolucion_medida,
        resolucion_esperada_nm=config.resolucion_esperada_nm,
        tolerancia_nm=tolerancia,
        comparaciones=comparaciones,
        coeficientes_recomendados=coef_nuevos,
        orden_correccion=orden,
        rms_actual_nm=rms_actual,
        rms_nuevo_nm=rms_nuevo,
        cobertura=cobertura,
        veredicto=veredicto,
        avisos=avisos,
        lampara=" + ".join(l for l, _ in fuentes) if fuentes else normalizar_lampara(config.lampara),
        lineas_referencia=(tuple(x for l, _ in fuentes for x in cargar_lineas(l)) if fuentes
                           else config.lineas_referencia()),
    )


def config_tiempo_lectura(espectro: Espectro) -> float | None:
    """Duración de una lectura (todos los grupos, sin repetir), si la medición la informa."""
    grupos = (espectro.metadatos or {}).get("grupos") if getattr(espectro, "metadatos", None) else None
    if not grupos:
        return None
    return float(sum(g["tiempo_us"] * g["promedios"] for g in grupos) / 1e6)


def cobertura_lamparas(longitudes_onda, resolucion_nm: float | None = None) -> list[dict]:
    """Antes de medir: qué cubriría cada lámpara en este equipo.

    Para cada lámpara cuenta las líneas útiles que caen en el rango del equipo
    (sin las que, con la resolución dada, se mezclarían con una vecina), la
    fracción del detector que abarcan y el orden de corrección que eso permite.
    Es una estimación: una línea puede quedar fuera si es débil o satura.
    """
    from .lineas import LAMPARAS, NOMBRES_LAMPARAS

    lam = np.asarray(longitudes_onda, float)
    n_pix = len(lam)
    creciente = lam[-1] >= lam[0]
    eje = lam if creciente else lam[::-1]
    pix = np.arange(n_pix, dtype=float) if creciente else np.arange(n_pix, dtype=float)[::-1]
    lo, hi = float(eje[0]), float(eje[-1])
    salida = []
    for clave in LAMPARAS:
        todas = lineas_en_rango(lo, hi, cargar_lineas(clave))
        utiles = []
        for l in todas:
            if not l.util:
                continue
            if resolucion_nm and any(
                o is not l and abs(o.longitud_onda - l.longitud_onda) < _ventana_mezcla(l, o) * resolucion_nm
                for o in todas
            ):
                continue
            utiles.append(l)
        pixeles = [float(np.interp(l.longitud_onda, eje, pix)) for l in utiles]
        cobertura = cobertura_de(pixeles, n_pix)
        salida.append({
            "clave": clave,
            "nombre": NOMBRES_LAMPARAS[clave],
            "lineas": len(utiles),
            "prioritarias": sum(1 for l in utiles if l.prioritaria),
            "nm": [min(l.longitud_onda for l in utiles), max(l.longitud_onda for l in utiles)] if utiles else None,
            "fraccion": cobertura,
            "orden_maximo": orden_correccion(pixeles, n_pix),
        })
    mejor = max(salida, key=lambda d: (round(d["fraccion"], 2), d["lineas"]), default=None)
    for d in salida:
        d["recomendada"] = bool(mejor and d is mejor and d["lineas"] > 0)
    return salida
