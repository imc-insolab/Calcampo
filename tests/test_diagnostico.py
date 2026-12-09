"""Inconsistencias que el programa debe detectar."""

from calcampo.equipo import EquipoSimulado
from calcampo.medicion import ConfigMedicion, analizar_medicion, combinar, medir_lampara, medir_oscuro, planificar

# Algunas líneas de neón (nm, intensidad relativa) para simular una lámpara equivocada.
LINEAS_NEON = [(585.249, 20000), (588.190, 10000), (594.483, 5000), (603.000, 1000), (607.434, 1000),
               (609.616, 3000), (614.306, 10000), (616.359, 5000), (621.728, 5000), (626.650, 10000),
               (630.479, 1000), (633.443, 10000), (638.299, 10000), (640.225, 20000), (650.653, 15000),
               (659.895, 10000), (667.828, 5000), (671.704, 7000), (692.947, 10000), (703.241, 8500),
               (717.394, 1000), (724.517, 10000), (743.890, 1000)]


def codigos(eq, cfg=None, cambio_tras_lampara=None, oscuro_con_lampara=False):
    cfg = cfg or ConfigMedicion()
    plan = planificar(eq, cfg)
    if not plan.grupos:
        return {h.codigo for h in plan.hallazgos}, None
    medir_lampara(eq, plan, cfg)
    eq.lampara_encendida = oscuro_con_lampara
    medir_oscuro(eq, plan)
    med = combinar(eq, plan, cfg)
    r = analizar_medicion(med)
    return {h.codigo for h in r.hallazgos}, r


def test_sin_luz():
    eq = EquipoSimulado(intensidad_por_ms=0.0)
    c, _ = codigos(eq)
    assert "sin_luz" in c


def test_fuente_continua():
    eq = EquipoSimulado(lineas=[], continuo_por_ms=200.0)
    c, _ = codigos(eq)
    assert "fuente_continua" in c


def test_lampara_equivocada():
    eq = EquipoSimulado(lineas=LINEAS_NEON)
    c, r = codigos(eq)
    assert "fuente_equivocada" in c
    assert r.veredicto == "no_concluyente"


def test_luz_ambiente_ademas_de_la_lampara():
    eq = EquipoSimulado(continuo_por_ms=60.0)
    c, _ = codigos(eq)
    assert "fondo_continuo" in c


def test_oscuro_con_lampara():
    c, r = codigos(EquipoSimulado(), oscuro_con_lampara=True)
    assert "oscuro_con_lampara" in c
    assert r.veredicto == "no_concluyente"


def test_lampara_inestable():
    eq = EquipoSimulado()
    cfg = ConfigMedicion()
    plan = planificar(eq, cfg)
    eq.factor_intensidad = 0.6  # la lámpara bajó entre la exploración y la medición
    medir_lampara(eq, plan, cfg)
    eq.lampara_encendida = False
    medir_oscuro(eq, plan)
    r = analizar_medicion(combinar(eq, plan, cfg))
    assert "lampara_inestable" in {h.codigo for h in r.hallazgos}


def test_lampara_sin_mercurio():
    from calcampo.lineas import LINEAS_HG_AR
    solo_ar = [(l.longitud_onda, l.intensidad_nist) for l in LINEAS_HG_AR if l.elemento == "Ar"]
    c, _ = codigos(EquipoSimulado(lineas=solo_ar))
    assert "sin_hg" in c


def test_medicion_correcta_sin_hallazgos():
    c, r = codigos(EquipoSimulado())
    assert c == set()
    assert r.veredicto == "calibrado"


CALIENTES = {35: 30.0, 552: 30.0, 1412: 25.0, 1680: 25.0, 1730: 20.0}


def test_pixeles_calientes_sin_lampara_no_cuentan_como_luz():
    # Lo que pasó en la prueba real: sin luz de la lámpara, solo píxeles calientes.
    eq = EquipoSimulado(intensidad_por_ms=0.0, pixeles_calientes=CALIENTES)
    c, _ = codigos(eq)
    assert "sin_luz" in c


def test_pixeles_calientes_no_estorban_una_medicion_correcta():
    c, r = codigos(EquipoSimulado(pixeles_calientes=CALIENTES))
    assert c == set()
    assert r.veredicto == "calibrado"


class Calentando(EquipoSimulado):
    """La intensidad sube un 5 % en cada adquisición."""

    def adquirir(self):
        self.factor_intensidad *= 1.05
        return super().adquirir()


def test_lampara_calentando():
    c, _ = codigos(Calentando())
    assert "lampara_calentando" in c
