"""Genera docs/fundamentos-tecnicos.md, docs/bibliografia.md y docs/pendientes.md.

    python herramientas/generar_documentos.py

Los supuestos y las fuentes que usa la app salen de calcampo/fundamentos.py. Aquí solo están las tareas
pendientes y las fuentes que se usan en los documentos pero no en la app. Una prueba comprueba que los tres
documentos estén al día.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from calcampo import fundamentos  # noqa: E402
from calcampo.fundamentos import FUENTES, FUNDAMENTOS, Fuente  # noqa: E402

_ANTES = "Consultada en dic. 2026 para docs/calibracion-ocean-insight.md."

FUENTES_DOCUMENTOS: dict[str, Fuente] = {
    "OCEAN_FAQ_CAL": Fuente("Calibration FAQs", "Ocean Optics", "s. f.",
                            "https://www.oceanoptics.com/faq/calibration-faqs/",
                            "la fábrica usa varias lámparas y posición subpíxel; los residuos no garantizan la "
                            "exactitud a largo plazo.", _ANTES),
    "OCEAN_ST": Fuente("ficha del espectrómetro Ocean ST", "White Bear Photonics (distribuidor)", "s. f.",
                       "https://cdn.shopify.com/s/files/1/0486/3796/8550/files/"
                       "ocean-st-product-sheet-white-bear-photonics.pdf",
                       "resolución ≈ 2,2 nm FWHM con ranura de 25 µm.", _ANTES + " Fuente secundaria."),
    "OCEAN_SOFTWARE": Fuente("Discontinued software", "Ocean Optics", "s. f.",
                             "https://www.oceanoptics.com/software/resources/discontinued-software/",
                             "las versiones antiguas publicadas de OceanDirect llegan solo hasta la 3.1.4, que tampoco "
                             "escribe coeficientes.", "Consultada el 9-dic-2026."),
    "SEABREEZE": Fuente("python-seabreeze", "A. Poehlmann y colaboradores", "s. f.",
                        "https://github.com/ap--/python-seabreeze",
                        "reconoce el SR2 y el ST, pero solo lee los coeficientes.", "Consultada el 9-dic-2026."),
    "ASTM_E275": Fuente("ASTM E275-08(2022), desempeño de espectrofotómetros UV-VIS-NIR", "ASTM", "2022",
                        "https://standards.iteh.ai/catalog/standards/astm/aca76cfe-c5b5-45e1-9ce5-c2f98cc741e1/"
                        "astm-e275-08-2022",
                        "incluye la exactitud de longitud de onda y el ancho de banda.",
                        "Solo el resumen; el texto es de pago."),
    "ASTM_E925": Fuente("ASTM E925, control periódico de espectrofotómetros con ancho de banda ≤ 2 nm", "ASTM",
                        "s. f.", None,
                        "usa ± 1,0 nm como tolerancia de ejemplo; sirve de comparación para el supuesto S-01.",
                        "Solo extractos del buscador (24-dic-2026); el texto es de pago."),
    "SHIMADZU": Fuente("FAQ: líneas de Hg y ancho de banda", "Shimadzu", "s. f.",
                       "https://www.ssi.shimadzu.com/service-support/faq/uv-vis/instrument-design/6/index.html",
                       "el triplete de 365 nm solo sirve con ancho de banda ≤ 0,5 nm.", _ANTES),
    "THERMO": Fuente("Guía de normas farmacéuticas UV-Vis, BR53063", "Thermo Fisher", "s. f.",
                     "https://assets.thermofisher.com/TFS-Assets/MSD/brochures/"
                     "BR53063-guide-pharmaceutical-standards-uv-vis-spectrophotometers.pdf",
                     "tolerancias de Ph. Eur. y USP.", _ANTES + " Fuente secundaria."),
    "ANALYTIK": Fuente("Nota técnica SPECORD", "Analytik Jena", "s. f.",
                       "https://analytik-jena.com/import/assets/12573552_TechNote_SPECORD_0001_en.pdf",
                       "criterios de USP.", _ANTES + " Fuente secundaria."),
}


@dataclass(frozen=True)
class Pendiente:
    codigo: str
    asunto: str
    detalle: str
    responsable: str


# Al cerrar una tarea se borra de aquí; los códigos no se reutilizan.
PENDIENTES: tuple[Pendiente, ...] = (
    Pendiente("P-01", "Aprobar el PR 11", "Los 12 cambios al reporte. Se fusiona solo con el «fusiona» de Insolab.",
              "Insolab"),
    Pendiente("P-02", "Aprobar el PR de esta revisión",
              "Va después del PR 11, porque parte de él.", "Insolab"),
    Pendiente("P-03", "Confirmar la frase «Regla de decisión tomada de ILAC G8»",
              "La eligió Claude para que el reporte no parezca una certificación. ILAC-G8:09/2019 describe las dos "
              "reglas de la app, así que la frase es correcta. Alternativa: no nombrar ILAC.", "Insolab"),
    Pendiente("P-04", "Completar el formato ST-FO-05", "Faltan el logo, la versión y la fecha. Se cargan en la app, "
              "no en el repositorio, que es público.", "Insolab"),
    Pendiente("P-05", "Instalar la versión nueva en COMERCIAL1", "Después de fusionar, solo con git pull.", "Claude"),
    Pendiente("P-06", "Repetir la prueba real en el SR2 con la versión nueva",
              "El ciclo completo ya se hizo dos veces el 9-dic-2026 (fuente PRUEBA_SR2), pero con una versión anterior, "
              "sin incertidumbre ni picos al 80–90 %.", "Insolab"),
    Pendiente("P-07", "Comprobar la lectura del firmware en el SR2", "Se agregó en el PR 11 y no se ha probado con un "
              "equipo real.", "Insolab"),
    Pendiente("P-08", "Probar con un ST", "Es el equipo del pedido original y no hay constancia de ninguna medición "
              "con él.", "Insolab"),
    Pendiente("P-09", "Decidir si se registra la temperatura en equipos sin control de temperatura",
              "Hoy solo se lee la del detector enfriado, y el SR2 no la dio. El manual MNL-1025 (p. 18) describe otra "
              "función para la temperatura de la placa. Propuesta: probarla en el SR2 y, si no responde, pedir la "
              "temperatura ambiente.", "Insolab"),
    Pendiente("P-10", "Decidir qué muestra el anexo del reporte al cliente",
              "Hoy muestra toda la tabla de fundamentos, sin decir cuáles son supuestos. Opciones: dejarlo así, "
              "resumirlo o indicar también los supuestos.", "Insolab"),
    Pendiente("P-11", "Leer el texto completo de las fuentes que faltan",
              "Ya se leyeron ILAC-G8, MNL-1015 y los apartados citados de la GUM. Las páginas de Ocean rechazan el "
              "acceso automático; esas, Newport y los artículos siguen comprobados por extractos o sin abrir, como "
              "indica la bibliografía.", "Claude"),
    Pendiente("P-12", "Pasar todo a la versión principal con el PR 1",
              "Al final. Antes hay que actualizar su descripción, que quedó antigua.", "Insolab"),
)

AVISO = "Este documento se genera con `python herramientas/generar_documentos.py`; no lo edite a mano."


def bibliografia() -> str:
    lineas = ["# Bibliografía de Calcampo", "", AVISO, ""]
    for titulo, fuentes in (("Fuentes que usa la app", FUENTES), ("Otras fuentes de los documentos", FUENTES_DOCUMENTOS)):
        lineas += [f"## {titulo}", "", "| Clave | Fuente | Qué dice | Para qué se usa | Cómo se comprobó |",
                   "|---|---|---|---|---|"]
        for clave, f in fuentes.items():
            usos = "; ".join(x.tema for x in FUNDAMENTOS if clave in x.fuentes) or "Documentos del proyecto"
            titulo_f = f"[{f.titulo}]({f.url})" if f.url else f.titulo
            celdas = [clave, f"{f.autor} ({f.anio}). {titulo_f}", f.dato, usos, f.consulta]
            lineas.append("| " + " | ".join(c.replace("|", "\\|") for c in celdas) + " |")
        lineas.append("")
    return "\n".join(lineas)


def pendientes() -> str:
    supuestos = sorted((f for f in FUNDAMENTOS if f.supuesto), key=lambda f: f.supuesto)
    lineas = [
        "# Pendientes de Calcampo", "",
        "Es la única lista de pendientes del proyecto. El proyecto se cierra cuando no quede ninguno y Insolab haya "
        "confirmado o cambiado todos los supuestos.", "", AVISO, "",
        "## Tareas y decisiones", "", "| Código | Asunto | Detalle | Responsable |", "|---|---|---|---|",
    ]
    lineas += [f"| {p.codigo} | {p.asunto} | {p.detalle} | {p.responsable} |" for p in PENDIENTES]
    grupos = (("Supuestos que pueden cambiar un APTO o NO APTO", True), ("Los demás supuestos", False))
    for titulo, prioridad in grupos:
        lineas += ["", f"## {titulo}", "",
                   "| Código | Tema | Valor actual | Por qué es un supuesto | Propuesta y opciones |",
                   "|---|---|---|---|---|"]
        for f in supuestos:
            if f.prioridad is prioridad:
                celdas = [f.supuesto, f.tema, f.valor, f.respaldo, f.opciones]
                lineas.append("| " + " | ".join(c.replace("|", "\\|") for c in celdas) + " |")
    return "\n".join(lineas) + "\n"


DOCUMENTOS = {
    "fundamentos-tecnicos.md": fundamentos.markdown,
    "bibliografia.md": bibliografia,
    "pendientes.md": pendientes,
}


def main() -> None:
    for nombre, generar in DOCUMENTOS.items():
        (RAIZ / "docs" / nombre).write_text(generar(), encoding="utf-8", newline="\n")
        print("docs/" + nombre)


if __name__ == "__main__":
    main()
