"""Servidor web de Calcampo (solo biblioteca estándar).

Uso, en el computador que tiene el espectrómetro por USB:

    python -m calcampo.web                # puerto 8000
    python -m calcampo.web --simulado     # sin hardware
    python -m calcampo.web --puerto 8080

Luego, desde el celular conectado a la misma red Wi-Fi, abra la dirección
que se muestra al iniciar (http://<ip-del-computador>:8000).
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import fundamentos
from .sesion import Sesion


class Servidor(ThreadingHTTPServer):
    """Servidor HTTP que no comparte el puerto con otra copia de Calcampo.

    En Windows, SO_REUSEADDR (que activa ThreadingHTTPServer) deja que dos procesos escuchen
    en el mismo puerto; allí se usa SO_EXCLUSIVEADDRUSE para que la segunda copia lo detecte."""

    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

PAGINA = Path(__file__).parent / "estatico" / "index.html"


def direcciones_locales() -> list[str]:
    ips = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # no envía nada; solo elige la interfaz de salida
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


def crear_manejador(sesion: Sesion, simulado_por_defecto: bool = False):
    class Manejador(BaseHTTPRequestHandler):
        server_version = "Calcampo"

        def log_message(self, formato, *args):  # silencioso salvo errores
            pass

        def _json(self, datos, estado=HTTPStatus.OK):
            cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
            self.send_response(estado)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(cuerpo)

        def _html(self, contenido: str):
            cuerpo = contenido.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def _cuerpo(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            return json.loads(self.rfile.read(n).decode("utf-8") or "{}")

        def do_GET(self):
            ruta = self.path.split("?")[0]
            if ruta in ("/", "/index.html"):
                cuerpo = PAGINA.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)
            elif ruta == "/fundamentos":
                self._html(fundamentos.pagina_html())
            elif ruta == "/api/estado":
                self._json(sesion.estado())
            elif ruta == "/reporte":
                contenido = sesion.html_reporte()
                if contenido is None:
                    self._json({"error": "Todavía no hay mediciones para el reporte"}, HTTPStatus.NOT_FOUND)
                else:
                    self._html(contenido)
            elif ruta.startswith("/reportes/"):
                partes = ruta.split("/")
                archivo = None
                if len(partes) == 4 and partes[3].endswith(".html") and all(
                        c.isalnum() or c in "-_." for c in partes[2] + partes[3]) and ".." not in ruta:
                    archivo = sesion.carpeta_reportes / partes[2] / partes[3]
                if archivo and archivo.is_file():
                    self._html(archivo.read_text(encoding="utf-8"))
                else:
                    self._json({"error": "No encontrado"}, HTTPStatus.NOT_FOUND)
            elif ruta == "/api/en_vivo":
                self._json(sesion.en_vivo())
            elif ruta.startswith("/api/espectro/"):
                datos = sesion.espectro(ruta.rsplit("/", 1)[1])
                self._json(datos or {}, HTTPStatus.OK if datos else HTTPStatus.NOT_FOUND)
            else:
                self._json({"error": "No encontrado"}, HTTPStatus.NOT_FOUND)

        def do_POST(self):
            ruta = self.path.split("?")[0]
            try:
                datos = self._cuerpo()
                if ruta == "/api/conectar":
                    sesion.conectar(bool(datos.get("simulado", simulado_por_defecto)), datos.get("numero_serie") or None)
                elif ruta == "/api/configurar":
                    if datos.get("carpeta_reportes") is not None:
                        sesion.cambiar_carpeta_reportes(datos["carpeta_reportes"])
                    sesion.configurar(datos.get("factor_tolerancia"), datos.get("resolucion_esperada_nm"),
                                      datos.get("condiciones"), datos.get("regla_decision"))
                    sesion.configurar_informe(datos.get("informe"), datos.get("formato"))
                elif ruta == "/api/guardar_reporte":
                    if datos.get("carpeta_reportes") is not None:
                        sesion.cambiar_carpeta_reportes(datos["carpeta_reportes"])
                    if datos.get("condiciones"):
                        sesion.configurar(condiciones=datos["condiciones"])
                    if "lecturas" in datos:
                        sesion.elegir_lecturas(datos["lecturas"])
                    sesion.configurar_informe(datos.get("informe"), datos.get("formato"))
                    sesion.guardar_reporte_pedido()
                elif ruta == "/api/lecturas_reporte":
                    sesion.elegir_lecturas(datos.get("lecturas"))
                elif ruta == "/api/adquisicion":
                    sesion.configurar_adquisicion(datos.get("config"), bool(datos.get("recomendada")))
                elif ruta == "/api/agregar_fuente":
                    sesion.agregar_fuente()
                elif ruta == "/api/cancelar_fuente":
                    sesion.cancelar_fuente()
                elif ruta == "/api/elegir_lampara":
                    sesion.elegir_lampara(datos.get("lampara"))
                elif ruta == "/api/lampara":
                    if datos.get("lampara"):  # lámpara confirmada por el usuario justo antes de medir
                        sesion.elegir_lampara(datos["lampara"])
                    if datos.get("config"):  # ajustes confirmados por el usuario justo antes de medir
                        sesion.configurar_adquisicion(datos["config"])
                    sesion.medir_lampara()
                elif ruta == "/api/oscuro":
                    sesion.medir_oscuro()
                elif ruta == "/api/liberar":
                    sesion.liberar()
                elif ruta == "/api/releer":
                    sesion.releer_equipo()
                elif ruta == "/api/reiniciar":
                    sesion.nueva_verificacion()
                else:
                    self._json({"error": "No encontrado"}, HTTPStatus.NOT_FOUND)
                    return
            except (RuntimeError, ValueError, json.JSONDecodeError) as e:
                self._json({"error": str(e)}, HTTPStatus.CONFLICT)
                return
            self._json(sesion.estado())

    return Manejador


def main(argv=None):
    ap = argparse.ArgumentParser(prog="calcampo.web", description="App web de Calcampo")
    ap.add_argument("--puerto", type=int, default=8000)
    ap.add_argument("--simulado", action="store_true", help="Usar un equipo simulado por defecto")
    ap.add_argument("--abrir", action="store_true", help="Abrir la app en el navegador al arrancar")
    ap.add_argument("--reportes", default=None,
                    help="Carpeta donde se guardan los reportes (por defecto, la última elegida en la app, o ./reportes)")
    args = ap.parse_args(argv)

    url_local = f"http://localhost:{args.puerto}"
    sesion = Sesion(args.reportes, archivo_ajustes=Path("calcampo_ajustes.json"),
                    archivo_fabrica=Path("coeficientes_fabrica.json"))
    try:
        servidor = Servidor(("0.0.0.0", args.puerto), crear_manejador(sesion, args.simulado))
    except OSError:
        # El puerto está ocupado: lo más probable es que Calcampo ya esté abierto.
        print(f"El puerto {args.puerto} está ocupado: Calcampo ya parece estar funcionando en {url_local}")
        if args.abrir:
            webbrowser.open(url_local)
        return 1
    if args.abrir:
        threading.Timer(1.0, webbrowser.open, (url_local,)).start()
    print("Calcampo está funcionando. Abra en el navegador:")
    print(f"  En este computador:  http://localhost:{args.puerto}")
    for ip in direcciones_locales():
        print(f"  Desde el celular:    http://{ip}:{args.puerto}")
    print(f"Los reportes se guardan en {sesion.carpeta_reportes} (se puede cambiar desde la app)")
    print("El celular debe estar en la misma red Wi-Fi. Ctrl+C para detener.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if sesion.equipo:
            sesion.equipo.cerrar()


if __name__ == "__main__":
    main()
