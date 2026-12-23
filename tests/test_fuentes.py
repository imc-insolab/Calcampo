"""Varias fuentes de luz en una misma lectura."""

import pytest

from calcampo.sesion import Sesion


def _medir(s, lampara):
    s.elegir_lampara(lampara)
    s.medir_lampara(esperar=True)
    assert s.etapa == "listo_oscuro", (s.mensaje, s.error)
    s.medir_oscuro(esperar=True)
    assert s.etapa == "resultado", (s.mensaje, s.error)
    return s.resultados[s.tipo]


def test_segunda_fuente_amplia_las_lineas_en_la_misma_lectura():
    s = Sesion(carpeta_reportes=None)
    s.conectar(simulado=True)
    s.configurar_adquisicion({"repeticiones": 1})
    r1 = _medir(s, "Hg")
    with pytest.raises(RuntimeError):
        s.medir_lampara()  # para medir otra fuente hay que pedirlo con agregar_fuente
    s.agregar_fuente()
    e = s.estado()
    assert e["agregando"] and e["etapa"] == "listo_lampara" and e["fuentes"] == ["Hg"]
    r2 = _medir(s, "Ar")
    assert r2["lampara"] == "Hg + Ar" and r2["fuentes"] == ["Hg", "Ar"]
    fuentes = {l["fuente"] for l in r2["lineas"]}
    assert fuentes == {"Hg", "Ar"}
    assert len(r2["lineas"]) > len(r1["lineas"])
    assert r2["cobertura"] > r1["cobertura"]
    assert {l["elemento"] for l in r2["lineas"] if l["fuente"] == "Ar"} == {"Ar"}
    assert len(s.lecturas) == 1  # sigue siendo la misma lectura
    assert {g["fuente"] for g in r2["grupos"]} == {"Hg", "Ar"}
    assert "Hg + Ar" in s.html_reporte()


def test_cancelar_vuelve_al_resultado_y_repetir_una_fuente_la_reemplaza():
    s = Sesion(carpeta_reportes=None)
    s.conectar(simulado=True)
    s.configurar_adquisicion({"repeticiones": 1})
    _medir(s, "Hg-Ar")
    s.agregar_fuente()
    s.cancelar_fuente()
    assert s.etapa == "resultado" and not s.agregando and s.resultados["inicial"]["lampara"] == "Hg-Ar"
    s.agregar_fuente()
    r = _medir(s, "Hg-Ar")
    assert r["fuentes"] == ["Hg-Ar"] and len(s.lecturas) == 1


def test_lampara_de_dos_gases_con_otra_fuente():
    # Hg-Ar tiene dos elementos: el diagnóstico revisa que se vean las líneas de los dos
    s = Sesion(carpeta_reportes=None)
    s.conectar(simulado=True)
    s.configurar_adquisicion({"repeticiones": 1})
    _medir(s, "Hg-Ar")
    s.agregar_fuente()
    r = _medir(s, "Xe")
    assert r["fuentes"] == ["Hg-Ar", "Xe"] and {l["fuente"] for l in r["lineas"]} == {"Hg-Ar", "Xe"}
    assert not {h["codigo"] for h in r["hallazgos"]} & {"sin_hg", "sin_ar"}
