"""Fundamentos técnicos de Calcampo: de dónde sale cada cálculo, valor y regla.

Cada entrada dice qué hace la app, dónde está en el código y en qué se basa.
El tipo de respaldo es uno de:

- ``norma``: documento normativo o guía metrológica (GUM, ILAC).
- ``fabricante``: documentación de Ocean Optics / Ocean Insight.
- ``referencia``: datos de referencia (NIST).
- ``literatura``: publicaciones técnicas o científicas.
- ``matematica``: resultado matemático o estadístico exacto.
- ``criterio``: criterio de ingeniería de Calcampo. No viene de una norma ni
  del fabricante; se declara como tal, con su justificación, y en general el
  usuario lo puede cambiar.

Con ``python -m calcampo.fundamentos`` se genera ``docs/fundamentos-tecnicos.md``
(una prueba comprueba que el documento esté al día). La misma tabla se muestra
en la app (/fundamentos) y como anexo del reporte.
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape

TIPOS = {
    "norma": "Norma / guía metrológica",
    "fabricante": "Fabricante (Ocean)",
    "referencia": "Datos de referencia (NIST)",
    "literatura": "Literatura técnica",
    "matematica": "Matemática / estadística",
    "criterio": "Criterio propio de Calcampo",
}

# Revisión de la guía que se cita en el reporte
GUIA_OCEAN = "MNL-1015 Rev A (feb. 2026)"

FUENTES = {
    "MNL1015": (f"Ocean Optics, Wavelength Calibration Quick Start Guide {GUIA_OCEAN}.",
                "https://www.oceanoptics.com/wp-content/uploads/2026/02/"
                "MNL-1015-Wavelength-Calibration-QSG-Rev-A_OceanOptics_Feb2026.pdf"),
    "OCEAN_MANUALES": ("Ocean Optics, manuales de usuario S2000 / USB2000, capítulo «Calibrating the wavelength» "
                       "(ejemplo de regresión con R² = 0,99999966).",
                       "https://www.manualsdir.com/manuals/292544/ocean-optics-usb2000.html?page=38"),
    "HG1": ("Ocean Optics, manual y ficha de la lámpara HG-1 (estabilización de amplitud ≈ 1 min; "
            "líneas útiles 253–922 nm; recalibrar al desatornillar la fibra en equipos sin ranura).",
            "https://pe2bz.philpem.me.uk/Misc/-%20Video/-%20Prod-900-OceanOptics-SpectrumAnalyzer-CCD/"
            "v-006-OceanOpticsSpectrumAnal/Manuals/Lighting/hg1.pdf"),
    "OCEAN_ADQ": ("Ocean Insight, «FAQ of the Month: Setting Data Acquisition Parameters» (señal entre 80 % y 90 % "
                  "de la escala, sin saturar ningún píxel).",
                  "https://oceanoptics.com/blog/faq-of-the-month-setting-data-acquisition-parameters/"),
    "OCEAN_RESOL": ("Ocean Optics, «Optical resolution» (resolución en píxeles según la ranura: ≈ 3,0 píxeles "
                    "con la ranura de 5 µm, la más fina).",
                    "https://pe2bz.philpem.me.uk/Misc/-%20Video/-%20Prod-900-OceanOptics-SpectrumAnalyzer-CCD/"
                    "v-006-OceanOpticsSpectrumAnal/opticalresolution.asp"),
    "NEWPORT6035": ("Newport, lámpara espectral Hg(Ar) 6035: el mercurio domina la descarga tras ≈ 2 min; "
                    "estabilización completa ≈ 30 min.", "https://www.newport.com/p/6035"),
    "NIST_ASD": ("Kramida, Ralchenko, Reader y NIST ASD Team, NIST Atomic Spectra Database "
                 "(longitudes de onda en aire de Hg I, Ar I y Xe I, con su incertidumbre).",
                 "https://physics.nist.gov/asd"),
    "SANSONETTI96": ("Sansonetti, Salit y Reader (1996), «Wavelengths of spectral lines in mercury pencil lamps», "
                     "Applied Optics 35 (incertidumbre ≈ 0,0001 nm entre 253 y 579 nm).",
                     "https://www.nist.gov/publications/wavelengths-spectral-lines-mercury-pencil-lamps"),
    "GUM": ("JCGM 100:2008, Evaluación de datos de medición — Guía para la expresión de la incertidumbre de medida "
            "(GUM).", "https://www.bipm.org/en/committees/jc/jcgm/publications"),
    "ILAC_G8": ("ILAC-G8:09/2019, Guidelines on Decision Rules and Statements of Conformity (y JCGM 106:2012).",
                "https://ilac.org/publications-and-resources/ilac-guidance-series/"),
    "ROBERTSON17": ("Robertson (2017), «Detector sampling of optical/IR spectra: how many pixels per FWHM?», "
                    "PASA 34 (2 píxeles por FWHM no es el límite de Nyquist; recomienda 3 o más).",
                    "https://arxiv.org/abs/1707.06455"),
    "ROUSSEEUW93": ("Rousseeuw y Croux (1993), «Alternatives to the median absolute deviation», JASA 88 "
                    "(MAD × 1,4826 estima σ de una normal).", "https://doi.org/10.1080/01621459.1993.10476408"),
    "STONE74": ("Stone (1974), «Cross-validatory choice and assessment of statistical predictions», "
                "JRSS B 36 (validación cruzada dejando uno fuera).", "https://doi.org/10.1111/j.2517-6161.1974.tb00994.x"),
    "SIMULACION": ("Simulación de Calcampo (13-dic-2026): equipo tipo SR2 (178–1062 nm) calibrado solo con Ar "
                   "(39 % del detector cubierto): corrección cúbica → 2,8 nm de error en 178 nm; lineal → 0,07 nm. "
                   "Pruebas tests/test_rango.py y tests/test_incertidumbre.py.", None),
    "USUARIO": ("Requisito del usuario de Calcampo (Insolab): la tolerancia no es fija; se calcula de la "
                "resolución del equipo.", None),
}


@dataclass(frozen=True)
class Fundamento:
    tema: str
    valor: str
    donde: str
    tipo: str
    respaldo: str
    fuentes: tuple[str, ...] = ()


FUNDAMENTOS: tuple[Fundamento, ...] = (
    # --- Modelo y líneas de referencia ---
    Fundamento("Modelo píxel → longitud de onda", "λ = I + C1·p + C2·p² + C3·p³, p desde 0", "calibracion.py",
               "fabricante", "Es el polinomio que guarda cada equipo Ocean y el que pide la guía de calibración.",
               ("MNL1015",)),
    Fundamento("Longitudes de onda de referencia", "Hg I, Ar I y Xe I en aire, 200–1100 nm, con su incertidumbre",
               "datos/lineas_nist.csv, lineas.py", "referencia",
               "Valores de NIST ASD (en aire, como trabaja el equipo). Las de Hg provienen de mediciones con "
               "incertidumbre ≈ 0,0001 nm.", ("NIST_ASD", "SANSONETTI96")),
    Fundamento("Líneas prominentes", "Lista de Ocean para Hg-Ar y Xe (solo Xe I)", "lineas.py",
               "fabricante", "El emparejamiento empieza por las líneas que Ocean indica como más prominentes.",
               ("MNL1015", "HG1")),
    Fundamento("Dobletes excluidos", "Hg 313,155 + 313,184 nm; Xe 764,20 + 764,39 nm", "lineas.py",
               "referencia", "Según NIST, son dos líneas separadas menos que la resolución de un equipo "
               "compacto: su centro no corresponde a ninguna de las dos.", ("NIST_ASD",)),
    Fundamento("Incertidumbre de la línea si NIST no la da", "0,001 nm", "calibracion.py (U_REF_POR_DEFECTO)",
               "criterio", "Valor conservador: diez veces la incertidumbre típica de NIST para Hg. Su efecto en "
               "la U final es despreciable frente al muestreo del detector.", ("SANSONETTI96",)),

    # --- Detección de picos ---
    Fundamento("Ruido del espectro", "σ = 1,4826 · MAD(diferencias entre píxeles) / √2; mínimo 0,5 cuentas",
               "picos.py (estimar_ruido)", "matematica",
               "1,4826 · MAD estima σ de una normal sin que lo afecten las líneas; la diferencia de dos píxeles "
               "independientes tiene σ·√2. El mínimo de 0,5 cuentas es criterio propio (cuantización del ADC).",
               ("ROUSSEEUW93",)),
    Fundamento("Píxeles calientes", "exceso > 10 σ y vecinos < 25 % del exceso", "picos.py", "criterio",
               "Una línea real ocupa varios píxeles (la resolución es de ≈ 3 o más); un pico de un solo píxel "
               "no puede ser una línea.", ("OCEAN_RESOL",)),
    Fundamento("Detección de picos", "SNR mínima 10 (20–50 en los diagnósticos)", "picos.py, medicion.py, "
               "diagnostico.py", "criterio",
               "Umbrales de detección holgados para no confundir ruido con líneas; los diagnósticos usan "
               "umbrales mayores porque solo deben actuar ante evidencia clara.", ()),
    Fundamento("Centro del pico", "Ajuste gaussiano por mínimos cuadrados; incertidumbre de la matriz de "
               "covarianza", "picos.py", "matematica",
               "Estimación estándar del centro con su incertidumbre estadística (1 σ).", ("GUM",)),
    Fundamento("Ancho a media altura", "FWHM = 2·√(2·ln 2)·σ ≈ 2,3548·σ", "picos.py", "matematica",
               "Relación exacta para una gaussiana.", ()),
    Fundamento("Centro si el ajuste falla", "centroide de la mitad superior; incertidumbre 0,5 píxel", "picos.py",
               "criterio", "Alternativa robusta con una incertidumbre deliberadamente grande para que pese poco.", ()),
    Fundamento("Picos saturados", "ajuste a los flancos; incertidumbre × 3 (mín. 0,1 px); se descarta si > 0,5 px",
               "picos.py", "criterio", "Un pico saturado pierde la cima; los flancos dan su centro con menos "
               "precisión, y por eso pesa menos o se descarta.", ()),

    # --- Adquisición ---
    Fundamento("Umbral de saturación", "98 % de la escala del equipo", "medicion.py", "criterio",
               "Ocean pide que ningún píxel sature; el 2 % deja margen al tope del conversor.", ("OCEAN_ADQ",)),
    Fundamento("Nivel de la cima del pico", "cada pico entre 80 % y 90 % (objetivo 85 %); editable", "medicion.py",
               "fabricante", "Ocean recomienda llevar la señal al 80–90 % de la escala sin saturar. Un pico fuera "
               "de ese rango se mide de nuevo con el tiempo corregido a partir de su propia lectura. Excepciones: "
               "falta de señal con el tiempo máximo, o saturación con el tiempo mínimo.", ("OCEAN_ADQ",)),
    Fundamento("Promedios", "N = (SNR objetivo / SNR de una lectura)²; SNR objetivo 300", "medicion.py",
               "matematica", "El ruido no correlacionado del promedio de N lecturas baja como 1/√N. El objetivo "
               "300 es criterio propio.", ("GUM",)),
    Fundamento("Oscuro", "medido con el mismo tiempo y promedios que cada grupo", "medicion.py", "fabricante",
               "Práctica de Ocean: el espectro de oscuro se resta con los mismos parámetros de adquisición.",
               ("OCEAN_ADQ",)),
    Fundamento("Agrupación y exploración", "grupos con tiempos dentro de × 1,1 (tiempo en su media geométrica); "
               "exploración larga × 30; hasta 8 correcciones por pico; si satura, tiempo × 0,8 y luego × 0,5",
               "medicion.py", "criterio",
               "Con × 1,1 y la media geométrica, todos los picos del grupo quedan en ≈ 81–89 % (85 % · 1,1^±½). "
               "Si un pico satura no se sabe cuánto sobra: primero un paso pequeño, luego uno grande.", ()),

    # --- Lámpara ---
    Fundamento("Espera antes de medir", "unos 5 minutos", "sesion.py, diagnostico.py", "criterio",
               "Ocean indica ≈ 1 min de estabilización para la HG-1; en otras lámparas Hg(Ar) el mercurio tarda "
               "≈ 2 min en dominar la descarga. 5 min cubre ambos casos.", ("HG1", "NEWPORT6035")),
    Fundamento("Lámpara calentando / inestable", "cambio de intensidad > 5 % en segundos; > 25 % durante la "
               "medición", "diagnostico.py", "criterio",
               "Un cambio así indica que la lámpara no está estable (Ocean da ≈ 1 min para la HG-1).", ("HG1",)),
    Fundamento("Cuándo recalibrar", "al cambiar la ranura; sin ranura, al cambiar o desatornillar la fibra",
               "reporte.py, informe.py", "fabricante", "Indicación de Ocean.", ("MNL1015", "HG1")),

    # --- Resolución y tolerancia ---
    Fundamento("Resolución medida", "FWHM mediano de las líneas aisladas, en nm", "sesion.py, calibracion.py",
               "fabricante", "Ocean expresa la resolución óptica como FWHM de una línea.", ("OCEAN_RESOL",)),
    Fundamento("Resolución antes de medir", "3 píxeles × dispersión (nm/píxel)", "sesion.py (_resolucion)",
               "fabricante", "Mínimo de Ocean (≈ 3,0 píxeles con la ranura de 5 µm). Solo se usa hasta medir la "
               "resolución real.", ("OCEAN_RESOL", "ROBERTSON17")),
    Fundamento("Tolerancia", "0,5 × resolución medida (FWHM); factor editable", "calibracion.py", "criterio",
               "Ocean no publica una tolerancia de longitud de onda para el usuario. El usuario pidió que la "
               "tolerancia salga de la resolución; el factor 0,5 (media resolución) es criterio propio.",
               ("USUARIO",)),

    # --- Emparejamiento ---
    Fundamento("Líneas mezcladas", "vecina a menos de 1,5 FWHM (2,5 FWHM si es ≥ 3 veces más intensa); vecinas "
               "dentro de 5 nm con ≥ 10 % de la intensidad", "calibracion.py, lineas.py", "criterio",
               "Dos gaussianas iguales separadas menos de 2σ ≈ 0,85 FWHM forman un solo pico (resultado exacto); "
               "más allá todavía desplazan el centro, de ahí el margen.", ()),
    Fundamento("Varias fuentes de luz", "cada fuente con su oscuro; sus picos se emparejan solo con las líneas "
               "de su lámpara; un único ajuste con todas; una línea repetida se toma de la medición más precisa",
               "calibracion.py (analizar), medicion.py (analizar_fuentes)", "criterio",
               "Amplía el tramo con líneas (menos extrapolación). Separar el emparejamiento por lámpara evita "
               "asignar un pico a una línea de un gas que esa fuente no emite.", ()),
    Fundamento("Radio de búsqueda", "máx(1 nm, 3 FWHM); radio fino máx(2 FWHM, 0,3 nm)", "calibracion.py",
               "criterio", "Primero se buscan líneas sin ambigüedad en un radio amplio; con la corrección "
               "aplicada se repite con un radio estrecho.", ()),

    # --- Ajuste ---
    Fundamento("Orden del polinomio", "hasta 3, como Ocean", "calibracion.py", "fabricante",
               "Ocean ajusta un polinomio de orden 3.", ("MNL1015",)),
    Fundamento("Orden según la cobertura", "< 50 % del detector: lineal; 50–70 %: cuadrática; ≥ 70 %: cúbica",
               "calibracion.py (ORDEN_POR_COBERTURA)", "criterio",
               "Un polinomio de orden alto ajustado en un tramo corto se desvía fuera de él. Umbrales elegidos "
               "con simulación.", ("SIMULACION",)),
    Fundamento("Calidad del ajuste (R²)", "aviso si R² < 0,9999 con 4 o más líneas", "diagnostico.py", "criterio",
               "Ocean solo pide que R² sea «muy cercano a 1» (su ejemplo: 0,99999966); el umbral 0,9999 es "
               "criterio propio.", ("MNL1015", "OCEAN_MANUALES")),
    Fundamento("Desviación grande", "aviso si la mediana de |desviación| > 3 nm", "diagnostico.py", "criterio",
               "Una desviación así suele indicar coeficientes de otro equipo o una lámpara equivocada.", ()),
    Fundamento("Fuente equivocada", "menos del 50 % de los picos intensos coincide con la lámpara elegida; "
               "otra lámpara explica ≥ 70 %", "diagnostico.py", "criterio",
               "Reglas para detectar una lámpara distinta de la indicada.", ()),

    # --- Incertidumbre y conformidad ---
    Fundamento("Repetibilidad", "u = s / √N con N lecturas repetidas (5 por defecto)", "calibracion.py, "
               "medicion.py", "norma", "Evaluación tipo A de la media de N observaciones (GUM 4.2.3).", ("GUM",)),
    Fundamento("Muestreo del detector", "semiancho 0,05 píxel, distribución rectangular: u = a / √3",
               "calibracion.py (FRACCION_MUESTREO)", "criterio",
               "La forma u = a/√3 es la de la GUM (4.3.7). El semiancho 0,05 píxel es criterio propio y "
               "conservador para equipos compactos.", ("GUM",)),
    Fundamento("Polinomio e interpolación", "validación cruzada dejando una línea fuera (solo líneas interiores)",
               "calibracion.py (_error_modelo)", "literatura",
               "Error de predicción en las longitudes de onda entre líneas (evaluación tipo A).", ("STONE74", "GUM")),
    Fundamento("Incertidumbre combinada y expandida", "u_c = √(Σ u²); U = 2 · u_c (≈ 95 %)", "calibracion.py",
               "norma", "Ley de propagación para componentes no correlacionadas (GUM 5.1.2) y factor de "
               "cobertura k = 2 (GUM 6.2–6.3). Comprobado por simulación: U cubre la desviación real en ≥ 90 % "
               "de los casos.", ("GUM", "SIMULACION")),
    Fundamento("Incertidumbre del instrumento", "U = 2 · √(máx u_línea² + u_polinomio²), solo en el tramo con "
               "líneas", "calibracion.py", "criterio",
               "Envolvente conservadora construida con los componentes GUM anteriores.", ("GUM",)),
    Fundamento("Regla de decisión", "banda de guarda w = U (por defecto) o aceptación simple w = 0; elegible",
               "calibracion.py (REGLAS_DECISION)", "norma",
               "Reglas de decisión de ILAC-G8. «Sin margen»: la desviación cumple pero U no cabe en la tolerancia.",
               ("ILAC_G8",)),
    Fundamento("Dictamen del reporte", "CALIBRADO: APTO; SIN MARGEN y FUERA DE TOLERANCIA: NO APTO; "
               "NO CONCLUYENTE: sin dictamen, se repite la medición", "ficha.py (DICTAMENES)", "criterio",
               "Definido por Insolab (23-dic-2026). Resume el veredicto en longitud de onda. Solo es APTO cuando la regla de decisión asegura que se "
               "cumple la tolerancia; una medición que no concluye no permite dictaminar.", ()),
)


def _fuentes_html(claves) -> str:
    partes = []
    for c in claves:
        texto, url = FUENTES[c]
        partes.append(f'<a href="{escape(url)}" target="_blank">{escape(texto)}</a>' if url else escape(texto))
    return "<br>".join(partes)


def tabla_html() -> str:
    filas = "".join(
        f"<tr><td>{escape(f.tema)}</td><td>{escape(f.valor)}</td><td>{escape(TIPOS[f.tipo])}</td>"
        f"<td>{escape(f.respaldo)}<div class=\"fuente\">{_fuentes_html(f.fuentes)}</div></td>"
        f"<td><code>{escape(f.donde)}</code></td></tr>"
        for f in FUNDAMENTOS
    )
    return ("<table class=\"fundamentos\"><thead><tr><th>Tema</th><th>Valor o cálculo</th><th>Respaldo</th>"
            f"<th>Justificación y fuente</th><th>Código</th></tr></thead><tbody>{filas}</tbody></table>")


def pagina_html() -> str:
    return f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Calcampo · Fundamentos técnicos</title>
<style>
body{{font-family:system-ui,sans-serif;margin:16px;color:#1d2430;font-size:14px}}
table.fundamentos{{border-collapse:collapse;width:100%}}
.fundamentos th,.fundamentos td{{border:1px solid #d5dbe3;padding:6px;vertical-align:top;text-align:left}}
.fundamentos th{{background:#eef2f6}} .fuente{{color:#566;font-size:12px;margin-top:4px}}
code{{font-size:12px}}
</style></head><body>
<h1>Fundamentos técnicos de Calcampo</h1>
<p>De dónde sale cada cálculo, valor y regla de la app. «Criterio propio» indica una decisión de ingeniería de
Calcampo que no proviene de una norma ni del fabricante; se declara con su justificación.</p>
{tabla_html()}
</body></html>"""


