"""Reporte de calibración en HTML imprimible (se guarda como PDF desde el navegador).

`generar_html(datos)` recibe el diccionario que arma `Sesion.datos_reporte()`:
equipo, resolución, condiciones, resultados inicial y de verificación, y los
espectros para el gráfico. No usa dependencias externas.
"""

from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path

from .ficha import FUERA_DE_USO, dictamen
from .fundamentos import GUIA_OCEAN, tabla_html as tabla_fundamentos
from .lineas import LAMPARA_POR_DEFECTO, NOMBRES_LAMPARAS

VEREDICTOS = {
    "calibrado": ("CALIBRADO", "Todas las líneas están dentro de la tolerancia.", "ok"),
    "calibrado_sin_margen": ("CALIBRADO SIN MARGEN", "Todas las líneas están dentro de la tolerancia, pero en alguna la "
                             "incertidumbre no permite asegurarlo (regla con banda de guarda).", "mal"),
    "fuera_de_tolerancia": ("FUERA DE TOLERANCIA", "Una o más líneas superan la tolerancia.", "mal"),
    "no_concluyente": ("NO CONCLUYENTE", "La medición no permite concluir; ver observaciones.", "nc"),
}
NOMBRES_COEF = ("Intercepto (I)", "1er coeficiente (C1)", "2do coeficiente (C2)", "3er coeficiente (C3)")
ESTADOS = {"normal": "", "saturado_estimado": "saturada, estimada", "saturado_descartado": "saturada, excluida"}


def e(texto) -> str:
    return html.escape("" if texto is None else str(texto))


def n(valor, decimales=3, signo=False) -> str:
    if valor is None:
        return "—"
    return f"{valor:+.{decimales}f}" if signo else f"{valor:.{decimales}f}"


def x(valor) -> str:
    return "—" if valor is None else f"{valor:.10e}"


def grafico_svg(espectro: dict | None, lineas: list[dict], ancho=700, alto=230, zonas=()) -> str:
    if not espectro or not espectro.get("lambda_nm"):
        return ""
    lam, y = espectro["lambda_nm"], espectro["intensidad"]
    m_i, m_d, m_a, m_b = 30, 10, 10, 26
    x0, x1 = lam[0], lam[-1]
    X = lambda v: m_i + (v - x0) / (x1 - x0) * (ancho - m_i - m_d)
    Y = lambda v: alto - m_b - max(0.0, min(1.0, v)) * (alto - m_a - m_b)
    partes = [f'<svg viewBox="0 0 {ancho} {alto}" xmlns="http://www.w3.org/2000/svg" class="graf">']
    rango = x1 - x0
    paso = 10 ** int(f"{rango / 5:e}".split("e")[1])
    paso = paso * 2 if rango / paso > 10 else paso
    v = (int(x0 / paso) + 1) * paso
    while v <= x1:
        if X(v) > ancho - m_d - 30:  # deja espacio a la etiqueta "nm"
            break
        partes.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{m_a}" y2="{alto - m_b}" stroke="#e6e9ec"/>'
                      f'<text x="{X(v):.1f}" y="{alto - 8}" font-size="10" text-anchor="middle" fill="#555">{v:g}</text>')
        v += paso
    for z in zonas or ():  # tramos sin líneas (extrapolación)
        a, b = max(x0, min(x1, z["nm"][0])), max(x0, min(x1, z["nm"][1]))
        if b > a:
            partes.append(f'<rect x="{X(a):.1f}" y="{m_a}" width="{X(b) - X(a):.1f}" height="{alto - m_a - m_b}" fill="#eef1f4"/>')
    for l in lineas:
        color = "#888" if l["pasa"] is None else ("#1d7a46" if l["pasa"] else "#b3261e")
        partes.append(f'<line x1="{X(l["referencia_nm"]):.1f}" x2="{X(l["referencia_nm"]):.1f}" y1="{m_a}" '
                      f'y2="{alto - m_b}" stroke="{color}" stroke-dasharray="3 3"/>')
    puntos = " ".join(f"{X(a):.1f},{Y(b):.1f}" for a, b in zip(lam, y))
    partes.append(f'<polyline points="{puntos}" fill="none" stroke="#0f3d5c" stroke-width="1"/>')
    partes.append(f'<line x1="{m_i}" x2="{ancho - m_d}" y1="{alto - m_b}" y2="{alto - m_b}" stroke="#888"/>')
    partes.append(f'<text x="{ancho - m_d}" y="{alto - 8}" font-size="10" text-anchor="end" fill="#555">nm</text></svg>')
    return "".join(partes)


def _pct(v) -> str:
    return "—" if v is None else f"{round(v * 100)} %"


