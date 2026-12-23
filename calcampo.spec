# PyInstaller: genera dist/Calcampo.exe (un solo archivo, con consola para ver las direcciones).
# Uso: pyinstaller calcampo.spec
import json
import os
import subprocess

# Commit con que se arma el .exe, para que el reporte diga la versión (ver calcampo/version.py)
os.makedirs("build", exist_ok=True)
with open("build/version.json", "w", encoding="utf-8") as f:
    json.dump({"commit": subprocess.run(["git", "log", "-1", "--format=%h %cs"], capture_output=True, text=True,
                                        check=True).stdout.strip()}, f)

a = Analysis(
    ["calcampo_exe.py"],
    datas=[("calcampo/estatico", "calcampo/estatico"), ("calcampo/datos", "calcampo/datos"),
           ("build/version.json", ".")],
    # El SDK OceanDirect se carga en tiempo de ejecución desde su carpeta de instalación:
    # se incluyen los módulos de la biblioteca estándar que puede necesitar.
    hiddenimports=["ctypes", "ctypes.util", "ctypes.wintypes", "enum", "platform", "typing", "struct", "threading"],
    excludes=["tkinter", "matplotlib", "pytest", "IPython"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="Calcampo", console=True, upx=False)