def markdown() -> str:
    lineas = [
        "# Fundamentos técnicos de Calcampo",
        "",
        "De dónde sale cada cálculo, valor y regla de la app. «Criterio propio» indica una decisión de "
        "ingeniería de Calcampo que no proviene de una norma ni del fabricante; se declara con su justificación.",
        "",
        "Este documento se genera con `python -m calcampo.fundamentos` a partir de `calcampo/fundamentos.py`; "
        "la misma tabla aparece en la app (/fundamentos) y como anexo del reporte.",
        "",
        "| Tema | Valor o cálculo | Respaldo | Justificación | Fuentes | Código |",
        "|---|---|---|---|---|---|",
    ]
    for f in FUNDAMENTOS:
        fuentes = "; ".join(f"[{c}](#fuentes)" for c in f.fuentes) or "—"
        celdas = [f.tema, f.valor, TIPOS[f.tipo], f.respaldo, fuentes, f"`{f.donde}`"]
        lineas.append("| " + " | ".join(c.replace("|", "\\|") for c in celdas) + " |")
    lineas += ["", "## Fuentes", ""]
    for clave, (texto, url) in FUENTES.items():
        lineas.append(f"- **{clave}**: {texto}" + (f" <{url}>" if url else ""))
    return "\n".join(lineas) + "\n"


if __name__ == "__main__":
    print(markdown(), end="")