def bloque_rango(r: dict, con_cambio: bool, ancho=700) -> str:
    """Rango total del equipo frente al tramo calibrado, y cambio de λ con los coeficientes nuevos."""
    g = r.get("rango")
    if not g:
        return ""
    e0, e1 = g["equipo_nm"]
    cal, tol = g.get("calibrado"), r.get("tolerancia_nm")
    con_cambio = con_cambio and bool(g.get("curva_cambio"))
    mi, md = 44, 12
    alto = 210 if con_cambio else 70
    X = lambda v: mi + (v - e0) / (e1 - e0) * (ancho - mi - md)
    p = [f'<svg viewBox="0 0 {ancho} {alto}" xmlns="http://www.w3.org/2000/svg" class="graf">',
         '<defs><pattern id="rayas" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
         '<rect width="6" height="6" fill="#eef1f4"/><line x1="0" y1="0" x2="0" y2="6" stroke="#b8c1ca" stroke-width="2"/></pattern></defs>']
    yb, hb = 22, 18
    p.append(f'<rect x="{X(e0):.1f}" y="{yb}" width="{X(e1) - X(e0):.1f}" height="{hb}" fill="url(#rayas)" stroke="#888"/>')
    if cal:
        p.append(f'<rect x="{X(cal["nm"][0]):.1f}" y="{yb}" width="{max(2, X(cal["nm"][1]) - X(cal["nm"][0])):.1f}" '
                 f'height="{hb}" fill="#cfe3f1" stroke="#0f3d5c"/>'
                 f'<text x="{(X(cal["nm"][0]) + X(cal["nm"][1])) / 2:.1f}" y="{yb - 9}" font-size="10" text-anchor="middle" '
                 f'fill="#0f3d5c">calibrado {_pct(cal["fraccion"])}</text>')
    for l in r.get("lineas", []):
        color = "#888" if l["pasa"] is None else ("#1d7a46" if l["pasa"] else "#b3261e")
        p.append(f'<line x1="{X(l["referencia_nm"]):.1f}" x2="{X(l["referencia_nm"]):.1f}" y1="{yb - 6}" '
                 f'y2="{yb + hb}" stroke="{color}" stroke-width="2"/>')
    p.append(f'<text x="{X(e0):.1f}" y="{yb + hb + 14}" font-size="10" fill="#555">{e0:.1f}</text>'
             f'<text x="{X(e1):.1f}" y="{yb + hb + 14}" font-size="10" text-anchor="end" fill="#555">{e1:.1f} nm</text>'
             f'<text x="4" y="{yb + 13}" font-size="9" fill="#555">equipo</text>')
    if con_cambio:
        c = g["curva_cambio"]
        y0, y1 = 80, alto - 22
        lim = max([tol or 0.0] + [abs(v) for v in c["cambio_nm"]] + [1e-3]) * 1.15
        Y = lambda v: (y0 + y1) / 2 - v / lim * (y1 - y0) / 2
        for z in g["zonas_sin_lineas"]:
            p.append(f'<rect x="{X(z["nm"][0]):.1f}" y="{y0}" width="{max(1, X(z["nm"][1]) - X(z["nm"][0])):.1f}" '
                     f'height="{y1 - y0}" fill="url(#rayas)" opacity=".7"/>')
        if tol:
            p.append(f'<rect x="{mi}" y="{Y(tol):.1f}" width="{ancho - mi - md}" height="{Y(-tol) - Y(tol):.1f}" fill="#1d7a46" opacity=".08"/>'
                     f'<line x1="{mi}" x2="{ancho - md}" y1="{Y(tol):.1f}" y2="{Y(tol):.1f}" stroke="#1d7a46" stroke-dasharray="4 3"/>'
                     f'<line x1="{mi}" x2="{ancho - md}" y1="{Y(-tol):.1f}" y2="{Y(-tol):.1f}" stroke="#1d7a46" stroke-dasharray="4 3"/>'
                     f'<text x="{ancho - md}" y="{Y(tol) - 3:.1f}" font-size="9" text-anchor="end" fill="#1d7a46">± tolerancia</text>')
        puntos = " ".join(f"{X(a):.1f},{Y(b):.1f}" for a, b in zip(c["lambda_nm"], c["cambio_nm"]))
        tope = lim / 1.15
        p.append(f'<line x1="{mi}" x2="{ancho - md}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" stroke="#888"/>'
                 f'<polyline points="{puntos}" fill="none" stroke="#0f3d5c" stroke-width="1.4"/>'
                 f'<text x="{mi - 4}" y="{Y(tope) + 4:.1f}" font-size="9" text-anchor="end" fill="#555">{tope:+.2f}</text>'
                 f'<text x="{mi - 4}" y="{Y(0) + 4:.1f}" font-size="9" text-anchor="end" fill="#555">0</text>'
                 f'<text x="{mi - 4}" y="{Y(-tope) + 4:.1f}" font-size="9" text-anchor="end" fill="#555">{-tope:+.2f}</text>'
                 f'<text x="{mi}" y="{y0 - 6}" font-size="10" fill="#555">Cambio de λ con los coeficientes recomendados (nm)</text>'
                 f'<text x="{X(e0):.1f}" y="{alto - 6}" font-size="10" fill="#555">{e0:.0f}</text>'
                 f'<text x="{X(e1):.1f}" y="{alto - 6}" font-size="10" text-anchor="end" fill="#555">{e1:.0f} nm</text>')
    p.append("</svg>")
    filas = [f"<tr><td>Rango del equipo</td><td>{e0:.1f}–{e1:.1f} nm</td><td>{g['n_pixeles']} píxeles</td><td>100 %</td>"
             + ("<td>—</td>" if con_cambio else "") + "</tr>"]
    if cal:
        filas.append(f"<tr><td><b>Calibrado (interpolación)</b></td><td>{cal['nm'][0]:.1f}–{cal['nm'][1]:.1f} nm</td>"
                     f"<td>{round(cal['pixel'][0])}–{round(cal['pixel'][1])} · {cal['lineas']} líneas</td><td><b>{_pct(cal['fraccion'])}</b></td>"
                     + (f"<td>{n(g.get('cambio_max_calibrado_nm'))} (comprobado)</td>" if con_cambio else "") + "</tr>")
    for z in g["zonas_sin_lineas"]:
        supera = con_cambio and tol is not None and z.get("cambio_max_nm") is not None and z["cambio_max_nm"] > tol
        estilo = ' style="color:#8a5a00;font-weight:600"' if supera else ""
        filas.append(f"<tr{estilo}><td>Sin líneas (extrapolación)</td><td>{z['nm'][0]:.1f}–{z['nm'][1]:.1f} nm</td>"
                     f"<td>{z['pixel'][0]}–{z['pixel'][1]}</td><td>{_pct(z['fraccion'])}</td>"
                     + (f"<td>{n(z.get('cambio_max_nm'))} (sin comprobar{', supera la tolerancia' if supera else ''})</td>" if con_cambio else "")
                     + "</tr>")
    tabla = ('<table class="datos"><tr><th>Tramo</th><th>Longitud de onda</th><th>Píxeles</th><th>Del detector</th>'
             + ("<th>Cambio máx. de λ con coef. recomendados (nm)</th>" if con_cambio else "") + "</tr>" + "".join(filas) + "</table>")
    return '<div class="junto"><h3>Rango calibrado</h3>' + "".join(p) + tabla + "</div>"


CONFORMIDAD = {"conforme": '<b class="ok">conforme</b>', "sin_margen": '<b class="mal">sin margen</b>',
               "no_conforme": '<b class="mal">no conforme</b>'}
REGLAS = {
    "banda_guarda": "con banda de guarda: conforme si |desviación| + U ≤ tolerancia (ILAC G8)",
    "simple": "simple: conforme si |desviación| ≤ tolerancia; la incertidumbre solo se informa",
}


