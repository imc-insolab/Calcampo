"""Registro de "coeficientes de fábrica": los primeros coeficientes de longitud de onda que
Calcampo leyó de cada espectrómetro (por número de serie).

Se guarda una sola vez por equipo y nunca se sobrescribe, para poder volver a esos valores en
cualquier momento. Si hay reportes anteriores del mismo equipo, se toman los coeficientes del más
antiguo (eran los del equipo antes de cualquier cambio hecho con Calcampo).
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path


class RegistroCorrupto(RuntimeError):
    pass


class RegistroFabrica:
    def __init__(self, archivo: str | Path):
        self.archivo = Path(archivo)

    def leer(self) -> dict:
        if not self.archivo.is_file():
            return {}
        try:
            return json.loads(self.archivo.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            # Nunca se reemplaza un registro que no se pudo leer: se perderían los valores de fábrica.
            raise RegistroCorrupto(f"No se pudo leer {self.archivo}: {e}. Revíselo; no se modificará.") from e

    def obtener(self, serie: str) -> dict | None:
        return self.leer().get(serie)

    def registrar(self, serie: str, coeficientes, modelo: str = "", n_pixeles: int | None = None,
                  origen: str = "primera conexión con Calcampo", fecha: str | None = None) -> dict:
        """Guarda los coeficientes de fábrica de `serie` si todavía no están; devuelve el registro vigente."""
        datos = self.leer()
        if serie in datos:
            return datos[serie]  # nunca se sobrescribe
        datos[serie] = {
            "coeficientes": [float(c) for c in coeficientes][:4],
            "modelo": modelo,
            "n_pixeles": n_pixeles,
            "origen": origen,
            "fecha": fecha or datetime.now().isoformat(timespec="seconds"),
            "registrado": datetime.now().isoformat(timespec="seconds"),
        }
        self.archivo.parent.mkdir(parents=True, exist_ok=True)
        temporal = self.archivo.with_suffix(".tmp")
        temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temporal, self.archivo)  # escritura atómica: no queda a medias
        return datos[serie]


def mas_antiguos_en_reportes(carpeta: str | Path, serie: str) -> tuple[list[float], str] | None:
    """Coeficientes del equipo en su reporte más antiguo (antes de la primera lectura) y su fecha."""
    mejor = None
    for archivo in Path(carpeta).glob("*/*.json"):
        if archivo.name == "coeficientes_fabrica.json":
            continue
        try:
            d = json.loads(archivo.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if (d.get("equipo") or {}).get("numero_serie") != serie:
            continue
        lecturas = d.get("lecturas") or []
        coef = (lecturas[0].get("coeficientes_equipo") if lecturas
                else (d.get("resultados", {}).get("inicial") or {}).get("coeficientes_actuales"))
        fecha = (lecturas[0]["resultado"].get("fecha") if lecturas else None) or d.get("fecha_reporte") or ""
        if coef and (mejor is None or fecha < mejor[1]):
            mejor = ([float(c) for c in coef[:4]], fecha)
    return mejor
