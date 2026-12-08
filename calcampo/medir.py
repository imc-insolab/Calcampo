"""Medición con el equipo conectado, desde la consola.

Uso:
    python -m calcampo.medir                 # primer equipo USB que encuentre
    python -m calcampo.medir --serie ST01234 # un equipo concreto
    python -m calcampo.medir --simulado      # sin hardware

Guarda los espectros (exploración, lámpara y oscuro de cada grupo) en una
carpeta con fecha, para poder revisarlos o repetir el análisis.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import numpy as np

from .calibracion import Configuracion, analizar
from .equipo import EquipoOceanDirect, EquipoSimulado, SinEquipo
from .informe import texto_resultado
from .medicion import ConfigMedicion, combinar, medir_lampara, medir_oscuro, planificar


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
    args = ap.parse_args(argv)

    try:
        if args.simulado:
            equipo = EquipoSimulado(coef_equipo=(340.4, 0.36, -1.5e-5, -1.0e-9))
        else:
            equipo = EquipoOceanDirect(args.serie)
    except SinEquipo as e:
        raise SystemExit(str(e))

    with equipo:
        info = equipo.info
        print(f"Equipo {info.numero_serie} ({info.modelo}), {info.n_pixeles} píxeles, "
              f"{info.longitudes_onda.min():.1f}–{info.longitudes_onda.max():.1f} nm, saturación {info.saturacion:g}")
        input("Encienda la lámpara Hg-Ar, conecte la fibra, espere a que se estabilice y pulse Enter...")
        cfg = ConfigMedicion()
        plan = planificar(equipo, cfg)
        if not plan.grupos:
            raise SystemExit("\n".join(plan.avisos))
        for i, g in enumerate(plan.grupos, 1):
            print(f"  Grupo {i}: {g.tiempo_us / 1000:g} ms × {g.promedios} promedios, {len(g.pixeles_picos)} picos")
        medir_lampara(equipo, plan, cfg)

        if args.simulado:
            equipo.lampara_encendida = False
        else:
            input("Apague o tape la lámpara (sin desconectar la fibra) y pulse Enter...")
        medir_oscuro(equipo, plan)

        medicion = combinar(equipo, plan, cfg)
        carpeta = Path(args.salida) / f"{info.numero_serie}_{datetime.now():%Y%m%d_%H%M%S}"
        guardar(carpeta, equipo, plan, medicion)

        resultado = analizar(
            medicion.espectro,
            Configuracion(factor_tolerancia=args.factor, resolucion_esperada_nm=args.resolucion_esperada),
            picos=medicion.picos,
        )
        resultado.avisos[:0] = medicion.avisos
        print()
        print(texto_resultado(resultado))
        print(f"\nMediciones guardadas en {carpeta}")


if __name__ == "__main__":
    main()
