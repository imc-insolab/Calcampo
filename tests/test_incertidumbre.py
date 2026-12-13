"""Error del instrumento, incertidumbre (GUM), regla de decisión y lecturas repetidas."""

import numpy as np
import pytest

from calcampo.calibracion import Configuracion, analizar
from calcampo.medicion import ConfigMedicion, config_desde_dict
from calcampo.sesion import Sesion
from tests.test_calibracion import COEF_REALES, espectro_simulado


def test_error_e_incertidumbre_en_el_tramo_con_lineas():
    r = analizar(espectro_simulado(COEF_REALES + np.array([0.3, 0, 0, 0])))
    inc = r.incertidumbre
    usadas = [c for c in r.comparaciones if c.usada_en_ajuste and c.pasa is not None]
    assert inc["error_nm"] == pytest.approx(max(abs(c.desviacion_nm) for c in usadas))
    assert inc["error_nm"] == pytest.approx(0.3, abs=0.03)
    assert inc["error_previsto_nm"] < 0.03
    assert inc["valido_nm"] == r.rango["calibrado"]["nm"]
    assert inc["k"] == 2
    assert inc["incertidumbre_nm"] == pytest.approx(2 * inc["u_combinada_nm"])
    assert 0 < inc["incertidumbre_nm"] < 0.2
    assert "dejando una fuera" in inc["metodo_modelo"]
    # Cada componente es positiva y la línea más desfavorable domina la combinada
    for clave in ("u_ref_nm", "u_rep_nm", "u_res_nm", "u_modelo_nm"):
        assert inc[clave] > 0
    assert all(c.incertidumbre_nm > 0 for c in usadas)


def test_la_incertidumbre_cubre_el_error_real():
    """Con ruido conocido, la U de cada línea cubre la desviación verdadera en ≈ 95 % de los casos."""
    desplazamiento = 0.3
    dentro = total = 0
    for semilla in range(12):
        r = analizar(espectro_simulado(COEF_REALES + np.array([desplazamiento, 0, 0, 0]), ruido=60.0, semilla=semilla))
        for c in r.comparaciones:
            if c.pasa is None:
                continue
            total += 1
            dentro += abs(c.desviacion_nm - desplazamiento) <= c.incertidumbre_nm
    assert total > 100
    assert dentro / total >= 0.9


def test_tabla_de_repeticiones_baja_como_raiz_de_n():
    r = analizar(espectro_simulado(COEF_REALES))
    tabla = {t["repeticiones"]: t for t in r.incertidumbre["tabla_repeticiones"]}
    assert tabla[5]["factor"] == pytest.approx(1 / np.sqrt(5))
    assert tabla[1]["u_rep_nm"] / tabla[10]["u_rep_nm"] == pytest.approx(np.sqrt(10))
    us = [t["incertidumbre_nm"] for t in r.incertidumbre["tabla_repeticiones"]]
    assert us == sorted(us, reverse=True)  # más repeticiones, menor (o igual) U


def _factor_entre(r):
    """Factor de tolerancia que deja la peor línea dentro de tolerancia pero sin margen."""
    peor = max((c for c in r.comparaciones if c.pasa is not None), key=lambda c: abs(c.desviacion_nm) + c.incertidumbre_nm)
    tol = abs(peor.desviacion_nm) + peor.incertidumbre_nm / 2
    return tol / r.resolucion_medida_nm


def test_regla_de_decision_con_banda_de_guarda_o_simple():
    espectro = espectro_simulado(COEF_REALES + np.array([0.3, 0, 0, 0]), ruido=60.0)
    base = analizar(espectro)
    factor = _factor_entre(base)
    con_banda = analizar(espectro, Configuracion(factor_tolerancia=factor, regla_decision="banda_guarda"))
    simple = analizar(espectro, Configuracion(factor_tolerancia=factor, regla_decision="simple"))
    assert all(c.pasa for c in con_banda.comparaciones if c.pasa is not None)
    assert con_banda.veredicto == "calibrado_sin_margen"
    assert any(c.conformidad == "sin_margen" for c in con_banda.comparaciones)
    assert simple.veredicto == "calibrado"
    assert simple.regla_decision == "simple"
    # Con mucha tolerancia todo es conforme con las dos reglas
    holgado = analizar(espectro, Configuracion(factor_tolerancia=3.0))
    assert holgado.veredicto == "calibrado"
    assert all(c.conformidad == "conforme" for c in holgado.comparaciones if c.pasa is not None)


def test_repeticiones_por_defecto_y_validacion():
    assert ConfigMedicion().repeticiones == 5
    assert config_desde_dict({"repeticiones": 3}, ConfigMedicion()).repeticiones == 3
    with pytest.raises(ValueError):
        config_desde_dict({"repeticiones": 0}, ConfigMedicion())
    with pytest.raises(ValueError):
        config_desde_dict({"repeticiones": 21}, ConfigMedicion())


def test_medicion_con_lecturas_repetidas():
    s = Sesion(carpeta_reportes=None)
    s.conectar(simulado=True)
    s.configurar_adquisicion({"repeticiones": 3})
    s.elegir_lampara("Hg-Ar")
    s.medir_lampara(esperar=True)
    assert all(len(g.lecturas) == 3 for g in s.plan.grupos)
    s.medir_oscuro(esperar=True)
    r = s.resultados["inicial"]
    inc = r["incertidumbre"]
    assert inc["repeticiones"] == 3
    assert all(l["repeticiones"] == 3 for l in r["lineas"] if l["estado"] == "normal")
    assert all(g["repeticiones"] == 3 for g in r["grupos"])
    # El tiempo de la tabla escala con N y el total de la medición incluye las repeticiones
    tabla = {t["repeticiones"]: t for t in inc["tabla_repeticiones"]}
    assert tabla[10]["tiempo_s"] == pytest.approx(10 * tabla[1]["tiempo_s"])
    assert r["adquisicion"]["tiempo_total_s"] >= 3 * tabla[1]["tiempo_s"] - 0.01
    assert r["adquisicion"]["config"]["repeticiones"] == 3
