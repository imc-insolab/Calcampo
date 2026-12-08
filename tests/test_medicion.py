import numpy as np

from calcampo.calibracion import analizar
from calcampo.equipo import EquipoSimulado
from calcampo.medicion import ConfigMedicion, analizar_medicion, combinar, medir_lampara, medir_oscuro, planificar
from calcampo.picos import SATURADO_DESCARTADO, SATURADO_ESTIMADO

COEF_REALES = (340.0, 0.36, -1.5e-5, -1.0e-9)


def medir_todo(equipo, cfg=None):
    cfg = cfg or ConfigMedicion()
    plan = planificar(equipo, cfg)
    medir_lampara(equipo, plan, cfg)
    equipo.lampara_encendida = False
    medir_oscuro(equipo, plan)
    equipo.lampara_encendida = True
    return plan, combinar(equipo, plan, cfg)


def test_cada_pico_queda_sin_saturar_y_con_buena_senal():
    eq = EquipoSimulado()
    cfg = ConfigMedicion()
    plan, med = medir_todo(eq, cfg)
    assert len(plan.grupos) >= 2  # líneas fuertes y débiles necesitan tiempos distintos
    util = eq.info.saturacion
    for g in plan.grupos:
        for px in g.pixeles_picos:
            i = int(round(px))
            cima = g.lampara[i - 3: i + 4].max()
            assert cima < 0.98 * eq.info.saturacion
            # Cada pico queda en una fracción razonable de la escala
            assert (cima - g.oscuro[i]) / util > 0.25
    assert all(p.estado == "normal" for p in med.picos)


def test_flujo_completo_corrige_un_equipo_desajustado():
    eq = EquipoSimulado(coef_reales=COEF_REALES, coef_equipo=(341.0, 0.3605, -1.5e-5, -1.0e-9))
    _, med = medir_todo(eq)
    r = analizar(med.espectro, picos=med.picos)
    assert r.veredicto == "fuera_de_tolerancia"
    assert r.rms_nuevo_nm < 0.02
    p = np.arange(eq.info.n_pixeles)
    real = np.polynomial.polynomial.polyval(p, COEF_REALES)
    nueva = np.polynomial.polynomial.polyval(p, r.coeficientes_recomendados)
    assert np.abs(nueva - real).max() < 0.05


def test_pico_que_satura_al_tiempo_minimo_se_avisa():
    # Lámpara muy intensa: las líneas fuertes saturan incluso con el tiempo mínimo.
    eq = EquipoSimulado(intensidad_por_ms=5e7, tiempo_min_us=1000)
    plan, med = medir_todo(eq)
    assert any("atenúe la luz" in a for a in plan.avisos)
    assert any(p.estado in (SATURADO_ESTIMADO, SATURADO_DESCARTADO) for p in med.picos)
    r = analizar(med.espectro, picos=med.picos)
    assert any("saturada" in a for a in r.avisos)


def test_oscuro_con_lampara_encendida_se_detecta():
    eq = EquipoSimulado()
    cfg = ConfigMedicion()
    plan = planificar(eq, cfg)
    medir_lampara(eq, plan, cfg)
    medir_oscuro(eq, plan)  # el usuario no apagó la lámpara
    med = combinar(eq, plan, cfg)
    assert "oscuro_con_lampara" in {h.codigo for h in med.hallazgos}
    r = analizar_medicion(med)
    assert r.veredicto == "no_concluyente"


def test_lineas_debiles_usan_tiempos_mas_largos():
    eq = EquipoSimulado()
    plan, _ = medir_todo(eq)
    tiempos = [g.tiempo_us for g in plan.grupos]
    assert max(tiempos) > 3 * min(tiempos)


def test_espectro_crudo_fuera_de_rango_se_rechaza():
    import pytest
    from calcampo.equipo import EspectroInvalido, validar_crudo

    validar_crudo(np.array([0.0, 1000.0, 65535.0]), 65535)
    with pytest.raises(EspectroInvalido):
        validar_crudo(np.array([-5000.0, 1000.0]), 65535)
    with pytest.raises(EspectroInvalido):
        validar_crudo(np.array([0.0, 9.7e6]), 65535)
