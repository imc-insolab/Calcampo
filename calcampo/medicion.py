"""Medición automática de la lámpara con parámetros adecuados para cada pico.

Pasos (los que necesitan al usuario están marcados):

1. Exploración, lámpara encendida: se busca un tiempo de integración en el
   que el espectro no sature y se localizan los picos.
2. Plan: para cada pico se calcula el tiempo que lo deja cerca del
   `nivel_objetivo` de la escala, sin saturar, y los promedios necesarios
   para la relación señal/ruido pedida. Los picos con tiempos parecidos se
   agrupan para no medir de más.
3. Lámpara: se mide cada grupo y se comprueba que ningún pico de su grupo
   saturó; si saturó, se reduce el tiempo y se repite.
4. [Usuario apaga o tapa la lámpara] Oscuro: se mide con los mismos tiempos
   y promedios de cada grupo.
5. Se combinan: cada pico se mide en el espectro (lámpara − oscuro) de su grupo.

Si un pico satura incluso con el tiempo mínimo, se informa para que el
usuario atenúe la luz; el análisis lo estimará desde sus flancos o lo excluirá.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field, fields, replace

import numpy as np

from .equipo import Equipo
from .espectro import Espectro
from . import diagnostico
from .picos import NORMAL, Pico, detectar_picos, estimar_base, estimar_ruido


AUTOMATICO = "automatico"  # tiempo y promedios calculados para cada grupo de picos (recomendado)
MANUAL = "manual"  # un solo tiempo de integración y número de promedios, fijados por el usuario

# Ajuste fijo de la adquisición. Las correcciones del equipo (oscuro eléctrico, no linealidad,
# boxcar) las elige el usuario antes de medir; por defecto van apagadas (cuentas crudas), porque el
# centro de los picos no mejora con ellas y en el SR2 la de no linealidad deformaba los datos.
AJUSTES_FIJOS = {
    "oscuro": "medido con la lámpara apagada o tapada, con el mismo tiempo y promedios de cada grupo",
}


# Lecturas de corrección como máximo por pico para dejarlo entre 80 y 90 % de la escala (o sin saturar).
REINTENTOS_SATURACION = 8


@dataclass
class ConfigMedicion:
    modo: str = AUTOMATICO
    correccion_oscuro_electrico: bool = False  # corrección del equipo con píxeles ópticamente negros
    correccion_no_linealidad: bool = False  # corrección del equipo con su polinomio de no linealidad
    boxcar: int = 0  # suavizado del equipo: promedia 2n+1 píxeles (ensancha los picos)
    tiempo_manual_ms: float = 100.0  # solo en modo manual
    promedios_manual: int = 10  # solo en modo manual
    # Ocean recomienda llevar la señal al 80–90 % de la escala (ver fundamentos.py).
    nivel_objetivo: float = 0.85  # fracción de la escala útil para la cima del pico
    nivel_maximo: float = 0.90  # por encima de esto se considera riesgo de saturar
    nivel_aceptado_min: float = 0.80  # cada pico se mide hasta quedar entre esto y nivel_maximo
    nivel_minimo: float = 0.30  # por debajo, el pico se considera débil
    snr_objetivo: float = 300.0  # SNR que se busca con los promedios
    promedios_max: int = 100
    tiempo_max_grupo_s: float = 10.0  # tiempo total de adquisición por grupo
    tiempo_max_us: int = 10_000_000  # tope propio, además del del equipo
    tiempo_exploracion_us: int = 100_000
    # Picos con tiempos dentro de este factor se miden juntos; con 1,1 y el tiempo en la media
    # geométrica del grupo, todos quedan cerca del nivel objetivo (85 % · 1,1^±½ ≈ 81–89 %).
    factor_agrupacion: float = 1.1
    factor_exploracion_larga: float = 30.0  # segunda exploración, más larga, para hallar picos débiles
    snr_minimo: float = 10.0
    # Lecturas repetidas de cada grupo: el centro de cada pico se mide en cada una y su dispersión da
    # la repetibilidad (incertidumbre tipo A). Con N lecturas baja como 1/√N.
    repeticiones: int = 5


# Límites aceptados para cada parámetro editable: (mínimo, máximo, descripción, unidad)
LIMITES = {
    "tiempo_manual_ms": (0.001, 60_000, "Tiempo de integración (modo manual)", "ms"),
    "promedios_manual": (1, 1000, "Promedios (modo manual)", ""),
    "nivel_objetivo": (0.2, 0.95, "Nivel objetivo de la cima del pico", "fracción de la escala"),
    "nivel_aceptado_min": (0.1, 0.95, "Nivel mínimo aceptado de la cima", "fracción de la escala"),
    "snr_objetivo": (10, 5000, "Relación señal/ruido buscada", ""),
    "promedios_max": (1, 1000, "Promedios máximos", ""),
    "tiempo_max_grupo_s": (0.1, 120, "Tiempo máximo de adquisición por grupo", "s"),
    "tiempo_max_us": (1, 60_000_000, "Tiempo de integración máximo", "µs"),
    "factor_agrupacion": (1.0, 10, "Factor para agrupar picos", ""),
    "snr_minimo": (3, 100, "SNR mínima para detectar un pico", ""),
    "boxcar": (0, 50, "Boxcar", "píxeles"),
    "repeticiones": (1, 20, "Repeticiones por lectura", ""),
}
ENTEROS = {"promedios_manual", "promedios_max", "tiempo_max_us", "boxcar", "repeticiones"}
BOOLEANOS = {"correccion_oscuro_electrico", "correccion_no_linealidad"}


def recomendada(info=None) -> ConfigMedicion:
    """Configuración recomendada para el espectrómetro conectado (valores por defecto).

    Modo automático, con los topes ajustados al rango de tiempos de integración del equipo."""
    cfg = ConfigMedicion()
    if info is not None:
        cfg.tiempo_max_us = int(min(cfg.tiempo_max_us, info.tiempo_max_us))
        cfg.tiempo_exploracion_us = int(min(max(cfg.tiempo_exploracion_us, info.tiempo_min_us), cfg.tiempo_max_us))
        cfg.tiempo_manual_ms = cfg.tiempo_exploracion_us / 1000
    return cfg


def config_a_dict(cfg: ConfigMedicion) -> dict:
    return asdict(cfg)


def config_desde_dict(datos: dict, base: ConfigMedicion, info=None) -> ConfigMedicion:
    """Nueva configuración a partir de `base` con los valores de `datos`, validados."""
    nueva = ConfigMedicion(**asdict(base))
    nombres = {f.name for f in fields(ConfigMedicion)}
    for clave, valor in (datos or {}).items():
        if clave not in nombres or valor is None or valor == "":
            continue
        if clave == "modo":
            if valor not in (AUTOMATICO, MANUAL):
                raise ValueError("El modo debe ser automático o manual")
            nueva.modo = valor
            continue
        if clave in BOOLEANOS:
            if isinstance(valor, str):
                valor = valor.strip().lower() in ("1", "true", "si", "sí", "on", "activada")
            setattr(nueva, clave, bool(valor))
            continue
        if clave not in LIMITES:
            continue
        minimo, maximo, nombre, unidad = LIMITES[clave]
        try:
            numero = float(valor)
        except (TypeError, ValueError):
            raise ValueError(f"{nombre}: escriba un número") from None
        if not math.isfinite(numero) or not minimo <= numero <= maximo:
            raise ValueError(f"{nombre}: debe estar entre {minimo:g} y {maximo:g} {unidad}".rstrip())
        setattr(nueva, clave, int(round(numero)) if clave in ENTEROS else numero)
    if info is not None:
        t_us = nueva.tiempo_manual_ms * 1000
        if nueva.modo == MANUAL and not info.tiempo_min_us <= t_us <= info.tiempo_max_us:
            raise ValueError(f"El tiempo de integración debe estar entre {info.tiempo_min_us / 1000:g} y "
                             f"{info.tiempo_max_us / 1000:g} ms para este equipo")
        nueva.tiempo_max_us = int(min(nueva.tiempo_max_us, info.tiempo_max_us))
    if nueva.nivel_objetivo >= nueva.nivel_maximo:
        raise ValueError(f"El nivel objetivo debe ser menor que {nueva.nivel_maximo:.0%} de la escala")
    if nueva.nivel_aceptado_min >= nueva.nivel_objetivo:
        raise ValueError(f"El nivel mínimo aceptado debe ser menor que el objetivo ({nueva.nivel_objetivo:.0%})")
    return nueva


@dataclass
class Grupo:
    tiempo_us: int
    promedios: int
    pixeles_picos: list[float]  # picos que se miden en este grupo (posición aproximada)
    lampara: np.ndarray | None = None  # promedio de las lecturas repetidas
    oscuro: np.ndarray | None = None
    reintentos: int = 0
    lecturas: list = field(default_factory=list)  # cada lectura repetida de la lámpara

    @property
    def neto(self) -> np.ndarray:
        return self.lampara - self.oscuro


@dataclass
class PlanMedicion:
    exploracion_tiempo_us: int
    exploracion: np.ndarray
    grupos: list[Grupo]
    avisos: list[str] = field(default_factory=list)
    hallazgos: list = field(default_factory=list)


@dataclass
class Medicion:
    espectro: Espectro  # espectro de referencia (grupo más corto) con los coeficientes del equipo
    picos: list[Pico]
    grupos: list[Grupo]
    avisos: list[str]
    hallazgos: list = field(default_factory=list)


def _redondear_tiempo(t_us: float, equipo: Equipo, tope_us: int) -> int:
    info = equipo.info
    inc = max(info.tiempo_incremento_us, 1)
    t = int(round(t_us / inc) * inc)
    return int(min(max(t, info.tiempo_min_us), info.tiempo_max_us, tope_us))


def _medir(equipo: Equipo, tiempo_us: int, promedios: int = 1) -> np.ndarray:
    equipo.configurar(tiempo_us, promedios)
    return equipo.adquirir()


def explorar(equipo: Equipo, cfg: ConfigMedicion) -> tuple[int, np.ndarray]:
    """Busca un tiempo en que el espectro no sature y tenga señal."""
    sat = equipo.info.saturacion
    tope = min(cfg.tiempo_max_us, equipo.info.tiempo_max_us)
    t = _redondear_tiempo(cfg.tiempo_exploracion_us, equipo, tope)
    t_saturado = None  # menor tiempo conocido que satura
    for _ in range(30):
        y = _medir(equipo, t)
        maximo = y.max()
        if maximo >= 0.98 * sat:
            t_saturado = t if t_saturado is None else min(t_saturado, t)
            if t <= equipo.info.tiempo_min_us:
                return t, y  # satura incluso al mínimo: se sigue y se avisará por pico
            t = _redondear_tiempo(t / 10, equipo, tope)
            continue
        base = estimar_base(y)
        fraccion = (maximo - base) / (sat - base)
        if fraccion < 0.2 and t < tope:
            propuesto = t * min(cfg.nivel_objetivo / max(fraccion, 1e-3), 10)
            if t_saturado is not None:
                propuesto = min(propuesto, (t + t_saturado) / 2)
            nuevo = _redondear_tiempo(propuesto, equipo, tope)
            if nuevo <= t:
                return t, y
            t = nuevo
            continue
        return t, y
    return t, y


def planificar_manual(equipo: Equipo, cfg: ConfigMedicion) -> PlanMedicion:
    """Modo manual: un solo grupo con el tiempo y los promedios que fijó el usuario."""
    info = equipo.info
    t = _redondear_tiempo(cfg.tiempo_manual_ms * 1000, equipo, info.tiempo_max_us)
    n = int(cfg.promedios_manual)
    avisos: list[str] = []
    y0 = _medir(equipo, t)
    hallazgos = diagnostico.revisar_luz(y0, info.saturacion, restado_oscuro=False)
    if any(h.gravedad == diagnostico.ERROR for h in hallazgos):
        return PlanMedicion(t, y0, [], avisos + [h.mensaje for h in hallazgos], hallazgos)
    picos = detectar_picos(y0, info.saturacion, cfg.snr_minimo)
    if not picos:
        avisos.append("No se detectaron picos con el tiempo de integración elegido: auméntelo o use el modo automático.")
        return PlanMedicion(t, y0, [], avisos, hallazgos)
    saturados = sum(p.estado != NORMAL for p in picos)
    if saturados:
        avisos.append(f"Modo manual: {saturados} pico(s) saturan con {t / 1000:g} ms; se estiman desde los flancos "
                      "o se excluyen. Reduzca el tiempo de integración o use el modo automático.")
    hallazgos += diagnostico.revisar_calentamiento(y0, _medir(equipo, t), info.saturacion)
    avisos += [h.mensaje for h in hallazgos if h.codigo == "lampara_calentando"]
    return PlanMedicion(t, y0, [Grupo(t, n, [p.pixel for p in picos])], avisos, hallazgos)


def planificar(equipo: Equipo, cfg: ConfigMedicion | None = None) -> PlanMedicion:
    """Exploración y cálculo de tiempo y promedios por pico (lámpara encendida)."""
    cfg = cfg or ConfigMedicion()
    if cfg.modo == MANUAL:
        return planificar_manual(equipo, cfg)
    info = equipo.info
    tope = min(cfg.tiempo_max_us, info.tiempo_max_us)
    avisos: list[str] = []
    t0, y0 = explorar(equipo, cfg)
    base = estimar_base(y0)
    util = max(info.saturacion - base, 1.0)

    ruido = estimar_ruido(y0)
    # ¿Llega luz, y es de líneas? Se mira la exploración más larga posible.
    t_max_luz = _redondear_tiempo(max(t0 * cfg.factor_exploracion_larga, t0), equipo, tope)
    y_luz = y0 if t_max_luz == t0 else _medir(equipo, t_max_luz)
    hallazgos = diagnostico.revisar_luz(y0, info.saturacion, restado_oscuro=False)
    if any(h.codigo == "sin_luz" for h in hallazgos) and t_max_luz > t0:
        hallazgos = diagnostico.revisar_luz(y_luz, info.saturacion, restado_oscuro=False)
    if any(h.gravedad == diagnostico.ERROR for h in hallazgos):
        return PlanMedicion(t0, y0, [], avisos + [h.mensaje for h in hallazgos], hallazgos)
    picos = [(p, t0) for p in detectar_picos(y0, info.saturacion, cfg.snr_minimo)]

    # Segunda exploración, más larga, para encontrar picos débiles que no se
    # ven en la primera. Los fuertes saturarán ahí, pero ya están en la lista.
    if t_max_luz > t0:
        y_larga = y_luz
        for p in detectar_picos(y_larga, info.saturacion, cfg.snr_minimo):
            if p.estado == NORMAL and all(abs(p.pixel - q.pixel) > 3 for q, _ in picos):
                picos.append((p, t_max_luz))

    if not picos:
        avisos.append("No se detectaron picos: revise que la lámpara esté encendida y la fibra conectada.")
        return PlanMedicion(t0, y0, [], avisos, hallazgos)

    necesidades = []  # (pixel, tiempo_us, promedios)
    for p, t in picos:
        altura = p.altura
        if p.estado != NORMAL:
            # Saturado en la exploración: se reduce el tiempo hasta que deje de saturar.
            while t > info.tiempo_min_us:
                t = _redondear_tiempo(t / 4, equipo, tope)
                y = _medir(equipo, t)
                i = int(round(p.pixel))
                cima = y[max(i - 3, 0): i + 4].max()
                if cima < 0.98 * info.saturacion:
                    altura = cima - estimar_base(y)
                    break
            else:
                avisos.append(
                    f"El pico en el píxel {p.pixel:.0f} satura incluso con el tiempo mínimo "
                    f"({info.tiempo_min_us} µs): atenúe la luz (aleje la fibra, use una fibra "
                    "más delgada o un filtro de densidad neutra) y repita."
                )
                necesidades.append((p.pixel, info.tiempo_min_us, 1))
                continue
        tasa = max(altura, 1e-9) / t  # cuentas por µs
        t_ideal = cfg.nivel_objetivo * util / tasa
        t_pico = _redondear_tiempo(t_ideal, equipo, tope)
        nivel = tasa * t_pico / util
        if nivel < cfg.nivel_minimo:
            avisos.append(
                f"El pico en el píxel {p.pixel:.0f} es débil: llega solo al {nivel:.0%} de la escala "
                "con el tiempo máximo; se compensa con promedios."
            )
        # Promedios para alcanzar el SNR objetivo (el ruido se toma de la exploración).
        snr_uno = tasa * t_pico / ruido
        promedios = math.ceil((cfg.snr_objetivo / max(snr_uno, 1e-9)) ** 2)
        limite_tiempo = max(int(cfg.tiempo_max_grupo_s * 1e6 / t_pico), 1)
        promedios = int(min(max(promedios, 1), cfg.promedios_max, limite_tiempo))
        necesidades.append((p.pixel, t_pico, promedios))

    # ¿La lámpara ya está estable? Se repite la primera lectura y se compara.
    hallazgos += diagnostico.revisar_calentamiento(y0, _medir(equipo, t0), info.saturacion)
    avisos += [h.mensaje for h in hallazgos if h.codigo == "lampara_calentando"]

    # Agrupación: se ordena por tiempo y se juntan los que caben en el factor;
    # el grupo usa el tiempo más corto (ninguno satura) y los promedios mayores.
    grupos: list[Grupo] = []
    for pixel, t, n in sorted(necesidades, key=lambda x: x[1]):
        if grupos and t <= grupos[-1].tiempo_us * cfg.factor_agrupacion:
            g = grupos[-1]
            g.pixeles_picos.append(pixel)
            g.promedios = max(g.promedios, n)
        else:
            grupos.append(Grupo(t, n, [pixel]))
    for g in grupos:
        g.tiempo_us = _tiempo_del_grupo(g.tiempo_us, tiempos_ideales(g, necesidades), cfg, equipo, tope)
        g.promedios = int(min(g.promedios, max(int(cfg.tiempo_max_grupo_s * 1e6 / g.tiempo_us), 1)))
    return PlanMedicion(t0, y0, grupos, avisos, hallazgos)


def tiempos_ideales(g: Grupo, necesidades) -> list[float]:
    return [t for p, t, _ in necesidades if p in g.pixeles_picos]


def _tiempo_del_grupo(t_min: float, tiempos, cfg: ConfigMedicion, equipo: Equipo, tope: int) -> int:
    """Media geométrica de los tiempos ideales del grupo, sin que el más brillante pase de nivel_maximo."""
    t_max = max(tiempos) if tiempos else t_min
    t = min(math.sqrt(t_min * t_max), t_min * cfg.nivel_maximo / cfg.nivel_objetivo)
    return _redondear_tiempo(max(t, t_min), equipo, tope)


def _ventana(y: np.ndarray, p: float) -> np.ndarray:
    i = int(round(p))
    return y[max(i - 3, 0): i + 4]


def _tiempo_corregido(puntos, offset: float, cfg: ConfigMedicion, sat: float) -> float | None:
    """Tiempo para llevar un pico al nivel objetivo, según sus lecturas anteriores.

    La cima crece linealmente con el tiempo: con dos lecturas sin saturar se usa la recta que pasa por
    ellas; con una, la recta desde el oscuro electrónico. Si solo hay lecturas saturadas, el tiempo se
    reduce ×0,8 y luego ×0,5. El resultado se mantiene siempre entre el mayor tiempo que quedó bajo
    y el menor que quedó alto o saturado (búsqueda acotada), así no oscila."""
    objetivo = cfg.nivel_objetivo * sat
    validos = [(t, c) for t, c, s in puntos if not s]
    bajos = [t for t, c, s in puntos if not s and c < cfg.nivel_aceptado_min * sat]
    altos = [t for t, c, s in puntos if s or c > cfg.nivel_maximo * sat]
    t_lo, t_hi = (max(bajos) if bajos else None), (min(altos) if altos else None)
    t = None
    if len(validos) >= 2 and validos[-1][0] != validos[-2][0]:
        (t1, c1), (t2, c2) = validos[-2], validos[-1]
        pendiente = (c2 - c1) / (t2 - t1)
        if pendiente > 0:
            t = t2 + (objetivo - c2) / pendiente
    if t is None and validos:
        t2, c2 = validos[-1]
        t = t2 * (objetivo - offset) / max(c2 - offset, 1e-9)
    if t is None:
        t = t_hi * (0.8 if len(altos) == 1 else 0.5)
    if t_lo is not None and t_hi is not None:
        if t_hi <= t_lo * 1.0001:
            return None
        if not t_lo < t < t_hi:
            t = math.sqrt(t_lo * t_hi)
    elif t_lo is not None and t <= t_lo:
        t = t_lo * 1.25
    elif t_hi is not None and t >= t_hi:
        t = t_hi * 0.8
    return t if t > 0 else None


def medir_lampara(equipo: Equipo, plan: PlanMedicion, cfg: ConfigMedicion | None = None) -> None:
    """Mide cada grupo con la lámpara encendida.

    En modo automático cada pico debe quedar entre `nivel_aceptado_min` y `nivel_maximo` de la escala
    (80–90 %, lo que recomienda Ocean). Los que quedan fuera pasan a un grupo nuevo con el tiempo
    corregido a partir de sus lecturas (ver `_tiempo_corregido`); los demás conservan su tiempo.
    No se corrige un pico débil que ya está
    en el tiempo máximo (falta de señal) ni uno que satura con el tiempo mínimo."""
    cfg = cfg or ConfigMedicion()
    sat = equipo.info.saturacion
    tope = min(cfg.tiempo_max_us, equipo.info.tiempo_max_us)
    historial: dict[float, list] = {}  # por pico: (tiempo, cima, saturado) de cada lectura
    deseado: dict[float, float] = {}  # por pico: último tiempo corregido
    i = 0
    while i < len(plan.grupos):
        g = plan.grupos[i]
        i += 1
        if cfg.modo == MANUAL:  # el usuario fijó los parámetros: no se cambian
            _repetir(equipo, g, _medir(equipo, g.tiempo_us, g.promedios), cfg.repeticiones)
            g.oscuro = None
            continue
        y = _medir(equipo, g.tiempo_us, g.promedios)
        offset = float(np.percentile(y, 1))  # parte que no crece con el tiempo (oscuro electrónico)
        aceptados, saturados, corregir = [], [], []  # corregir: (pixel, tiempo nuevo)
        for p in g.pixeles_picos:
            cima = float(_ventana(y, p).max())
            nivel = cima / sat
            puntos = historial.setdefault(p, [])
            puntos.append((g.tiempo_us, cima, nivel >= 0.98))
            en_rango = cfg.nivel_aceptado_min <= nivel <= cfg.nivel_maximo
            if en_rango or len(puntos) > REINTENTOS_SATURACION:
                aceptados.append(p)
            elif nivel >= 0.98 and g.tiempo_us <= equipo.info.tiempo_min_us:
                aceptados.append(p)  # satura incluso con el tiempo mínimo: se estima desde los flancos
            elif nivel < cfg.nivel_aceptado_min and g.tiempo_us >= tope:
                aceptados.append(p)  # falta de señal: ya está en el tiempo máximo
            else:
                t_nuevo = _tiempo_corregido(puntos, offset, cfg, sat)
                if t_nuevo is None or _redondear_tiempo(t_nuevo, equipo, tope) == g.tiempo_us:
                    aceptados.append(p)  # el incremento del equipo no permite acercarse más
                else:
                    corregir.append((p, t_nuevo))
                    deseado[p] = t_nuevo
            if p in aceptados and nivel >= 0.98:
                saturados.append(p)
        if corregir:
            # Los picos a corregir se agrupan por su tiempo nuevo y se miden aparte.
            nuevos: list[Grupo] = []
            for p, t in sorted(corregir, key=lambda x: x[1]):
                if nuevos and t <= nuevos[-1].tiempo_us * cfg.factor_agrupacion:
                    nuevos[-1].pixeles_picos.append(p)
                else:
                    nuevos.append(Grupo(_redondear_tiempo(t, equipo, tope), g.promedios, [p],
                                        reintentos=g.reintentos + 1))
            for n in nuevos:
                n.promedios = int(min(n.promedios, max(int(cfg.tiempo_max_grupo_s * 1e6 / n.tiempo_us), 1)))
            plan.grupos.extend(nuevos)
            # Las correcciones aún sin medir se juntan si sus tiempos caben en el factor (menos lecturas).
            pendientes = sorted((x for x in plan.grupos[i:] if x.reintentos > 0), key=lambda x: x.tiempo_us)
            juntos: list[Grupo] = []
            for x in pendientes:
                if juntos and x.tiempo_us <= juntos[-1].tiempo_us * cfg.factor_agrupacion:
                    juntos[-1].pixeles_picos += x.pixeles_picos
                    juntos[-1].promedios = max(juntos[-1].promedios, x.promedios)
                    juntos[-1].reintentos = max(juntos[-1].reintentos, x.reintentos)
                else:
                    juntos.append(x)
            for x in juntos:
                tiempos = [deseado.get(p, x.tiempo_us) for p in x.pixeles_picos]
                x.tiempo_us = _tiempo_del_grupo(min(tiempos), tiempos, cfg, equipo, tope)
            plan.grupos[i:] = [x for x in plan.grupos[i:] if x.reintentos == 0] + juntos
        g.pixeles_picos = aceptados
        if not aceptados:
            g.lampara = None
            continue
        if saturados:
            lam = equipo.info.longitudes_onda
            donde = ", ".join(f"{float(np.interp(p, np.arange(len(lam)), lam)):.1f} nm" for p in saturados)
            plan.avisos.append(
                f"El grupo medido con {g.tiempo_us / 1000:g} ms quedó saturado en {donde} después de "
                f"{g.reintentos} reintentos: la lámpara sigue subiendo (espere a que se caliente) o llega "
                "demasiada luz. Esos picos se estiman desde sus flancos o se descartan; repita la medición.")
        _repetir(equipo, g, y, cfg.repeticiones)
        g.oscuro = None  # cualquier oscuro anterior ya no corresponde
    plan.grupos = [g for g in plan.grupos if g.pixeles_picos]
    plan.grupos.sort(key=lambda g: g.tiempo_us)


def _repetir(equipo: Equipo, g: Grupo, primera: np.ndarray, repeticiones: int) -> None:
    """Completa las lecturas repetidas del grupo con sus mismos parámetros; `lampara` es el promedio."""
    g.lecturas = [primera] + [_medir(equipo, g.tiempo_us, g.promedios) for _ in range(max(int(repeticiones), 1) - 1)]
    g.lampara = np.mean(g.lecturas, axis=0)


def _cima_cruda(g: Grupo) -> np.ndarray:
    """Máximo píxel a píxel de las lecturas repetidas (para detectar saturación en cualquiera)."""
    return np.max(g.lecturas, axis=0) if g.lecturas else g.lampara


def _centros_repetidos(g: Grupo, pico: Pico, cfg: ConfigMedicion, saturacion: float) -> Pico:
    """Mide el centro del pico en cada lectura repetida y guarda su dispersión."""
    if len(g.lecturas) < 2 or pico.estado != NORMAL:
        return replace(pico, repeticiones=max(len(g.lecturas), 1))
    centros = []
    for lectura in g.lecturas:
        mascara = lectura >= 0.98 * saturacion
        cercanos = [p for p in detectar_picos(lectura - g.oscuro, snr_minimo=cfg.snr_minimo, mascara_saturacion=mascara)
                    if abs(p.pixel - pico.pixel) <= 1.5 and p.estado == NORMAL]
        if cercanos:
            centros.append(min(cercanos, key=lambda p: abs(p.pixel - pico.pixel)).pixel)
    if len(centros) < 2:
        return replace(pico, repeticiones=len(g.lecturas))
    return replace(pico, repeticiones=len(centros), desv_repeticion_pixel=float(np.std(centros, ddof=1)))


def medir_oscuro(equipo: Equipo, plan: PlanMedicion) -> None:
    """Mide el oscuro de cada grupo (lámpara apagada o tapada)."""
    for g in plan.grupos:
        g.oscuro = _medir(equipo, g.tiempo_us, g.promedios)


def _cima_grupo(g: Grupo) -> float:
    """Cuentas máximas (lámpara, sin restar oscuro) en los picos que se miden en este grupo."""
    return float(max(_cima_cruda(g)[max(int(round(p)) - 3, 0): int(round(p)) + 4].max() for p in g.pixeles_picos))


def combinar(equipo: Equipo, plan: PlanMedicion, cfg: ConfigMedicion | None = None) -> Medicion:
    """Toma cada pico del espectro neto de su grupo."""
    cfg = cfg or ConfigMedicion()
    info = equipo.info
    avisos = list(plan.avisos) + list(info.avisos)
    hallazgos = list(plan.hallazgos)
    picos: list[Pico] = []
    pixeles_por_grupo: list[list[float]] = []  # centro de cada pico tomado de cada grupo
    for g in plan.grupos:
        if g.lampara is None or g.oscuro is None:
            raise RuntimeError("Faltan la medición de la lámpara o del oscuro")
        mascara = _cima_cruda(g) >= 0.98 * info.saturacion
        encontrados = detectar_picos(g.neto, snr_minimo=cfg.snr_minimo, mascara_saturacion=mascara)
        tomados: list[float] = []
        for objetivo in g.pixeles_picos:
            cercanos = [p for p in encontrados if abs(p.pixel - objetivo) <= 3]
            if cercanos:
                elegido = min(cercanos, key=lambda p: abs(p.pixel - objetivo))
                if float(elegido.pixel) in tomados:
                    continue  # dos picos previstos muy juntos resultaron ser el mismo en este grupo
                picos.append(_centros_repetidos(g, elegido, cfg, info.saturacion))
                tomados.append(float(elegido.pixel))
        pixeles_por_grupo.append(tomados)
    picos.sort(key=lambda p: p.pixel)

    referencia = min(plan.grupos, key=lambda g: g.tiempo_us)
    for g in plan.grupos:
        hallazgos += diagnostico.revisar_oscuro(g.lampara, g.oscuro, g.tiempo_us)
    hallazgos += diagnostico.revisar_estabilidad(
        plan.exploracion, plan.exploracion_tiempo_us, referencia.lampara, referencia.oscuro,
        referencia.tiempo_us, info.saturacion,
    )
    mas_largo = max(plan.grupos, key=lambda g: g.tiempo_us)
    hallazgos += [h for h in diagnostico.revisar_luz(mas_largo.neto, info.saturacion, restado_oscuro=True)
                  if h.codigo != "sin_luz"]
    espectro = Espectro(
        intensidades=referencia.neto,
        coeficientes=np.asarray(info.coeficientes, float),
        numero_serie=info.numero_serie,
        tiempo_integracion_s=referencia.tiempo_us / 1e6,
        promedios=referencia.promedios,
        metadatos={
            "modelo": info.modelo,
            "grupos": [
                {"tiempo_us": g.tiempo_us, "promedios": g.promedios, "picos": len(g.pixeles_picos),
                 "repeticiones": max(len(g.lecturas), 1),
                 "reintentos": g.reintentos,
                 "maximo_lampara": _cima_grupo(g), "saturacion": float(info.saturacion),
                 "pixeles": pixeles,
                 "cimas": [float(_cima_cruda(g)[max(int(round(p)) - 3, 0): int(round(p)) + 4].max()) for p in pixeles]}
                for g, pixeles in zip(plan.grupos, pixeles_por_grupo)
            ],
        },
    )
    return Medicion(espectro, picos, plan.grupos, avisos, hallazgos)


def grupos_usados(lineas: list[dict], grupos: list[dict]) -> list[dict]:
    """Deja solo los grupos con picos usados en la calibración (los de la tabla de líneas).

    Los grupos se renumeran en orden y cada línea recibe su grupo, tiempo de integración y
    promedios. En cada grupo, `picos` y `maximo_lampara` cuentan solo esas líneas; los picos
    medidos que no coinciden con una línea de referencia no se muestran."""
    usados = []
    for g in grupos:
        pixeles = g.get("pixeles", [])
        suyas = [l for l in lineas if "grupo" not in l and l.get("fuente") in (None, g.get("fuente"))
                 and any(abs(l["pixel"] - p) < 1e-6 for p in pixeles)]
        if not suyas:
            continue
        n = len(usados) + 1
        for l in suyas:
            l["grupo"], l["tiempo_ms"], l["promedios"] = n, g["tiempo_us"] / 1000, g["promedios"]
        cimas = [c for p, c in zip(pixeles, g.get("cimas", []))
                 if any(abs(l["pixel"] - p) < 1e-6 for l in suyas)]
        usados.append(dict(g, picos=len(suyas), maximo_lampara=max(cimas) if cimas else g["maximo_lampara"]))
    return usados


def analizar_medicion(medicion: Medicion, config=None):
    """Análisis de la calibración más el diagnóstico de inconsistencias."""
    from .calibracion import analizar

    resultado = analizar(medicion.espectro, config, picos=medicion.picos)
    resultado.avisos[:0] = medicion.avisos
    lam = medicion.espectro.longitudes_onda
    hallazgos = list(medicion.hallazgos)
    hallazgos += diagnostico.revisar_fuente(resultado, medicion.picos, medicion.espectro.coeficientes,
                                            (float(lam.min()), float(lam.max())))
    hallazgos += diagnostico.revisar_resultado(resultado)
    return diagnostico.aplicar(resultado, hallazgos)


def analizar_fuentes(fuentes: list[tuple[str, Medicion]], config=None):
    """Análisis con varias fuentes de luz medidas con el mismo equipo (cada una con su oscuro).

    Los picos de cada fuente se emparejan solo con las líneas de su lámpara y todas las líneas
    entran en un único ajuste. El diagnóstico de fuente se hace para cada lámpara por separado."""
    from types import SimpleNamespace

    from .calibracion import analizar
    from .lineas import cargar_lineas

    if len(fuentes) == 1:
        return analizar_medicion(fuentes[0][1], config)
    referencia = fuentes[0][1]
    resultado = analizar(referencia.espectro, config, fuentes=[(l, m.picos) for l, m in fuentes])
    lam = referencia.espectro.longitudes_onda
    avisos, hallazgos = [], []
    for lampara, m in fuentes:
        avisos += [f"[{lampara}] {a}" for a in m.avisos]
        hallazgos += list(m.hallazgos)
        una = SimpleNamespace(lampara=lampara, lineas_referencia=cargar_lineas(lampara),
                              coeficientes_recomendados=resultado.coeficientes_recomendados,
                              resolucion_medida_nm=resultado.resolucion_medida_nm,
                              comparaciones=[c for c in resultado.comparaciones if c.fuente == lampara])
        hallazgos += diagnostico.revisar_fuente(una, m.picos, m.espectro.coeficientes, (float(lam.min()), float(lam.max())))
    resultado.avisos[:0] = list(dict.fromkeys(avisos))
    hallazgos += diagnostico.revisar_resultado(resultado)
    return diagnostico.aplicar(resultado, hallazgos)
