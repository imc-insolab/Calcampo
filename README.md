# Calcampo

Verificación en campo de la calibración en longitud de onda de espectrómetros
Ocean Optics / Ocean Insight con una lámpara Hg-Ar.

## Estado

Pasos 1 y 2 de 4: núcleo de cálculo y medición con el equipo conectado.

1. Núcleo de cálculo
2. **Conexión al equipo con OceanDirect y medición automática por pico** ← este paso
3. App web para usar desde el celular
4. Informe PDF e historial por número de serie

## Qué hace el núcleo

- Lee espectros `.txt` exportados por OceanView (coma o punto decimal) y
  recupera los coeficientes vigentes del equipo a partir del eje de λ.
- Detecta los picos y mide su centro subpíxel (ajuste gaussiano) y su FWHM.
  Un pico saturado se ajusta solo con sus flancos y se marca como
  "estimado"; si no tiene flancos suficientes, se excluye.
- Empareja los picos con las líneas Hg I / Ar I de NIST
  (`calcampo/datos/lineas_nist_hg_ar.csv`), descartando las que pueden estar
  mezcladas con una vecina según la resolución del equipo.
- Calcula la desviación de cada línea. La **tolerancia** es
  `factor × resolución`, con la resolución medida del FWHM de los propios
  picos (factor 0,5 por defecto) y comparada con la esperada si se indica.
- Recomienda **coeficientes nuevos**: ajusta una corrección sobre los
  coeficientes vigentes, de orden 0 a 3 según cuántas líneas haya
  (1 línea: desplazamiento; 2-3: lineal; 4: cuadrática; 5 o más: cúbica).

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

## Medición con el equipo conectado (paso 2)

Requisitos en el computador que tiene el espectrómetro por USB:

1. Instalar el SDK **OceanDirect** de Ocean Insight y su paquete de Python
   (`oceandirect`), según el manual MNL-1025. Comprobar con
   `python -c "from oceandirect.OceanDirectAPI import OceanDirectAPI"`.
2. `pip install -r requirements.txt`
3. Cerrar OceanView (no puede usar el equipo al mismo tiempo).

```
python -m calcampo.medir                    # primer equipo USB
python -m calcampo.medir --serie ST01234    # un equipo concreto
python -m calcampo.medir --simulado         # sin hardware, para probar
```

El programa:

1. Lee del equipo el número de serie, el modelo, el eje de λ, los
   coeficientes vigentes, la saturación y los límites de integración.
2. Con la lámpara encendida explora el espectro (un tiempo corto y otro
   largo para encontrar también las líneas débiles).
3. Calcula para cada pico el tiempo de integración que lo deja cerca del
   70 % de la escala sin saturar, y los promedios para una SNR de ~300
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
