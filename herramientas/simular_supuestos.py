"""Simulaciones que respaldan dos valores de Calcampo (fuente SIMULACION de fundamentos.py).

1. Cobertura: cuánto se equivoca la λ en todo el detector al corregir con una lámpara que solo cubre una
   parte (Ar en un equipo tipo SR2, 178–1062 nm), con corrección lineal, cuadrática o cúbica.
2. Incertidumbre: en qué fracción de las líneas la U calculada cubre la desviación verdadera.

    python herramientas/simular_supuestos.py            # unos 2 minutos

Las semillas son fijas: el resultado se repite.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from calcampo import calibracion  # noqa: E402
from calcampo.calibracion import Configuracion, analizar  # noqa: E402
from calcampo.equipo import EquipoSimulado  # noqa: E402
from calcampo.espectro import Espectro, evaluar_polinomio  # noqa: E402
from calcampo.lineas import cargar_lineas  # noqa: E402
from calcampo.medicion import (  # noqa: E402
    ConfigMedicion, analizar_medicion, combinar, medir_lampara, medir_oscuro, planificar,
)

N_PIXELES = 2110
COEF_REALES = np.array([178.0, 0.47, -1.2e-5, -1e-9])
SIGMA_PICO = 1.274  # píxeles (FWHM ≈ 3)
ORDENES = {"lineal": 1, "cuadrática": 2, "cúbica": 3}
# Deriva del equipo: coeficientes del equipo − coeficientes reales
DERIVAS = {
    "desplazamiento y pendiente": (0.4, 2e-4, 0.0, 0.0),
    "además, curvatura de 5e-7 nm/píxel²": (0.4, 2e-4, -5e-7, 0.0),
}


def espectro_ar(coef_equipo, error_pixel: float, semilla: int) -> Espectro:
    """Espectro de Ar en el que cada línea cae con un error aleatorio de `error_pixel` (1 σ)."""
    azar = np.random.default_rng(semilla)
    p = np.arange(N_PIXELES, dtype=float)
    lam = evaluar_polinomio(COEF_REALES, p)
    y = np.full(N_PIXELES, 500.0)
    for linea in cargar_lineas("Ar"):
        if linea.util and lam.min() < linea.longitud_onda < lam.max():
            centro = np.interp(linea.longitud_onda, lam, p) + azar.normal(0, error_pixel)
            y += 20000 * np.exp(-0.5 * ((p - centro) / SIGMA_PICO) ** 2)
    return Espectro(intensidades=y + azar.normal(0, 20, N_PIXELES), coeficientes=coef_equipo)


def simular_cobertura(semillas=range(30)) -> list[dict]:
    p = np.arange(N_PIXELES, dtype=float)
    lam = evaluar_polinomio(COEF_REALES, p)
    regla = calibracion.ORDEN_POR_COBERTURA
    filas = []
    try:
        for deriva, delta in DERIVAS.items():
            for error_pixel in (0.0, 0.02, 0.05):
                fila = {"deriva": deriva, "error_pixel": error_pixel}
                for nombre, orden in ORDENES.items():
                    calibracion.ORDEN_POR_COBERTURA = ((0.0, orden),)
                    errores = []
                    for semilla in semillas:
                        r = analizar(espectro_ar(COEF_REALES + np.array(delta), error_pixel, semilla),
                                     Configuracion(lampara="Ar"))
                        errores.append(np.abs(evaluar_polinomio(r.coeficientes_recomendados, p) - lam).max())
                    fila[nombre] = (float(np.median(errores)), float(np.percentile(errores, 95)))
                filas.append(fila)
    finally:
        calibracion.ORDEN_POR_COBERTURA = regla
    return filas


def simular_incertidumbre(semillas=range(12), repeticiones=5, desplazamiento=0.3) -> dict:
    reales = (340.0, 0.36, -1.5e-5, -1e-9)
    cubiertas, desviaciones, incertidumbres = 0, [], []
    for semilla in semillas:
        equipo = EquipoSimulado(coef_reales=reales, coef_equipo=(reales[0] + desplazamiento,) + reales[1:],
                                semilla=semilla, ruido_lectura=60.0, intensidad_por_ms=400.0)
        cfg = ConfigMedicion(repeticiones=repeticiones, snr_objetivo=60.0)
        plan = planificar(equipo, cfg)
        medir_lampara(equipo, plan, cfg)
        equipo.lampara_encendida = False
        medir_oscuro(equipo, plan)
        for c in analizar_medicion(combinar(equipo, plan, cfg), Configuracion()).comparaciones:
            if c.pasa is not None:
                error = abs(c.desviacion_nm - desplazamiento)
                cubiertas += error <= c.incertidumbre_nm
                desviaciones.append(error)
                incertidumbres.append(c.incertidumbre_nm)
    return {"lineas": len(desviaciones), "cubiertas": cubiertas / len(desviaciones),
            "error_mediano_nm": float(np.median(desviaciones)), "U_mediana_nm": float(np.median(incertidumbres))}


def main() -> None:
    print("Error máximo de λ en todo el detector, nm: mediana (percentil 95). Ar cubre ≈ 39 % del detector.\n")
    print("| Deriva | Error de posición, px | " + " | ".join(ORDENES) + " |")
    print("|---|---|" + "---|" * len(ORDENES))
    for f in simular_cobertura():
        print(f"| {f['deriva']} | {f['error_pixel']:g} | "
              + " | ".join(f"{f[o][0]:.3f} ({f[o][1]:.3f})" for o in ORDENES) + " |")
    r = simular_incertidumbre()
    print(f"\nLa U cubre la desviación verdadera en {r['cubiertas']:.1%} de {r['lineas']} líneas "
          f"(error mediano {r['error_mediano_nm']:.4f} nm; U mediana {r['U_mediana_nm']:.4f} nm).")


if __name__ == "__main__":
    main()
