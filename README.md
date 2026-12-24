# Calcampo

Verificación en campo de la calibración en longitud de onda de espectrómetros
Ocean Optics / Ocean Insight con una lámpara de calibración: Hg-Ar, Hg, Ar o Xe.
Antes de medir, la app pregunta qué lámpara tiene el cliente y solo usa las
líneas de los elementos de esa lámpara.

## Estado

Las cuatro partes están hechas:

1. Núcleo de cálculo
2. Conexión al equipo con OceanDirect y medición automática por pico
3. App web para usar desde el celular
4. Reporte imprimible e historial por número de serie

Lo que falta, y los supuestos que Insolab debe confirmar o cambiar, está en una sola lista:
[docs/pendientes.md](docs/pendientes.md).

## Documentos

- [docs/pendientes.md](docs/pendientes.md): tareas, decisiones y supuestos por confirmar.
- [docs/fundamentos-tecnicos.md](docs/fundamentos-tecnicos.md): de dónde sale cada valor y regla.
- [docs/bibliografia.md](docs/bibliografia.md): todas las fuentes y cómo se comprobó cada una.
- [docs/calibracion-ocean-insight.md](docs/calibracion-ocean-insight.md): investigación inicial.

Los tres primeros se generan con `python herramientas/generar_documentos.py` a partir de
`calcampo/fundamentos.py`. Un valor nuevo en el código se agrega ahí, con su fuente o como supuesto.
Las simulaciones que se citan se repiten con `python herramientas/simular_supuestos.py`.

## Qué hace el núcleo

- Lee espectros `.txt` exportados por OceanView (coma o punto decimal) y
  recupera los coeficientes vigentes del equipo a partir del eje de λ.
- Detecta los picos y mide su centro subpíxel (ajuste gaussiano) y su FWHM.
  Un pico saturado se ajusta solo con sus flancos y se marca como
  "estimado"; si no tiene flancos suficientes, se excluye.
- Empareja los picos con las líneas de NIST de la lámpara elegida
  (`calcampo/datos/lineas_nist.csv`: Hg I, Ar I y Xe I en aire, 200–1100 nm;
  lámparas en `calcampo/lineas.py`, `LAMPARAS`), descartando las que pueden
  estar mezcladas con una vecina de cualquiera de los elementos de la lámpara
  según la resolución del equipo.
- Calcula la desviación de cada línea. La **tolerancia** es
  `factor × resolución`, con la resolución medida del FWHM de los propios
  picos (factor 0,5 por defecto) y comparada con la esperada si se indica.
- Recomienda **coeficientes nuevos**: ajusta una corrección sobre los
  coeficientes vigentes, de orden 0 a 3 según cuántas líneas haya
  (1 línea: desplazamiento; 2-3: lineal; 4: cuadrática; 5 o más: cúbica) y qué
  parte del detector cubran (menos de 50 %: lineal; 50–70 %: cuadrática).

## Uso

```
pip install -r requirements.txt
python -m calcampo tests/datos/HgAr_HR4D0753_2023-04-24.txt --saturacion 16383
python -m pytest
```

Opciones: `--factor` (tolerancia como fracción de la resolución),
`--resolucion-esperada` (nm, de la hoja de datos), `--saturacion` (cuentas).

## Tabla de líneas

`herramientas/generar_lineas_nist.py` regenera el CSV a partir de una consulta
de NIST ASD (Hg;Ar, 200–1100 nm, aire, formato tab-delimited).

## Medición con el equipo conectado

Requisitos en el computador que tiene el espectrómetro por USB:

1. Instalar el SDK **OceanDirect** de Ocean Insight y su paquete de Python
   (`oceandirect`), según el manual MNL-1025. Comprobar con
   `python -c "from oceandirect.OceanDirectAPI import OceanDirectAPI"`.
2. `pip install -r requirements.txt`
3. Cerrar OceanView (no puede usar el equipo al mismo tiempo).

```
python -m calcampo.medir --lampara Hg-Ar                    # primer equipo USB
python -m calcampo.medir --lampara Xe --serie ST01234       # un equipo concreto
python -m calcampo.medir --lampara Hg-Ar --simulado         # sin hardware, para probar
```

El programa:

1. Lee del equipo el número de serie, el modelo, el eje de λ, los
   coeficientes vigentes, la saturación y los límites de integración.
2. Con la lámpara encendida explora el espectro (un tiempo corto y otro
   largo para encontrar también las líneas débiles).
3. Calcula para cada pico el tiempo de integración que lo deja entre
   el 80 % y el 90 % de la escala sin saturar, y los promedios para una SNR de ~300
   (con tope de 10 s por grupo). Los picos con tiempos parecidos se miden
   juntos.
4. Mide cada grupo; si un pico satura (la lámpara aún se calienta), acorta
   el tiempo y repite.
5. Pide apagar o tapar la lámpara y mide el oscuro con los mismos
   parámetros de cada grupo. Avisa si el "oscuro" tiene picos.
6. Mide cada pico en el espectro neto de su grupo, analiza y muestra el
   resultado. Guarda los espectros en `mediciones/<serie>_<fecha>/`.

Si un pico satura incluso con el tiempo mínimo, se pide atenuar la luz; el
análisis lo estima desde sus flancos (con menos peso) o lo excluye si el
ajuste no es fiable.

## App web

En el computador que tiene el espectrómetro (y OceanView cerrado):

```
python -m calcampo.web            # o --simulado para practicar sin equipo
```

