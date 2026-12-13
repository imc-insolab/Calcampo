from pathlib import Path

import numpy as np
import pytest

from calcampo.calibracion import Configuracion, analizar, orden_para
from calcampo.espectro import Espectro, evaluar_polinomio, leer_oceanview
from calcampo.lineas import LINEAS_HG_AR
from calcampo.picos import NORMAL, SATURADO_DESCARTADO, SATURADO_ESTIMADO, detectar_picos

DATOS = Path(__file__).parent / "datos"
N_PIX = 2048
# Coeficientes "verdaderos" de un equipo VIS-NIR simulado (≈ 340–1030 nm)
COEF_REALES = np.array([340.0, 0.36, -1.5e-5, -1.0e-9])


def espectro_simulado(coef_equipo, fwhm_pix=3.0, ruido=5.0, altura=20000.0, saturacion=None, semilla=0):
    """Lámpara Hg-Ar simulada: picos en las posiciones que dictan COEF_REALES."""
    rng = np.random.default_rng(semilla)
    p = np.arange(N_PIX, dtype=float)
    lam = evaluar_polinomio(COEF_REALES, p)
    y = np.full(N_PIX, 500.0)
    sigma = fwhm_pix / 2.3548
    for linea in LINEAS_HG_AR:
        if linea.util and lam.min() < linea.longitud_onda < lam.max():
            centro = np.interp(linea.longitud_onda, lam, p)
            y += altura * np.exp(-0.5 * ((p - centro) / sigma) ** 2)
    y += rng.normal(0, ruido, N_PIX)
    if saturacion is not None:
        y = np.minimum(y, saturacion)
    return Espectro(intensidades=y, coeficientes=np.array(coef_equipo, float), saturacion=saturacion)


def test_equipo_bien_calibrado_pasa():
    r = analizar(espectro_simulado(COEF_REALES))
    assert r.veredicto == "calibrado"
    assert len(r.comparaciones) >= 15
    assert r.rms_actual_nm < 0.02


def test_desplazamiento_se_detecta_y_se_corrige():
    coef_mal = COEF_REALES + np.array([0.6, 0, 0, 0])  # el equipo marca 0,6 nm de más
    r = analizar(espectro_simulado(coef_mal))
    assert r.veredicto == "fuera_de_tolerancia"
    assert np.median([c.desviacion_nm for c in r.comparaciones]) == pytest.approx(0.6, abs=0.03)
    assert r.rms_nuevo_nm < 0.02
    lam_nueva = evaluar_polinomio(r.coeficientes_recomendados, np.arange(N_PIX))
    lam_real = evaluar_polinomio(COEF_REALES, np.arange(N_PIX))
    assert np.abs(lam_nueva - lam_real).max() < 0.05


def test_error_de_dispersion_se_corrige():
    coef_mal = COEF_REALES * np.array([1, 1.002, 1, 1])
    r = analizar(espectro_simulado(coef_mal))
    assert r.veredicto == "fuera_de_tolerancia"
    assert r.rms_nuevo_nm < 0.02


def test_tolerancia_depende_de_la_resolucion():
    angosto = analizar(espectro_simulado(COEF_REALES, fwhm_pix=2.5))
    ancho = analizar(espectro_simulado(COEF_REALES, fwhm_pix=6.0))
    assert ancho.resolucion_medida_nm > 2 * angosto.resolucion_medida_nm
    assert ancho.tolerancia_nm == pytest.approx(0.5 * ancho.resolucion_medida_nm)


def test_aviso_si_resolucion_peor_que_la_esperada():
    r = analizar(espectro_simulado(COEF_REALES, fwhm_pix=6.0), Configuracion(resolucion_esperada_nm=0.5))
    assert any("resolución medida" in a for a in r.avisos)


def test_pico_saturado_se_estima_desde_los_flancos():
    e = espectro_simulado(COEF_REALES, fwhm_pix=5.0, altura=30000, saturacion=20000)
    picos = detectar_picos(e.intensidades, e.saturacion)
    estimados = [p for p in picos if p.estado == SATURADO_ESTIMADO]
    assert estimados
    r = analizar(e)
    for c in r.comparaciones:
        if c.estado == SATURADO_ESTIMADO:
            assert abs(c.desviacion_nm) < 0.1


def test_pico_muy_saturado_se_excluye():
    e = espectro_simulado(COEF_REALES, fwhm_pix=3.0, altura=1e6, saturacion=1000)
    picos = detectar_picos(e.intensidades, e.saturacion)
    assert any(p.estado == SATURADO_DESCARTADO for p in picos)
    r = analizar(e)
    assert all(c.pasa is None for c in r.comparaciones if c.estado == SATURADO_DESCARTADO)


@pytest.mark.parametrize("n, orden", [(0, None), (1, 0), (2, 1), (3, 1), (4, 2), (5, 3), (12, 3)])
def test_orden_segun_lineas(n, orden):
    assert orden_para(n) == orden


def test_espectro_real_hr4000():
    e = leer_oceanview(DATOS / "HgAr_HR4D0753_2023-04-24.txt")
    assert e.numero_serie == "HR4D0753"
    assert len(e.intensidades) == 3648
    assert e.longitudes_onda[0] == pytest.approx(923.9479, abs=1e-3)
    r = analizar(e)
    referencias = {round(c.referencia_nm, 1) for c in r.comparaciones}
    assert {965.8, 1014.0} <= referencias
    assert all(abs(c.desviacion_nm) < 0.1 for c in r.comparaciones)
    assert r.resolucion_medida_nm == pytest.approx(0.22, abs=0.05)
    assert r.coeficientes_recomendados is not None


def test_error_grande_se_empareja_bien():
    coef_mal = COEF_REALES + np.array([1.2, 0.0006, 0, 0])  # hasta ~2,4 nm de error
    r = analizar(espectro_simulado(coef_mal))
    assert len(r.comparaciones) >= 12
    assert r.rms_nuevo_nm < 0.02
