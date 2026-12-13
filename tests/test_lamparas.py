"""Lámparas de calibración: base de líneas Hg, Ar y Xe, y uso solo de la lámpara elegida."""

import urllib.error

import pytest

from calcampo.calibracion import Configuracion, emparejar
from calcampo.equipo import EquipoSimulado
from calcampo.lineas import LAMPARAS, LINEAS_HG_AR, cargar_lineas, normalizar_lampara
from calcampo.medicion import ConfigMedicion, analizar_medicion, combinar, medir_lampara, medir_oscuro, planificar
from calcampo.picos import NORMAL, Pico

from test_web import esperar, llamar, servidor  # noqa: F401 (fixture)

COEF_EQUIPO = (340.4, 0.36, -1.5e-5, -1.0e-9)


def medir(lampara_conectada, lampara_elegida):
    eq = EquipoSimulado(coef_equipo=COEF_EQUIPO, lampara=lampara_conectada)
    cfg = ConfigMedicion()
    plan = planificar(eq, cfg)
    medir_lampara(eq, plan, cfg)
    eq.lampara_encendida = False
    medir_oscuro(eq, plan)
    return analizar_medicion(combinar(eq, plan, cfg), Configuracion(lampara=lampara_elegida))


def test_base_tiene_hg_ar_y_xe():
    assert set(LAMPARAS) == {"Hg-Ar", "Hg", "Ar", "Xe"}
    for lampara, elementos in LAMPARAS.items():
        lineas = cargar_lineas(lampara)
        assert {l.elemento for l in lineas} == set(elementos)
        assert {l.elemento for l in lineas if l.util} == set(elementos)
    # Las líneas de calibración de Hg-Ar no cambian al agregar el xenón.
    assert sum(l.util for l in LINEAS_HG_AR) == 37
    assert sum(l.util for l in cargar_lineas("Xe")) == 28
    xe = {round(l.longitud_onda, 3) for l in cargar_lineas("Xe") if l.util}
    assert {823.163, 828.012, 881.941, 992.320} <= xe
    assert 764.202 not in xe  # doblete con 764,39 nm


def test_nombres_de_lampara():
    assert normalizar_lampara("hgar") == "Hg-Ar"
    assert normalizar_lampara("XE") == "Xe"
    assert normalizar_lampara(None) == "Hg-Ar"
    with pytest.raises(ValueError):
        normalizar_lampara("Ne")


def test_vecinas_de_otro_elemento_cuentan_como_mezcla():
    # Hg 709,19 nm (intensa) está a 1,56 nm de Ar 710,75 nm (débil): en una Hg-Ar es vecina no útil
    lineas = cargar_lineas("Hg-Ar")
    vecina = next(l for l in lineas if abs(l.longitud_onda - 709.186) < 0.01)
    assert vecina.elemento == "Hg" and not vecina.util
    ar = next(l for l in lineas if abs(l.longitud_onda - 710.748) < 0.01)
    pico = Pico(pixel=100.0, incertidumbre_pixel=0.01, altura=1000.0, fwhm_pixeles=3.0, snr=100.0, estado=NORMAL)
    coef = (ar.longitud_onda - 100 * 0.3, 0.3)  # el pico cae justo en Ar 710,75 nm
    assert emparejar([pico], coef, lineas, 1.0, 0.7) == []
    # En una lámpara solo de argón, Hg 709,19 nm no existe: la línea sí se usa
    assert len(emparejar([pico], coef, cargar_lineas("Ar"), 1.0, 0.7)) == 1


def test_lampara_xe_usa_solo_lineas_de_xenon():
    r = medir("Xe", "Xe")
    assert r.veredicto == "calibrado", [h.mensaje for h in r.hallazgos]
    assert r.lampara == "Xe"
    assert len(r.comparaciones) >= 8
    assert {c.elemento for c in r.comparaciones} == {"Xe"}
    assert not r.hallazgos


def test_hg_ar_elegida_como_hg_ar_usa_ambos():
    r = medir("Hg-Ar", "Hg-Ar")
    assert {c.elemento for c in r.comparaciones} == {"Hg", "Ar"}


def test_lampara_equivocada_sugiere_la_conectada():
    r = medir("Hg-Ar", "Xe")
    assert r.veredicto == "no_concluyente"
    h = next(h for h in r.hallazgos if h.codigo == "fuente_equivocada")
    assert "Hg-Ar" in h.mensaje


def test_gas_que_la_lampara_elegida_no_tiene():
    r = medir("Hg-Ar", "Ar")
    assert r.veredicto == "no_concluyente"
    h = next(h for h in r.hallazgos if h.codigo == "lampara_distinta")
    assert "mercurio" in h.mensaje and "Hg-Ar" in h.mensaje


def test_la_app_pide_la_lampara_y_la_guarda_en_el_reporte(servidor):  # noqa: F811
    base, sesion = servidor
    e = llamar(base, "/api/conectar", {"simulado": True})
    assert e["lampara"] is None and [l["clave"] for l in e["lamparas"]] == list(LAMPARAS)
    with pytest.raises(urllib.error.HTTPError) as err:
        llamar(base, "/api/lampara", {})
    assert err.value.code == 409
    llamar(base, "/api/lampara", {"lampara": "Xe"})
    esperar(base)
    llamar(base, "/api/oscuro", {})
    e = esperar(base)
    assert e["lampara"] == "Xe"
    ini = e["resultados"]["inicial"]
    assert ini["lampara"] == "Xe" and {l["elemento"] for l in ini["lineas"]} == {"Xe"}
    html = sesion.html_reporte()
    assert "Xenón (Xe)" in html and "lámpara de calibración Xe" in html
    # Una verificación nueva vuelve a preguntar la lámpara
    e = llamar(base, "/api/reiniciar", {})
    assert e["lampara"] is None