def bloque_error(r: dict, inicial: bool) -> str:
    """Error del instrumento, incertidumbre expandida, presupuesto y mejora según repeticiones."""
    inc = r.get("incertidumbre")
    if not inc:
        return ""
    v = inc.get("valido_nm")
    fuera = " y ".join(f"{z['nm'][0]:.1f}–{z['nm'][1]:.1f} nm" for z in (r.get("rango") or {}).get("zonas_sin_lineas", []))
    titulo = ("Error del instrumento con los coeficientes que traía" if inicial
              else "Error del instrumento (verificado con los coeficientes grabados)")
    partes = ['<div class="junto"><h3>Error e incertidumbre</h3>',
              f'<div class="declaracion"><small>{e(titulo)}</small><br><b>{n(inc["error_nm"])} nm</b> · '
              f'incertidumbre expandida <b>U = {n(inc["incertidumbre_nm"])} nm</b> (k = {inc["k"]:g}, ≈ 95 %)<br>'
              f'Válido entre <b>{(f"{v[0]:.1f} y {v[1]:.1f} nm") if v else "—"}</b> (tramo con líneas).'
              + (f" Fuera de ese tramo ({e(fuera)}): <b>no determinado</b>." if fuera else "")
              + "</div>"]
    if inicial and inc.get("error_previsto_nm") is not None:
        partes.append(f'<p class="peq">Previsto con los coeficientes recomendados: {n(inc["error_previsto_nm"])} nm '
                      "(no verificado hasta la lectura con los coeficientes grabados).</p>")
    partes.append(f'<p class="peq">Regla de decisión: {e(REGLAS.get(r.get("regla_decision"), r.get("regla_decision") or "—"))}.</p>')
    filas = [("Valor de referencia de la línea (NIST ASD)", inc["u_ref_nm"], "B"),
             (f"Repetibilidad del centro del pico ({inc['repeticiones']} lecturas)", inc["u_rep_nm"], "A"),
             ("Polinomio e interpolación entre líneas", inc["u_modelo_nm"], "A"),
             ("Muestreo del detector", inc["u_res_nm"], "B")]
    partes.append('<table class="datos"><tr><th>Componente</th><th>u (1σ, nm)</th><th>Tipo</th></tr>'
                  + "".join(f"<tr><td>{e(a)}</td><td>{n(b, 4)}</td><td>{t}</td></tr>" for a, b, t in filas)
                  + f'<tr><td><b>Incertidumbre combinada</b> (línea más desfavorable)</td><td><b>{n(inc["u_combinada_nm"], 4)}</b></td><td></td></tr>'
                  + f'<tr><td><b>Incertidumbre expandida U</b> (k = {inc["k"]:g})</td><td><b>{n(inc["incertidumbre_nm"], 4)}</b></td><td></td></tr></table>')
    partes.append(f'<p class="peq">Componentes: medianas de las líneas usadas. Polinomio: {e(inc.get("metodo_modelo", ""))}.</p>')
    tabla = inc.get("tabla_repeticiones") or []
    if tabla:
        filas_rep = []
        for t in tabla:
            usada = t["repeticiones"] == inc["repeticiones"]
            tiempo = "—" if t.get("tiempo_s") is None else f"{t['tiempo_s']:.3g} s"
            filas_rep.append(
                f'<tr{" class=usada" if usada else ""}><td>{t["repeticiones"]}{" (usadas)" if usada else ""}</td>'
                f'<td>{n(t["u_rep_nm"], 4)} ({round(t["factor"] * 100)} %)</td>'
                f'<td>{n(t["incertidumbre_nm"], 4)}</td><td>{tiempo}</td></tr>')
        partes.append('<table class="datos"><tr><th>Repeticiones</th><th>u repetibilidad (nm)</th>'
                      '<th>U, k=2 (nm)</th><th>Tiempo de lectura</th></tr>' + "".join(filas_rep) + "</table>"
                      '<p class="peq">Mejora según el número de repeticiones: la repetibilidad baja como 1/√N; '
                      "la U deja de mejorar cuando dominan las demás fuentes.</p>")
    partes.append("</div>")
    return "".join(partes)


def _tabla_lineas(r: dict, con_nuevos: bool) -> str:
    con_tiempo = any(l.get("tiempo_ms") is not None for l in r["lineas"])  # reportes anteriores no lo tienen
    con_u = any(l.get("incertidumbre_nm") is not None for l in r["lineas"])
    filas = []
    for l in r["lineas"]:
        pasa = "—" if l["pasa"] is None else ('<b class="ok">Sí</b>' if l["pasa"] else '<b class="mal">No</b>')
        filas.append(
            f"<tr><td>{e(l['elemento'])}{' (' + e(l['fuente']) + ')' if l.get('fuente') else ''}</td><td>{n(l['referencia_nm'], 4)}</td><td>{n(l['medida_nm'], 4)}</td>"
            f"<td>{n(l['desviacion_nm'], 4, True)}</td>"
            + (f"<td>± {n(l.get('incertidumbre_nm'), 4)}</td>" if con_u else "")
            + f"<td>{pasa}</td>"
            + (f"<td>{CONFORMIDAD.get(l.get('conformidad'), '—')}</td>" if con_u else "")
            + (f"<td>{n(l['desviacion_nueva_nm'], 4, True)}</td>" if con_nuevos else "")
            + f"<td>{n(l['fwhm_nm'], 2)}</td>"
            + ((f"<td>{l.get('grupo', '—')}</td><td>{l['tiempo_ms']:g}</td><td>{l['promedios']}</td>"
                if l.get("tiempo_ms") is not None else "<td>—</td><td>—</td><td>—</td>") if con_tiempo else "")
            + f"<td>{e(ESTADOS.get(l['estado'], ''))}</td></tr>"
        )
    cab = ("<tr><th>Elem.</th><th>λ referencia NIST (nm)</th><th>λ medida (nm)</th><th>Desviación (nm)</th>"
           + ("<th>U, k=2 (nm)</th>" if con_u else "") + "<th>Pasa</th>"
           + ("<th>Conformidad</th>" if con_u else "") + ("<th>Desv. con coef. recomendados</th>" if con_nuevos else "")
           + "<th>FWHM (nm)</th>"
           + ("<th>Grupo</th><th>Tiempo de integración (ms)</th><th>Promedios</th>" if con_tiempo else "")
           + "<th>Nota</th></tr>")
    return f'<table class="datos">{cab}{"".join(filas)}</table>'


# Parámetros editables que se muestran en el reporte: (clave, nombre, formato del valor)
PARAMETROS_AUTO = [
    ("nivel_objetivo", "Nivel objetivo de la cima del pico", lambda v: f"{v * 100:.0f} % de la escala"),
    ("nivel_aceptado_min", "Nivel mínimo aceptado de la cima", lambda v: f"{v * 100:.0f} % de la escala"),
    ("snr_objetivo", "Relación señal/ruido buscada", lambda v: f"{v:g}"),
    ("promedios_max", "Promedios máximos", lambda v: f"{v:g}"),
    ("tiempo_max_grupo_s", "Tiempo máximo de adquisición por grupo", lambda v: f"{v:g} s"),
    ("tiempo_max_us", "Tiempo de integración máximo", lambda v: f"{v / 1000:g} ms"),
    ("factor_agrupacion", "Factor para agrupar picos de tiempos parecidos", lambda v: f"{v:g}"),
    ("snr_minimo", "SNR mínima para detectar un pico", lambda v: f"{v:g}"),
]
ACTIVADA = lambda v: "activada" if v else "desactivada"
PARAMETROS_EQUIPO = [
    ("correccion_oscuro_electrico", "Corrección de oscuro eléctrico del equipo", ACTIVADA),
    ("correccion_no_linealidad", "Corrección de no linealidad del equipo", ACTIVADA),
    ("boxcar", "Boxcar (suavizado del equipo)", lambda v: "0 (sin suavizado)" if not v else f"{v} ({2 * v + 1} píxeles)"),
    ("repeticiones", "Repeticiones por lectura", lambda v: f"{v:g}"),
]
PARAMETROS_MANUAL = [
    ("tiempo_manual_ms", "Tiempo de integración", lambda v: f"{v:g} ms"),
    ("promedios_manual", "Promedios", lambda v: f"{v:g}"),
    ("snr_minimo", "SNR mínima para detectar un pico", lambda v: f"{v:g}"),
]
NOMBRES_FIJOS = {
    "correccion_no_linealidad": "Corrección de no linealidad del equipo",
    "correccion_oscuro_electrico": "Corrección de oscuro eléctrico",
    "boxcar": "Suavizado boxcar (píxeles)",
    "oscuro": "Oscuro",
}


