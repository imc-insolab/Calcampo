# Cómo calibra Ocean Insight la longitud de onda, y qué implica para Calcampo

Investigación de diciembre de 2026. Las fuentes están al final. Las marcadas como
"inferencia" son criterio propio, no algo que diga una fuente.

> Es la investigación inicial y queda como registro. Los valores vigentes están en
> [fundamentos-tecnicos.md](fundamentos-tecnicos.md), las fuentes en [bibliografia.md](bibliografia.md) y lo que
> falta confirmar en [pendientes.md](pendientes.md). La sección 4 dice que 0,5 × FWHM es "más exigente y
> razonable": eso es opinión de Claude, sin fuente (supuesto S-01).

## 1. Procedimiento oficial (Quick Start Guide MNL-1015, rev. feb. 2026)

1. **Modelo.** La relación píxel → λ es un polinomio de **orden 3**:
   `λ(p) = I + C1·p + C2·p² + C3·p³`, con `I` = λ del píxel 0 (nm), `C1` en nm/píxel,
   `C2` en nm/píxel², `C3` en nm/píxel³. Se calculan los cuatro.
2. **Materiales.** Fuente de líneas (Ocean recomienda **HG-2** Hg-Ar o **AR-2** Ar),
   el espectrómetro, una fibra (si el equipo no tiene ranura, fibra de **50 µm** o menor)
   y una hoja de cálculo con regresión lineal múltiple.
3. **Medición.** En modo osciloscopio, ajustar el **tiempo de integración hasta que haya
   varios picos sin saturar**. Ubicar el cursor en el máximo de cada pico y anotar el
   **píxel** (el manual usa el píxel entero del máximo).
4. **Ajuste.** Tabla con λ verdadera, p, p², p³. Regresión con λ como variable dependiente
   y p, p², p³ como independientes. El ejemplo oficial usa 17–22 líneas Hg-Ar entre 253 y
   751 nm y obtiene residuos de −0,25 a +0,19 nm, error estándar 0,126 nm y R² = 0,99999966.
5. **Criterio de aceptación.** El único criterio explícito es que **R² sea "muy cercano a 1"**;
   si no lo es, "probablemente asignó mal una de las longitudes de onda". Ocean no publica
   una tolerancia en nm para la recalibración del usuario.
6. **Grabar los coeficientes (OceanView 2.x).** Acquisition Group Window → *Add/Remove
   Controls* → marcar *Wavelength Coefficients* → contraseña de fábrica **`oceanfactory`**
   (publicada en la propia guía) → en *Main Controls* escribir Intercept, 1st, 2nd y 3rd
   Coefficient → *Apply* → cerrar OceanView → abrirlo de nuevo y **verificar que cargó los
   coeficientes nuevos**. En OceanView 1.6.3 es parecido (Schematic → New Output Control →
   Wavelength Coefficients). La guía pide "extrema precaución" y sugiere contactar a soporte.
7. **Dónde viven.** En la EEPROM del equipo (junto con los coeficientes de no linealidad y el
   número de serie); el software los lee del equipo, por eso se puede cambiar de PC sin
   reingresarlos.
8. **Cuándo recalibrar.** La λ "deriva levemente con el tiempo y las condiciones
   ambientales"; se recomienda recalibrar **después de cambiar la ranura**. En equipos sin
   ranura, el manual del HG-1 pide calibrar con cada diámetro de fibra y **cada vez que se
   desatornilla la fibra**.

### Cómo calibra la fábrica (FAQ de calibración)

- Usa muchas fuentes (Hg, Ar, Xe, Ne…) y **posición de pico sub-píxel** (interpolada con la
  forma del pico), no el píxel entero. Los píxeles impresos en la hoja de calibración son
  enteros, así que con ellos no se reproducen exactamente los "Predicted λ".
- La hoja trae Pixel #, Predicted λ, Δλ (residuo del ajuste), los 4 coeficientes y el
  "Regression Fit" (R², p. ej. 0,9999995828). Ocean aclara que los Δλ son residuos del
  ajuste y **no garantizan la exactitud a largo plazo**.

## 2. Lámpara Hg-Ar (HG-1 / HG-2)

