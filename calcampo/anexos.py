"""Anexo del reporte: espectros originales en cuentas, tal como los entregó el equipo.

Un archivo CSV por lectura y fuente de luz. Las primeras líneas, que empiezan por «#», describen
la medición; después va una columna por adquisición, sin restar el oscuro ni normalizar.
"""

from __future__ import annotations

import hashlib

import numpy as np


def capturar(info, plan, correcciones: dict, fecha: str) -> dict:
    """Copia lo necesario para escribir el anexo de una fuente ya medida (lámpara y oscuro)."""
    return {
        "numero_serie": info.numero_serie, "modelo": info.modelo, "saturacion": float(info.saturacion),
        "coeficientes": [float(c) for c in info.coeficientes[:4]],
        "longitudes_onda": np.array(info.longitudes_onda, float),
        "fecha": fecha, "correcciones": dict(correcciones),
        "exploracion": (plan.exploracion_tiempo_us, np.array(plan.exploracion, float)),
        "grupos": [{"tiempo_us": g.tiempo_us, "promedios": g.promedios,
                    "lecturas": [np.array(y, float) for y in (g.lecturas or [g.lampara])],
                    "oscuro": np.array(g.oscuro, float)} for g in plan.grupos],
    }


def correcciones_activas(crudo: dict) -> list[str]:
    c = crudo["correcciones"]
    activas = [nombre for clave, nombre in (("oscuro_electrico", "oscuro eléctrico"), ("no_linealidad", "no linealidad"))
               if c.get(clave)]
    return activas + ([f"boxcar {c['boxcar']}"] if c.get("boxcar") else [])


def csv_crudo(crudo: dict, lectura: int, fuente: str) -> bytes:
    activas = correcciones_activas(crudo)
    lineas = [
        "Calcampo: espectros originales en cuentas, sin restar oscuro ni normalizar",
        f"Espectrómetro: {crudo['numero_serie']} ({crudo['modelo']})",
        f"Lectura: {lectura}; fuente de luz: {fuente}; fecha: {crudo['fecha']}",
        f"Saturación: {crudo['saturacion']:g} cuentas",
        "Correcciones del equipo activas: " + (", ".join(activas) if activas else "ninguna (cuentas crudas)"),
        "Coeficientes en el equipo (I; C1; C2; C3): " + "; ".join(f"{c:.10e}" for c in crudo["coeficientes"]),
        f"exploracion: {crudo['exploracion'][0] / 1000:g} ms",
    ]
    nombres = ["pixel", "lambda_equipo_nm", "exploracion"]
    columnas = [np.arange(len(crudo["longitudes_onda"])), crudo["longitudes_onda"], crudo["exploracion"][1]]
    for i, g in enumerate(crudo["grupos"], 1):
        lineas.append(f"g{i}: {g['tiempo_us'] / 1000:g} ms; promedios: {g['promedios']}; "
                      f"{len(g['lecturas'])} lecturas de la lámpara y 1 de oscuro")
        for j, y in enumerate(g["lecturas"], 1):
            nombres.append(f"g{i}_lampara_{j}")
            columnas.append(y)
        nombres.append(f"g{i}_oscuro")
        columnas.append(g["oscuro"])
    filas = [",".join(f"{v:.10g}" for v in fila) for fila in np.column_stack(columnas)]
    texto = [f"# {l}" for l in lineas] + [",".join(nombres)] + filas
    return ("\r\n".join(texto) + "\r\n").encode("utf-8-sig")  # con BOM, para que Excel lea las tildes


def crear(numero_reporte: str, crudos: dict[int, list[tuple[str, dict]]], lecturas) -> tuple[list[dict], dict[str, bytes]]:
    """Índice de los anexos (para el reporte) y contenido de cada archivo, de las lecturas indicadas."""
    indice, archivos = [], {}
    for n in lecturas:
        for fuente, crudo in crudos.get(n, []):
            nombre = f"{numero_reporte}_lectura{n}_{fuente}_cuentas.csv"
            contenido = csv_crudo(crudo, n, fuente)
            archivos[nombre] = contenido
            indice.append({"archivo": nombre, "lectura": n, "fuente": fuente,
                           "correcciones": correcciones_activas(crudo),
                           "sha256": hashlib.sha256(contenido).hexdigest()})
    return indice, archivos
