"""Orden de la corrección según la cobertura, rango calibrado y cobertura de cada lámpara."""

import numpy as np
import pytest

from calcampo.calibracion import (
    Configuracion, analizar, analizar_rango, cobertura_lamparas, orden_correccion, orden_por_cobertura,
)
from calcampo.espectro import Espectro, evaluar_polinomio
from calcampo.lineas import cargar_lineas

N_PIX = 2110
# Equipo tipo SR2 (≈ 178–1100 nm); la deriva es un desplazamiento más un cambio de pendiente.
COEF_REALES = np.array([178.0, 0.47, -1.2e-5, -1.0e-9])
COEF_EQUIPO = COEF_REALES + np.array([0.4, 2e-4, 0, 0])


def espectro_lampara(lampara, coef_equipo=COEF_EQUIPO, fwhm_pix=3.0, semilla=0):
    rng = np.random.default_rng(semilla)
    p = np.arange(N_PIX, dtype=float)
    lam = evaluar_polinomio(COEF_REALES, p)
    y = np.full(N_PIX, 500.0)
    sigma = fwhm_pix / 2.3548
    for linea in cargar_lineas(lampara):
        if linea.util and lam.min() < linea.longitud_onda < lam.max():
            y += 20000.0 * np.exp(-0.5 * ((p - np.interp(linea.longitud_onda, lam, p)) / sigma) ** 2)
    y += rng.normal(0, 5.0, N_PIX)
    return Espectro(intensidades=y, coeficientes=np.array(coef_equipo, float))


def test_orden_por_cobertura():
    assert orden_por_cobertura(0.2) == 1
    assert orden_por_cobertura(0.55) == 2
    assert orden_por_cobertura(0.8) == 3
    # El menor entre el que permite el número de líneas y el que permite la cobertura
    assert orden_correccion(np.linspace(1000, 1500, 10), 2000) == 1
    assert orden_correccion(np.linspace(0, 1999, 10), 2000) == 3
    assert orden_correccion([500, 600], 2000) == 1
    assert orden_correccion([500], 2000) == 0


def test_lampara_ar_no_desvia_la_zona_sin_lineas():
    r = analizar(espectro_lampara("Ar"), Configuracion(lampara="Ar"))
    assert r.cobertura < 0.5
    assert r.orden_correccion == 1
    lam_nueva = evaluar_polinomio(r.coeficientes_recomendados, np.arange(N_PIX))
    lam_real = evaluar_polinomio(COEF_REALES, np.arange(N_PIX))
    # Con orden 1 la extrapolación a 178 nm sigue cerca de la real (una cúbica se iba ~3 nm)
    assert abs(lam_nueva[0] - lam_real[0]) < 0.2
    assert any("se limita a orden 1" in a for a in r.avisos)

    g = r.rango
    assert g["calibrado"]["nm"][0] == pytest.approx(696.5, abs=0.1)
    assert g["calibrado"]["fraccion"] == pytest.approx(r.cobertura)
    assert len(g["zonas_sin_lineas"]) >= 1
    baja = g["zonas_sin_lineas"][0]
    assert baja["pixel"][0] == 0 and baja["nm"][0] == pytest.approx(178.0, abs=0.5)
    # Las fracciones de las zonas y del tramo calibrado suman todo el detector
    total = g["calibrado"]["fraccion"] + sum(z["fraccion"] for z in g["zonas_sin_lineas"])
    assert total == pytest.approx(1.0, abs=0.01)


def test_cambio_en_zona_sin_lineas_genera_aviso():
    deriva = COEF_REALES + np.array([1.2, 2e-4, 0, 0])
    r = analizar(espectro_lampara("Ar", coef_equipo=deriva), Configuracion(lampara="Ar"))
    g = r.rango
    baja = g["zonas_sin_lineas"][0]
    # El equipo marca ~1,2 nm de más en 178 nm: la corrección mueve la zona sin líneas más que la tolerancia
    assert baja["cambio_max_nm"] > r.tolerancia_nm
    assert g["extrapolacion_supera_tolerancia"]
    assert any("sin poder comprobarlo" in a for a in r.avisos)
    curva = g["curva_cambio"]
    assert curva["pixel"][0] == 0 and curva["pixel"][-1] == N_PIX - 1
    assert curva["cambio_nm"][0] == pytest.approx(g["cambio_primer_pixel_nm"], abs=1e-3)


def test_hg_ar_cubre_casi_todo_y_no_avisa():
    real = np.array([340.0, 0.36, -1.5e-5, -1.0e-9])
    p = np.arange(2048, dtype=float)
    lam = evaluar_polinomio(real, p)
    y = np.full(2048, 500.0)
    for linea in cargar_lineas("Hg-Ar"):
        if linea.util and lam.min() < linea.longitud_onda < lam.max():
            y += 20000.0 * np.exp(-0.5 * ((p - np.interp(linea.longitud_onda, lam, p)) / 1.27) ** 2)
    r = analizar(Espectro(intensidades=y, coeficientes=real), Configuracion(lampara="Hg-Ar"))
    assert r.rango["calibrado"]["fraccion"] > 0.7
    assert r.orden_correccion == 3
    assert not r.rango["extrapolacion_supera_tolerancia"]


def test_analizar_rango_sin_coeficientes_nuevos():
    g = analizar_rango([400.0, 0.3, 0, 0], None, [100.0, 900.0], [430.0, 670.0], 1000, 0.2)
    assert g["curva_cambio"] is None and g["cambio_primer_pixel_nm"] is None
    assert [z["pixel"] for z in g["zonas_sin_lineas"]] == [[0, 100], [900, 999]]
    assert not g["extrapolacion_supera_tolerancia"]


def test_cobertura_de_cada_lampara():
    lam = evaluar_polinomio(COEF_REALES, np.arange(N_PIX))
    cob = {c["clave"]: c for c in cobertura_lamparas(lam, resolucion_nm=1.5)}
    assert cob["Hg-Ar"]["recomendada"]
    assert cob["Hg-Ar"]["fraccion"] > cob["Ar"]["fraccion"]
    assert cob["Ar"]["nm"][0] >= 696
    assert cob["Hg"]["nm"][0] < 260
    assert cob["Ar"]["orden_maximo"] == 1
    # En un equipo UV (200–400 nm) el argón no tiene líneas
    uv = np.linspace(200, 400, 1024)
    cob_uv = {c["clave"]: c for c in cobertura_lamparas(uv, resolucion_nm=1.0)}
    assert cob_uv["Ar"]["lineas"] == 0 and cob_uv["Ar"]["nm"] is None
    assert not cob_uv["Ar"]["recomendada"]
