"""Versión de Calcampo, para que cada reporte diga con qué programa se hizo el cálculo.

`VERSION` se sube a mano cuando cambia el cálculo o el reporte. El commit sale de `version.json`
(portable y .exe, que no llevan git) o del propio repositorio.
"""

from __future__ import annotations

import json
import subprocess
from functools import lru_cache
from pathlib import Path

VERSION = "1.0.0"
RAIZ = Path(__file__).resolve().parent.parent


def _git(*args) -> str:
    return subprocess.run(["git", "-C", str(RAIZ), *args], capture_output=True, text=True, encoding="utf-8",
                          check=True, timeout=10).stdout.strip()


def _commit() -> str | None:
    try:
        return str(json.loads((RAIZ / "version.json").read_text(encoding="utf-8"))["commit"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if not (RAIZ / ".git").exists():  # copiado dentro de otro repositorio: su commit no es el de Calcampo
        return None
    try:
        commit = _git("log", "-1", "--format=%h %cs")
        return commit + (" con cambios locales" if _git("status", "--porcelain", "--", "calcampo") else "")
    except (OSError, subprocess.SubprocessError):
        return None


@lru_cache(maxsize=1)
def version_completa() -> str:
    """Por ejemplo «1.0.0 (cf2f305 2026-12-13)».

    Se calcula una sola vez, al arrancar: si se actualiza el código con la app abierta, el cálculo
    lo sigue haciendo la versión que ya estaba cargada."""
    commit = _commit()
    return f"{VERSION} ({commit})" if commit else VERSION
