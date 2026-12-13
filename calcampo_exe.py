"""Punto de entrada del ejecutable de Windows (Calcampo.exe, generado con PyInstaller).

Arranca la app web, abre el navegador y guarda reportes y ajustes junto al .exe.
"""

import os
import sys

from calcampo.web import main

if __name__ == "__main__":
    if getattr(sys, "frozen", False):
        os.chdir(os.path.dirname(sys.executable))  # reportes/ y calcampo_ajustes.json junto al .exe
    argumentos = sys.argv[1:]
    if "--no-abrir" in argumentos:
        argumentos.remove("--no-abrir")
    else:
        argumentos.append("--abrir")
    try:
        codigo = main(argumentos)
    except Exception as e:  # que la ventana no se cierre sin mostrar el error
        print(f"Error: {e}")
        codigo = 1
    if codigo and getattr(sys, "frozen", False):
        input("Pulse Enter para cerrar...")
    sys.exit(codigo or 0)