- HG-1: líneas de 253 a 922 nm; HG-2: 253–1700 nm según Ocean. Las líneas sobre 922 nm
  son difíciles de detectar con estos espectrómetros (manual HG-1).
- Hg domina bajo 600 nm y Ar sobre 600 nm.
- **Estabilización de amplitud ≈ 1 minuto**; vida del bulbo ≈ 3500 h (HG-1). Emite UV y el
  conector SMA se calienta.
- Líneas "más prominentes" que lista Ocean (nm, en aire):
  - Hg: 253,65 · 296,73 · 302,15 · 313,16 · 334,15 · 365,01 · 404,66 · 407,78 · 435,84 ·
    546,08 · 576,96 · 579,07
  - Ar: 696,54 · 706,72 · 710,75 · 727,29 · 738,40 · 750,39 · 763,51 · 772,40 · 794,82 ·
    800,62 · 811,53 · 826,45 · 842,46 · 852,14 · 866,79 · 912,30 · 922,45
- Para el NIR Ocean ofrece AR-2 (696–1704 nm) y XE-2 (916–1984 nm).

## 3. Normas y buenas prácticas generales

- **ASTM E275** (práctica para describir y medir el desempeño de espectrofotómetros UV-VIS-NIR)
  incluye exactitud y precisión de longitud de onda y ancho de banda espectral; la lámpara de
  Hg es el patrón primario recomendado (E275, USP, Ph. Eur.). El texto completo es de pago;
  no se obtuvo la lista exacta de líneas ni tolerancias.
- **Farmacopeas** (fuentes secundarias, verificar en el texto oficial): Ph. Eur. ±1 nm en UV y
  ±3 nm en visible; USP ±1 nm (200–400 nm) y ±2 nm (400–780 nm) con holmio. Son tolerancias
  pensadas para espectrofotómetros de laboratorio, mucho más holgadas que el residuo típico
  de un ajuste Hg-Ar (≈0,1–0,2 nm).
- **Multipletes y ancho de banda:** el 365 nm del Hg es un triplete; Shimadzu indica que solo
  sirve con ancho de banda ≤ 0,5 nm. En general las líneas mezcladas o débiles se excluyen del
  ajuste.
- **Posición del pico:** la práctica habitual es ajuste gaussiano o centroide para obtener la
  posición sub-píxel, y luego el polinomio con al menos 3 líneas.
- **Deriva no uniforme:** en otros instrumentos la deriva crece hacia los bordes del detector;
  conviene tener líneas repartidas por todo el rango.

## 4. Qué confirma y qué cambia para Calcampo

### Confirma (ya está bien encaminado)

- **Polinomio de orden 3 con 4 coeficientes (I, C1, C2, C3)** y píxel con origen 0: coincide con
  `ORDEN_MAXIMO = 3` y con la tabla Actual/Recomendado del informe.
- **Píxel sub-píxel por centroide:** es lo que hace la fábrica y es mejor que el procedimiento
  manual (píxel entero).
- **Ajustar el tiempo de integración para que ningún pico sature:** es el paso 1 oficial;
  Calcampo va más allá midiendo por pico.
- **Líneas NIST en aire:** los valores que publica Ocean son en aire y coinciden con NIST al
  centésimo (p. ej. 546,08 vs 546,074).
- **Marcar líneas mezcladas como no útiles** (`util=False` en `lineas.py`): coincide con la
  práctica general; el 365 nm es el caso típico.
- **Mostrar coeficientes actuales y recomendados y medir de nuevo después:** coincide con el
  paso "relanzar OceanView y verificar".
- **Tolerancia propia basada en el FWHM:** Ocean no publica una; las de farmacopea son mucho
  más holgadas. La regla 0,5 × FWHM es más exigente y razonable para un equipo con ranura.

### Cambios o agregados recomendados

1. **Informar R² y error estándar del ajuste**, además del RMS, para que el usuario lo compare
   con la hoja de calibración de fábrica (que trae el "Regression Fit"). Un R² bajo debe
   sugerir "línea mal asignada", como dice Ocean.
