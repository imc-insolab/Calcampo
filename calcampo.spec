# PyInstaller: genera dist/Calcampo.exe (un solo archivo, con consola para ver las direcciones).
# Uso: pyinstaller calcampo.spec
a = Analysis(
    ["calcampo_exe.py"],
    datas=[("calcampo/estatico", "calcampo/estatico"), ("calcampo/datos", "calcampo/datos")],
    # El SDK OceanDirect se carga en tiempo de ejecución desde su carpeta de instalación:
    # se incluyen los módulos de la biblioteca estándar que puede necesitar.
    hiddenimports=["ctypes", "ctypes.util", "ctypes.wintypes", "enum", "platform", "typing", "struct", "threading"],
    excludes=["tkinter", "matplotlib", "pytest", "IPython"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="Calcampo", console=True, upx=False)
