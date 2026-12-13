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


# Veces que se acorta a la mitad el tiempo de un grupo cuyos picos saturan al medir la lámpara.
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
    nivel_minimo: float = 0.30  # por debajo, el pico se considera débil
    snr_objetivo: float = 300.0  # SNR que se busca con los promedios
    promedios_max: int = 100
    tiempo_max_grupo_s: float = 10.0  # tiempo total de adquisición por grupo
    tiempo_max_us: int = 10_000_000  # tope propio, además del del equipo
    tiempo_exploracion_us: int = 100_000
    factor_agrupacion: float = 1.5  # picos con tiempos dentro de este factor se miden juntos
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
        g.promedios = int(min(g.promedios, max(int(cfg.tiempo_max_grupo_s * 1e6 / g.tiempo_us), 1)))
    return PlanMedicion(t0, y0, grupos, avisos, hallazgos)


def medir_lampara(equipo: Equipo, plan: PlanMedicion, cfg: ConfigMedicion | None = None) -> None:
    """Mide cada grupo con la lámpara encendida.

    Si solo algunos picos del grupo saturan, esos pasan a un grupo nuevo con la mitad del tiempo y
    los demás se quedan con su tiempo (así un pico brillante no deja débiles a los otros). Si saturan
    todos, se acorta el tiempo del grupo a la mitad y se repite."""
    cfg = cfg or ConfigMedicion()
    sat = equipo.info.saturacion
    tope = min(cfg.tiempo_max_us, equipo.info.tiempo_max_us)
    i = 0
    while i < len(plan.grupos):
        g = plan.grupos[i]
        i += 1
        if cfg.modo == MANUAL:  # el usuario fijó los parámetros: no se cambian
            _repetir(equipo, g, _medir(equipo, g.tiempo_us, g.promedios), cfg.repeticiones)
            g.oscuro = None
            continue
        while True:
            y = _medir(equipo, g.tiempo_us, g.promedios)
            cimas = [y[max(int(round(p)) - 3, 0): int(round(p)) + 4].max() for p in g.pixeles_picos]
            saturados = [p for p, c in zip(g.pixeles_picos, cimas) if c >= 0.98 * sat]
            if (not saturados or g.tiempo_us <= equipo.info.tiempo_min_us
                    or g.reintentos >= REINTENTOS_SATURACION):
                break  # el tiempo del grupo es siempre el de la lectura que se guarda
            # La lámpara puede haber subido desde la exploración (calentamiento: las líneas de Hg
            # crecen mucho los primeros minutos) o un pico se estimó mal.
            t_nuevo = _redondear_tiempo(g.tiempo_us * 0.5, equipo, tope)
            if len(saturados) < len(g.pixeles_picos):
                g.pixeles_picos = [p for p in g.pixeles_picos if p not in saturados]
                plan.grupos.append(Grupo(t_nuevo, g.promedios, saturados, reintentos=g.reintentos + 1))
                continue  # se vuelve a medir este grupo sin los picos que se fueron
            g.tiempo_us = t_nuevo
            g.reintentos += 1
        if saturados:
            lam = equipo.info.longitudes_onda
            donde = ", ".join(f"{float(np.interp(p, np.arange(len(lam)), lam)):.1f} nm" for p in saturados)
            plan.avisos.append(
                f"El grupo medido con {g.tiempo_us / 1000:g} ms quedó saturado en {donde} después de "
                f"{g.reintentos} reintentos: la lámpara sigue subiendo (espere a que se caliente) o llega "
                "demasiada luz. Esos picos se estiman desde sus flancos o se descartan; repita la medición.")
        _repetir(equipo, g, y, cfg.repeticiones)
        g.oscuro = None  # cualquier oscuro anterior ya no corresponde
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
        suyas = [l for l in lineas if "grupo" not in l and any(abs(l["pixel"] - p) < 1e-6 for p in pixeles)]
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
