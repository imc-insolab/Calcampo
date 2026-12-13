"""Medición con el equipo conectado, desde la consola.

Uso:
    python -m calcampo.medir --lampara Hg-Ar   # primer equipo USB que encuentre
    python -m calcampo.medir --lampara Xe --serie ST01234  # un equipo concreto
    python -m calcampo.medir --lampara Hg-Ar --simulado    # sin hardware
    python -m calcampo.medir --info          # solo muestra los datos del equipo

En dos fases, cuando quien opera no está frente a la consola:
    python -m calcampo.medir --lampara Hg-Ar --fase lampara              # lámpara encendida
    python -m calcampo.medir --lampara Hg-Ar --fase oscuro --carpeta X   # lámpara apagada o tapada

Guarda los espectros (exploración, lámpara y oscuro de cada grupo) en una
carpeta con fecha, para poder revisarlos o repetir el análisis.
"""

from __future__ import annotations

import argparse
import json
import pickle
from datetime import datetime
from pathlib import Path

import numpy as np

from .calibracion import Configuracion
from .equipo import EquipoOceanDirect, EquipoSimulado, EspectroInvalido, SinEquipo
from .informe import texto_resultado
from .lineas import LAMPARAS
from .medicion import ConfigMedicion, analizar_medicion, combinar, medir_lampara, medir_oscuro, planificar


def guardar(carpeta: Path, equipo, plan, medicion) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    info = equipo.info
    columnas = {"pixel": np.arange(info.n_pixeles), "lambda_equipo_nm": info.longitudes_onda,
                "exploracion": plan.exploracion}
    for i, g in enumerate(plan.grupos, 1):
        columnas[f"lampara_g{i}"] = g.lampara
        columnas[f"oscuro_g{i}"] = g.oscuro
    np.savetxt(carpeta / "espectros.csv", np.column_stack(list(columnas.values())),
               delimiter=",", header=",".join(columnas), comments="", fmt="%.6g")
    (carpeta / "medicion.json").write_text(json.dumps({
        "numero_serie": info.numero_serie,
        "modelo": info.modelo,
        "coeficientes": list(map(float, info.coeficientes)),
        "saturacion": info.saturacion,
        "grupos": medicion.espectro.metadatos["grupos"],
        "avisos": medicion.avisos,
    }, indent=2, ensure_ascii=False), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="calcampo.medir", description=__doc__.splitlines()[0])
    ap.add_argument("--serie", help="Número de serie del equipo a usar")
    ap.add_argument("--simulado", action="store_true", help="Usar un equipo simulado")
    ap.add_argument("--factor", type=float, default=0.5, help="Tolerancia = factor × resolución")
    ap.add_argument("--resolucion-esperada", type=float, help="Resolución esperada del equipo, en nm")
    ap.add_argument("--salida", default="mediciones", help="Carpeta donde guardar las mediciones")
    ap.add_argument("--info", action="store_true", help="Solo mostrar los datos del equipo")
    ap.add_argument("--lampara", choices=list(LAMPARAS),
                    help="Lámpara de calibración conectada: solo se usan las líneas de sus elementos")
    ap.add_argument("--fase", choices=["todo", "lampara", "oscuro"], default="todo")
    ap.add_argument("--carpeta", help="Con --fase oscuro: carpeta que dejó la fase lampara")
    args = ap.parse_args(argv)
    if not args.info and not args.lampara:
        ap.error("indique la lámpara de calibración con --lampara (" + ", ".join(LAMPARAS) + ")")
    if args.fase == "oscuro" and not args.carpeta:
        ap.error("--fase oscuro necesita --carpeta")

    try:
        if args.simulado:
            equipo = EquipoSimulado(coef_equipo=(340.4, 0.36, -1.5e-5, -1.0e-9), lampara=args.lampara or "Hg-Ar")
        else:
            equipo = EquipoOceanDirect(args.serie)
    except SinEquipo as e:
        raise SystemExit(str(e))

    with equipo:
        info = equipo.info
        print(f"Equipo {info.numero_serie} ({info.modelo}), {info.n_pixeles} píxeles, "
              f"{info.longitudes_onda.min():.1f}–{info.longitudes_onda.max():.1f} nm, saturación {info.saturacion:g}")
        if args.info:
            print(f"Coeficientes: {list(map(float, info.coeficientes))}")
            print(f"Integración: {info.tiempo_min_us}–{info.tiempo_max_us} µs (incremento {info.tiempo_incremento_us})")
            for a in info.avisos:
                print(f"Aviso: {a}")
            return
        cfg = ConfigMedicion()

        if args.fase == "oscuro":
            carpeta = Path(args.carpeta)
            plan = pickle.loads((carpeta / "plan.pkl").read_bytes())
            if (carpeta / "serie.txt").read_text().strip() != info.numero_serie:
                raise SystemExit("El equipo conectado no es el de la fase lampara.")
        else:
            if args.fase == "todo":
                input(f"Encienda la lámpara {args.lampara}, conecte la fibra, espere a que se estabilice y pulse Enter...")
            plan = planificar(equipo, cfg)
            if not plan.grupos:
                raise SystemExit("\n".join(plan.avisos))
            for i, g in enumerate(plan.grupos, 1):
                print(f"  Grupo {i}: {g.tiempo_us / 1000:g} ms × {g.promedios} promedios, {len(g.pixeles_picos)} picos")
            for a in plan.avisos:
                print(f"  Aviso: {a}")
            medir_lampara(equipo, plan, cfg)
            carpeta = Path(args.salida) / f"{info.numero_serie}_{datetime.now():%Y%m%d_%H%M%S}"

            if args.fase == "lampara":
                carpeta.mkdir(parents=True, exist_ok=True)
                (carpeta / "plan.pkl").write_bytes(pickle.dumps(plan))
                (carpeta / "serie.txt").write_text(info.numero_serie)
                print(f"\nLámpara medida. Apague o tape la lámpara y ejecute:\n"
                      f"  python -m calcampo.medir --lampara {args.lampara} --fase oscuro --carpeta \"{carpeta}\"")
                return
            if args.simulado:
                equipo.lampara_encendida = False
            else:
                input("Apague o tape la lámpara (sin desconectar la fibra) y pulse Enter...")

        if args.simulado:
            equipo.lampara_encendida = False
        medir_oscuro(equipo, plan)

        medicion = combinar(equipo, plan, cfg)
        guardar(carpeta, equipo, plan, medicion)

        resultado = analizar_medicion(
            medicion,
            Configuracion(factor_tolerancia=args.factor, resolucion_esperada_nm=args.resolucion_esperada,
                          lampara=args.lampara),
        )
        print()
        print(texto_resultado(resultado))
        print(f"\nMediciones guardadas en {carpeta}")


if __name__ == "__main__":
    try:
        main()
    except EspectroInvalido as e:
        raise SystemExit(f"Error: {e}")
