import json

import pytest

from calcampo import reporte
from calcampo.fabrica import RegistroCorrupto, RegistroFabrica, mas_antiguos_en_reportes
from calcampo.sesion import Sesion


def test_registro_nunca_se_sobrescribe(tmp_path):
    r = RegistroFabrica(tmp_path / "f.json")
    r.registrar("S1", [1, 2, 3, 4, 5], "SR2", 2110)
    vigente = r.registrar("S1", [9, 9, 9, 9], "SR2", 2110)
    assert vigente["coeficientes"] == [1, 2, 3, 4]
    assert r.obtener("S1")["coeficientes"] == [1, 2, 3, 4]
    r.registrar("S2", [5, 6, 7, 8])
    assert set(r.leer()) == {"S1", "S2"}


def test_registro_corrupto_no_se_toca(tmp_path):
    archivo = tmp_path / "f.json"
    archivo.write_text("{roto", encoding="utf-8")
    r = RegistroFabrica(archivo)
    with pytest.raises(RegistroCorrupto):
        r.registrar("S1", [1, 2, 3, 4])
    assert archivo.read_text(encoding="utf-8") == "{roto"


def test_mas_antiguos_en_reportes(tmp_path):
    for nombre, fecha, coef in [("b", "2026-05-01T10:00:00", [2, 0, 0, 0]), ("a", "2025-01-01T10:00:00", [1, 0, 0, 0])]:
        (tmp_path / "S1").mkdir(exist_ok=True)
        (tmp_path / "S1" / f"{nombre}.json").write_text(json.dumps({
            "equipo": {"numero_serie": "S1"},
            "lecturas": [{"coeficientes_equipo": coef, "resultado": {"fecha": fecha}}]}), encoding="utf-8")
    assert mas_antiguos_en_reportes(tmp_path, "S1") == ([1.0, 0.0, 0.0, 0.0], "2025-01-01T10:00:00")
    assert mas_antiguos_en_reportes(tmp_path, "S9") is None


def _sesion_real(tmp_path):
    """Sesión con el simulador, pero tratada como equipo real para el registro de fábrica."""
    s = Sesion(tmp_path / "reportes", archivo_fabrica=tmp_path / "fabrica.json")
    s.conectar(simulado=True)
    s.simulado = False
    s._registrar_fabrica()
    return s


def test_sesion_registra_y_compara(tmp_path):
    s = _sesion_real(tmp_path)
    f = s.coeficientes_fabrica()
    assert f["iguales"] and f["coeficientes"] == list(s.equipo.info.coeficientes[:4])
    # El equipo cambia de coeficientes: el registro de fábrica sigue igual
    original = list(s.equipo.info.coeficientes)
    s.equipo.info.coeficientes = [original[0] + 0.5] + original[1:]
    s._registrar_fabrica()
    f = s.coeficientes_fabrica()
    assert not f["iguales"] and f["diferencia_max_nm"] == pytest.approx(0.5)
    assert f["coeficientes"][0] == original[0]
    assert s.estado()["coeficientes_fabrica"]["coeficientes"][0] == original[0]


def test_simulado_no_registra(tmp_path):
    s = Sesion(tmp_path / "reportes", archivo_fabrica=tmp_path / "fabrica.json")
    s.conectar(simulado=True)
    assert s.coeficientes_fabrica() is None
    assert not (tmp_path / "fabrica.json").exists()


def test_registro_corrupto_avisa(tmp_path):
    (tmp_path / "fabrica.json").write_text("{roto", encoding="utf-8")
    s = _sesion_real(tmp_path)
    assert s.aviso_fabrica and "no se modificará" in s.aviso_fabrica
    assert (tmp_path / "fabrica.json").read_text(encoding="utf-8") == "{roto"


def test_reporte_muestra_fabrica(tmp_path):
    import threading, urllib.request
    from calcampo.web import ThreadingHTTPServer, crear_manejador
    from tests.test_web import esperar, llamar
    s = _sesion_real(tmp_path)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), crear_manejador(s))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        llamar(base, "/api/lampara", {"lampara": "Hg-Ar"})
        esperar(base)
        llamar(base, "/api/oscuro", {})
        esperar(base)
        with urllib.request.urlopen(base + "/reporte") as r:
            html = r.read().decode()
        assert "De fábrica" in html and "primeros coeficientes registrados" in html
    finally:
        srv.shutdown()
