"""Verificación de la calibración en longitud de onda y cálculo de coeficientes nuevos.

Flujo:
1. Detectar picos en el espectro de la lámpara (en píxeles).
2. Emparejar cada pico con una línea de referencia de la lámpara elegida.
3. Desviación de cada línea = λ que da el equipo − λ de referencia.
4. Tolerancia = factor × resolución, con la resolución medida del FWHM de
   los propios picos (y comparada con la que se espera del equipo).
5. Coeficientes recomendados: se ajusta una corrección polinómica sobre los
   coeficientes vigentes, con un orden que depende de cuántas líneas hay.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .espectro import Espectro, evaluar_polinomio
from .lineas import LAMPARA_POR_DEFECTO, LineaReferencia, cargar_lineas, lineas_en_rango, normalizar_lampara
from .picos import NORMAL, SATURADO_DESCARTADO, SATURADO_ESTIMADO, Pico, detectar_picos

ORDEN_MAXIMO = 3  # los equipos Ocean usan un polinomio de orden 3


@dataclass
class Configuracion:
    factor_tolerancia: float = 0.5  # tolerancia = factor × resolución (FWHM)
    resolucion_esperada_nm: float | None = None  # de la hoja de datos o del usuario
    radio_busqueda_nm: float | None = None  # None: max(1 nm, 3 × resolución)
    snr_minimo: float = 10.0
    orden_maximo: int = ORDEN_MAXIMO
    lampara: str = LAMPARA_POR_DEFECTO  # lámpara que tiene el cliente (ver lineas.LAMPARAS)
    lineas: tuple[LineaReferencia, ...] | None = None  # None: las de `lampara`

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
        orden = orden_para(len(pares), orden_maximo)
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


def analizar(espectro: Espectro, config: Configuracion | None = None, picos: list[Pico] | None = None) -> Resultado:
    """Verifica la calibración de `espectro`.

    `picos` permite pasar picos ya medidos (por ejemplo, cada uno con su
    propio tiempo de integración); si no se dan, se detectan en el espectro.
    """
    config = config or Configuracion()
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
    orden = orden_para(len(para_ajuste), config.orden_maximo)
    coef_nuevos = None
    cobertura = 0.0

    if orden is not None and n_confiables >= 1:
        p = np.array([c.pixel for c in para_ajuste])
        delta = np.array([-c.desviacion_nm for c in para_ajuste])  # referencia − medida
        incert = np.array([
            max(pk.incertidumbre_pixel, 0.02) * _dispersion_local(coef, pk.pixel)
            for c, pk in pares_ajuste
        ])
        pesos = 1.0 / incert
        coef_nuevos = _sumar(coef, _ajustar_correccion(p, delta, pesos, orden, n_pix))

        for c in para_ajuste:
            c.usada_en_ajuste = True
        for c in comparaciones:
            c.medida_nueva_nm = float(evaluar_polinomio(coef_nuevos, c.pixel))
            c.desviacion_nueva_nm = c.medida_nueva_nm - c.referencia_nm

        cobertura = float((p.max() - p.min()) / (n_pix - 1)) if len(p) > 1 else 0.0
        if orden == 0:
            avisos.append("Solo hay una línea utilizable: la corrección es un desplazamiento constante.")
        if cobertura < 0.5:
            avisos.append(
                f"Las líneas usadas cubren solo el {cobertura:.0%} del detector: fuera de ese "
                "intervalo la corrección es una extrapolación."
            )
        if orden < ORDEN_MAXIMO:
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

    if n_confiables == 0:
        veredicto = "no_concluyente"
        avisos.append("Ninguna línea de referencia se midió de forma confiable.")
    elif all(c.pasa for c in evaluadas):
        veredicto = "calibrado"
    else:
        veredicto = "fuera_de_tolerancia"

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

    return Resultado(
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
        lampara=normalizar_lampara(config.lampara),
        lineas_referencia=config.lineas_referencia(),
    )
