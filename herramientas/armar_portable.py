"""Arma Calcampo_portable.zip: Calcampo listo para un Windows sin Python instalado.

Contenido del zip (se descomprime en cualquier carpeta y no instala nada):

    Calcampo/
      Iniciar Calcampo.cmd      doble clic para arrancar
      Crear acceso directo.cmd  pone el icono "Calcampo" en el escritorio
      LEAME.txt
      python/                   Python oficial de Windows (paquete NuGet "python" de python.org)
                                con numpy y scipy en Lib/site-packages
      calcampo/, windows/       código de la app

Se puede armar desde cualquier sistema (Linux, Windows o macOS) con Python 3.9+ y pip:
    python herramientas/armar_portable.py [--python 3.12.10] [--salida dist]
"""

from __future__ import annotations

import argparse
import io
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
NUGET = "https://api.nuget.org/v3-flatcontainer/python/{v}/python.{v}.nupkg"
# Partes de la biblioteca estándar que la app no usa (reduce el tamaño)
SOBRAN = ["test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "pydoc_data"]

LANZADOR = (
    "@echo off\r\n"
    "rem Arranca Calcampo con el Python incluido en esta carpeta.\r\n"
    'call "%~dp0windows\\Iniciar Calcampo.cmd" %*\r\n'
)
ACCESO = (
    "@echo off\r\n"
    'powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\\crear_accesos.ps1"\r\n'
    "pause\r\n"
)
LEAME = """Calcampo portátil - verificación de calibración en longitud de onda
====================================================================

No necesita Python ni instalar nada: trae su propio Python oficial (python.org).

1. Descomprima esta carpeta donde quiera (por ejemplo en Documentos o C:\\Calcampo).
   No la ejecute desde dentro del zip.
2. Doble clic en "Iniciar Calcampo.cmd": se abre una ventana y el navegador con la app.
   La ventana muestra la dirección para abrirla desde el celular (misma red Wi-Fi).
   Cierre la ventana para detener la app.
3. Opcional: "Crear acceso directo.cmd" pone el icono "Calcampo" en el escritorio.

Para usar el espectrómetro hace falta el SDK OceanDirect de Ocean instalado
(C:\\Program Files\\Ocean Optics\\OceanDirect SDK). Sin él funciona el modo simulado.
Los reportes se guardan en la carpeta reportes\\ (o en la que elija en la app).

Versión: {version}
"""


def descargar(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=300) as r:
        return r.read()


def armar(version_python: str, salida: Path) -> Path:
    corto = "".join(version_python.split(".")[:2])  # 3.12.10 -> 312
    menor = ".".join(version_python.split(".")[:2])
    commit = subprocess.run(["git", "-C", str(RAIZ), "log", "-1", "--format=%h %cs"],
                            capture_output=True, text=True).stdout.strip() or "sin git"
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "Calcampo"
        py = base / "python"
        print(f"Python {version_python} (NuGet)...")
        with zipfile.ZipFile(io.BytesIO(descargar(NUGET.format(v=version_python)))) as z:
            for nombre in z.namelist():
                if nombre.startswith("tools/") and not nombre.endswith("/"):
                    destino = py / nombre[len("tools/"):]
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    destino.write_bytes(z.read(nombre))
        if not (py / "python.exe").is_file():
            raise SystemExit("El paquete de Python no trae python.exe")
        for sobra in SOBRAN:
            shutil.rmtree(py / "Lib" / sobra, ignore_errors=True)
        for sobra in ("include", "libs"):  # solo sirven para compilar extensiones
            shutil.rmtree(py / sobra, ignore_errors=True)

        print("numpy y scipy (ruedas de Windows)...")
        ruedas = Path(tmp) / "ruedas"
        requisitos = [l.strip() for l in (RAIZ / "requirements.txt").read_text().splitlines()
                      if l.strip() and not l.startswith(("#", "pytest"))]
        subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--only-binary=:all:",
                        "--platform", "win_amd64", "--python-version", menor, "--implementation", "cp",
                        "-d", str(ruedas), *requisitos], check=True)
        sitio = py / "Lib" / "site-packages"
        sitio.mkdir(parents=True, exist_ok=True)
        for rueda in sorted(ruedas.glob("*.whl")):
            print("  ", rueda.name)
            with zipfile.ZipFile(rueda) as z:
                z.extractall(sitio)

        # Sin pip (no se instala nada) ni las pruebas internas de numpy y scipy
        for sobra in list(sitio.glob("pip*")) + [d for d in sitio.rglob("tests") if d.is_dir()]:
            shutil.rmtree(sobra, ignore_errors=True)
        for vacio in sitio.glob("*.whl"):
            vacio.unlink()

        print("Código de Calcampo...")
        ignorar = shutil.ignore_patterns("__pycache__", "*.pyc")
        shutil.copytree(RAIZ / "calcampo", base / "calcampo", ignore=ignorar)
        shutil.copytree(RAIZ / "windows", base / "windows", ignore=ignorar)
        for archivo in ("README.md", "requirements.txt"):
            shutil.copy2(RAIZ / archivo, base / archivo)
        (base / "Iniciar Calcampo.cmd").write_bytes(LANZADOR.encode("ascii"))
        (base / "Crear acceso directo.cmd").write_bytes(ACCESO.encode("ascii"))
        (base / "LEAME.txt").write_bytes(LEAME.format(version=f"{commit} · Python {version_python}")
                                         .replace("\n", "\r\n").encode("utf-8-sig"))
        (base / "version.json").write_text(json.dumps({"commit": commit, "python": version_python}))

        salida.mkdir(parents=True, exist_ok=True)
        zip_final = salida / "Calcampo_portable.zip"
        print(f"Comprimiendo {zip_final}...")
        with zipfile.ZipFile(zip_final, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for f in sorted(base.rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(base.parent).as_posix())
    print(f"Listo: {zip_final} ({zip_final.stat().st_size / 1e6:.1f} MB)")
    return zip_final


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--python", default="3.12.10", help="Versión de Python de Windows (paquete NuGet)")
    ap.add_argument("--salida", type=Path, default=RAIZ / "dist")
    args = ap.parse_args()
    armar(args.python, args.salida)
