# Calcampo

Verificación en campo de la calibración en longitud de onda de espectrómetros
Ocean Optics / Ocean Insight con una lámpara Hg-Ar.

## Estado

Paso 1 de 4: núcleo de cálculo (sin hardware).

1. **Núcleo de cálculo** ← este paso
2. Conexión al equipo con OceanDirect y medición automática por pico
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
