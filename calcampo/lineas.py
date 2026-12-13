"""Líneas de emisión de referencia de las lámparas de calibración.

Los valores salen de la base NIST Atomic Spectra Database (longitudes de onda
en aire, especies neutras Hg I, Ar I y Xe I, 200–1100 nm), guardada en
`datos/lineas_nist.csv` por `herramientas/generar_lineas_nist.py`.

Cada lámpara (`LAMPARAS`) emite las líneas de uno o más elementos. Para una
lámpara se usan para calibrar solo las líneas que una lámpara de baja presión
de esos elementos emite con intensidad suficiente (`LINEAS_CALIBRACION`). Las
líneas vecinas que podrían mezclarse con ellas, de cualquiera de los elementos
de la lámpara, se cargan con `util=False`: nunca se usan para calibrar, pero
sirven para descartar un pico que, con la resolución del equipo, podría ser la
suma de dos líneas.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

ARCHIVO_NIST = Path(__file__).parent / "datos" / "lineas_nist.csv"

# Lámparas que se pueden elegir: elementos que emite cada una y nombre para mostrar.
LAMPARAS = {
    "Hg-Ar": ("Hg", "Ar"),
    "Hg": ("Hg",),
    "Ar": ("Ar",),
    "Xe": ("Xe",),
}
NOMBRES_LAMPARAS = {
    "Hg-Ar": "Mercurio-argón (Hg-Ar)",
    "Hg": "Mercurio (Hg)",
    "Ar": "Argón (Ar)",
    "Xe": "Xenón (Xe)",
}
NOMBRES_ELEMENTOS = {"Hg": "mercurio", "Ar": "argón", "Xe": "xenón"}
LAMPARA_POR_DEFECTO = "Hg-Ar"

# Líneas habituales de cada elemento en una lámpara de baja presión (valor
# aproximado; el valor exacto se toma de NIST). Hg 313,16 nm no se incluye
# porque es un doblete (313,155 + 313,184 nm) que ningún equipo compacto separa.
# Xe: las líneas Xe I de la lista de Ocean (guía de las lámparas AR-2…XE-2) más
# las Xe I más intensas de NIST en el NIR. Las de Xe II de esa lista (452,19,
# 466,85, 469,80 nm) no se usan: una lámpara de baja presión emite sobre todo
# la especie neutra. Xe 764,20 + 764,39 nm no se incluye: es un doblete.
LINEAS_CALIBRACION = {
    "Hg": (253.652, 296.728, 302.150, 334.148, 365.016, 404.657, 407.784, 435.834,
           546.075, 576.961, 579.067, 1013.975),
    "Ar": (696.543, 706.722, 710.748, 714.704, 727.294, 738.398, 750.387, 751.465, 763.511,
           772.376, 794.818, 800.616, 801.479, 810.369, 811.531, 826.452, 840.821,
           842.465, 852.144, 866.794, 912.297, 922.450, 965.779, 978.450, 1047.005),
    "Xe": (469.097, 473.415, 479.262, 480.702, 482.971, 484.329, 491.651, 492.315, 755.979,
           758.468, 780.265, 788.132, 796.734, 805.726, 806.134, 820.634, 823.163, 826.652,
           828.012, 834.682, 840.919, 881.941, 895.225, 904.545, 916.265, 979.970, 992.320,
           1083.834),
}

# Líneas "más prominentes" según Ocean (Hg-Ar: guía MNL-1015 y manual HG-1;
# Xe: guía de las lámparas AR-2…XE-2, solo las Xe I). El emparejamiento empieza por ellas; las demás de la lista
# sirven de apoyo (por ejemplo en el NIR, donde Ocean casi no lista líneas).
# 313,16 y 772,40 nm de la lista de Ocean son mezclas de dos líneas y 365,01 nm
# es un triplete: se usan solo si la resolución las separa.
PRIORITARIAS_OCEAN = {
    "Hg": (253.652, 296.728, 302.150, 334.148, 365.016, 404.657, 407.784, 435.834,
           546.075, 576.961, 579.067),
    "Ar": (696.543, 706.722, 710.748, 727.294, 738.398, 750.387, 763.511, 794.818,
           800.616, 811.531, 826.452, 842.465, 852.144, 866.794, 912.297, 922.450),
    "Xe": (469.097, 473.415, 479.262, 480.702, 482.971, 484.329, 491.651, 492.315, 755.979,
           758.468, 780.265, 788.132, 796.734, 805.726, 806.134, 823.163, 826.652, 881.941,
           904.545, 916.265, 979.970, 992.320, 1083.834),
}

# Una línea vecina cuenta como posible mezcla si está a menos de esta
# distancia y tiene al menos esta fracción de la intensidad de la línea. Entre
# elementos distintos las intensidades de NIST no son comparables (cada
# espectro tiene su escala), así que cada una se divide antes por la mediana de
# las líneas de calibración de su elemento.
VENTANA_VECINAS_NM = 5.0
FRACCION_VECINAS = 0.10
# Una vecina de otro elemento debe además tener al menos esta fracción de la
# mediana de su elemento, para no descartar una línea débil por otra
# despreciable del otro gas.
MINIMO_OTRO_ELEMENTO = 0.05


@dataclass(frozen=True)
class LineaReferencia:
    longitud_onda: float  # nm, en aire
    elemento: str  # "Hg", "Ar" o "Xe"
    util: bool = True  # False: solo sirve para detectar mezclas
    prioritaria: bool = False  # en la lista de líneas prominentes de Ocean
    incertidumbre_nm: float | None = None
    intensidad_nist: float | None = None
    # intensidad de NIST dividida por la mediana de las líneas de calibración de su
    # elemento: comparable entre elementos de la misma lámpara
    intensidad_relativa: float | None = None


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


def normalizar_lampara(lampara: str | None) -> str:
    """Nombre de lámpara válido; acepta mayúsculas/minúsculas y "HgAr"."""
    if not lampara:
        return LAMPARA_POR_DEFECTO
    clave = str(lampara).strip().lower().replace(" ", "").replace("_", "-")
    for nombre in LAMPARAS:
        if clave in (nombre.lower(), nombre.lower().replace("-", "")):
            return nombre
    raise ValueError(f"Lámpara desconocida: {lampara}. Opciones: {', '.join(LAMPARAS)}")


@lru_cache(maxsize=None)
def cargar_lineas(lampara: str = LAMPARA_POR_DEFECTO) -> tuple[LineaReferencia, ...]:
    """Líneas de referencia de una lámpara: las de calibración de sus elementos
    y, como no útiles, las vecinas (de cualquiera de sus elementos) que podrían
    mezclarse con ellas."""
    elementos = LAMPARAS[normalizar_lampara(lampara)]
    nist = [f for f in _leer_nist() if f.elemento in elementos]
    lineas: dict[float, LineaReferencia] = {}

    calibracion: dict[str, list[_FilaNist]] = {}
    for elemento in elementos:
        propias = [f for f in nist if f.elemento == elemento]
        calibracion[elemento] = []
        for aprox in LINEAS_CALIBRACION[elemento]:
            fila = min(propias, key=lambda f: abs(f.longitud_onda - aprox))
            if abs(fila.longitud_onda - aprox) > 0.01:
                raise ValueError(f"{elemento} {aprox} nm no está en la tabla de NIST")
            calibracion[elemento].append(fila)
    escala = {
        e: float(np.median([f.intensidad for f in filas if f.intensidad > 0] or [1.0]))
        for e, filas in calibracion.items()
    }

    for elemento, filas in calibracion.items():
        for fila in filas:
            prioritaria = any(abs(fila.longitud_onda - o) < 0.01 for o in PRIORITARIAS_OCEAN[elemento])
            lineas[fila.longitud_onda] = LineaReferencia(
                fila.longitud_onda, elemento, True, prioritaria, fila.incertidumbre, fila.intensidad,
                fila.intensidad / escala[elemento],
            )
    for elemento, filas in calibracion.items():
        for fila in filas:
            relativa = fila.intensidad / escala[elemento]
            for vecina in nist:
                if (
                    vecina is not fila
                    and abs(vecina.longitud_onda - fila.longitud_onda) <= VENTANA_VECINAS_NM
                    and vecina.intensidad / escala[vecina.elemento] >= FRACCION_VECINAS * relativa
                    and (vecina.elemento == elemento
                         or vecina.intensidad / escala[vecina.elemento] >= MINIMO_OTRO_ELEMENTO)
                    and vecina.longitud_onda not in lineas
                ):
                    lineas[vecina.longitud_onda] = LineaReferencia(
                        vecina.longitud_onda, vecina.elemento, False, False, vecina.incertidumbre, vecina.intensidad,
                        vecina.intensidad / escala[vecina.elemento],
                    )

    return tuple(sorted(lineas.values(), key=lambda l: l.longitud_onda))


def cargar_lineas_hg_ar() -> tuple[LineaReferencia, ...]:
    return cargar_lineas("Hg-Ar")


LINEAS_HG_AR = cargar_lineas("Hg-Ar")


def lineas_en_rango(minimo: float, maximo: float, lineas=LINEAS_HG_AR):
    """Todas las líneas (útiles o no) dentro de [minimo, maximo] nm."""
    return [l for l in lineas if minimo <= l.longitud_onda <= maximo]
