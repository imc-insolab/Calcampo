import json
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from calcampo.sesion import Sesion
from calcampo.web import ThreadingHTTPServer, crear_manejador


@pytest.fixture
def servidor(tmp_path):
    sesion = Sesion(tmp_path / "reportes")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), crear_manejador(sesion))
    hilo = threading.Thread(target=srv.serve_forever, daemon=True)
    hilo.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", sesion
    srv.shutdown()


def llamar(base, ruta, datos=None):
    req = urllib.request.Request(base + ruta, data=None if datos is None else json.dumps(datos).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def esperar(base, etapa_excluida="trabajando", limite=30):
    fin = time.time() + limite
    while time.time() < fin:
        e = llamar(base, "/api/estado")
        if e["etapa"] != etapa_excluida:
            return e
        time.sleep(0.05)
    raise TimeoutError


def test_pagina(servidor):
    base, _ = servidor
    with urllib.request.urlopen(base + "/") as r:
        html = r.read().decode()
    assert "Calcampo" in html and "/api/estado" in html


def test_flujo_completo_con_verificacion(servidor):
    base, _ = servidor
    e = llamar(base, "/api/conectar", {"simulado": True})
    assert e["etapa"] == "listo_lampara" and e["equipo"]["numero_serie"] == "SIM0001"

    llamar(base, "/api/lampara", {"lampara": "Hg-Ar"})
    e = esperar(base)
    assert e["etapa"] == "listo_oscuro", e
    llamar(base, "/api/oscuro", {})
    e = esperar(base)
    assert e["etapa"] == "resultado"
    ini = e["resultados"]["inicial"]
    assert ini["veredicto"] in ("calibrado", "fuera_de_tolerancia")
    assert ini["coeficientes_recomendados"] and len(ini["lineas"]) > 10
    # Cada línea indica el tiempo de integración y los promedios con que se midió su pico
    for l in ini["lineas"]:
        g = ini["grupos"][l["grupo"] - 1]
        assert l["tiempo_ms"] == g["tiempo_us"] / 1000 and l["promedios"] == g["promedios"]
    assert len({l["tiempo_ms"] for l in ini["lineas"]}) >= 2  # líneas fuertes y débiles: tiempos distintos
    # Solo se muestran los grupos con picos usados, numerados en orden y sin picos de más
    assert [g["picos"] for g in ini["grupos"]] == [sum(1 for l in ini["lineas"] if l["grupo"] == i)
                                                   for i in range(1, len(ini["grupos"]) + 1)]
    assert all(g["picos"] > 0 for g in ini["grupos"])
    esp = llamar(base, "/api/espectro/inicial")
    assert len(esp["lambda_nm"]) == len(esp["intensidad"]) > 100

    # El usuario ingresa los coeficientes y verifica
    llamar(base, "/api/liberar", {})
    e = llamar(base, "/api/releer", {})
    assert e["tipo"] == "verificacion" and e["etapa"] == "listo_lampara"
    assert e["coeficientes_cambiados"] is True
    llamar(base, "/api/lampara", {"lampara": "Hg-Ar"})
    esperar(base)
    llamar(base, "/api/oscuro", {})
    e = esperar(base)
    ver = e["resultados"]["verificacion"]
    assert ver["veredicto"] == "calibrado"
    assert ver["rms_actual_nm"] < 0.02


def test_configuracion_y_errores(servidor):
    base, _ = servidor
    llamar(base, "/api/conectar", {"simulado": True})
    e = llamar(base, "/api/configurar", {"factor_tolerancia": 0.25, "resolucion_esperada_nm": 1.0})
    assert {k: e["config"][k] for k in ("factor_tolerancia", "resolucion_esperada_nm")} == {
        "factor_tolerancia": 0.25, "resolucion_esperada_nm": 1.0}
    assert e["config"]["regla_decision"] == "banda_guarda"
    e = llamar(base, "/api/configurar", {"regla_decision": "simple"})
    assert e["config"]["regla_decision"] == "simple"
    with pytest.raises(urllib.error.HTTPError) as err:
        llamar(base, "/api/oscuro", {})  # todavía no se midió la lámpara
    assert err.value.code == 409


def test_sin_luz_se_informa(servidor):
    base, sesion = servidor
    sesion.conectar(simulado=True, intensidad_por_ms=0.0)
    llamar(base, "/api/lampara", {"lampara": "Hg-Ar"})
    e = esperar(base)
    assert e["etapa"] == "listo_lampara"
    codigos = {h["codigo"] for h in e["resultados"]["inicial"]["hallazgos"]}
    assert "sin_luz" in codigos


def test_espectro_en_vivo(servidor):
    base, _ = servidor
    assert "cuentas" not in llamar(base, "/api/en_vivo")
    llamar(base, "/api/conectar", {"simulado": True})
    llamar(base, "/api/lampara", {"lampara": "Hg-Ar"})
    vistos = set()
    fin = time.time() + 30
    while time.time() < fin:
        v = llamar(base, "/api/en_vivo")
        if "cuentas" in v:
            vistos.add(v["n"])
            assert len(v["cuentas"]) == len(v["lambda_nm"]) > 100
            assert v["tiempo_ms"] > 0 and v["saturacion"] == 65535
        if not v["adquiriendo"] and vistos:
            break
        time.sleep(0.01)
    assert vistos and max(vistos) >= 3  # varias adquisiciones durante la exploración y la medición


def test_resolucion_del_equipo(servidor):
    base, _ = servidor
    e = llamar(base, "/api/conectar", {"simulado": True})
    r = e["resolucion"]
    assert r["medida"] is None and r["dispersion_nm_px"] > 0 and r["limite_pixeles_nm"] > r["dispersion_nm_px"]
    llamar(base, "/api/lampara", {"lampara": "Hg-Ar"}); esperar(base)
    llamar(base, "/api/oscuro", {}); e = esperar(base)
    m = e["resolucion"]["medida"]
    # El simulador tiene FWHM de 3 píxeles
    assert m["fwhm_nm"] == pytest.approx(3 * r["dispersion_nm_px"], rel=0.15)
    assert m["lineas"] > 10 and m["fwhm_min_nm"] <= m["fwhm_nm"] <= m["fwhm_max_nm"]


def test_reporte(servidor, tmp_path):
    base, sesion = servidor
    sesion.carpeta_reportes = tmp_path
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(base + "/reporte")
    llamar(base, "/api/conectar", {"simulado": True})
    llamar(base, "/api/configurar", {"condiciones": {"responsable": "Técnico de prueba", "fibra": "50 µm"}})
    llamar(base, "/api/lampara", {"lampara": "Hg-Ar"}); esperar(base)
    llamar(base, "/api/oscuro", {}); e = esperar(base)
    numero = e["numero_reporte"]
    # No se guarda solo: solo con el botón
    assert e["reporte_pendiente"] and e["ultimo_reporte"] is None and not list(tmp_path.rglob("*.html"))
    html = urllib.request.urlopen(base + "/reporte").read().decode()  # la vista previa tampoco guarda
    assert "Reporte de verificación de calibración" in html and "Técnico de prueba" in html and "<svg" in html
    assert "<th>Grupo</th><th>Tiempo de integración (ms)</th><th>Promedios</th><th>Nota</th>" in html
    assert "<th>Picos usados</th>" in html
    assert not list(tmp_path.rglob("*.html"))
    e = llamar(base, "/api/guardar_reporte", {"condiciones": {"responsable": "Otra persona", "observaciones": "Sin novedad"}})
    guardado = tmp_path / "SIM0001" / f"{numero}.html"
    assert not e["reporte_pendiente"] and Path(e["ultimo_reporte"]) == guardado.resolve()
    texto = guardado.read_text(encoding="utf-8")
    assert "Otra persona" in texto and "Sin novedad" in texto
    # Cambio de coeficientes y lectura nueva: el reporte guardado no cambia hasta pulsar el botón
    llamar(base, "/api/liberar", {}); llamar(base, "/api/releer", {})
    llamar(base, "/api/lampara", {"lampara": "Hg-Ar"}); esperar(base)
    llamar(base, "/api/oscuro", {}); e = esperar(base)
    assert e["numero_reporte"] == numero and e["reporte_pendiente"] and len(e["lecturas"]) == 2
    assert "Antes y después" not in guardado.read_text(encoding="utf-8")
    e = llamar(base, "/api/guardar_reporte", {})
    html = guardado.read_text(encoding="utf-8")
    assert "Antes y después del cambio de coeficientes" in html and "Desviación después (nm)" in html
    assert "Después (en el equipo)" in html and "Lectura 2: después del cambio de coeficientes" in html
    assert e["historial"][0]["numero_reporte"] == numero and e["historial"][0]["verificado"]
    assert urllib.request.urlopen(f"{base}/reportes/SIM0001/{numero}.html").status == 200
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(f"{base}/reportes/..%2F..%2Fetc/passwd.html")


def test_reporte_antes_y_despues_con_varias_lecturas(servidor, tmp_path):
    base, sesion = servidor
    sesion.carpeta_reportes = tmp_path
    llamar(base, "/api/conectar", {"simulado": True})
    llamar(base, "/api/lampara", {"lampara": "Hg-Ar"}); esperar(base)
    llamar(base, "/api/oscuro", {}); e = esperar(base)
    antes = e["resultados"]["inicial"]
    for _ in range(2):  # dos cambios de coeficientes con lectura nueva
        llamar(base, "/api/liberar", {}); llamar(base, "/api/releer", {})
        llamar(base, "/api/lampara", {"lampara": "Hg-Ar"}); esperar(base)
        llamar(base, "/api/oscuro", {}); e = esperar(base)
    assert [l["n"] for l in e["lecturas"]] == [1, 2, 3]
    assert e["lecturas"][0]["coeficientes"] != e["lecturas"][-1]["coeficientes"]
    html = urllib.request.urlopen(base + "/reporte").read().decode()
    # Antes = lectura 1 con sus coeficientes y resultados; después = lectura 3
    assert "Lectura 1: antes del cambio de coeficientes" in html and "Lectura 3: después del cambio de coeficientes" in html
    assert "Lectura 2: intermedia" in html
    assert f"{antes['coeficientes_actuales'][0]:.10e}" in html
    assert f"{e['lecturas'][-1]['coeficientes'][0]:.10e}" in html
    assert not list(tmp_path.rglob("*.html"))  # nada se guardó solo


def test_carpeta_del_reporte(servidor, tmp_path):
    base, sesion = servidor
    sesion.archivo_ajustes = tmp_path / "ajustes.json"
    llamar(base, "/api/conectar", {"simulado": True})
    llamar(base, "/api/lampara", {"lampara": "Hg-Ar"}); esperar(base)
    llamar(base, "/api/oscuro", {}); e = esperar(base)
    nueva = tmp_path / "Clientes" / "Planta 1"
    e = llamar(base, "/api/guardar_reporte", {"carpeta_reportes": str(nueva), "condiciones": {"responsable": "Ana"}})
    assert e["carpeta_reportes"] == str(nueva.resolve()) and nueva.is_dir()
    archivo = nueva / "SIM0001" / f"{e['numero_reporte']}.html"
    assert Path(e["ultimo_reporte"]) == archivo.resolve() and "Ana" in archivo.read_text(encoding="utf-8")
    assert e["historial"] and e["historial"][0]["numero_reporte"] == e["numero_reporte"]
    # Se recuerda para la próxima vez que se abra la app
    assert Sesion(None, archivo_ajustes=tmp_path / "ajustes.json").carpeta_reportes == nueva.resolve()
    # Una carpeta inválida se rechaza con un mensaje
    with pytest.raises(urllib.error.HTTPError):
        llamar(base, "/api/guardar_reporte", {"carpeta_reportes": str(archivo / "no_es_carpeta")})
    with pytest.raises(urllib.error.HTTPError):
        llamar(base, "/api/configurar", {"carpeta_reportes": "  "})


def test_parametros_de_adquisicion(servidor, tmp_path):
    base, sesion = servidor
    sesion.carpeta_reportes = tmp_path
    e = llamar(base, "/api/conectar", {"simulado": True})
    adq = e["adquisicion"]
    assert adq["es_recomendada"] and adq["config"]["modo"] == "automatico"
    # Valores fuera de rango se rechazan con un mensaje
    with pytest.raises(urllib.error.HTTPError):
        llamar(base, "/api/adquisicion", {"config": {"nivel_objetivo": 1.5}})
    # Modo manual
    e = llamar(base, "/api/adquisicion", {"config": {"modo": "manual", "tiempo_manual_ms": 20, "promedios_manual": 3}})
    assert not e["adquisicion"]["es_recomendada"] and e["adquisicion"]["config"]["tiempo_manual_ms"] == 20
    llamar(base, "/api/lampara", {"lampara": "Hg-Ar"}); esperar(base)
    llamar(base, "/api/oscuro", {}); e = esperar(base)
    r = e["resultados"]["inicial"]
    assert [(g["tiempo_us"], g["promedios"]) for g in r["grupos"]] == [(20000, 3)]
    assert r["adquisicion"]["config"]["modo"] == "manual" and not r["adquisicion"]["es_recomendada"]
    html = urllib.request.urlopen(base + "/reporte").read().decode()
    assert "Parámetros de adquisición" in html and "modificada por el usuario" in html and "Tiempo de integración *" in html
    # Volver a los recomendados
    e = llamar(base, "/api/adquisicion", {"recomendada": True})
    assert e["adquisicion"]["es_recomendada"]


def test_cambiar_parametros_despues_de_la_lampara_obliga_a_repetirla(servidor):
    base, sesion = servidor
    llamar(base, "/api/conectar", {"simulado": True})
    llamar(base, "/api/lampara", {"lampara": "Hg-Ar"}); e = esperar(base)
    assert e["etapa"] == "listo_oscuro"
    e = llamar(base, "/api/adquisicion", {"config": {"snr_objetivo": 200}})
    assert e["etapa"] == "listo_lampara"


def test_segunda_copia_no_comparte_el_puerto(tmp_path):
    from calcampo.web import Servidor
    uno = Servidor(("127.0.0.1", 0), crear_manejador(Sesion(tmp_path)))
    try:
        with pytest.raises(OSError):
            Servidor(("127.0.0.1", uno.server_address[1]), crear_manejador(Sesion(tmp_path)))
    finally:
        uno.server_close()


def test_correcciones_del_equipo_se_eligen_antes_de_medir(servidor, tmp_path):
    base, sesion = servidor
    e = llamar(base, "/api/conectar", {"simulado": True})
    c = e["adquisicion"]["config"]
    assert (c["correccion_oscuro_electrico"], c["correccion_no_linealidad"], c["boxcar"]) == (False, False, 0)
    with pytest.raises(urllib.error.HTTPError):
        llamar(base, "/api/lampara", {"lampara": "Hg-Ar", "config": {"boxcar": 99}})
    llamar(base, "/api/lampara", {"lampara": "Hg-Ar", "config": {"correccion_oscuro_electrico": True, "correccion_no_linealidad": True, "boxcar": 2}})
    esperar(base)
    assert sesion.equipo.correcciones == {"oscuro_electrico": True, "no_linealidad": True, "boxcar": 2}
    llamar(base, "/api/oscuro", {}); e = esperar(base)
    r = e["resultados"]["inicial"]
    assert r["adquisicion"]["config"]["boxcar"] == 2 and r["adquisicion"]["correcciones_aplicadas"]["oscuro_electrico"]
    assert not r["adquisicion"]["es_recomendada"]
    html = urllib.request.urlopen(base + "/reporte").read().decode()
    assert "Corrección de oscuro eléctrico del equipo *" in html and "2 (5 píxeles)" in html
    # Verificación con otros ajustes: el reporte avisa que la comparación no es directa
    llamar(base, "/api/liberar", {}); llamar(base, "/api/releer", {})
    llamar(base, "/api/lampara", {"lampara": "Hg-Ar", "config": {"correccion_oscuro_electrico": False, "correccion_no_linealidad": False, "boxcar": 0}})
    esperar(base); llamar(base, "/api/oscuro", {}); esperar(base)
    assert sesion.equipo.correcciones == {"oscuro_electrico": False, "no_linealidad": False, "boxcar": 0}
    html = urllib.request.urlopen(base + "/reporte").read().decode()
    assert "la comparación no es directa" in html


def test_validacion_con_correcciones():
    import numpy as np
    from calcampo.equipo import EspectroInvalido, validar_crudo
    y = np.array([-2000.0, 100.0, 60000.0])
    with pytest.raises(EspectroInvalido):
        validar_crudo(y, 65535)  # crudo: no se admiten negativos
    validar_crudo(y, 65535, {"oscuro_electrico": True})  # con oscuro eléctrico sí, un poco
    with pytest.raises(EspectroInvalido, match="no linealidad"):
        validar_crudo(np.array([0.0, 1e6]), 65535, {"no_linealidad": True})  # divergencia como en el SR2


def test_elegir_lecturas_del_reporte(servidor, tmp_path):
    base, sesion = servidor
    sesion.carpeta_reportes = tmp_path
    llamar(base, "/api/conectar", {"simulado": True})
    llamar(base, "/api/lampara", {"lampara": "Hg-Ar"}); esperar(base)
    llamar(base, "/api/oscuro", {}); esperar(base)
    for _ in range(2):
        llamar(base, "/api/liberar", {}); llamar(base, "/api/releer", {})
        llamar(base, "/api/lampara", {"lampara": "Hg-Ar"}); esperar(base)
        llamar(base, "/api/oscuro", {}); e = esperar(base)
    assert len(e["lecturas"]) == 3 and e["seleccion"] is None
    with pytest.raises(urllib.error.HTTPError):
        llamar(base, "/api/guardar_reporte", {"lecturas": []})
    e = llamar(base, "/api/guardar_reporte", {"lecturas": [1, 3]})
    assert e["seleccion"] == [1, 3]
    html = Path(e["ultimo_reporte"]).read_text(encoding="utf-8")
    assert "incluye 2 de las 3 lecturas" in html and "Lectura 3: después del cambio" in html
    assert "Lectura 2" not in html
    datos = json.loads(Path(e["ultimo_reporte"]).with_suffix(".json").read_text(encoding="utf-8"))
    assert [l["n"] for l in datos["lecturas"]] == [1, 3]
    # Solo una lectura: sin antes y después
    llamar(base, "/api/lecturas_reporte", {"lecturas": [2]})
    html = urllib.request.urlopen(base + "/reporte").read().decode()
    assert "Antes y después" not in html and "incluye 1 de las 3 lecturas" in html
    # Todas otra vez
    e = llamar(base, "/api/lecturas_reporte", {"lecturas": [1, 2, 3]})
    assert e["seleccion"] is None


def test_fundamentos_documentados():
    from pathlib import Path

    from calcampo import fundamentos

    raiz = Path(__file__).resolve().parent.parent
    assert (raiz / "docs" / "fundamentos-tecnicos.md").read_text(encoding="utf-8") == fundamentos.markdown(), \
        "Regenere docs/fundamentos-tecnicos.md con: python herramientas/generar_documentos.py"
    for f in fundamentos.FUNDAMENTOS:
        assert f.tipo in fundamentos.TIPOS
        assert all(c in fundamentos.FUENTES for c in f.fuentes)
        assert f.tipo == "criterio" or f.tipo == "matematica" or f.fuentes, f.tema
        # Un criterio propio está confirmado por Insolab o figura como supuesto con sus opciones.
        assert f.tipo != "criterio" or f.confirmado or f.supuesto, f.tema
        assert bool(f.supuesto) == bool(f.opciones), f.tema
    codigos = [f.supuesto for f in fundamentos.FUNDAMENTOS if f.supuesto]
    assert len(codigos) == len(set(codigos))
    assert "Fundamentos técnicos" in fundamentos.pagina_html()
    assert "sin confirmar" in fundamentos.pagina_html()
    assert "sin confirmar" not in fundamentos.tabla_html()  # el anexo del reporte no lleva el estado


def test_bibliografia_y_pendientes_al_dia():
    import importlib.util
    from pathlib import Path

    raiz = Path(__file__).resolve().parent.parent
    ruta = raiz / "herramientas" / "generar_documentos.py"
    spec = importlib.util.spec_from_file_location("generar_documentos", ruta)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo
    spec.loader.exec_module(modulo)
    for nombre, generar in modulo.DOCUMENTOS.items():
        assert (raiz / "docs" / nombre).read_text(encoding="utf-8") == generar(), \
            f"Regenere docs/{nombre} con: python herramientas/generar_documentos.py"


def test_error_de_conexion_simple(monkeypatch):
    from calcampo import sesion as modulo

    def falla(*a, **k):
        raise RuntimeError("detalle interno del SDK")

    monkeypatch.setattr(modulo, "EquipoOceanDirect", falla)
    s = modulo.Sesion(carpeta_reportes=None)
    s.conectar(simulado=False)
    e = s.estado()
    assert e["error"] == "No se detecta el espectrómetro."
    assert "SDK" not in e["mensaje"] + e["error"]