2. **Instrucciones de grabado en el informe/app:** pasos de OceanView 2.x del punto 1.6
   (con la contraseña `oceanfactory`), con el número de decimales suficiente (Ocean muestra
   C2 y C3 en notación científica con 6–7 cifras significativas) y el recordatorio de
   **anotar primero los coeficientes actuales** (respaldo) y de reabrir OceanView para
   verificar. Calcampo ya lee los actuales; conviene guardarlos en el historial antes de
   cualquier cambio.
3. **Calentamiento de la lámpara:** esperar al menos ~1 minuto (estabilización de amplitud del
   HG-1) antes de medir; sugerencia: 2–5 minutos y exigir dos lecturas seguidas consistentes.
   *Inferencia:* en los primeros segundos de una lámpara Hg-Ar predominan las líneas de Ar y
   las de Hg crecen al calentarse; sin esta espera, el diagnóstico de "fuente equivocada"
   podría dar un falso positivo.
4. **Lista "recomendada" de líneas:** dar prioridad en el emparejamiento a las 29 líneas
   prominentes que lista Ocean (sección 2) y tratar el resto de las ~920 líneas NIST solo como
   apoyo o para detectar mezclas. Excluir 365 nm (triplete) salvo FWHM ≤ 0,5 nm, y usar
   576,96/579,07 solo si el FWHM medido los separa.
5. **Cobertura en NIR:** sobre ~922 nm la HG-1/HG-2 casi no da líneas (el espectro de prueba
   HR4000 de 924–1088 nm tenía solo 2). Mantener el aviso de corrección de orden bajo y
   sugerir una AR-2 para equipos NIR.
6. **Registrar condiciones:** fecha, temperatura ambiente (y la del equipo si OceanDirect la
   entrega), fibra/ranura usada y horas de la lámpara. Ocean atribuye la deriva al tiempo y al
   ambiente; sin estos datos el historial no permite interpretar los cambios.
7. **Recordatorio al usuario** de que debe recalibrar tras cambiar la ranura y, en equipos sin
   ranura, tras cambiar o desatornillar la fibra.
8. **Escritura directa en EEPROM (opcional, futuro):** el SDK permite leer y escribir
   coeficientes, y Calcampo ya usa `Advanced.get_wavelength_coeffs()`. No se pudo confirmar en
   línea el nombre ni la firma de la función de escritura; revisar el manual OceanDirect que
   está en *Documentacion inicial* antes de ofrecerlo. Mientras tanto, mantener el ingreso
   manual en OceanView que pidió el usuario. *Inferencia:* comprobar también cuántos
   coeficientes devuelve cada modelo (ST, SR2, HR4000) en vez de asumir 4.

## Fuentes

- Ocean Optics, *Wavelength Calibration Quick Start Guide*, MNL-1015 Rev A, feb. 2026:
  https://www.oceanoptics.com/wp-content/uploads/2026/02/MNL-1015-Wavelength-Calibration-QSG-Rev-A_OceanOptics_Feb2026.pdf
- Ocean Optics, *Calibration FAQs*: https://www.oceanoptics.com/faq/calibration-faqs/
- Ocean Optics, manual *HG-1 Mercury Argon Calibration Source* (copia):
  https://pe2bz.philpem.me.uk/Misc/-%20Video/-%20Prod-900-OceanOptics-SpectrumAnalyzer-CCD/v-006-OceanOpticsSpectrumAnal/Manuals/Lighting/hg1.pdf
- Ocean ST, ficha de producto (resolución ≈ 2,2 nm FWHM con ranura de 25 µm, fuente secundaria):
  https://cdn.shopify.com/s/files/1/0486/3796/8550/files/ocean-st-product-sheet-white-bear-photonics.pdf
- ASTM E275-08(2022), resumen: https://standards.iteh.ai/catalog/standards/astm/aca76cfe-c5b5-45e1-9ce5-c2f98cc741e1/astm-e275-08-2022
- Shimadzu, FAQ sobre líneas de Hg y ancho de banda:
  https://www.ssi.shimadzu.com/service-support/faq/uv-vis/instrument-design/6/index.html