def _tabla_adquisicion(r: dict) -> str:
    """Parámetros de adquisición usados en una medición, frente a los recomendados."""
    adq = r.get("adquisicion")
    grupos = r.get("grupos") or []
    if not adq and not grupos:
        return ""
    partes = ['<div class="junto"><h3>Parámetros de adquisición</h3>']
    if adq:
        usada, reco = adq["config"], adq["recomendada"]
        manual = usada.get("modo") == "manual"
        partes.append(
            f'<p class="peq">Modo <b>{"manual (tiempo y promedios fijados por el usuario)" if manual else "automático (tiempo y promedios calculados por grupo de picos)"}</b> · '
            + ("Configuración <b>recomendada</b> para este equipo." if adq.get("es_recomendada")
               else "Configuración <b>modificada por el usuario</b>; los valores distintos de la recomendada van marcados con *.")
            + "</p>")
        filas = []
        if usada.get("modo") != reco.get("modo"):
            filas.append('<tr><td>Modo *</td><td>Manual</td><td>Automático</td></tr>')
        aplicadas = adq.get("correcciones_aplicadas") or {}
        sin_soporte = {"correccion_oscuro_electrico": "oscuro_electrico", "correccion_no_linealidad": "no_linealidad",
                       "boxcar": "boxcar"}
        for clave, nombre, fmt in PARAMETROS_EQUIPO + (PARAMETROS_MANUAL if manual else PARAMETROS_AUTO):
            if clave not in usada:
                continue  # reportes anteriores a este parámetro
            if clave in sin_soporte and sin_soporte[clave] in aplicadas and aplicadas[sin_soporte[clave]] is None and usada[clave]:
                nombre += " (el equipo no la admite: no se aplicó)"
            distinto = usada.get(clave) != reco.get(clave)
            filas.append(f"<tr><td>{e(nombre)}{' *' if distinto else ''}</td><td>{e(fmt(usada[clave]))}</td>"
                         f"<td>{e(fmt(reco[clave]))}</td></tr>")
        filas += [f"<tr><td>{e(NOMBRES_FIJOS.get(k, k))}</td><td colspan=\"2\" style=\"text-align:left\">{e(v)} (fijo)</td></tr>"
                  for k, v in adq.get("fijos", {}).items()]
        partes.append('<table class="datos"><tr><th>Parámetro</th><th>Usado</th><th>Recomendado</th></tr>'
                      + "".join(filas) + "</table>")
    if grupos:
        con_fuente = len({g.get("fuente") for g in grupos}) > 1
        filas = "".join(
            f"<tr><td>{i}</td>{'<td>' + e(g.get('fuente') or '') + '</td>' if con_fuente else ''}<td>{g['tiempo_us'] / 1000:g}</td><td>{g['promedios']}</td><td>{g['picos']}</td>"
            f"<td>{n(100 * g['maximo_lampara'] / g['saturacion'], 0) + ' %' if g.get('saturacion') else '—'}</td>"
            f"<td>{g.get('reintentos', 0)}</td></tr>"
            for i, g in enumerate(grupos, 1))
        partes.append('<table class="datos" style="margin-top:6px"><tr><th>Grupo</th>' + ("<th>Fuente</th>" if con_fuente else "")
                      + '<th>Tiempo de integración (ms)</th>'
                      "<th>Promedios</th><th>Picos usados</th><th>Cima de esos picos (% saturación)</th><th>Reintentos</th></tr>"
                      + filas + "</table>")
        extra = []
        if adq and adq.get("exploracion_ms") is not None:
            extra.append(f"exploración inicial con {adq['exploracion_ms']:g} ms")
        if adq and adq.get("tiempo_total_s") is not None:
            extra.append(f"tiempo de adquisición de la lámpara {adq['tiempo_total_s']:g} s (igual para el oscuro)")
        temp = (r.get("condiciones") or {}).get("temperatura_equipo_c")
        if temp is not None:
            extra.append(f"temperatura del detector {n(temp, 1)} °C")
        if extra:
            partes.append(f'<p class="peq">{e("; ".join(extra)).capitalize()}.</p>')
    partes.append("</div>")
    return "".join(partes)


def _bloque_resultado(titulo: str, r: dict, espectro: dict | None, inicial: bool) -> str:
    rotulo, frase, clase = VEREDICTOS.get(r["veredicto"], (r["veredicto"], "", "nc"))
    partes = [f"<h2>{e(titulo)}</h2>",
              f'<div class="veredicto {clase}"><b>{rotulo}</b> · {e(frase)}</div>']
    if r.get("fecha"):
        partes.append(f'<p class="peq">Medición: {e(r["fecha"].replace("T", " "))}</p>')
    if r["lineas"]:
        partes.append(
            '<table class="resumen"><tr>'
            f'<td><small>Resolución medida (FWHM)</small>{n(r.get("resolucion_medida_nm"))} nm</td>'
            f'<td><small>Tolerancia</small>± {n(r.get("tolerancia_nm"))} nm</td>'
            f'<td><small>Error RMS</small>{n(r.get("rms_actual_nm"), 4)} nm</td>'
            f'<td><small>Líneas evaluadas</small>{sum(1 for l in r["lineas"] if l["pasa"] is not None)}</td>'
            "</tr></table>"
        )
        partes.append(grafico_svg(espectro, r["lineas"], zonas=(r.get("rango") or {}).get("zonas_sin_lineas", ())))
        partes.append(bloque_error(r, inicial))
        partes.append(bloque_rango(r, inicial and r.get("coeficientes_recomendados") is not None))
        partes.append(_tabla_lineas(r, inicial and r.get("coeficientes_recomendados") is not None))
    partes.append(_tabla_adquisicion(r))
    obs = [h["mensaje"] for h in r.get("hallazgos", [])] + list(r.get("avisos", []))
    if obs:
        partes.append("<h3>Observaciones</h3><ul class=\"peq\">" + "".join(f"<li>{e(o)}</li>" for o in obs) + "</ul>")
    return "".join(partes)


def _nota_seleccion(datos: dict, lecturas: list[dict]) -> str:
    total = datos.get("lecturas_sesion")
    if not total or total == len(lecturas):
        return ""
    return (f'<p class="peq">Este reporte incluye {len(lecturas)} de las {total} lecturas de la sesión '
            f'(lecturas {", ".join(str(l["n"]) for l in lecturas)}), elegidas por el usuario.</p>')


def _titulo_lectura(l: dict, lecturas: list[dict]) -> str:
    if len(lecturas) == 1:
        return "Medición inicial" if l["n"] == 1 else f"Lectura {l['n']}"
    if l is lecturas[0]:
        return "Lectura 1: antes del cambio de coeficientes"
    if l is lecturas[-1]:
        return f"Lectura {l['n']}: después del cambio de coeficientes"
    return f"Lectura {l['n']}: intermedia"


