"""Fundamentos técnicos de Calcampo: de dónde sale cada cálculo, valor y regla.

Cada entrada dice qué hace la app, dónde está en el código, en qué se basa y si
Insolab ya lo confirmó. El tipo de respaldo es uno de:

- ``norma``: documento normativo o guía metrológica (GUM, ILAC).
- ``fabricante``: documentación de Ocean Optics / Ocean Insight.
- ``referencia``: datos de referencia (NIST).
- ``literatura``: publicaciones técnicas o científicas.
- ``matematica``: resultado matemático o estadístico exacto.
- ``criterio``: criterio de ingeniería de Calcampo. No viene de una norma ni
  del fabricante; se declara como tal, con su justificación.

Un valor que no sale directamente de una fuente es un supuesto: lleva un código
(``S-01``…) y las opciones entre las que Insolab elige. Al confirmarlo o
cambiarlo se llena ``confirmado`` y se quita ``supuesto``; los códigos no se
reutilizan. Los supuestos pasan solos a ``docs/pendientes.md``.

``python -m calcampo.fundamentos`` genera ``docs/fundamentos-tecnicos.md``. La
bibliografía y la lista de pendientes las genera
``herramientas/generar_documentos.py``. La tabla se muestra en la app
(/fundamentos) y, sin el estado de confirmación, como anexo del reporte.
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


@dataclass(frozen=True)
class Fuente:
    titulo: str
    autor: str
    anio: str
    url: str | None
    dato: str  # qué dice la fuente que usa Calcampo
    consulta: str  # cómo se comprobó

    @property
    def cita(self) -> str:
        return f"{self.autor} ({self.anio}), {self.titulo}: {self.dato}"


_COMPLETO = "Texto leído al hacer la investigación (dic. 2026)."
_LEIDO = "Texto completo leído el 24-dic-2026."
_EXTRACTO = "Comprobado el 24-dic-2026 con extractos del buscador; falta releer el texto completo."
_SIN_TEXTO = "Cita conocida; el texto completo no se ha abierto en este proyecto."

FUENTES: dict[str, Fuente] = {
    "MNL1015": Fuente(
        f"Wavelength Calibration Quick Start Guide, {GUIA_OCEAN}", "Ocean Optics", "2026",
        "https://www.oceanoptics.com/wp-content/uploads/2026/02/"
        "MNL-1015-Wavelength-Calibration-QSG-Rev-A_OceanOptics_Feb2026.pdf",
        "polinomio de orden 3; ejemplo con 17 líneas de Hg y Ar entre 253,65 y 751,47 nm; R² «muy cercano a 1»; la λ "
        "deriva con el tiempo y el ambiente; recalibrar al cambiar la ranura.", _LEIDO),
    "MNL1025": Fuente(
        "OceanDirect Programming Manual, MNL-1025", "Ocean Insight", "2022", None,
        "el oscuro eléctrico y la no linealidad vienen activados por defecto (p. 15); algunos equipos informan la "
        "temperatura de la placa o del detector (p. 18).",
        "PDF de Insolab, carpeta «Documentacion inicial»; texto leído el 24-dic-2026."),
    "OCEAN_MANUALES": Fuente(
        "manuales de usuario S2000 / USB2000, capítulo «Calibrating the wavelength»", "Ocean Optics", "s. f.",
        "https://www.manualsdir.com/manuals/292544/ocean-optics-usb2000.html?page=38",
        "ejemplo de regresión con R² = 0,99999966.", _COMPLETO + " Es una copia en un sitio de terceros."),
    "HG1": Fuente(
        "manual de la lámpara HG-1 Mercury Argon", "Ocean Optics", "s. f.",
        "https://pe2bz.philpem.me.uk/Misc/-%20Video/-%20Prod-900-OceanOptics-SpectrumAnalyzer-CCD/"
        "v-006-OceanOpticsSpectrumAnal/Manuals/Lighting/hg1.pdf",
        "estabilización de amplitud ≈ 1 min; líneas útiles 253–922 nm; recalibrar al desatornillar la fibra en "
        "equipos sin ranura.", _COMPLETO + " Es una copia en un sitio de terceros."),
    "OCEAN_ADQ": Fuente(
        "FAQ of the Month: Setting Data Acquisition Parameters", "Ocean Insight", "s. f.",
        "https://oceanoptics.com/blog/faq-of-the-month-setting-data-acquisition-parameters/",
        "señal entre 80 % y 90 % de la escala, sin saturar ningún píxel.", _EXTRACTO),
    "OCEAN_RESOL": Fuente(
        "Optical resolution (tabla del S2000)", "Ocean Optics", "2002",
        "https://pe2bz.philpem.me.uk/Misc/-%20Video/-%20Prod-900-OceanOptics-SpectrumAnalyzer-CCD/"
        "v-006-OceanOpticsSpectrumAnal/opticalresolution.asp",
        "resolución en píxeles según la ranura: 5 µm, 3,0; 10 µm, 3,2; 25 µm, 4,2; 50 µm, 6,5; 100 µm, 12; 200 µm, "
        "24. Son datos del S2000; no se han comprobado para el ST ni el SR2.",
        _EXTRACTO + " Es una copia en un sitio de terceros."),
    "NEWPORT6035": Fuente(
        "lámpara espectral Hg(Ar) 6035", "Newport", "s. f.", "https://www.newport.com/p/6035",
        "el mercurio domina la descarga tras ≈ 2 min; estabilización completa ≈ 30 min.", _EXTRACTO),
    "NIST_ASD": Fuente(
        "Atomic Spectra Database", "Kramida, Ralchenko, Reader y NIST ASD Team", "consulta de dic. 2026",
        "https://physics.nist.gov/asd",
        "longitudes de onda en aire de Hg I, Ar I y Xe I, con la incertidumbre cuando NIST la da.",
        "Datos descargados en calcampo/datos/lineas_nist.csv."),
    "SANSONETTI96": Fuente(
        "Wavelengths of spectral lines in mercury pencil lamps, Applied Optics 35(1), 74–77",
        "Sansonetti, Salit y Reader", "1996", "https://doi.org/10.1364/AO.35.000074",
        "19 líneas de Hg entre 253 y 579 nm con incertidumbre 0,0001 nm.", _EXTRACTO),
    "GUM": Fuente(
        "Guía para la expresión de la incertidumbre de medida (GUM), JCGM 100:2008", "JCGM / BIPM", "2008",
        "https://www.bipm.org/en/committees/jc/jcgm/publications",
        "evaluación tipo A y B, ley de propagación, factor de cobertura k y grados de libertad efectivos (anexo G).",
        "Leída el 24-dic-2026 en los apartados que se citan: 4.2.3, 4.3.7, 5.1.2, 6.3.1 y G.6.6."),
    "ILAC_G8": Fuente(
        "ILAC-G8:09/2019, Guidelines on Decision Rules and Statements of Conformity", "ILAC", "2019",
        "https://ilac.org/publications-and-resources/ilac-guidance-series/",
        "con banda de guarda w = U el riesgo de aceptar algo no conforme es menor de 2,5 % (tabla 1); con aceptación "
        "simple puede llegar a 50 % (4.1). La especificación y la regla se acuerdan con el cliente antes de medir "
        "(apartado 7).", "Leída el 24-dic-2026: apartados 1 a 5.2 y 7."),
    "ROBERTSON17": Fuente(
        "Detector sampling of optical/IR spectra: how many pixels per FWHM?, PASA 34, e035", "Robertson", "2017",
        "https://doi.org/10.1017/pasa.2017.29",
        "2 píxeles por FWHM no es el límite de Nyquist; suele ser un mínimo aceptable con señal/ruido moderada, y "
        "conviene evaluar cada caso con simulación.", _EXTRACTO),
    "ROUSSEEUW93": Fuente(
        "Alternatives to the median absolute deviation, JASA 88", "Rousseeuw y Croux", "1993",
        "https://doi.org/10.1080/01621459.1993.10476408", "MAD × 1,4826 estima σ de una normal.", _SIN_TEXTO),
    "STONE74": Fuente(
        "Cross-validatory choice and assessment of statistical predictions, JRSS B 36", "Stone", "1974",
        "https://doi.org/10.1111/j.2517-6161.1974.tb00994.x", "validación cruzada dejando uno fuera.", _SIN_TEXTO),
    "SIMULACION": Fuente(
        "Simulación de cobertura e incertidumbre", "Calcampo", "2026", None,
        "equipo tipo SR2 calibrado solo con Ar (39 % del detector cubierto) y 0,05 píxeles de error de posición: la "
        "corrección cúbica se equivoca hasta 1,2 nm en los extremos y la lineal 0,02 nm, si la deriva es un "
        "desplazamiento y una pendiente. Si además cambia la curvatura en 5e-7 nm/píxel², la lineal se equivoca "
        "1,1 nm. La U cubrió la desviación verdadera en 240 de 240 líneas. Reemplaza a la cifra anterior (2,8 y "
        "0,07 nm), que no indicaba sus condiciones.",
        "Se repite con herramientas/simular_supuestos.py."),
    "PRUEBA_SR2": Fuente(
        "Medición real de un SR2 con lámpara Hg-Ar", "Insolab", "9-dic-2026", None,
        "dos ciclos completos de medir, ingresar coeficientes en OceanView y volver a medir. El error RMS bajó de "
        "0,91 a 0,09 nm y de 0,93 a 0,09 nm. FWHM ≈ 1,64 nm (≈ 3,9 píxeles). Con 18 líneas, la desviación que queda "
        "en cada línea va de 0,04 a 0,42 píxeles.",
        "Reportes de Insolab en COMERCIAL1, hechos con una versión anterior de la app (cima al 70 %, sin "
        "incertidumbre); revisados el 24-dic-2026."),
    "INSOLAB": Fuente(
        "Decisiones de Insolab en la conversación del proyecto", "Insolab", "dic. 2026", None,
        "requisitos y valores confirmados; la fecha va en cada entrada.", "Conversación del proyecto."),
}


@dataclass(frozen=True)
class Fundamento:
    tema: str
    valor: str
    donde: str
    tipo: str
    respaldo: str
    fuentes: tuple[str, ...] = ()
    confirmado: str = ""  # qué confirmó Insolab y cuándo
    supuesto: str = ""  # código del supuesto por confirmar
    opciones: str = ""  # propuesta y alternativas del supuesto
    prioridad: bool = False  # puede cambiar un APTO / NO APTO

    @property
    def estado(self) -> str:
        partes = [f"Confirmado por Insolab: {self.confirmado}"] if self.confirmado else []
        if self.supuesto:
            partes.append(f"Supuesto {self.supuesto}, sin confirmar")
        return ". ".join(partes) or "Sale de la fuente"


FUNDAMENTOS: tuple[Fundamento, ...] = (
    # --- Modelo y líneas de referencia ---
    Fundamento(
        tema="Modelo píxel → longitud de onda",
        valor="λ = I + C1·p + C2·p² + C3·p³, p desde 0",
        donde="calibracion.py",
        tipo="fabricante",
        respaldo="Es el polinomio que guarda cada equipo Ocean y el que pide la guía de calibración.",
        fuentes=("MNL1015",),
    ),
    Fundamento(
        tema="Longitudes de onda de referencia",
        valor="Hg I, Ar I y Xe I en aire, 200–1100 nm",
        donde="datos/lineas_nist.csv, lineas.py",
        tipo="referencia",
        respaldo="Valores de NIST ASD en aire, como trabaja el equipo. La incertidumbre de Hg es ≈ 0,0001 nm entre"
                 " 253 y 579 nm, y 0,005 nm en 1013,975 nm. NIST no da incertidumbre para las líneas de Ar que usa"
                 " Calcampo.",
        fuentes=("NIST_ASD", "SANSONETTI96"),
        confirmado="usar NIST ASD (8-dic-2026)",
    ),
    Fundamento(
        tema="Líneas que se usan para calibrar",
        valor="12 de Hg, 25 de Ar y 28 de Xe; se excluye Xe II",
        donde="lineas.py (LINEAS_CALIBRACION)",
        tipo="criterio",
        respaldo="Incluye las que lista Ocean y agrega otras de NIST, sobre todo en el infrarrojo cercano (por "
                 "ejemplo Hg 1013,975 y Ar 965–1047 nm), donde Ocean casi no lista líneas.",
        fuentes=("NIST_ASD", "MNL1015"),
        supuesto="S-10",
        opciones="Propuesta: mantener la lista. Alternativa: usar solo las líneas que lista Ocean, con menos "
                 "cobertura en el infrarrojo.",
    ),
    Fundamento(
        tema="Líneas prominentes",
        valor="Lista de Ocean para Hg-Ar (manual HG-1) y Xe (solo Xe I)",
        donde="lineas.py",
        tipo="fabricante",
        respaldo="El emparejamiento empieza por las líneas que Ocean indica como más prominentes. La lista está en el "
                 "manual de la HG-1; la guía MNL-1015 solo usa 17 líneas de ejemplo, hasta 751,47 nm.",
        fuentes=("MNL1015", "HG1"),
    ),
    Fundamento(
        tema="Dobletes excluidos",
        valor="Hg 313,155 + 313,184 nm; Xe 764,20 + 764,39 nm",
        donde="lineas.py",
        tipo="referencia",
        respaldo="Según NIST, son dos líneas separadas menos que la resolución de un equipo compacto: su centro no"
                 " corresponde a ninguna de las dos.",
        fuentes=("NIST_ASD",),
    ),
    Fundamento(
        tema="Incertidumbre de la línea si NIST no la da",
        valor="0,001 nm (todas las de Ar)",
        donde="calibracion.py (U_REF_POR_DEFECTO)",
        tipo="criterio",
        respaldo="Diez veces la incertidumbre de NIST para Hg. No hay una fuente que la fije para Ar. Su efecto en"
                 " la U final es muy pequeño.",
        fuentes=("SANSONETTI96",),
        supuesto="S-11",
        opciones="Propuesta: mantener 0,001 nm. Alternativa: buscar la incertidumbre de cada línea de Ar en la "
                 "publicación que cita NIST.",
    ),
    # --- Detección de picos ---
    Fundamento(
        tema="Ruido del espectro",
        valor="σ = 1,4826 · MAD(diferencias entre píxeles) / √2; mínimo 0,5 cuentas",
        donde="picos.py (estimar_ruido)",
        tipo="matematica",
        respaldo="1,4826 · MAD estima σ de una normal sin que lo afecten las líneas; la diferencia de dos píxeles "
                 "independientes tiene σ·√2. El mínimo de 0,5 cuentas es criterio propio (cuantización del ADC).",
        fuentes=("ROUSSEEUW93",),
        supuesto="S-18",
        opciones="Propuesta: mantener el mínimo de ruido de 0,5 cuentas y el mínimo de 0,02 píxeles al ponderar "
                 "cada línea. Alternativa: quitarlos.",
    ),
    Fundamento(
        tema="Píxeles calientes",
        valor="exceso > 10 σ y vecinos < 25 % del exceso; se reemplaza por el promedio de sus vecinos",
        donde="picos.py",
        tipo="criterio",
        respaldo="Una línea real ocupa varios píxeles (≈ 3 o más); un pico de un solo píxel no puede ser una "
                 "línea.",
        fuentes=("OCEAN_RESOL",),
        supuesto="S-14",
        opciones="Propuesta: mantener. Alternativa: solo avisar, sin reemplazar el píxel.",
    ),
    Fundamento(
        tema="Detección de picos",
        valor="SNR mínima 10 (20–50 en los diagnósticos); ancho mínimo 1,5 píxeles",
        donde="picos.py, medicion.py, diagnostico.py",
        tipo="criterio",
        respaldo="Umbrales holgados para no confundir ruido con líneas; los diagnósticos usan umbrales mayores "
                 "porque solo deben actuar ante evidencia clara.",
        supuesto="S-13",
        opciones="Propuesta: mantener. La SNR mínima ya se puede cambiar en la app.",
    ),
    Fundamento(
        tema="Centro del pico",
        valor="Ajuste gaussiano por mínimos cuadrados; incertidumbre de la matriz de covarianza",
        donde="picos.py",
        tipo="matematica",
        respaldo="Estimación estándar del centro con su incertidumbre estadística (1 σ).",
        fuentes=("GUM",),
    ),
    Fundamento(
        tema="Ventana del ajuste",
        valor="± 1,5 FWHM (mínimo 3 píxeles), sin pasar del punto medio con el pico vecino",
        donde="picos.py",
        tipo="criterio",
        respaldo="Incluye la cima y los flancos sin tomar luz del pico de al lado.",
        supuesto="S-15",
        opciones="Propuesta: mantener.",
    ),
    Fundamento(
        tema="Ancho a media altura",
        valor="FWHM = 2·√(2·ln 2)·σ ≈ 2,3548·σ",
        donde="picos.py",
        tipo="matematica",
        respaldo="Relación exacta para una gaussiana.",
    ),
    Fundamento(
        tema="Centro si el ajuste falla",
        valor="centroide de la mitad superior; incertidumbre 0,5 píxel",
        donde="picos.py",
        tipo="criterio",
        respaldo="Alternativa con una incertidumbre deliberadamente grande para que pese poco.",
        supuesto="S-17",
        opciones="Propuesta: mantener. Alternativa: descartar el pico.",
    ),
    Fundamento(
        tema="Picos saturados",
        valor="ajuste a los flancos (al menos 2 píxeles por lado); incertidumbre × 3 (mín. 0,1 px); se descarta"
              " si > 0,5 px",
        donde="picos.py",
        tipo="criterio",
        respaldo="Un pico saturado pierde la cima; los flancos dan su centro con menos precisión, y por eso pesa "
                 "menos o se descarta.",
        supuesto="S-16",
        opciones="Propuesta: mantener. Alternativa: descartar siempre los picos saturados, porque Ocean pide que "
                 "no saturen.",
    ),
    # --- Adquisición ---
    Fundamento(
        tema="Umbral de saturación",
        valor="98 % de la escala del equipo",
        donde="medicion.py",
        tipo="criterio",
        respaldo="Ocean pide que ningún píxel sature; el 2 % deja margen al tope del conversor.",
        fuentes=("OCEAN_ADQ",),
        supuesto="S-19",
        opciones="Propuesta: mantener 98 %.",
    ),
    Fundamento(
        tema="Nivel de la cima del pico",
        valor="cada pico entre 80 % y 90 % (objetivo 85 %); editable",
        donde="medicion.py",
        tipo="fabricante",
        respaldo="Ocean recomienda llevar la señal al 80–90 % de la escala sin saturar. Un pico fuera de ese rango"
                 " se mide de nuevo con el tiempo corregido a partir de su propia lectura. Excepciones: falta de "
                 "señal con el tiempo máximo, o saturación con el tiempo mínimo.",
        fuentes=("OCEAN_ADQ", "INSOLAB"),
        confirmado="objetivo 85 % y cada pico ≥ 80 % (13-dic-2026)",
    ),
    Fundamento(
        tema="Promedios",
        valor="N = (SNR objetivo / SNR de una lectura)²; SNR objetivo 300; máximo 100 promedios y 10 s por "
              "grupo",
        donde="medicion.py",
        tipo="matematica",
        respaldo="El ruido no correlacionado del promedio de N lecturas baja como 1/√N. El objetivo 300 y los dos "
                 "topes son criterio propio.",
        fuentes=("GUM",),
        supuesto="S-20",
        opciones="Propuesta: mantener; los tres valores se pueden cambiar en la app.",
    ),
    Fundamento(
        tema="Oscuro",
        valor="medido con el mismo tiempo y promedios que cada grupo",
        donde="medicion.py",
        tipo="fabricante",
        respaldo="Práctica de Ocean: el espectro de oscuro se resta con los mismos parámetros de adquisición.",
        fuentes=("OCEAN_ADQ",),
    ),
    Fundamento(
        tema="Correcciones del equipo",
        valor="oscuro eléctrico y no linealidad apagados, boxcar 0; se preguntan antes de medir",
        donde="medicion.py (ConfigMedicion)",
        tipo="criterio",
        respaldo="Es lo contrario de OceanDirect, que las trae activadas. Se apagaron porque en el SR2 de Insolab "
                 "la no linealidad devolvía datos fuera de rango (9-dic-2026).",
        fuentes=("MNL1025", "INSOLAB"),
        confirmado="preguntarlas antes de cada medición (9-dic-2026)",
        supuesto="S-23",
        opciones="Propuesta: mantenerlas apagadas y preguntar a Ocean por la no linealidad del SR2. Alternativa: "
                 "activarlas por defecto, como Ocean, si el equipo entrega datos válidos.",
    ),
    Fundamento(
        tema="Exploración",
        valor="empieza en 100 ms; ÷ 10 si satura; sube si la señal es < 20 % de la escala; exploración larga × "
              "30; tiempo máximo 10 s; pico débil si < 30 %",
        donde="medicion.py",
        tipo="criterio",
        respaldo="Pasos para hallar un tiempo útil sin conocer la lámpara.",
        supuesto="S-21",
        opciones="Propuesta: mantener. No cambia el cálculo; solo cuántas lecturas se hacen y qué picos débiles se"
                 " ven.",
    ),
    Fundamento(
        tema="Agrupación y correcciones",
        valor="grupos con tiempos dentro de × 1,1 (tiempo en su media geométrica); hasta 8 correcciones por "
              "pico; si satura, tiempo × 0,8 y luego × 0,5",
        donde="medicion.py",
        tipo="criterio",
        respaldo="Con × 1,1 y la media geométrica, todos los picos del grupo quedan en ≈ 81–89 % (85 % · 1,1^±½). "
                 "Si un pico satura no se sabe cuánto sobra: primero un paso pequeño, luego uno grande.",
        supuesto="S-22",
        opciones="Propuesta: mantener. Es lo que permite cumplir el 80–90 % en cada pico.",
    ),
    Fundamento(
        tema="Validez de los datos crudos",
        valor="entre −1 % y 101 % de la escala; con oscuro eléctrico, desde −10 %; con no linealidad, hasta 200"
              " %",
        donde="equipo.py (validar_crudo)",
        tipo="criterio",
        respaldo="Fuera de esos límites la app rechaza la lectura, porque la corrección del equipo está deformando"
                 " los datos.",
        supuesto="S-36",
        opciones="Propuesta: mantener. Alternativa: bajar el límite de 200 %, que es muy amplio.",
    ),
    # --- Lámpara ---
    Fundamento(
        tema="Espera antes de medir",
        valor="unos 5 minutos",
        donde="sesion.py, diagnostico.py",
        tipo="criterio",
        respaldo="Las fuentes no coinciden: Ocean indica ≈ 1 min para la HG-1; Newport, ≈ 2 min para que domine el"
                 " mercurio y ≈ 30 min para la estabilización completa de su lámpara 6035. 5 min cubre los dos "
                 "primeros valores, no el último.",
        fuentes=("HG1", "NEWPORT6035"),
        supuesto="S-25",
        opciones="Propuesta: seguir el manual de la lámpara que se use y dejar 5 min como mínimo. Alternativas: 30"
                 " min siempre, o 1 min como la HG-1.",
    ),
    Fundamento(
        tema="Lámpara calentando / inestable",
        valor="cambio de intensidad > 5 % en segundos; > 25 % durante la medición",
        donde="diagnostico.py",
        tipo="criterio",
        respaldo="Un cambio así indica que la lámpara no está estable. Ninguna fuente consultada da un umbral.",
        fuentes=("HG1",),
        supuesto="S-26",
        opciones="Propuesta: mantener los umbrales. Qué hacer cuando se superan es el supuesto S-03.",
    ),
    Fundamento(
        tema="Luz, fondo y oscuro",
        valor="fondo: percentil 20 en ventanas de 61 píxeles o más; hay señal si supera 30 σ (y 5 % de la "
              "escala sin restar oscuro); aviso si el fondo pasa del 10 % de las líneas; oscuro con las líneas "
              "de la lámpara a menos de 2 píxeles: error",
        donde="diagnostico.py",
        tipo="criterio",
        respaldo="Reglas para detectar falta de luz, fuente continua, luz ambiente y oscuro mal tomado.",
        fuentes=("INSOLAB",),
        confirmado="detectar fuente equivocada, sin fuente e inconsistencias (8-dic-2026)",
        supuesto="S-28",
        opciones="Propuesta: mantener los umbrales. En las pruebas reales con el SR2 el aviso de fondo continuo "
                 "salió en casi todas las lecturas; conviene revisar si es luz real o un umbral bajo.",
    ),
    Fundamento(
        tema="Fuente equivocada",
        valor="menos del 50 % de los 12 picos más intensos coincide con la lámpara elegida; si otra lámpara "
              "explica ≥ 70 %, la sugiere; 2 o más líneas de otro gas: error",
        donde="diagnostico.py",
        tipo="criterio",
        respaldo="Reglas para detectar una lámpara distinta de la indicada. La sugerencia de cuál es la lámpara ya"
                 " está en el código, aunque no hay registro de que Insolab la aprobara.",
        fuentes=("INSOLAB",),
        confirmado="detectar la fuente equivocada (8-dic-2026)",
        supuesto="S-27",
        opciones="Propuesta: mantener los umbrales y la sugerencia. Alternativa: solo avisar que la lámpara no "
                 "coincide, sin sugerir cuál es.",
    ),
    Fundamento(
        tema="Cuándo recalibrar",
        valor="al cambiar la ranura; sin ranura, al cambiar o desatornillar la fibra",
        donde="reporte.py, informe.py",
        tipo="fabricante",
        respaldo="Indicación de Ocean.",
        fuentes=("MNL1015", "HG1"),
    ),
    # --- Resolución y tolerancia ---
    Fundamento(
        tema="Resolución medida",
        valor="mediana del FWHM, en nm, de los 10 picos sin saturar más intensos; aviso si pasa de 1,3 veces la"
              " esperada",
        donde="calibracion.py",
        tipo="fabricante",
        respaldo="Ocean expresa la resolución óptica como FWHM de una línea. Usar la mediana de 10 picos y el "
                 "aviso de 1,3 son criterio propio.",
        fuentes=("OCEAN_RESOL",),
        supuesto="S-32",
        opciones="Propuesta: mantener la mediana. Alternativa: usar la resolución de cada línea para su propia "
                 "tolerancia.",
        prioridad=True,
    ),
    Fundamento(
        tema="Resolución antes de medir",
        valor="3 píxeles × dispersión (nm/píxel)",
        donde="sesion.py (_resolucion)",
        tipo="criterio",
        respaldo="Es el valor del S2000 con la ranura de 5 µm, aplicado a otros equipos. En el SR2 de Insolab se "
                 "midieron ≈ 3,9 píxeles. Solo se usa hasta medir la resolución real.",
        fuentes=("OCEAN_RESOL", "ROBERTSON17", "PRUEBA_SR2"),
        supuesto="S-31",
        opciones="Propuesta: mantener. Alternativa: pedir la ranura del equipo y usar el valor de la tabla de "
                 "Ocean.",
    ),
    Fundamento(
        tema="Tolerancia",
        valor="0,5 × resolución medida (FWHM); factor editable entre 0,05 y 5",
        donde="calibracion.py",
        tipo="criterio",
        respaldo="Ocean no publica una tolerancia de longitud de onda para el usuario. No se encontró ninguna "
                 "fuente que fije 0,5: fue un ejemplo de Claude en el plan inicial. En el SR2 de Insolab equivale "
                 "a ± 0,82 nm, unas 9 veces el error RMS que queda después de calibrar. ILAC-G8 (apartado 7) pide "
                 "que la tolerancia corresponda a un requisito acordado con el cliente.",
        fuentes=("INSOLAB", "PRUEBA_SR2", "ILAC_G8"),
        confirmado="la tolerancia se calcula de la resolución del equipo (8-dic-2026)",
        supuesto="S-01",
        opciones="Opciones: (a) mantener 0,5; (b) otro factor, por ejemplo 0,25 (± 0,41 nm en ese SR2); (c) un "
                 "valor en nm por modelo, tomado de la hoja de datos o de lo que pida el cliente. Propuesta: (c) "
                 "cuando exista ese dato, y 0,5 declarado como criterio de Insolab cuando no.",
        prioridad=True,
    ),
    # --- Emparejamiento ---
    Fundamento(
        tema="Líneas mezcladas",
        valor="vecina a menos de 1,5 FWHM (2,5 FWHM si es ≥ 3 veces más intensa); vecinas dentro de 5 nm con ≥ "
              "10 % de la intensidad (y ≥ 5 % de la mediana de su gas si es de otro elemento)",
        donde="calibracion.py, lineas.py",
        tipo="criterio",
        respaldo="Dos gaussianas iguales separadas menos de 2σ ≈ 0,85 FWHM forman un solo pico (resultado exacto);"
                 " más allá todavía desplazan el centro, de ahí el margen.",
        supuesto="S-12",
        opciones="Propuesta: mantener.",
    ),
    Fundamento(
        tema="Varias fuentes de luz",
        valor="cada fuente con su oscuro; sus picos se emparejan solo con las líneas de su lámpara; un único "
              "ajuste con todas; una línea repetida se toma de la medición más precisa",
        donde="calibracion.py (analizar), medicion.py (analizar_fuentes)",
        tipo="criterio",
        respaldo="Amplía el tramo con líneas (menos extrapolación). Separar el emparejamiento por lámpara evita "
                 "asignar un pico a una línea de un gas que esa fuente no emite.",
        fuentes=("INSOLAB",),
        confirmado="poder usar varias fuentes en una lectura, con un único ajuste (13-dic-2026)",
    ),
    Fundamento(
        tema="Radio de búsqueda",
        valor="máx(1 nm, 3 FWHM); radio fino máx(2 FWHM, 0,3 nm); hasta 4 repeticiones",
        donde="calibracion.py",
        tipo="criterio",
        respaldo="Primero se buscan líneas sin ambigüedad en un radio amplio; con la corrección aplicada se repite"
                 " con un radio estrecho.",
        supuesto="S-33",
        opciones="Propuesta: mantener.",
    ),
    # --- Ajuste ---
    Fundamento(
        tema="Forma del ajuste",
        valor="corrección ponderada sobre los coeficientes vigentes, no un polinomio nuevo",
        donde="calibracion.py (_ajustar_correccion)",
        tipo="criterio",
        respaldo="La guía de Ocean ajusta el polinomio completo con regresión sin pesos. Calcampo ajusta la "
                 "diferencia contra los coeficientes vigentes: con pocas líneas conserva la curvatura que ya tenía"
                 " el equipo, y las líneas menos precisas pesan menos.",
        fuentes=("MNL1015",),
        supuesto="S-24",
        opciones="Propuesta: mantener. Alternativa: seguir la regresión de Ocean cuando haya líneas y cobertura "
                 "suficientes.",
    ),
    Fundamento(
        tema="Orden del polinomio",
        valor="hasta 3, como Ocean",
        donde="calibracion.py",
        tipo="fabricante",
        respaldo="Ocean ajusta un polinomio de orden 3.",
        fuentes=("MNL1015",),
    ),
    Fundamento(
        tema="Orden según el número de líneas",
        valor="1 línea: desplazamiento; 2–3: lineal; 4: cuadrática; 5 o más: cúbica",
        donde="calibracion.py (orden_para)",
        tipo="criterio",
        respaldo="Desde 3 líneas deja al menos un grado de libertad. Ocean no describe qué hacer con pocas líneas.",
        supuesto="S-08",
        opciones="Propuesta: mantener.",
    ),
    Fundamento(
        tema="Orden según la cobertura",
        valor="< 50 % del detector: lineal; 50–70 %: cuadrática; ≥ 70 %: cúbica; aviso si < 50 %",
        donde="calibracion.py (ORDEN_POR_COBERTURA)",
        tipo="criterio",
        respaldo="Un polinomio de orden alto ajustado en un tramo corto amplifica fuera de él los errores de "
                 "posición de los picos. La regla supone que la deriva del equipo es un desplazamiento y una "
                 "pendiente: si también cambia la curvatura, la corrección lineal deja un error mayor.",
        fuentes=("SIMULACION", "INSOLAB"),
        confirmado="los límites 50 % y 70 % (13-dic-2026), con una simulación que no declaraba esa condición",
        supuesto="S-07",
        opciones="Propuesta: mantener los límites, ahora con la condición declarada, y agregar otra lámpara cuando"
                 " la cobertura sea baja. Alternativa: no recomendar coeficientes con menos del 50 % cubierto.",
        prioridad=True,
    ),
    Fundamento(
        tema="Calidad del ajuste (R²)",
        valor="aviso si R² < 0,9999 con 4 o más líneas",
        donde="diagnostico.py",
        tipo="criterio",
        respaldo="Ocean solo pide que R² sea «muy cercano a 1» (su ejemplo: 0,99999966). En el SR2 de Insolab dio "
                 "0,99999985.",
        fuentes=("MNL1015", "OCEAN_MANUALES", "PRUEBA_SR2"),
        supuesto="S-29",
        opciones="Propuesta: mantener. Alternativa: 0,99999, más cerca de los valores reales.",
    ),
    Fundamento(
        tema="Desviación grande",
        valor="aviso si la mediana de |desviación| > 3 nm",
        donde="diagnostico.py",
        tipo="criterio",
        respaldo="Una desviación así suele indicar coeficientes de otro equipo o una lámpara equivocada.",
        supuesto="S-30",
        opciones="Propuesta: mantener.",
    ),
    # --- Incertidumbre y conformidad ---
    Fundamento(
        tema="Repetibilidad",
        valor="u = s / √N con N lecturas repetidas (5 por defecto)",
        donde="calibracion.py, medicion.py",
        tipo="norma",
        respaldo="Evaluación tipo A de la media de N observaciones (GUM 4.2.3).",
        fuentes=("GUM", "INSOLAB"),
        confirmado="5 repeticiones por defecto, elegibles (13-dic-2026)",
    ),
    Fundamento(
        tema="Muestreo del detector",
        valor="semiancho 0,05 píxel, distribución rectangular: u = a / √3",
        donde="calibracion.py (FRACCION_MUESTREO)",
        tipo="criterio",
        respaldo="La forma u = a/√3 es la de la GUM (4.3.7). El 0,05 no tiene fuente y es el componente que más "
                 "pesa en la U de cada línea. En la prueba real la desviación que queda en cada línea fue de 0,04 "
                 "a 0,42 píxeles, así que no se puede afirmar que sea conservador.",
        fuentes=("GUM", "PRUEBA_SR2"),
        supuesto="S-05",
        opciones="Opciones: (a) mantener 0,05; (b) calcularlo con mediciones reales del SR2 y del ST. Propuesta: "
                 "(b).",
        prioridad=True,
    ),
    Fundamento(
        tema="Polinomio e interpolación",
        valor="validación cruzada dejando una línea fuera (solo líneas interiores, mínimo 3); si no se puede, "
              "error estándar del ajuste",
        donde="calibracion.py (_error_modelo)",
        tipo="literatura",
        respaldo="Error de predicción en las longitudes de onda entre líneas (evaluación tipo A). El mínimo de 3 y"
                 " el valor alterno son criterio propio.",
        fuentes=("STONE74", "GUM"),
        supuesto="S-09",
        opciones="Propuesta: mantener. Con 1 o 2 líneas este componente queda en cero, lo que se resuelve con el "
                 "supuesto S-02.",
        prioridad=True,
    ),
    Fundamento(
        tema="Incertidumbre combinada y expandida",
        valor="u_c = √(Σ u²); U = 2 · u_c",
        donde="calibracion.py",
        tipo="norma",
        respaldo="Ley de propagación para componentes no correlacionadas (GUM 5.1.2). La GUM permite k = 2 para ≈ 95 % si "
                 "hay varias componentes de tamaño parecido y más de 10 grados de libertad efectivos (G.6.6). Calcampo "
                 "no comprueba esa condición: domina una sola componente, la del muestreo o la del polinomio. En "
                 "simulación U cubrió la desviación real en todos los casos.",
        fuentes=("GUM", "SIMULACION"),
        supuesto="S-04",
        opciones="Propuesta: mantener k = 2 y que la app avise cuando los grados de libertad efectivos sean 10 o "
                 "menos. Alternativa: calcular k con esos grados de libertad.",
        prioridad=True,
    ),
    Fundamento(
        tema="Incertidumbre del instrumento",
        valor="U = 2 · √(máx u_línea² + u_polinomio²), solo en el tramo con líneas",
        donde="calibracion.py",
        tipo="criterio",
        respaldo="Combina la línea menos precisa con el error del polinomio. No incluye la temperatura ni la "
                 "deriva posterior a la medición.",
        fuentes=("GUM",),
        supuesto="S-06",
        opciones="Propuesta: mantener; el reporte ya dice que no incluye la temperatura ni la deriva. "
                 "Alternativa: agregar esos componentes cuando haya datos.",
        prioridad=True,
    ),
    Fundamento(
        tema="Regla de decisión",
        valor="banda de guarda w = U (por defecto) o aceptación simple w = 0; elegible",
        donde="calibracion.py (REGLAS_DECISION)",
        tipo="norma",
        respaldo="Son dos reglas de ILAC-G8. Con w = U el riesgo de aceptar algo no conforme es menor de 2,5 %; con "
                 "aceptación simple puede llegar a 50 %. «Sin margen»: la desviación cumple pero U no cabe en la "
                 "tolerancia. ILAC-G8 pide acordar la regla con el cliente antes de medir.",
        fuentes=("ILAC_G8", "INSOLAB"),
        confirmado="que el usuario pueda elegir la regla (13-dic-2026)",
        supuesto="S-37",
        opciones="Propuesta: mantener la banda de guarda por defecto y registrar en el reporte que la regla y la "
                 "tolerancia se acordaron con el cliente. Alternativa: aceptación simple por defecto.",
        prioridad=True,
    ),
    Fundamento(
        tema="Líneas mínimas para dar un veredicto",
        valor="1 línea; con menos de 3 solo hay un aviso",
        donde="calibracion.py, diagnostico.py (pocas_lineas)",
        tipo="criterio",
        respaldo="Con 1 o 2 líneas la app puede decir CALIBRADO, y el reporte APTO, aunque casi todo el rango "
                 "quede sin comprobar. Ocean ajusta 4 coeficientes, para lo que hacen falta al menos 4 líneas.",
        fuentes=("MNL1015",),
        supuesto="S-02",
        opciones="Opciones: (a) NO CONCLUYENTE con menos de 3 líneas; (b) con menos de 4; (c) dejarlo como está, "
                 "con el aviso. Propuesta: (b).",
        prioridad=True,
    ),
    Fundamento(
        tema="Avisos y veredicto",
        valor="los errores dan NO CONCLUYENTE; las advertencias no cambian el veredicto",
        donde="diagnostico.py (aplicar)",
        tipo="criterio",
        respaldo="Un reporte puede salir APTO con la lámpara calentando, inestable o con fondo continuo. Pasó en "
                 "la prueba real del SR2: CALIBRADO con aviso de lámpara calentando.",
        fuentes=("PRUEBA_SR2",),
        supuesto="S-03",
        opciones="Opciones: (a) dejarlo así; (b) que «lámpara calentando» y «lámpara inestable» obliguen a repetir"
                 " la medición. Propuesta: (b).",
        prioridad=True,
    ),
    Fundamento(
        tema="Dictamen del reporte",
        valor="CALIBRADO: APTO; SIN MARGEN y FUERA DE TOLERANCIA: NO APTO; NO CONCLUYENTE: sin dictamen, se "
              "repite la medición",
        donde="ficha.py (DICTAMENES)",
        tipo="criterio",
        respaldo="Resume el veredicto en longitud de onda. Solo es APTO cuando la regla de decisión asegura que se"
                 " cumple la tolerancia; una medición que no concluye no permite dictaminar.",
        fuentes=("INSOLAB",),
        confirmado="la equivalencia completa (23-dic-2026)",
    ),
    # --- Coeficientes del equipo ---
    Fundamento(
        tema="Coeficientes de fábrica",
        valor="los primeros que leyó Calcampo, o los del reporte más antiguo del equipo",
        donde="fabrica.py",
        tipo="criterio",
        respaldo="Insolab pidió guardarlos con ese nombre. No está comprobado que sean los de Ocean: si el equipo "
                 "ya se había recalibrado, serán los de esa recalibración.",
        fuentes=("INSOLAB",),
        confirmado="guardar los primeros coeficientes leídos como «de fábrica» (9-dic-2026)",
        supuesto="S-34",
        opciones="Propuesta: llamarlos «primeros coeficientes registrados», salvo que se comparen con la hoja de "
                 "calibración de Ocean. Alternativa: mantener el nombre.",
    ),
    Fundamento(
        tema="Coeficientes ingresados",
        valor="se dan por ingresados si la λ difiere menos de 0,01 nm de la recomendada en todo el detector",
        donde="sesion.py (_coeficientes_cambiados)",
        tipo="criterio",
        respaldo="Admite el redondeo al copiarlos en OceanView.",
        supuesto="S-35",
        opciones="Propuesta: mantener.",
    ),
)


def _fuentes_html(claves) -> str:
    partes = []
    for c in claves:
        f = FUENTES[c]
        partes.append(f'<a href="{escape(f.url)}" target="_blank">{escape(f.cita)}</a>' if f.url else escape(f.cita))
    return "<br>".join(partes)


def tabla_html(con_estado: bool = False) -> str:
    """Tabla de fundamentos; `con_estado` agrega qué está confirmado y qué es un supuesto."""
    filas = "".join(
        f"<tr><td>{escape(f.tema)}</td><td>{escape(f.valor)}</td><td>{escape(TIPOS[f.tipo])}</td>"
        f"<td>{escape(f.respaldo)}<div class=\"fuente\">{_fuentes_html(f.fuentes)}</div></td>"
        + (f"<td>{escape(f.estado)}</td>" if con_estado else "")
        + f"<td><code>{escape(f.donde)}</code></td></tr>"
        for f in FUNDAMENTOS
    )
    return ("<table class=\"fundamentos\"><thead><tr><th>Tema</th><th>Valor o cálculo</th><th>Respaldo</th>"
            "<th>Justificación y fuente</th>" + ("<th>Estado</th>" if con_estado else "")
            + f"<th>Código</th></tr></thead><tbody>{filas}</tbody></table>")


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
Calcampo que no proviene de una norma ni del fabricante; se declara con su justificación. La columna «Estado»
dice qué confirmó Insolab y qué es todavía un supuesto.</p>
{tabla_html(con_estado=True)}
</body></html>"""


