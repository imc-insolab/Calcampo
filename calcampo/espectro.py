"""Espectro medido y lectura de archivos de texto de OceanView."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

MARCA_INICIO = ">>>>>Begin Spectral Data<<<<<"
MARCA_FIN = ">>>>>End Spectral Data<<<<<"


@dataclass
class Espectro:
    """Intensidades por píxel y el eje de longitud de onda que dio el equipo.

    `coeficientes` son los coeficientes de calibración vigentes en el equipo,
    en el orden de Ocean (c0, c1, c2, c3): λ(p) = c0 + c1·p + c2·p² + c3·p³,
    con p el índice de píxel desde 0.
    """

    intensidades: np.ndarray
    coeficientes: np.ndarray
    numero_serie: str = ""
    tiempo_integracion_s: float | None = None
    promedios: int | None = None
    saturacion: float | None = None  # cuentas a partir de las cuales el píxel está saturado
    metadatos: dict = field(default_factory=dict)

    @property
    def pixeles(self) -> np.ndarray:
        return np.arange(len(self.intensidades), dtype=float)

    @property
    def longitudes_onda(self) -> np.ndarray:
        return evaluar_polinomio(self.coeficientes, self.pixeles)


def evaluar_polinomio(coeficientes, pixeles):
    """λ(p) con coeficientes en orden ascendente (c0, c1, ...)."""
    return np.polynomial.polynomial.polyval(pixeles, np.asarray(coeficientes, float))


def coeficientes_desde_eje(longitudes_onda, orden: int = 3) -> np.ndarray:
    """Recupera los coeficientes del equipo a partir del eje de λ exportado.

    OceanView exporta λ(p) evaluado con los coeficientes del equipo y
    redondeado; un ajuste de orden 3 los recupera con error despreciable.
    """
    p = np.arange(len(longitudes_onda), dtype=float)
    return np.polynomial.polynomial.polyfit(p, np.asarray(longitudes_onda, float), orden)


def _numero(texto: str) -> float:
    return float(texto.strip().replace(",", "."))


def leer_oceanview(ruta: str | Path) -> Espectro:
    """Lee un archivo .txt exportado por OceanView / SpectraSuite.

    Acepta coma o punto como separador decimal.
    """
    texto = Path(ruta).read_text(encoding="latin-1")
    if MARCA_INICIO not in texto:
        raise ValueError("El archivo no tiene el bloque de datos de OceanView")
    cabecera, datos = texto.split(MARCA_INICIO, 1)
    datos = datos.split(MARCA_FIN, 1)[0]

    metadatos: dict[str, str] = {}
    for linea in cabecera.splitlines():
        if ":" in linea:
            clave, valor = linea.split(":", 1)
            metadatos[clave.strip()] = valor.strip()

    filas = []
    for linea in datos.splitlines():
        partes = linea.replace(";", "\t").split("\t")
        if len(partes) >= 2 and partes[0].strip():
            filas.append((_numero(partes[0]), _numero(partes[1])))
    if not filas:
        raise ValueError("El archivo no tiene datos espectrales")
    eje, intensidades = np.array(filas).T

    if metadatos.get("XAxis mode", "Wavelengths").lower().startswith("wavelength"):
        coeficientes = coeficientes_desde_eje(eje)
    else:
        raise ValueError("El eje X del archivo debe estar en longitudes de onda")

    def opcional(clave, conversion):
        try:
            return conversion(metadatos[clave])
        except (KeyError, ValueError):
            return None

    return Espectro(
        intensidades=intensidades,
        coeficientes=coeficientes,
        numero_serie=metadatos.get("Spectrometer", ""),
        tiempo_integracion_s=opcional("Integration Time (sec)", _numero),
        promedios=opcional("Scans to average", int),
        metadatos=metadatos,
    )