Muestra la dirección para abrir desde el celular (`http://<ip>:8000`); el
celular debe estar en la misma red Wi-Fi. La primera vez Windows puede
preguntar si permite el acceso de red a Python: acepte para redes privadas.

Flujo: conectar → medir lámpara → medir oscuro → resultado (desviación por
línea, gráfico, R², coeficientes recomendados con botón Copiar y pasos para
grabarlos en OceanView) → liberar equipo, grabar coeficientes, releer →
medición de verificación. Se registran la fibra, la ranura, las horas de la
lámpara y la temperatura.

## Datos del reporte

En la ventana «Guardar reporte…» se escriben el cliente, los números de informe y certificado, las
desviaciones y la próxima calibración. Lo que falte se avisa, pero no impide guardar.

- **Dictamen:** CALIBRADO es APTO; SIN MARGEN y FUERA DE TOLERANCIA son NO APTO; NO CONCLUYENTE queda
  sin dictamen. La equivalencia está en `DICTAMENES`, en `calcampo/ficha.py`.
- **Encabezado del SGC:** código, versión, fecha y logo se cambian en esa misma ventana y se recuerdan en
  `calcampo_ajustes.json`. El logo no va en el repositorio.
- **Paquete completo:** agrega firmware, modelo y serie de la lámpara, código interno y los espectros
  originales en cuentas, un CSV por lectura y fuente, guardados junto al reporte.
- **Versión:** cada reporte indica la versión de Calcampo (`calcampo/version.py`) y su commit.

## Uso en Windows (recomendado: sin .exe)

Calcampo corre con el Python oficial (firmado por la Python Software Foundation), así que los
antivirus no lo bloquean como a un .exe nuevo, y siempre ejecuta una versión que está en GitHub.

- **Calcampo** (acceso directo → `windows\Iniciar Calcampo.cmd`): arranca la app y abre el
  navegador; la ventana muestra las direcciones para el celular. Al cerrarla se detiene.
- **Actualizar Calcampo** (→ `windows\Actualizar Calcampo.cmd`): `git pull` y pruebas.
- Crear los accesos directos: `powershell -ExecutionPolicy Bypass -File windows\crear_accesos.ps1`.
- **Computador sin Python (ni Git):** `Calcampo_portable.zip` trae el Python oficial de Windows
  (paquete NuGet de python.org) con numpy y scipy. Se descomprime y se abre `Iniciar Calcampo.cmd`;
  no instala nada ni necesita internet. Se arma con `python herramientas/armar_portable.py` desde
  cualquier sistema, y GitHub Actions lo genera y lo prueba en cada cambio (artefacto
  `Calcampo_portable-<commit>`).
- Computador nuevo: `windows\instalar.ps1` instala Git y uv (que trae su propio Python), clona el
  repositorio, prepara `.venv` con las dependencias, corre las pruebas y crea los accesos directos.
  Hace falta el SDK OceanDirect de Ocean para usar el espectrómetro.

## Ejecutable de Windows (Calcampo.exe, opcional)

GitHub Actions genera `Calcampo.exe` en cada cambio (flujo *Ejecutable de Windows*, artefacto
`Calcampo-<commit>`): corre las pruebas, arma el .exe con PyInstaller (`calcampo.spec`) y lo prueba
con el equipo simulado. Para armarlo a mano en Windows: `pip install pyinstaller` y
`pyinstaller calcampo.spec`.

Doble clic en `Calcampo.exe`: arranca la app, abre el navegador y muestra en su ventana las
direcciones para el celular; al cerrar la ventana se detiene. Reportes y ajustes quedan junto al
.exe. No necesita Python, pero sí el SDK OceanDirect instalado (lo busca en
`C:\Program Files\Ocean Optics\OceanDirect SDK\Python` o en la variable `OCEANDIRECT_SDK`).
Opciones: `--simulado`, `--puerto N`, `--no-abrir`.

## Diagnóstico

El programa avisa si no llega luz, si la fuente es continua o no es la lámpara
elegida (y sugiere cuál parece ser), si se ven líneas de un gas que la lámpara
elegida no tiene, si en una Hg-Ar faltan las líneas de Hg o de Ar, si hay luz ambiente, si el oscuro se tomó
con la lámpara encendida, si la lámpara aún se calienta o cambió de
intensidad, si hay píxeles calientes (los ignora), si el R² del ajuste se
aleja de 1 (línea mal asignada) y si el equipo entrega datos fuera de rango.

De la guía de calibración de Ocean (MNL-1015) salen el polinomio de orden 3 y
los picos sin saturar. La prioridad a las líneas prominentes sale de las listas
de Ocean (Hg-Ar: manual de la HG-1; Xe: guía de las lámparas AR-2…XE-2, solo Xe I).

## Coeficientes de fábrica

La primera vez que se conecta un espectrómetro real, Calcampo guarda sus coeficientes de longitud de
onda en `coeficientes_fabrica.json` (por número de serie). Si ya existen reportes de ese equipo, toma
los del más antiguo. Ese registro no se sobrescribe nunca: la tarjeta «Equipo» lo muestra con botones
para copiar cada valor y los pasos para volver a ingresarlos en OceanView, y el reporte lo incluye
como columna «De fábrica». Conserve este archivo al reinstalar.

Calcampo no escribe coeficientes en el equipo: el SDK OceanDirect 3.x no ofrece esa función (se
quitó en la versión 2.0.0), así que se ingresan en OceanView.