def markdown() -> str:
    lineas = [
        "# Fundamentos técnicos de Calcampo",
        "",
        "De dónde sale cada cálculo, valor y regla de la app. «Criterio propio» indica una decisión de "
        "ingeniería de Calcampo que no proviene de una norma ni del fabricante; se declara con su justificación. "
        "«Estado» dice qué confirmó Insolab y qué es todavía un supuesto; las opciones de cada supuesto están en "
        "[pendientes.md](pendientes.md).",
        "",
        "Este documento se genera con `python -m calcampo.fundamentos` a partir de `calcampo/fundamentos.py`; "
        "la misma tabla aparece en la app (/fundamentos) y, sin el estado, como anexo del reporte.",
        "",
        "| Tema | Valor o cálculo | Respaldo | Justificación | Fuentes | Estado | Código |",
        "|---|---|---|---|---|---|---|",
    ]
    for f in FUNDAMENTOS:
        fuentes = "; ".join(f"[{c}](bibliografia.md)" for c in f.fuentes) or "—"
        celdas = [f.tema, f.valor, TIPOS[f.tipo], f.respaldo, fuentes, f.estado, f"`{f.donde}`"]
        lineas.append("| " + " | ".join(c.replace("|", "\\|") for c in celdas) + " |")
    lineas += ["", "Las fuentes están descritas en [bibliografia.md](bibliografia.md)."]
    return "\n".join(lineas) + "\n"


if __name__ == "__main__":
    print(markdown(), end="")