def _lecturas(datos: dict) -> list[dict]:
    """Lecturas de la sesión en orden (reportes antiguos: inicial y verificación)."""
    if datos.get("lecturas"):
        return datos["lecturas"]
    salida = []
    for tipo in ("inicial", "verificacion"):
        r = datos["resultados"].get(tipo)
        if r:
            salida.append({"n": len(salida) + 1, "tipo": tipo, "resultado": r,
                           "coeficientes_equipo": r.get("coeficientes_actuales"),
                           "espectro": (datos.get("espectros") or {}).get(tipo)})
    return salida


def _mismos(a, b) -> bool:
    return a is not None and b is not None and all(abs(p - q) <= 1e-12 * max(abs(p), 1e-30) for p, q in zip(a, b))


def _antes_y_despues(lecturas: list[dict]) -> str:
    """Comparación de coeficientes y resultados entre la primera lectura (antes) y la última (después)."""
    if len(lecturas) < 2:
        return ""
    antes, despues = lecturas[0], lecturas[-1]
    ra, rd = antes["resultado"], despues["resultado"]
    cols = lecturas if len(lecturas) <= 4 else [antes, *lecturas[-3:-1], despues]
    def rotulo(l):
        return "Antes" if l is antes else ("Después" if l is despues else f"Lectura {l['n']}")
    cab = "<tr><th></th>" + "".join(f"<th>{rotulo(l)}<br><small>lectura {l['n']}</small></th>" for l in cols) + "</tr>"
    filas = ["<tr><td>Fecha</td>" + "".join(f"<td>{e((l['resultado'].get('fecha') or '').replace('T', ' '))}</td>" for l in cols) + "</tr>"]
    for i, nombre in enumerate(NOMBRES_COEF):
        filas.append(f"<tr><td>{nombre} en el equipo</td>" + "".join(
            f"<td>{x((l.get('coeficientes_equipo') or [None] * 4)[i])}</td>" for l in cols) + "</tr>")
    def pasan(r):
        ev = [l for l in r.get("lineas", []) if l["pasa"] is not None]
        return f"{sum(1 for l in ev if l['pasa'])} de {len(ev)}" if ev else "—"
    def maxima(r):
        d = [abs(l["desviacion_nm"]) for l in r.get("lineas", []) if l.get("desviacion_nm") is not None]
        return n(max(d), 4) if d else "—"
    for nombre, f in (("Veredicto", lambda r: VEREDICTOS.get(r["veredicto"], (r["veredicto"],))[0]),
                      ("Error RMS (nm)", lambda r: n(r.get("rms_actual_nm"), 4)),
                      ("Desviación máxima (nm)", maxima),
                      ("Incertidumbre expandida U, k=2 (nm)", lambda r: n((r.get("incertidumbre") or {}).get("incertidumbre_nm"), 4)),
                      ("Líneas dentro de tolerancia", pasan),
                      ("Tolerancia (nm)", lambda r: "± " + n(r.get("tolerancia_nm")))):
        filas.append(f"<tr><td>{nombre}</td>" + "".join(f"<td>{e(f(l['resultado']))}</td>" for l in cols) + "</tr>")
    def ajuste(r, clave):
        cfg = (r.get("adquisicion") or {}).get("config") or {}
        return cfg.get(clave)
    for clave, nombre, fmt in PARAMETROS_EQUIPO:
        if any(ajuste(l["resultado"], clave) is not None for l in cols):
            filas.append(f"<tr><td>{e(nombre)}</td>" + "".join(
                f"<td>{e(fmt(ajuste(l['resultado'], clave))) if ajuste(l['resultado'], clave) is not None else '—'}</td>"
                for l in cols) + "</tr>")
    partes = ["<section><h2>Antes y después del cambio de coeficientes</h2>"]
    distintos = [nombre for clave, nombre, _ in PARAMETROS_EQUIPO if ajuste(ra, clave) != ajuste(rd, clave)]
    if distintos:
        partes.append('<p class="peq mal"><b>Atención:</b> las lecturas de antes y después se hicieron con distinta '
                      + e(", ".join(n.lower() for n in distintos)) + ": la comparación no es directa.</p>")
    if _mismos(antes.get("coeficientes_equipo"), despues.get("coeficientes_equipo")):
        partes.append('<p class="peq mal"><b>Atención:</b> el equipo tiene los mismos coeficientes en la primera y '
                      "en la última lectura: no se registró ningún cambio.</p>")
    elif len(lecturas) > len(cols):
        partes.append(f'<p class="peq">Se hicieron {len(lecturas)} lecturas; se muestran la primera, las dos anteriores '
                      "a la última y la última. Todas están más abajo.</p>")
    partes.append(f'<div class="junto"><table class="datos">{cab}{"".join(filas)}</table></div>')
    # Desviación por línea, antes y después
    despues_por_ref = {round(l["referencia_nm"], 4): l for l in rd.get("lineas", [])}
    filas = []
    for la in ra.get("lineas", []):
        ld = despues_por_ref.get(round(la["referencia_nm"], 4))
        def pasa(l):
            return "—" if not l or l["pasa"] is None else ('<b class="ok">Sí</b>' if l["pasa"] else '<b class="mal">No</b>')
        filas.append(f"<tr><td>{e(la['elemento'])}</td><td>{n(la['referencia_nm'], 4)}</td>"
                     f"<td>{n(la['desviacion_nm'], 4, True)}</td><td>{pasa(la)}</td>"
                     f"<td>{n(ld['desviacion_nm'], 4, True) if ld else '—'}</td><td>{pasa(ld)}</td></tr>")
    if filas:
        partes.append('<h3>Desviación por línea</h3><table class="datos"><tr><th>Elem.</th><th>λ referencia NIST (nm)</th>'
                      "<th>Desviación antes (nm)</th><th>Pasa antes</th><th>Desviación después (nm)</th><th>Pasa después</th></tr>"
                      + "".join(filas) + "</table>")
    partes.append("</section>")
    return "".join(partes)


def _tabla_datos(filas) -> str:
    return '<table class="equipo">' + "".join(f"<tr><th>{e(a)}</th><td>{e(b)}</td></tr>" for a, b in filas) + "</table>"


def _parrafo(texto) -> str:
    return e(texto).replace("\n", "<br>")


def _encabezado_sgc(datos: dict) -> str:
    f = datos.get("formato")
    if not f:  # reportes anteriores al encabezado del SGC
        return ""
    logo = f'<img src="{e(f["logo"])}" alt="Logo">' if f.get("logo") else ""
    return (f'<table class="sgc"><tr><td class="logo">{logo}</td><td class="nombre">Reporte de calibración</td>'
            f'<td class="ctrl">Código: <b>{e(f.get("codigo") or "—")}</b><br>Versión: {e(f.get("version") or "—")}'
            f'<br>Fecha: {e(f.get("fecha") or "—")}</td></tr></table>')


def _bloque_cliente(datos: dict) -> str:
    i = datos.get("informe")
    if not i:
        return ""
    return '<section class="junto"><h2>Cliente</h2>' + _tabla_datos([
        ("Empresa", i.get("cliente") or "—"), ("Sede", i.get("sede") or "—"), ("Ciudad", i.get("ciudad") or "—"),
        ("Informe de servicio", i.get("numero_informe") or "—"),
        ("Certificado", i.get("numero_certificado") or "—")]) + "</section>"