- Thermo Fisher, guía de normas farmacéuticas UV-Vis:
  https://assets.thermofisher.com/TFS-Assets/MSD/brochures/BR53063-guide-pharmaceutical-standards-uv-vis-spectrophotometers.pdf
- Analytik Jena, nota técnica SPECORD (criterios USP):
  https://analytik-jena.com/import/assets/12573552_TechNote_SPECORD_0001_en.pdf

## 5. Estado al 13 de diciembre de 2026 (revisión contra la rama `claude/project-thread-z813eh`, PR 1 a 7)

### Ya implementado

| Mejora de la sección 4 | Estado |
| --- | --- |
| 1. R² y error estándar | Hecho (`calibracion.py`, informe y reporte). |
| 2. Pasos de OceanView y respaldo | Hecho: pasos con `oceanfactory` en informe y app; coeficientes de fábrica guardados por serie en `coeficientes_fabrica.json` y mostrados en el reporte. |
| 3. Calentamiento de la lámpara | Hecho: la app pide esperar 5 min y `revisar_calentamiento` avisa si la intensidad cambia más de 5 % durante la exploración. |
| 4. Líneas prioritarias de Ocean | Hecho, y ampliado a Ar y Xe (PR 7). 313,16 y 772,40 nm (mezclas) y el triplete de 365 nm se usan solo si la resolución los separa. |
| 5. Cobertura en NIR | Hecho: aviso si las líneas cubren menos del 50 % del detector. |
| 6. Condiciones | Hecho: fibra, ranura, horas de lámpara, temperatura ambiente, responsable; temperatura del detector si hay TEC. |
| 7. Recordatorio de recalibrar | Hecho (app, informe y reporte). |
| 8. Escritura en EEPROM | Descartado: OceanDirect 3.3 solo lee coeficientes (la escritura se quitó en la v2.0). Se siguen ingresando en OceanView, por decisión del usuario. |

### Recomendaciones nuevas

Vienen sobre todo de la elección de lámpara (PR 7). Con una lámpara de un solo gas la cobertura del detector baja mucho: Hg solo da líneas entre 253 y 579 nm, Ar entre 696 y ~1050 nm, Xe sobre todo en el NIR.

1. **Limitar el orden de la corrección según la cobertura, no solo según el número de líneas.**
   Hoy, con 5 líneas o más, la corrección es cúbica aunque todas estén en un tercio del
   detector, y fuera de ese tramo una cúbica extrapolada puede mover la λ varios nm. Propuesta:
   orden ≤ 1 si la cobertura es < 50 %, y orden ≤ 2 si es < 70 %.
2. **Medir cuánto cambia la extrapolación.** Calcular la diferencia entre los coeficientes
   vigentes y los recomendados en los píxeles 0 y N−1. Si supera la tolerancia en la zona sin
   líneas, decirlo en el veredicto ("corrige el tramo medido, pero no se puede verificar fuera
   de X–Y nm") y no recomendar grabar sin confirmación.
3. **Mostrar, al elegir la lámpara y antes de medir, cuántas líneas útiles caen en el rango del
   equipo y qué fracción cubren.** Si otra lámpara de la lista cubre mejor, sugerirla. Ejemplo:
   un ST-VIS (350–810 nm) con lámpara Ar solo tiene líneas sobre 696 nm.
4. **Comprobar que la lámpara elegida coincide con la conectada**, por ejemplo si eligió Hg y
   aparecen líneas fuertes de Ar. *Inferencia:* hoy `fuente_equivocada` revisa contra la
   lámpara elegida; conviene que sugiera cuál parece ser la conectada.
5. **Temperatura del equipo sin TEC.** El ST y el SR2 no tienen TEC, así que hoy no se registra
   la temperatura del detector. Revisar en el manual de OceanDirect que está en *Documentacion
   inicial* si estos modelos informan la temperatura de la placa. Si no la informan, pedir la
   temperatura ambiente como dato obligatorio, porque Ocean atribuye la deriva al ambiente.
6. **Bajo prioridad:** permitir cargar el R² y los Δλ de la hoja de calibración de fábrica,
   para comparar la calidad del ajuste en campo con la de fábrica.
