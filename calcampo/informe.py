"""Presentación del resultado en texto (el informe PDF llega en el paso 4)."""

from .calibracion import Resultado

VEREDICTOS = {
    "calibrado": "CALIBRADO: todas las líneas dentro de tolerancia",
    "fuera_de_tolerancia": "FUERA DE TOLERANCIA: se recomiendan coeficientes nuevos",
    "no_concluyente": "NO CONCLUYENTE",
}

ESTADOS = {"normal": "", "saturado_estimado": "saturada (estimada)", "saturado_descartado": "saturada (excluida)"}


def _f(valor, formato="{:+.4f}"):
    return "—" if valor is None else formato.format(valor)


def texto_resultado(r: Resultado) -> str:
    lineas = [f"Equipo: {r.numero_serie or '(sin número de serie)'}", f"Lámpara: {r.lampara}"]
    lineas.append(
        f"Resolución medida: {_f(r.resolucion_medida_nm, '{:.3f}')} nm"
        + (f" (esperada {r.resolucion_esperada_nm:.3f} nm)" if r.resolucion_esperada_nm else "")
    )
    lineas.append(f"Tolerancia: ±{_f(r.tolerancia_nm, '{:.3f}')} nm")
    lineas.append("")
    lineas.append(f"{'Referencia':>11} {'Elem':>4} {'Píxel':>9} {'Medida':>10} {'Desv.':>8} {'Pasa':>4} {'Desv. nueva':>11}  Nota")
    for c in r.comparaciones:
        pasa = "—" if c.pasa is None else ("sí" if c.pasa else "NO")
        lineas.append(
            f"{c.referencia_nm:11.4f} {c.elemento:>4} {c.pixel:9.2f} {c.medida_nm:10.4f} "
            f"{c.desviacion_nm:+8.4f} {pasa:>4} {_f(c.desviacion_nueva_nm):>11}  {ESTADOS[c.estado]}"
        )
    lineas.append("")
    lineas.append(f"RMS actual: {_f(r.rms_actual_nm, '{:.4f}')} nm   RMS con coeficientes nuevos: {_f(r.rms_nuevo_nm, '{:.4f}')} nm")
    if r.r2 is not None:
        lineas.append(f"Ajuste: R² = {r.r2:.8f}   error estándar: {_f(r.error_estandar_nm, '{:.4f}')} nm")
    lineas.append("")
    lineas.append(VEREDICTOS[r.veredicto])
    lineas.append("")
    nombres = ["Intercepto (c0)", "1er coeficiente (c1)", "2do coeficiente (c2)", "3er coeficiente (c3)"]
    lineas.append(f"{'Coeficiente':<22}{'Actual':>18}{'Recomendado':>18}")
    for i, nombre in enumerate(nombres):
        actual = r.coeficientes_actuales[i] if i < len(r.coeficientes_actuales) else 0.0
        nuevo = r.coeficientes_recomendados[i] if r.coeficientes_recomendados is not None else None
        lineas.append(f"{nombre:<22}{actual:>18.10e}{_f(nuevo, '{:.10e}'):>18}")
    for h in getattr(r, "hallazgos", []):
        lineas.append("")
        lineas.append(f"{'ERROR' if h.gravedad == 'error' else 'Advertencia'}: {h.mensaje}")
    if r.avisos:
        lineas.append("")
        lineas.extend(f"Aviso: {a}" for a in r.avisos)
    if r.veredicto == "fuera_de_tolerancia" and r.coeficientes_recomendados is not None:
        lineas.append("")
        lineas.append(PASOS_OCEANVIEW)
    return "\n".join(lineas)


PASOS_OCEANVIEW = """Cómo grabar los coeficientes en el equipo con OceanView 2.x (guía MNL-1015 de Ocean):
 1. Anote o guarde los coeficientes actuales como respaldo.
 2. En la ventana del grupo de adquisición: Add/Remove Controls > marque Wavelength Coefficients.
 3. Contraseña de fábrica que publica Ocean: oceanfactory
 4. En Main Controls escriba Intercept, 1st, 2nd y 3rd Coefficient con todos sus decimales > Apply.
 5. Cierre OceanView, ábralo de nuevo y compruebe que cargó los coeficientes nuevos.
Recalibre después de cambiar la ranura y, en equipos sin ranura, al cambiar o desatornillar la fibra."""