def _alcance(r: dict) -> str:
    """A qué se refiere el dictamen: solo a la longitud de onda, en el tramo con líneas."""
    v = (r.get("incertidumbre") or {}).get("valido_nm")
    if not v or r.get("tolerancia_nm") is None:
        return ""
    return (f'<p class="peq">El dictamen se refiere solo a la longitud de onda, entre {v[0]:.1f} y {v[1]:.1f} nm '
            f'(tramo con líneas), con una tolerancia de ± {n(r["tolerancia_nm"])} nm.</p>')


def _incumplimientos(lecturas: list[dict]) -> list[str]:
    """Lo que las propias lecturas muestran que no se cumplió."""
    salida = []
    for l in lecturas:
        r = l["resultado"]
        evaluadas = [x for x in r.get("lineas", []) if x["pasa"] is not None]
        fuera = [x for x in evaluadas if not x["pasa"]]
        sin_margen = [x for x in evaluadas if x["pasa"] and x.get("conformidad") == "sin_margen"]
        if fuera:
            peor = max(fuera, key=lambda x: abs(x["desviacion_nm"]))
            salida.append(f"Lectura {l['n']}: {len(fuera)} de {len(evaluadas)} líneas superan la tolerancia de "
                          f"± {n(r.get('tolerancia_nm'))} nm; la mayor desviación es {n(peor['desviacion_nm'], 3, True)} nm "
                          f"en {n(peor['referencia_nm'], 2)} nm.")
        if sin_margen and r.get("veredicto") != "calibrado":
            salida.append(f"Lectura {l['n']}: {len(sin_margen)} de {len(evaluadas)} líneas están dentro de la tolerancia, "
                          "pero sin margen para la incertidumbre.")
        if r.get("veredicto") == "no_concluyente":
            salida.append(f"Lectura {l['n']}: la medición no fue concluyente.")
    return salida


def _bloque_desviaciones(datos: dict, lecturas: list[dict]) -> str:
    i = datos.get("informe")
    if not i:
        return ""
    detectado = _incumplimientos(lecturas)
    no_cumplio = "".join(f"<div>{e(t)}</div>" for t in detectado)
    if i.get("incumplimiento"):
        no_cumplio += f"<div>{_parrafo(i['incumplimiento'])}</div>"
    acciones = _parrafo(i.get("acciones")) or ("Sin indicar" if no_cumplio else "—")
    return ('<section class="junto"><h2>Desviaciones</h2><table class="equipo">'
            f"<tr><th>Qué no se cumplió</th><td>{no_cumplio or 'Ninguna desviación registrada'}</td></tr>"
            f"<tr><th>Qué se hizo</th><td>{acciones}</td></tr>"
            f"<tr><th>¿El equipo quedó fuera de uso?</th><td>{e(FUERA_DE_USO.get(i.get('fuera_de_uso') or '', '—'))}</td></tr>"
            "</table></section>")


def _bloque_paquete(datos: dict) -> str:
    """Datos que solo van con «Paquete completo»."""
    p = datos.get("paquete")
    if not p:
        return ""
    firmware = "—"
    if p.get("firmware"):
        firmware = f"{p['firmware']} ({'leído del equipo' if p.get('firmware_leido') else 'indicado por el técnico'})"
    filas = [("Firmware del espectrómetro", firmware), ("Código interno del equipo", p.get("codigo_interno") or "—")]
    for l in p.get("lamparas", []):
        filas.append((f"Lámpara {l['lampara']}", f"Modelo {l.get('modelo') or '—'} · número de serie {l.get('serie') or '—'}"))
    partes = ['<section class="junto"><h2>Información adicional del equipo</h2>', _tabla_datos(filas)]
    if p.get("anexos"):
        partes.append("<h3>Espectros originales (archivos anexos)</h3><p class=\"peq\">Cuentas tal como las entregó el equipo, "
                      "con la lámpara y el oscuro por separado, sin restar ni normalizar. Se entregan junto con este reporte.</p>"
                      '<table class="datos"><tr><th>Archivo</th><th>Lectura</th><th>Fuente</th><th>Correcciones del equipo</th></tr>')
        for a in p["anexos"]:
            correcciones = ", ".join(a.get("correcciones") or []) or "ninguna"
            partes.append(f'<tr><td class="archivo">{e(a["archivo"])}<br><small>SHA-256: {e(a["sha256"])}</small></td>'
                          f'<td>{a["lectura"]}</td><td>{e(a["fuente"])}</td><td>{e(correcciones)}</td></tr>')
        partes.append("</table>")
    return "".join(partes) + "</section>"


