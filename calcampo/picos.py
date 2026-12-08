"""Detección de picos y medición de su centro y ancho, en el dominio de píxeles.

Se trabaja en píxeles (no en nm) porque lo que se calibra es la relación
píxel → longitud de onda.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import curve_fit
from scipy.signal import find_peaks, peak_widths

NORMAL = "normal"
SATURADO_ESTIMADO = "saturado_estimado"  # centro estimado desde los flancos
SATURADO_DESCARTADO = "saturado_descartado"  # sin flancos suficientes


@dataclass
class Pico:
    pixel: float  # centro, en píxeles (subpíxel)
    incertidumbre_pixel: float  # 1 sigma del centro, en píxeles
    fwhm_pixeles: float
    altura: float  # cuentas sobre la línea base
    snr: float
    estado: str = NORMAL

    @property
    def confiable(self) -> bool:
        return self.estado == NORMAL


def estimar_ruido(intensidades: np.ndarray) -> float:
    """Ruido (1 sigma) robusto a partir de la diferencia entre píxeles vecinos."""
    d = np.diff(intensidades)
    mad = np.median(np.abs(d - np.median(d)))
    return max(1.4826 * mad / np.sqrt(2), 1e-9)


def estimar_base(intensidades: np.ndarray) -> float:
    return float(np.median(intensidades))


def _gauss(x, a, x0, sigma, c):
    return a * np.exp(-0.5 * ((x - x0) / sigma) ** 2) + c


def _ajustar_centro(x, y, x0, sigma0, base):
    """Ajuste gaussiano; devuelve (centro, incertidumbre, sigma) o None."""
    if len(x) < 4:
        return None
    try:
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
) -> list[Pico]:
    """Encuentra los picos de emisión y mide su centro subpíxel.

    - snr_minimo: prominencia mínima del pico en múltiplos del ruido.
    - saturacion: cuentas de saturación del detector. Si se da, los picos con
      píxeles saturados se ajustan solo con sus flancos y se marcan.
    """
    y = np.asarray(intensidades, float)
    x = np.arange(len(y), dtype=float)
    ruido = estimar_ruido(y)
    base = estimar_base(y)

    indices, _ = find_peaks(y, prominence=snr_minimo * ruido, width=ancho_minimo_pixeles)
    if len(indices) == 0:
        return []
    anchos = peak_widths(y, indices, rel_height=0.5)[0]

    picos = []
    for i, fwhm in zip(indices, anchos):
        medio = max(int(np.ceil(1.5 * fwhm)), 3)
        lo, hi = max(i - medio, 0), min(i + medio + 1, len(y))
        xs, ys = x[lo:hi], y[lo:hi]

        estado = NORMAL
        if saturacion is not None:
            saturados = ys >= 0.98 * saturacion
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
                centro = float((x[lo:hi] * peso).sum() / peso.sum())
                incertidumbre = 0.5
            else:
                estado = SATURADO_DESCARTADO
                centro, incertidumbre = float(i), float(fwhm)
        else:
            centro, incertidumbre, sigma = ajuste
            if estado == NORMAL:
                fwhm = 2.3548 * sigma
            # Un ajuste con flancos solamente es menos fiable: se infla su error.
            if estado == SATURADO_ESTIMADO:
                incertidumbre = max(incertidumbre * 3, 0.1)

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
