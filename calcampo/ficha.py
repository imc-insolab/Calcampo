"""Datos del reporte que no salen de la medición: cliente, números, desviaciones y formato del SGC.

También está aquí la equivalencia entre el veredicto de la medición y el dictamen del reporte.
"""

from __future__ import annotations

import base64
import binascii
from datetime import date

# Dictamen que corresponde a cada veredicto: (rótulo, explicación, clase de color).
# Para cambiar la equivalencia basta con editar esta tabla (y su entrada en fundamentos.py).
DICTAMENES = {
    "calibrado": ("APTO", "Cumple la tolerancia en todas las líneas evaluadas.", "ok"),
    "calibrado_sin_margen": ("NO APTO", "La incertidumbre no permite asegurar que cumple la tolerancia.", "mal"),
    "fuera_de_tolerancia": ("NO APTO", "Una o más líneas superan la tolerancia.", "mal"),
    "no_concluyente": ("SIN DICTAMEN", "La medición no permite concluir: hay que repetirla.", "nc"),
}


def dictamen(veredicto: str | None) -> tuple[str, str, str]:
    return DICTAMENES.get(veredicto, DICTAMENES["no_concluyente"])


# Encabezado del SGC por defecto. Se cambia desde la app y se recuerda en calcampo_ajustes.json.
FORMATO_POR_DEFECTO = {"codigo": "ST-FO-05", "version": "Borrador", "fecha": "", "logo": ""}

FUERA_DE_USO = {"": "Sin indicar", "si": "Sí", "no": "No"}

# Textos que escribe el técnico y su largo máximo
_TEXTOS = {"cliente": 120, "sede": 120, "ciudad": 80, "numero_informe": 40, "numero_certificado": 40,
           "incumplimiento": 1000, "acciones": 1000, "codigo_interno": 80, "firmware": 80}
# Lo que se conserva al empezar otra verificación del mismo equipo (el cliente es el mismo)
_DEL_CLIENTE = ("cliente", "sede", "ciudad", "codigo_interno", "firmware", "paquete_completo", "lamparas")

TAMANO_MAXIMO_LOGO = 1_000_000  # bytes


def informe_vacio() -> dict:
    return {**{k: "" for k in _TEXTOS}, "fuera_de_uso": "", "proxima_calibracion": "",
            "paquete_completo": False, "lamparas": {}}


def informe_siguiente(informe: dict) -> dict:
    """Datos para otra verificación del mismo equipo: sin números, desviaciones ni próxima fecha."""
    return {**informe_vacio(), **{k: informe[k] for k in _DEL_CLIENTE}}


def _fecha(valor, nombre: str) -> str:
    texto = str(valor or "").strip()
    if not texto:
        return ""
    try:
        return date.fromisoformat(texto).isoformat()
    except ValueError:
        raise ValueError(f"{nombre}: escriba la fecha como AAAA-MM-DD") from None


def actualizar_informe(actual: dict, cambios: dict) -> dict:
    """Devuelve los datos del informe con los cambios; ValueError si alguno no es válido."""
    nuevo = dict(actual)
    for clave, largo in _TEXTOS.items():
        if clave in cambios:
            nuevo[clave] = str(cambios[clave] or "").strip()[:largo]
    if "fuera_de_uso" in cambios:
        valor = str(cambios["fuera_de_uso"] or "")
        if valor not in FUERA_DE_USO:
            raise ValueError("Indique si el equipo quedó fuera de uso: sí o no")
        nuevo["fuera_de_uso"] = valor
    if "proxima_calibracion" in cambios:
        fecha = _fecha(cambios["proxima_calibracion"], "Próxima calibración")
        if fecha and fecha != actual["proxima_calibracion"] and date.fromisoformat(fecha) <= date.today():
            raise ValueError("La fecha de la próxima calibración debe ser posterior a hoy")
        nuevo["proxima_calibracion"] = fecha
    if "paquete_completo" in cambios:
        nuevo["paquete_completo"] = bool(cambios["paquete_completo"])
    if "lamparas" in cambios:
        nuevo["lamparas"] = {**actual["lamparas"], **{
            str(clave)[:20]: {c: str((d or {}).get(c) or "").strip()[:80] for c in ("modelo", "serie")}
            for clave, d in (cambios["lamparas"] or {}).items()}}
    return nuevo


def _logo(valor) -> str:
    """Comprueba que el logo sea un PNG o JPEG en forma de data URL."""
    texto = str(valor or "")
    if not texto:
        return ""
    cabecera, _, datos = texto.partition(",")
    firmas = {"data:image/png;base64": b"\x89PNG\r\n\x1a\n", "data:image/jpeg;base64": b"\xff\xd8\xff"}
    try:
        contenido = base64.b64decode(datos, validate=True)
    except (binascii.Error, ValueError):
        contenido = b""
    if cabecera not in firmas or not contenido.startswith(firmas[cabecera]):
        raise ValueError("El logo debe ser una imagen PNG o JPG")
    if len(contenido) > TAMANO_MAXIMO_LOGO:
        raise ValueError("El logo pesa más de 1 MB: use una imagen más pequeña")
    return texto


def actualizar_formato(actual: dict, cambios: dict) -> dict:
    nuevo = dict(actual)
    for clave in ("codigo", "version"):
        if clave in cambios:
            nuevo[clave] = str(cambios[clave] or "").strip()[:40]
    if "fecha" in cambios:
        nuevo["fecha"] = _fecha(cambios["fecha"], "Fecha del formato")
    if "logo" in cambios:
        nuevo["logo"] = _logo(cambios["logo"])
    return nuevo


def formato_guardado(ajustes: dict) -> dict:
    """Formato guardado en los ajustes; si está dañado, el de por defecto."""
    try:
        return actualizar_formato(FORMATO_POR_DEFECTO, ajustes.get("formato_sgc") or {})
    except (ValueError, TypeError, AttributeError):
        return dict(FORMATO_POR_DEFECTO)
