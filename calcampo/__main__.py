"""Uso: python -m calcampo espectro.txt [--factor 0.5] [--resolucion-esperada NM] [--saturacion CUENTAS] [--lampara Hg-Ar|Hg|Ar|Xe]"""

import argparse

from .calibracion import Configuracion
from .diagnostico import analizar_archivo
from .espectro import leer_oceanview
from .informe import texto_resultado
from .lineas import LAMPARA_POR_DEFECTO, LAMPARAS


def main(argv=None):
    ap = argparse.ArgumentParser(prog="calcampo", description="Verifica la calibración en λ con una lámpara de calibración (Hg-Ar, Hg, Ar o Xe)")
    ap.add_argument("archivo", help="Espectro .txt exportado por OceanView")
    ap.add_argument("--factor", type=float, default=0.5, help="Tolerancia = factor × resolución (por defecto 0,5)")
    ap.add_argument("--resolucion-esperada", type=float, help="Resolución óptica esperada del equipo, en nm")
    ap.add_argument("--saturacion", type=float, help="Cuentas de saturación del detector")
    ap.add_argument("--lampara", choices=list(LAMPARAS), default=LAMPARA_POR_DEFECTO,
                    help="Lámpara usada: solo se comparan las líneas de sus elementos (por defecto Hg-Ar)")
    args = ap.parse_args(argv)

    espectro = leer_oceanview(args.archivo)
    espectro.saturacion = args.saturacion
    resultado = analizar_archivo(espectro, Configuracion(
        factor_tolerancia=args.factor, resolucion_esperada_nm=args.resolucion_esperada, lampara=args.lampara
    ))
    print(texto_resultado(resultado))


if __name__ == "__main__":
    main()