def generar_html(datos: dict) -> str:
    eq = datos["equipo"]
    lecturas = _lecturas(datos)
    ini = lecturas[0]["resultado"] if lecturas else datos["resultados"].get("inicial")
    ver = lecturas[-1]["resultado"] if len(lecturas) > 1 else None
    cond = datos.get("condiciones", {})
    resol = (datos.get("resolucion") or {}).get("medida")
    final = ver or ini
    rotulo, frase, clase = VEREDICTOS.get(final["veredicto"], ("—", "", "nc")) if final else ("SIN MEDICIÓN", "", "nc")
    numero = datos.get("numero_reporte") or ""
    dic, frase_dic, clase_dic = dictamen(final["veredicto"] if final else None)
    version = (final or {}).get("version_calcampo") or datos.get("version_calcampo") or "no registrada"
    informe = datos.get("informe") or {}

    coef = ""
    if ini:
        # Recomendados: los de la lectura anterior a la última (los que se debieron ingresar)
        previa = lecturas[-2]["resultado"] if len(lecturas) > 1 else ini
        recomendados = previa.get("coeficientes_recomendados") or ini.get("coeficientes_recomendados")
        en_equipo = lecturas[-1].get("coeficientes_equipo") if len(lecturas) > 1 else None
        fab = (datos.get("coeficientes_fabrica") or {}).get("coeficientes")
        filas = "".join(
            f"<tr><td>{NOMBRES_COEF[i]}</td>"
            + (f"<td>{x(fab[i])}</td>" if fab else "")
            + f"<td>{x(ini['coeficientes_actuales'][i])}</td>"
            f"<td>{x(recomendados[i]) if recomendados else '—'}</td>"
            + (f"<td>{x(en_equipo[i])}</td>" if en_equipo else "")
            + "</tr>"
            for i in range(4)
        )
        coef = ("<h2>Coeficientes de calibración</h2><p class=\"peq\">λ(p) = I + C1·p + C2·p² + C3·p³, con p el píxel desde 0.</p>"
                '<table class="datos"><tr><th>Coeficiente</th>' + ("<th>De fábrica</th>" if fab else "")
                + "<th>Antes (en el equipo)</th><th>Recomendado</th>"
                + ("<th>Después (en el equipo)</th>" if en_equipo else "") + f"</tr>{filas}</table>")
        if fab:
            f = datos["coeficientes_fabrica"]
            coef += (f'<p class="peq">De fábrica: primeros coeficientes registrados para este equipo '
                     f'({e(f.get("origen") or "")}, {e((f.get("fecha") or "")[:10])}).</p>')
        if previa.get("r2") is not None:
            coef += (f'<p class="peq">Ajuste con los coeficientes recomendados: R² = {previa["r2"]:.8f}; '
                     f'error estándar = {n(previa.get("error_estandar_nm"), 4)} nm; '
                     f'RMS = {n(previa.get("rms_nuevo_nm"), 4)} nm.</p>')
        if ver and ver.get("coeficientes_recomendados") and ver.get("veredicto") != "calibrado":
            coef += ("<p class=\"peq\">Según la última lectura, todavía se recomienda corregir: "
                     + ", ".join(f"{NOMBRES_COEF[i].split(' (')[0]} = {x(c)}" for i, c in enumerate(ver["coeficientes_recomendados"]))
                     + ".</p>")

    resol_txt = (f"{n(resol['fwhm_nm'], 2)} nm (FWHM mediana de {resol['lineas']} líneas; "
                 f"{n(resol['fwhm_min_nm'], 2)} a {n(resol['fwhm_max_nm'], 2)} nm según la zona)"
                 if resol else "No medida")
    lampara = datos.get("lampara") or LAMPARA_POR_DEFECTO
    nombre_lampara = NOMBRES_LAMPARAS.get(lampara, lampara)
    filas_eq = [
        ("Número de serie", eq.get("numero_serie")), ("Modelo", eq.get("modelo")),
        ("Lámpara de calibración", nombre_lampara),
        ("Rango", f'{n(eq["rango_nm"][0], 1)} – {n(eq["rango_nm"][1], 1)} nm · {eq.get("n_pixeles")} píxeles'),
        ("Resolución", resol_txt),
        ("Dispersión", f'{n((datos.get("resolucion") or {}).get("dispersion_nm_px"), 3)} nm/píxel'),
        ("Fibra", cond.get("fibra") or "—"), ("Ranura", cond.get("ranura") or "—"),
        ("Horas de la lámpara", n(cond.get("horas_lampara"), 0) if cond.get("horas_lampara") is not None else "—"),
        ("Temperatura ambiente", f'{n(cond.get("temperatura_ambiente_c"), 1)} °C' if cond.get("temperatura_ambiente_c") is not None else "—"),
    ]

    return f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reporte de calibración {e(eq.get("numero_serie"))} {e(numero)}</title>
