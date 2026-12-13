"""Genera calcampo/datos/lineas_nist.csv a partir de una consulta de NIST ASD.

Uso:
    python herramientas/generar_lineas_nist.py consulta_nist.tsv

La consulta es la del formulario de líneas de NIST ASD con spectra=Hg;Ar;Xe,
200–1100 nm, longitudes de onda en aire, y "Format output: Tab-delimited"
(format=3). Se conservan solo las especies neutras (Hg I, Ar I, Xe I), que son las
que emite una lámpara de calibración de baja presión.
"""

import csv
import re
import sys
from pathlib import Path

DESTINO = Path(__file__).resolve().parents[1] / "calcampo" / "datos" / "lineas_nist.csv"


def limpiar(valor: str) -> str:
    return valor.strip().strip('"')


def numero(valor: str) -> str:
    m = re.match(r"\d+(\.\d+)?", valor)
    return m.group() if m else ""


def main(origen: str) -> None:
    filas = []
    with open(origen, encoding="latin-1", newline="") as f:
        lector = csv.reader(f, delimiter="\t")
        cabecera = next(lector)
        col = {nombre.strip().lower(): i for i, nombre in enumerate(cabecera)}
        for r in lector:
            if len(r) < len(cabecera) - 1 or r[col["sp_num"]] != "1":
                continue
            observada = limpiar(r[col["obs_wl_air(nm)"]])
            ritz = limpiar(r[col["ritz_wl_air(nm)"]])
            # NIST marca con "+", "?", etc. algunos valores: se deja solo el número.
            lam = numero(observada) or numero(ritz)
            if not lam:
                continue
            incert = limpiar(r[col["unc_obs_wl"]]) if numero(observada) else limpiar(r[col["unc_ritz_wl"]])
            intensidad_txt = limpiar(r[col["intens"]])
            m = re.match(r"[\d.]+", intensidad_txt)
            filas.append({
                "elemento": limpiar(r[col["element"]]),
                "longitud_onda_aire_nm": lam,
                "incertidumbre_nm": incert,
                "fuente": "observada" if numero(observada) else "ritz",
                "intensidad_relativa": m.group() if m else "",
                "intensidad_nist": intensidad_txt,
            })
    filas.sort(key=lambda x: float(x["longitud_onda_aire_nm"]))
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    with open(DESTINO, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    print(f"{len(filas)} líneas escritas en {DESTINO}")


if __name__ == "__main__":
    main(sys.argv[1])
