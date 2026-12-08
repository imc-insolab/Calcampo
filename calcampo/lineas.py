"""Líneas de emisión de referencia de una lámpara Hg-Ar.

Los valores salen de la base NIST Atomic Spectra Database (longitudes de onda
en aire, especies neutras Hg I y Ar I, 200–1100 nm), guardada en
`datos/lineas_nist_hg_ar.csv` por `herramientas/generar_lineas_nist.py`.

De esa base se usan para calibrar solo las líneas que una lámpara Hg-Ar de
baja presión emite con intensidad suficiente (`LINEAS_CALIBRACION`). Las
líneas vecinas que podrían mezclarse con ellas se cargan con `util=False`:
nunca se usan para calibrar, pero sirven para descartar un pico que, con la
resolución del equipo, podría ser la suma de dos líneas.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ARCHIVO_NIST = Path(__file__).parent / "datos" / "lineas_nist_hg_ar.csv"

# Líneas habituales de una lámpara Hg-Ar (valor aproximado; el valor exacto
# se toma de NIST). Hg 313,16 nm no se incluye porque es un doblete
# (313,155 + 313,184 nm) que ningún equipo compacto separa.
LINEAS_CALIBRACION = {
    "Hg": (253.652, 296.728, 302.150, 334.148, 365.016, 404.657, 407.784, 435.834,
           546.075, 576.961, 579.067, 1013.975),
    "Ar": (696.543, 706.722, 710.748, 714.704, 727.294, 738.398, 750.387, 751.465, 763.511,
           772.376, 794.818, 800.616, 801.479, 810.369, 811.531, 826.452, 840.821,
           842.465, 852.144, 866.794, 912.297, 922.450, 965.779, 978.450, 1047.005),
}

# Líneas "más prominentes" de una lámpara Hg-Ar según Ocean (guía MNL-1015 y
# manual HG-1). El emparejamiento empieza por ellas; las demás de la lista
# sirven de apoyo (por ejemplo en el NIR, donde Ocean casi no lista líneas).
# 313,16 y 772,40 nm de la lista de Ocean son mezclas de dos líneas y 365,01 nm
# es un triplete: se usan solo si la resolución las separa.
PRIORITARIAS_OCEAN = {
    "Hg": (253.652, 296.728, 302.150, 334.148, 365.016, 404.657, 407.784, 435.834,
           546.075, 576.961, 579.067),
    "Ar": (696.543, 706.722, 710.748, 727.294, 738.398, 750.387, 763.511, 794.818,
           800.616, 811.531, 826.452, 842.465, 852.144, 866.794, 912.297, 922.450),
}

# Una línea vecina cuenta como posible mezcla si está a menos de esta
# distancia y tiene al menos esta fracción de la intensidad de la línea.
VENTANA_VECINAS_NM = 5.0
FRACCION_VECINAS = 0.10


@dataclass(frozen=True)
class LineaReferencia:
    longitud_onda: float  # nm, en aire
    elemento: str  # "Hg" o "Ar"
    util: bool = True  # False: solo sirve para detectar mezclas
    prioritaria: bool = False  # en la lista de líneas prominentes de Ocean
    incertidumbre_nm: float | None = None
    intensidad_nist: float | None = None


@dataclass(frozen=True)
class _FilaNist:
    elemento: str
    longitud_onda: float
    incertidumbre: float | None
    intensidad: float


def _leer_nist(ruta: Path = ARCHIVO_NIST) -> list[_FilaNist]:
    filas = []
    with open(ruta, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            filas.append(_FilaNist(
                r["elemento"],
                float(r["longitud_onda_aire_nm"]),
                float(r["incertidumbre_nm"]) if r["incertidumbre_nm"] else None,
                float(r["intensidad_relativa"]) if r["intensidad_relativa"] else 0.0,
            ))
    return filas


@lru_cache(maxsize=1)
def cargar_lineas_hg_ar() -> tuple[LineaReferencia, ...]:
    nist = _leer_nist()
    lineas: dict[float, LineaReferencia] = {}

    for elemento, aproximadas in LINEAS_CALIBRACION.items():
        propias = [f for f in nist if f.elemento == elemento]
        for aprox in aproximadas:
            fila = min(propias, key=lambda f: abs(f.longitud_onda - aprox))
            if abs(fila.longitud_onda - aprox) > 0.01:
                raise ValueError(f"{elemento} {aprox} nm no está en la tabla de NIST")
            prioritaria = any(abs(fila.longitud_onda - o) < 0.01 for o in PRIORITARIAS_OCEAN[elemento])
            lineas[fila.longitud_onda] = LineaReferencia(
                fila.longitud_onda, elemento, True, prioritaria, fila.incertidumbre, fila.intensidad
            )
            for vecina in propias:
                if (
                    vecina is not fila
                    and abs(vecina.longitud_onda - fila.longitud_onda) <= VENTANA_VECINAS_NM
                    and vecina.intensidad >= FRACCION_VECINAS * fila.intensidad
                    and vecina.longitud_onda not in lineas
                ):
                    lineas[vecina.longitud_onda] = LineaReferencia(
                        vecina.longitud_onda, elemento, False, False, vecina.incertidumbre, vecina.intensidad
                    )

    # Una vecina que resultó ser también línea de calibración queda como útil.
    return tuple(sorted(lineas.values(), key=lambda l: l.longitud_onda))


LINEAS_HG_AR = cargar_lineas_hg_ar()


def lineas_en_rango(minimo: float, maximo: float, lineas=LINEAS_HG_AR):
    """Todas las líneas (útiles o no) dentro de [minimo, maximo] nm."""
    return [l for l in lineas if minimo <= l.longitud_onda <= maximo]
