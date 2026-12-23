"""Datos del reporte: cliente, encabezado del SGC, dictamen, desviaciones y «Paquete completo»."""

import base64
import csv
import hashlib
import json
from datetime import date, timedelta

import numpy as np
import pytest

from calcampo import ficha, reporte
from calcampo.fundamentos import GUIA_OCEAN
from calcampo.sesion import Sesion

LOGO = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 20).decode()
FUTURO = (date.today() + timedelta(days=365)).isoformat()


def medir(s, lampara="Hg-Ar"):
    s.elegir_lampara(lampara)
    s.medir_lampara(esperar=True)
    s.medir_oscuro(esperar=True)
    assert s.etapa == "resultado", s.error


@pytest.fixture
def sesion(tmp_path):
    s = Sesion(tmp_path / "reportes", archivo_ajustes=tmp_path / "ajustes.json")
    s.conectar(simulado=True)
    return s


def test_dictamen_por_veredicto():
    assert {k: ficha.dictamen(k)[0] for k in reporte.VEREDICTOS} == {
        "calibrado": "APTO", "calibrado_sin_margen": "NO APTO",
        "fuera_de_tolerancia": "NO APTO", "no_concluyente": "SIN DICTAMEN"}


def test_reporte_para_todos_los_clientes(sesion):
    sesion.configurar(factor_tolerancia=0.25)  # para que haya líneas fuera de tolerancia
    medir(sesion)
    sesion.configurar_informe(
        {"cliente": "Empresa <Ficticia>", "sede": "Planta Norte", "ciudad": "Ciudad Ejemplo", "numero_informe": "IOT-ST-00000",
         "numero_certificado": "ICC-EJEMPLO", "acciones": "Se grabaron\nlos coeficientes", "fuera_de_uso": "no",
         "proxima_calibracion": FUTURO, "codigo_interno": "INT-9", "firmware": "9.9"},
        {"codigo": "ST-FO-99", "version": "2", "fecha": "2026-01-15", "logo": LOGO})
    html = sesion.html_reporte()
    for texto in ("Empresa &lt;Ficticia&gt;", "Planta Norte", "Ciudad Ejemplo", "IOT-ST-00000", "ICC-EJEMPLO", FUTURO, "ST-FO-99",
                  "2026-01-15", LOGO, "Se grabaron<br>los coeficientes", "líneas superan la tolerancia", GUIA_OCEAN,
                  sesion.version, "no declara el cumplimiento de ninguna norma"):
        assert texto in html, texto
    assert "Regla de decisión tomada de ILAC G8" in html and "Conformidad: ILAC" not in html
    assert 'dictamen">NO APTO<' in html and "FUERA DE TOLERANCIA" in html
    # Sin «Paquete completo» no aparecen esos datos, ni en el reporte ni en su JSON, y no hay anexos
    assert "Información adicional" not in html
    ruta = sesion.guardar_reporte_pedido()
    datos = ruta.with_suffix(".json").read_text(encoding="utf-8")
    assert "INT-9" not in html + datos and "SIM-1.0" not in html + datos
    assert not list(ruta.parent.glob("*.csv"))


def test_sin_datos_el_reporte_lo_dice(sesion):
    medir(sesion)
    html = sesion.html_reporte()
    assert "ST-FO-05" in html and "Borrador" in html and "<td>Sin indicar</td>" in html


