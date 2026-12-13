"""Detección de picos y medición de su centro y ancho, en el dominio de píxeles.

Se trabaja en píxeles (no en nm) porque lo que se calibra es la relación
píxel → longitud de onda.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass

import numpy as np
from scipy.optimize import curve_fit
from scipy.signal import find_peaks, peak_widths

NORMAL = "normal"
SATURADO_ESTIMADO = "saturado_estimado"  # centro estimado desde los flancos
SATURADO_DESCARTADO = "saturado_descartado"  # sin flancos suficientes o ajuste poco fiable

# Un centro estimado desde los flancos con más incertidumbre que esto (en
# píxeles) no se usa.
INCERTIDUMBRE_MAXIMA_ESTIMADO = 0.5


@dataclass
class Pico:
    pixel: float  # centro, en píxeles (subpíxel)
    incertidumbre_pixel: float  # 1 sigma del centro, en píxeles
    fwhm_pixeles: float
    altura: float  # cuentas sobre la línea base
    snr: float
    estado: str = NORMAL
    repeticiones: int = 1  # lecturas repetidas en que se midió el centro
    desv_repeticion_pixel: float | None = None  # desviación estándar del centro entre repeticiones

    @property
    def confiable(self) -> bool:
        return self.estado == NORMAL


def estimar_ruido(intensidades: np.ndarray) -> float:
    """Ruido (1 sigma) robusto a partir de la diferencia entre píxeles vecinos."""
    d = np.diff(intensidades)
    mad = np.median(np.abs(d - np.median(d)))
    # 1,4826·MAD estima σ de una normal (Rousseeuw y Croux 1993); la diferencia de dos píxeles tiene σ·√2.
    return max(1.4826 * mad / np.sqrt(2), 0.5)  # ningún detector tiene menos de ~0,5 cuentas de ruido


def estimar_base(intensidades: np.ndarray) -> float:
    return float(np.median(intensidades))


def quitar_pixeles_calientes(y: np.ndarray, ruido: float | None = None) -> np.ndarray:
    """Reemplaza los picos de un solo píxel (píxeles calientes, rayos cósmicos).

    Una línea real ocupa varios píxeles; un píxel cuyo exceso sobre el fondo
    es más de 4 veces el de sus dos vecinos no es una línea.
    """
    y = np.asarray(y, float).copy()
    if len(y) < 5:
        return y
    ruido = ruido or estimar_ruido(y)
    fondo = np.convolve(np.pad(y, 2, mode="edge"), np.ones(5) / 5, mode="valid")
    fondo = np.minimum(fondo, np.median(np.lib.stride_tricks.sliding_window_view(np.pad(y, 2, mode="edge"), 5), axis=1))
    exceso = y - fondo
    vecinos = np.maximum(np.roll(exceso, 1), np.roll(exceso, -1))
    calientes = (exceso > 10 * ruido) & (vecinos < 0.25 * exceso)
    calientes[[0, -1]] = False
    for i in np.flatnonzero(calientes):
        y[i] = 0.5 * (y[i - 1] + y[i + 1])
    return y


def _gauss(x, a, x0, sigma, c):
    return a * np.exp(-0.5 * ((x - x0) / sigma) ** 2) + c


def _ajustar_centro(x, y, x0, sigma0, base):
    """Ajuste gaussiano; devuelve (centro, incertidumbre, sigma) o None."""
    if len(x) < 4:
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            p, cov = curve_fit(
                _gauss,
                x,
                y,
                p0=(max(y.max() - base, 1.0), x0, sigma0, base),
                maxfev=5000,
            )
    except (RuntimeError, ValueError):
        return None
    centro, sigma = p[1], abs(p[2])
    if not np.isfinite(cov).all() or not (x.min() <= centro <= x.max()):
        return None
    return centro, float(np.sqrt(cov[1, 1])), sigma


def detectar_picos(
    intensidades,
    saturacion: float | None = None,
    snr_minimo: float = 10.0,
    ancho_minimo_pixeles: float = 1.5,
    mascara_saturacion=None,
) -> list[Pico]:
    """Encuentra los picos de emisión y mide su centro subpíxel.

    - snr_minimo: prominencia mínima del pico en múltiplos del ruido.
    - saturacion: cuentas de saturación del detector. Si se da, los picos con
      píxeles saturados se ajustan solo con sus flancos y se marcan.
    - mascara_saturacion: alternativa a `saturacion` cuando el espectro ya
      tiene restado el oscuro: True en los píxeles que saturaron en crudo.
    """
    y = quitar_pixeles_calientes(np.asarray(intensidades, float))
    x = np.arange(len(y), dtype=float)
    if mascara_saturacion is not None:
        mascara = np.asarray(mascara_saturacion, bool)
    elif saturacion is not None:
        mascara = y >= 0.98 * saturacion
    else:
        mascara = np.zeros(len(y), bool)
    ruido = estimar_ruido(y)
    base = estimar_base(y)

    indices, _ = find_peaks(y, prominence=snr_minimo * ruido, width=ancho_minimo_pixeles)
    if len(indices) == 0:
        return []
    anchos = peak_widths(y, indices, rel_height=0.5)[0]

    picos = []
    for k, (i, fwhm) in enumerate(zip(indices, anchos)):
        medio = max(int(np.ceil(1.5 * fwhm)), 3)
        lo, hi = max(i - medio, 0), min(i + medio + 1, len(y))
        # La ventana no cruza el punto medio hacia el pico vecino.
        if k > 0:
            lo = max(lo, (indices[k - 1] + i) // 2 + 1)
        if k + 1 < len(indices):
            hi = min(hi, (i + indices[k + 1]) // 2)
        xs, ys = x[lo:hi], y[lo:hi]

        estado = NORMAL
        saturados = mascara[lo:hi]
        if saturados.any():
            izquierda = np.count_nonzero(~saturados & (xs < i))
            derecha = np.count_nonzero(~saturados & (xs > i))
            if izquierda < 2 or derecha < 2:
                estado = SATURADO_DESCARTADO
            else:
                estado = SATURADO_ESTIMADO
            xs, ys = xs[~saturados], ys[~saturados]

        sigma0 = fwhm / 2.3548
        ajuste = None if estado == SATURADO_DESCARTADO else _ajustar_centro(xs, ys, float(i), sigma0, base)
        if ajuste is None:
            if estado == NORMAL:
                # Respaldo: centroide sobre la mitad superior del pico.
                ventana = y[lo:hi] - base
                peso = np.clip(ventana - 0.5 * ventana.max(), 0, None)
                centro = float((x[lo:hi] * peso).sum() / peso.sum()) if peso.sum() > 0 else float(i)
                incertidumbre = 0.5
            else:
                estado = SATURADO_DESCARTADO
                centro, incertidumbre = float(i), float(fwhm)
        else:
            centro, incertidumbre, sigma = ajuste
            # En un pico saturado el ancho del ajuste a los flancos es mejor
            # estimación que el ancho a media altura del pico recortado.
            fwhm = 2.3548 * sigma
            # Un ajuste con flancos solamente es menos fiable: se infla su error.
            if estado == SATURADO_ESTIMADO:
                incertidumbre = max(incertidumbre * 3, 0.1)
                if incertidumbre > INCERTIDUMBRE_MAXIMA_ESTIMADO:
                    estado = SATURADO_DESCARTADO

        altura = float(y[i] - base)
        picos.append(
            Pico(
                pixel=float(centro),
                incertidumbre_pixel=float(incertidumbre),
                fwhm_pixeles=float(fwhm),
                altura=altura,
                snr=altura / ruido,
                estado=estado,
            )
        )
    return picos