<style>
  @page {{ size: A4; margin: 14mm; }}
  body {{ font: 11pt/1.4 system-ui, "Segoe UI", Roboto, Arial, sans-serif; color: #1b2530; margin: 0 auto; max-width: 820px; padding: 16px; }}
  h1 {{ font-size: 17pt; margin: 0; }} h2 {{ font-size: 12.5pt; margin: 18px 0 6px; border-bottom: 1.5px solid #0f3d5c; padding-bottom: 3px; color: #0f3d5c; }}
  h3 {{ font-size: 11pt; margin: 10px 0 4px; }}
  .sgc {{ margin-bottom: 14px; table-layout: fixed; }} .sgc td {{ border: 1px solid #0f3d5c; padding: 6px 10px; vertical-align: middle; }}
  .sgc .logo {{ width: 26%; text-align: center; }} .sgc .logo img {{ max-width: 100%; max-height: 60px; }}
  .sgc .nombre {{ text-align: center; font-weight: 600; font-size: 12pt; }} .sgc .ctrl {{ width: 28%; font-size: 9.5pt; }}
  .dictamen {{ font-size: 18pt; font-weight: 700; padding: 10px 12px; }} .dictamen small {{ display: block; font-size: 10pt; font-weight: 400; }}
  .archivo {{ word-break: break-all; }} .archivo small {{ color: #555; font-size: 7.5pt; }}
  .cab {{ display: flex; justify-content: space-between; align-items: flex-end; gap: 12px; border-bottom: 3px solid #0f3d5c; padding-bottom: 8px; }}
  .cab .der {{ text-align: right; font-size: 9.5pt; color: #444; }}
  table {{ border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }}
  .datos th, .datos td {{ border: 1px solid #cfd6dc; padding: 3px 6px; font-size: 9.5pt; text-align: right; }}
  .datos th {{ background: #eef2f5; font-weight: 600; }} .datos td:first-child, .datos th:first-child {{ text-align: left; }}
  .equipo th {{ text-align: left; width: 34%; color: #555; font-weight: 500; padding: 2px 6px; }} .equipo td {{ padding: 2px 6px; }} .equipo th, .equipo td {{ vertical-align: top; }}
  .resumen td {{ border: 1px solid #cfd6dc; padding: 5px 8px; font-weight: 600; }} .resumen small {{ display: block; font-weight: 400; color: #555; font-size: 8.5pt; }}
  .veredicto {{ padding: 8px 10px; border-radius: 6px; margin: 6px 0; }}
  .veredicto.ok {{ background: #e4f4ea; color: #1d7a46; }} .veredicto.mal {{ background: #fff3d6; color: #8a5a00; }} .veredicto.nc {{ background: #fbe9e7; color: #b3261e; }}
  .grande {{ font-size: 13pt; }} .ok {{ color: #1d7a46; }} .mal {{ color: #b3261e; }}
  .declaracion {{ border: 2px solid #0f3d5c; border-radius: 6px; padding: 8px 10px; margin: 6px 0; }} .declaracion b {{ font-size: 12pt; }} tr.usada td {{ font-weight: 700; background: #e3eef6; }}
  .peq {{ font-size: 9.5pt; color: #444; }}
  .graf {{ width: 100%; height: auto; border: 1px solid #cfd6dc; margin: 6px 0; }}
  .firmas {{ display: flex; gap: 30px; margin-top: 36px; }} .firmas div {{ flex: 1; border-top: 1px solid #555; padding-top: 4px; font-size: 9.5pt; }}
  .barra {{ position: sticky; top: 0; background: #fff; padding: 8px 0; display: flex; gap: 8px; }}
  .barra button {{ font: inherit; padding: 10px 14px; border: 0; border-radius: 8px; background: #0f3d5c; color: #fff; }}
  .junto {{ break-inside: avoid; }} h2, h3 {{ break-after: avoid; }} tr, .graf, .resumen {{ break-inside: avoid; }}
  @media print {{ .barra {{ display: none; }} body {{ padding: 0; }} }}
table.fundamentos{{border-collapse:collapse;width:100%;font-size:9.5px}} .fundamentos td,.fundamentos th{{border:1px solid #ccd;padding:3px;vertical-align:top}} .fundamentos .fuente{{color:#556;margin-top:2px}} .fundamentos a{{color:inherit}}
</style></head><body>
<div class="barra"><button onclick="window.print()">Imprimir o guardar PDF</button></div>
{_encabezado_sgc(datos)}
<div class="cab">
  <div><h1>Reporte de verificación de calibración en longitud de onda</h1>
  <div class="peq">Espectrómetro con lámpara de calibración {e(lampara)} · Calcampo</div></div>
  <div class="der">Reporte {e(numero)}<br>{e(datos.get("fecha_reporte", "").replace("T", " "))}</div>
</div>

{'<div class="veredicto nc"><b>EQUIPO SIMULADO</b> · Reporte de práctica, sin valor de calibración.</div>' if datos.get("simulado") else ""}
{_bloque_cliente(datos)}
<section class="junto"><h2>Resultado</h2>
<div class="veredicto {clase_dic} dictamen">{dic}<small>{e(frase_dic)}</small></div>
<div class="veredicto {clase} grande"><b>{rotulo}</b> · {e(frase)}</div>
<p class="peq">{"Resultado de la última lectura, después del cambio de coeficientes." if ver else "Resultado de la medición inicial (todavía sin cambio de coeficientes)."}</p>
{_alcance(final or {})}
{_tabla_datos([("Próxima calibración recomendada", informe.get("proxima_calibracion") or "Sin indicar")]) if informe else ""}</section>
{_bloque_desviaciones(datos, lecturas)}

<section class="junto"><h2>Equipo y condiciones</h2>{_tabla_datos(filas_eq)}</section>
{_bloque_paquete(datos)}

<section class="junto"><h2>Método</h2><p class="peq">
{"Se midieron varias fuentes de luz (" + e(nombre_lampara) + "), cada una con su propio oscuro; los picos de cada fuente se compararon solo con las líneas de su lámpara y todas las líneas entraron en un único ajuste. Mediciones" if "+" in lampara else "Se midió una lámpara " + e(nombre_lampara)} en cuentas del detector, con resta de oscuro tomado con los mismos parámetros. En modo automático el tiempo de integración y los promedios se ajustan
para cada grupo de picos (cerca del nivel objetivo, sin saturar); los valores usados en cada medición, y las correcciones del equipo que estaban activas, están en «Parámetros de adquisición».
El centro de cada pico se obtuvo con un ajuste gaussiano subpíxel y se comparó con la longitud de onda en aire de la base NIST Atomic Spectra Database
(solo líneas de los elementos de esa lámpara; prioridad a las prominentes que lista Ocean). La tolerancia es {n(datos.get("factor_tolerancia"), 2)} × la resolución medida (FWHM).
Los coeficientes recomendados corrigen el polinomio de orden 3 del equipo con un ajuste ponderado sobre los coeficientes vigentes.
El modelo es el de la guía {GUIA_OCEAN} de Ocean; el ajuste no es igual, porque la guía calcula el polinomio completo con una regresión sin pesos.
El orden de la corrección depende del número de líneas y de la fracción del detector que cubren (menos de 50 %: lineal; 50–70 %: cuadrática; 70 % o más: cúbica),
para no desviar la longitud de onda fuera del tramo con líneas. Solo el tramo calibrado (entre la primera y la última línea usada) está comprobado.
La incertidumbre sigue la GUM (JCGM 100:2008): valor de la línea en NIST ASD (tipo B), repetibilidad del centro del pico en lecturas repetidas (tipo A, desviación estándar / √N),
polinomio e interpolación entre líneas por validación dejando una fuera (tipo A) y muestreo del detector (0,05 píxel, rectangular, tipo B; valor de Calcampo); U = 2·u (≈ 95 %). No incluye la temperatura ni la deriva posterior a la medición.
El error del instrumento es la máxima |desviación| en las líneas usadas y solo es válido en el tramo con líneas. Regla de decisión tomada de ILAC G8. El origen de cada valor y regla está en el anexo «Fundamentos técnicos».</p>
<p class="peq">Los documentos citados indican de dónde sale el método de cálculo; este reporte no declara el cumplimiento de ninguna norma.</p>
{_tabla_datos([("Versión de Calcampo", version), ("Guía de calibración citada", GUIA_OCEAN + ", Ocean Optics")])}</section>

{_nota_seleccion(datos, lecturas)}
{_antes_y_despues(lecturas)}
{f'<section class="junto">{coef}</section>' if coef else ""}
{"".join(f"<section>{_bloque_resultado(_titulo_lectura(l, lecturas), l['resultado'], l.get('espectro'), l is lecturas[0])}</section>" for l in lecturas)}
{f'<section><h2>Observaciones del responsable</h2><p>{e(cond.get("observaciones"))}</p></section>' if cond.get("observaciones") else ""}

<section><h2>Anexo: fundamentos técnicos</h2><p class="peq">De dónde sale cada cálculo, valor y regla. «Criterio propio» es una decisión de ingeniería de Calcampo, declarada con su justificación.</p>{tabla_fundamentos()}</section>

<div class="junto"><div class="firmas"><div>Realizado por: {e(cond.get("responsable") or "")}</div><div>Revisado por:</div><div>Fecha:</div></div>
<p class="peq" style="margin-top:18px">Generado por Calcampo {e(version)}. Los residuos del ajuste no garantizan la exactitud a largo plazo: recalibre después de cambiar la ranura y, en equipos sin ranura, al cambiar o desatornillar la fibra.</p></div>
</body></html>"""


def guardar(datos: dict, carpeta: Path, anexos: dict[str, bytes] | None = None) -> Path:
    """Guarda el reporte (HTML), sus datos (JSON) y los archivos anexos en carpeta/<serie>/; devuelve la ruta del HTML."""
    serie = "".join(c for c in datos["equipo"]["numero_serie"] if c.isalnum() or c in "-_") or "equipo"
    destino = Path(carpeta) / serie
    destino.mkdir(parents=True, exist_ok=True)
    base = datos["numero_reporte"]
    for nombre, contenido in (anexos or {}).items():
        (destino / nombre).write_bytes(contenido)
    (destino / f"{base}.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    ruta = destino / f"{base}.html"
    ruta.write_text(generar_html(datos), encoding="utf-8")
    return ruta


def historial(carpeta: Path, serie: str | None = None) -> list[dict]:
    """Resumen de los reportes guardados (más reciente primero)."""
    salida = []
    for archivo in Path(carpeta).glob("*/*.json"):
        try:
            d = json.loads(archivo.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if serie and d["equipo"]["numero_serie"] != serie:
            continue
        final = ((d.get("lecturas") or [{}])[-1].get("resultado")
                 or d["resultados"].get("verificacion") or d["resultados"].get("inicial") or {})
        resol = (d.get("resolucion") or {}).get("medida") or {}
        salida.append({
            "numero_reporte": d["numero_reporte"], "fecha": d.get("fecha_reporte"),
            "numero_serie": d["equipo"]["numero_serie"], "veredicto": final.get("veredicto"),
            "resolucion_nm": resol.get("fwhm_nm"), "rms_nm": final.get("rms_actual_nm"),
            "verificado": len(d.get("lecturas") or []) > 1 or "verificacion" in d["resultados"],
            "lampara": d.get("lampara") or LAMPARA_POR_DEFECTO,
        })
    return sorted(salida, key=lambda h: h["fecha"] or "", reverse=True)


def numero_nuevo(serie: str) -> str:
    return f"{serie}-{datetime.now():%Y%m%d-%H%M%S}"