def test_paquete_completo_con_cuentas_crudas(sesion):
    medir(sesion, "Hg-Ar")
    sesion.agregar_fuente()
    medir(sesion, "Xe")
    sesion.configurar_informe({"paquete_completo": True, "codigo_interno": "INT-9", "lamparas": {
        "Hg-Ar": {"modelo": "HG-X", "serie": "L-1"}, "Xe": {"modelo": "XE-X", "serie": "L-2"}}})
    ruta = sesion.guardar_reporte_pedido()
    html = ruta.read_text(encoding="utf-8")
    for texto in ("SIM-1.0 (leído del equipo)", "INT-9", "HG-X", "L-2"):
        assert texto in html, texto
    anexos = json.loads(ruta.with_suffix(".json").read_text(encoding="utf-8"))["paquete"]["anexos"]
    assert [a["fuente"] for a in anexos] == ["Hg-Ar", "Xe"]
    for a, (_, medicion) in zip(anexos, sesion.fuentes):
        contenido = (ruta.parent / a["archivo"]).read_bytes()
        assert hashlib.sha256(contenido).hexdigest() == a["sha256"] and a["sha256"] in html
        filas = list(csv.reader(l for l in contenido.decode("utf-8-sig").splitlines() if not l.startswith("#")))
        columnas = dict(zip(filas[0], np.array(filas[1:], float).T))
        g = medicion.grupos[0]
        assert len(columnas["pixel"]) == sesion.equipo.info.n_pixeles
        np.testing.assert_allclose(columnas["g1_lampara_2"], g.lecturas[1], rtol=1e-9)
        np.testing.assert_allclose(columnas["g1_oscuro"], g.oscuro, rtol=1e-9)
        assert columnas["g1_lampara_1"].max() > 10000  # cuentas del detector, no normalizadas


def test_anexos_solo_de_las_lecturas_elegidas_y_sin_mezclar_verificaciones(sesion):
    medir(sesion)
    sesion.liberar(); sesion.releer_equipo()
    medir(sesion)
    sesion.configurar_informe({"cliente": "Empresa", "numero_certificado": "ICC-1", "incumplimiento": "x",
                               "paquete_completo": True})
    assert {a["lectura"] for a in sesion.datos_reporte()["paquete"]["anexos"]} == {1, 2}
    assert 'dictamen">APTO<' in sesion.html_reporte()
    sesion.elegir_lecturas([2])
    assert {a["lectura"] for a in sesion.datos_reporte()["paquete"]["anexos"]} == {2}
    # Otra verificación del mismo equipo: el cliente se conserva; los números y desviaciones, no
    sesion.nueva_verificacion()
    assert sesion.crudos == {} and sesion.informe["cliente"] == "Empresa"
    assert sesion.informe["numero_certificado"] == sesion.informe["incumplimiento"] == ""


def test_otro_equipo_borra_los_datos_del_cliente(sesion):
    sesion.configurar_informe({"cliente": "Empresa"})
    sesion.conectar(simulado=True)
    assert sesion.informe["cliente"] == "Empresa"
    sesion._serie_config = "OTRO"
    sesion.conectar(simulado=True)
    assert sesion.informe == ficha.informe_vacio()


def test_formato_sgc_se_recuerda(sesion, tmp_path):
    sesion.configurar_informe(formato={"codigo": "ST-FO-07", "logo": LOGO})
    sesion.cambiar_carpeta_reportes(str(tmp_path / "otra"))  # no borra los demás ajustes
    otra = Sesion(None, archivo_ajustes=tmp_path / "ajustes.json")
    assert otra.formato["codigo"] == "ST-FO-07" and otra.formato["logo"] == LOGO
    assert otra.carpeta_reportes == (tmp_path / "otra").resolve()
    assert "logo" not in otra.estado()["formato"]  # no se envía en cada consulta


@pytest.mark.parametrize("informe, formato", [
    ({"proxima_calibracion": "2020-01-01"}, None), ({"proxima_calibracion": "pronto"}, None),
    ({"fuera_de_uso": "quizá"}, None), (None, {"logo": "data:image/svg+xml;base64,PHN2Zy8+"}),
    (None, {"logo": "data:image/png;base64,AAAA"}), (None, {"fecha": "ayer"})])
def test_datos_invalidos(sesion, informe, formato):
    antes = (dict(sesion.informe), dict(sesion.formato))
    with pytest.raises(ValueError):
        sesion.configurar_informe(informe, formato)
    assert (sesion.informe, sesion.formato) == antes


def test_firmware_que_el_equipo_no_informa():
    from calcampo.equipo import EquipoOceanDirect
    equipo = object.__new__(EquipoOceanDirect)
    equipo._dispositivo = object()
    assert equipo._leer_firmware() == ""
