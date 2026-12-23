"""Estado de una verificación en campo, independiente de la interfaz.

Una sesión guía el flujo:

    conectar → medir lámpara → medir oscuro → resultado inicial
             → (el usuario ingresa los coeficientes) → releer equipo
             → medir lámpara → medir oscuro → resultado de verificación

Las mediciones tardan, así que corren en un hilo; la interfaz consulta
`estado()` para ver el avance.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

import numpy as np

from .calibracion import REGLAS_DECISION, Configuracion, Resultado, cobertura_lamparas
from .lineas import LAMPARAS, NOMBRES_LAMPARAS, normalizar_lampara
from .equipo import EquipoOceanDirect, EquipoSimulado, EspectroInvalido, SinEquipo
from . import anexos, ficha, reporte
from .fabrica import RegistroCorrupto, RegistroFabrica, mas_antiguos_en_reportes
from . import medicion as med
from .medicion import ConfigMedicion, analizar_fuentes, combinar, medir_lampara, medir_oscuro, planificar
from .version import version_completa

# Etapas
SIN_EQUIPO = "sin_equipo"
LISTO_LAMPARA = "listo_lampara"  # equipo conectado, esperando medir la lámpara
LISTO_OSCURO = "listo_oscuro"  # lámpara medida, esperando que la apaguen
TRABAJANDO = "trabajando"
RESULTADO = "resultado"
LIBERADO = "liberado"  # equipo cerrado para que el usuario ingrese los coeficientes

INICIAL = "inicial"
VERIFICACION = "verificacion"


def _f(x):
    return None if x is None else float(x)


def resultado_a_dict(r: Resultado) -> dict:
    return {
        "numero_serie": r.numero_serie,
        "veredicto": r.veredicto,
        "resolucion_medida_nm": _f(r.resolucion_medida_nm),
        "resolucion_esperada_nm": _f(r.resolucion_esperada_nm),
        "tolerancia_nm": _f(r.tolerancia_nm),
        "rms_actual_nm": _f(r.rms_actual_nm),
        "rms_nuevo_nm": _f(r.rms_nuevo_nm),
        "cobertura": _f(r.cobertura),
        "orden_correccion": r.orden_correccion,
        "r2": _f(r.r2),
        "error_estandar_nm": _f(r.error_estandar_nm),
        "coeficientes_actuales": [float(c) for c in r.coeficientes_actuales[:4]],
        "coeficientes_recomendados": (
            None if r.coeficientes_recomendados is None else [float(c) for c in r.coeficientes_recomendados[:4]]
        ),
        "lineas": [
            {
                "referencia_nm": c.referencia_nm,
                "elemento": c.elemento,
                "pixel": c.pixel,
                "medida_nm": c.medida_nm,
                "desviacion_nm": c.desviacion_nm,
                "desviacion_nueva_nm": _f(c.desviacion_nueva_nm),
                "fwhm_nm": c.fwhm_nm,
                "snr": float(c.snr),
                "estado": c.estado,
                "pasa": c.pasa,
                "u_ref_nm": c.u_ref_nm,
                "u_rep_nm": c.u_rep_nm,
                "u_res_nm": c.u_res_nm,
                "repeticiones": c.repeticiones,
                "incertidumbre_nm": _f(c.incertidumbre_nm),
                "conformidad": c.conformidad,
                "fuente": c.fuente,
            }
            for c in r.comparaciones
        ],
        "hallazgos": [{"codigo": h.codigo, "gravedad": h.gravedad, "mensaje": h.mensaje} for h in r.hallazgos],
        "avisos": list(r.avisos),
        "lampara": r.lampara,
        "rango": r.rango,
        "incertidumbre": r.incertidumbre,
        "regla_decision": r.regla_decision,
    }


NO_SE_DETECTA = "No se detecta el espectrómetro."

MENSAJE_ENCENDER = ("Encienda la lámpara de calibración, conecte la fibra y espere unos 5 minutos a que se "
                    "caliente y estabilice (Ocean indica ≈ 1 minuto para la HG-1; otras lámparas Hg-Ar tardan más). Al pulsar «Medir lámpara» se pregunta qué lámpara es.")


class Sesion:
    def __init__(self, carpeta_reportes: str | Path | None = "reportes", archivo_ajustes: str | Path | None = None,
                 archivo_fabrica: str | Path | None = None):
        # La carpeta elegida por el usuario se recuerda entre sesiones en archivo_ajustes.
        self.archivo_ajustes = None if archivo_ajustes is None else Path(archivo_ajustes)
        ajustes = self._leer_ajustes()
        self.carpetas_recientes: list[str] = ajustes.get("carpetas_recientes", [])
        guardada = ajustes.get("carpeta_reportes")
        self.carpeta_reportes = Path(carpeta_reportes or guardada or "reportes").resolve()
        self.ultimo_reporte: Path | None = None
        self.version = version_completa()
        # Encabezado del SGC (logo, código, versión y fecha del formato); se recuerda entre sesiones
        self.formato = ficha.formato_guardado(ajustes)
        # Cliente, números, desviaciones y «Paquete completo»: los escribe el técnico
        self.informe = ficha.informe_vacio()
        # Espectros originales por lectura, para el anexo: {n: [(lámpara, datos)]}
        self.crudos: dict[int, list[tuple[str, dict]]] = {}
        self._crudos_fuentes: list[tuple[str, dict]] = []  # los de la lectura en curso
        # Coeficientes de fábrica por número de serie (persistente; nunca se sobrescribe)
        self.fabrica = None if archivo_fabrica is None else RegistroFabrica(archivo_fabrica)
        self.aviso_fabrica: str | None = None
        self.numero_reporte: str | None = None
        self._candado = threading.Lock()
        self.equipo = None
        self.simulado = False
        self.etapa = SIN_EQUIPO
        self.tipo = INICIAL
        self.mensaje = "Conecte el espectrómetro."
        self.error: str | None = None
        self.plan = None
        self.medicion = None
        # Fuentes de luz medidas en la lectura en curso: (lámpara, Medicion). Con varias, sus líneas
        # se combinan en un único ajuste.
        self.fuentes: list[tuple[str, object]] = []
        self.agregando = False  # se está midiendo otra fuente para la misma lectura
        self.resultados: dict[str, dict] = {}
        # Todas las lecturas de la sesión, en orden: la primera es el "antes" y la última el "después"
        # (cada cambio de coeficientes seguido de una lectura nueva agrega una).
        self.lecturas: list[dict] = []
        self.seleccion: list[int] | None = None  # lecturas elegidas para el reporte (None = todas)
        self.reporte_pendiente = False  # hay cambios que no se han guardado en el reporte
        self.espectros: dict[str, dict] = {}
        self.config = Configuracion()
        # Lámpara que tiene el cliente: se pregunta antes de la primera medición (None = sin elegir)
        self.lampara: str | None = None
        self.config_medicion = ConfigMedicion()
        self._serie_config: str | None = None  # equipo para el que vale config_medicion
        self._config_plan = self.config_medicion  # la usada en la medición en curso
        self._correcciones = {"aplicadas": {}, "avisos": []}
        # Condiciones de la medición (Ocean atribuye la deriva al tiempo y al ambiente)
        self.condiciones = {"fibra": "", "ranura": "", "horas_lampara": None, "temperatura_ambiente_c": None,
                            "responsable": "", "observaciones": ""}
        self._hilo: threading.Thread | None = None
        self.resoluciones: dict[str, dict] = {}  # por número de serie
        self._vivo = {"n": 0, "cuentas": None, "tiempo_us": None, "promedios": None, "hora": None}

    # -- espectro en tiempo real -----------------------------------------
    def _observar(self, equipo):
        """Registra cada espectro que adquiere el equipo, para mostrarlo en vivo."""
        configurar, adquirir = equipo.configurar, equipo.adquirir
        ajustes = {}

        def configurar_obs(tiempo_us, promedios):
            ajustes.update(tiempo_us=int(tiempo_us), promedios=int(promedios))
            configurar(tiempo_us, promedios)

        def adquirir_obs():
            y = adquirir()
            self._vivo = {"n": self._vivo["n"] + 1, "cuentas": y, "hora": datetime.now().isoformat(timespec="seconds"),
                          "tiempo_us": ajustes.get("tiempo_us"), "promedios": ajustes.get("promedios")}
            return y

        equipo.configurar, equipo.adquirir = configurar_obs, adquirir_obs
        return equipo

    def en_vivo(self, puntos: int = 700) -> dict:
        v = self._vivo
        datos = {"n": v["n"], "adquiriendo": self.etapa == TRABAJANDO, "mensaje": self.mensaje,
                 "tiempo_ms": None if v["tiempo_us"] is None else v["tiempo_us"] / 1000,
                 "promedios": v["promedios"], "hora": v["hora"]}
        if v["cuentas"] is None or not self.equipo:
            return datos
        y = np.asarray(v["cuentas"], float)
        lam = self.equipo.info.longitudes_onda
        paso = max(1, len(y) // puntos)
        idx = np.arange(0, len(y), paso)
        datos.update({
            "saturacion": float(self.equipo.info.saturacion),
            "maximo": float(y.max()),
            "lambda_nm": [round(float(lam[i]), 2) for i in idx],
            "cuentas": [round(float(y[i: i + paso].max()), 1) for i in idx],
        })
        return datos

    # -- consulta -------------------------------------------------------
    def estado(self) -> dict:
        info = self.equipo.info if self.equipo else None
        return {
            "etapa": self.etapa,
            "tipo": self.tipo,
            "mensaje": self.mensaje,
            "error": self.error,
            "simulado": self.simulado,
            "equipo": None if info is None else {
                "numero_serie": info.numero_serie,
                "modelo": info.modelo,
                "n_pixeles": info.n_pixeles,
                "rango_nm": [float(info.longitudes_onda.min()), float(info.longitudes_onda.max())],
                "coeficientes": [float(c) for c in info.coeficientes[:4]],
                "saturacion": info.saturacion,
                "avisos": list(info.avisos),
                "firmware": info.firmware,
                "lamparas_cobertura": self._cobertura_lamparas(info),
            },
            "resolucion": None if info is None else self._resolucion(info),
            "grupos": [] if not self.plan else [
                {"tiempo_ms": g.tiempo_us / 1000, "promedios": g.promedios, "picos": len(g.pixeles_picos)}
                for g in self.plan.grupos
            ],
            "lampara": self.lampara,
            "fuentes": [l for l, _ in self.fuentes],
            "agregando": self.agregando,
            "lampara_inicial": (self.resultados.get(INICIAL) or {}).get("lampara"),
            "lamparas": [{"clave": k, "nombre": NOMBRES_LAMPARAS[k], "elementos": list(v)} for k, v in LAMPARAS.items()],
            "config": {
                "factor_tolerancia": self.config.factor_tolerancia,
                "resolucion_esperada_nm": self.config.resolucion_esperada_nm,
                "regla_decision": self.config.regla_decision,
                "reglas_decision": REGLAS_DECISION,
            },
            "adquisicion": self._adquisicion(info),
            "condiciones": self.condiciones,
            "version": self.version,
            "informe": self.informe,
            "formato": {**{k: v for k, v in self.formato.items() if k != "logo"}, "con_logo": bool(self.formato["logo"])},
            "dictamenes": {k: v[0] for k, v in ficha.DICTAMENES.items()},
            "lamparas_usadas": self._lamparas_usadas(self.lecturas),
            "resultados": self.resultados,
            "coeficientes_cambiados": self._coeficientes_cambiados(),
            "numero_reporte": self.numero_reporte,
            "carpeta_reportes": str(self.carpeta_reportes),
            "carpetas_recientes": self.carpetas_recientes,
            "ultimo_reporte": None if self.ultimo_reporte is None else str(self.ultimo_reporte),
            "reporte_pendiente": self.reporte_pendiente,
            "coeficientes_fabrica": self.coeficientes_fabrica(),
            "aviso_fabrica": self.aviso_fabrica,
            "lecturas": [self._resumen_lectura(l) for l in self.lecturas],
            "seleccion": self.seleccion,
            "historial": [] if info is None else reporte.historial(self.carpeta_reportes, info.numero_serie)[:5],
        }

    # -- reporte --------------------------------------------------------
    def elegir_lecturas(self, numeros) -> None:
        """Lecturas que van en el reporte (números de lectura); None o vacío = todas."""
        if numeros is None:
            self.seleccion = None
            return
        validos = {l["n"] for l in self.lecturas}
        elegidas = sorted({int(n) for n in numeros} & validos)
        if self.lecturas and not elegidas:
            raise ValueError("Elija al menos una lectura para el reporte")
        self.seleccion = None if set(elegidas) == validos else elegidas
        self.reporte_pendiente = True

    def lecturas_del_reporte(self) -> list[dict]:
        if not self.seleccion:
            return self.lecturas
        return [l for l in self.lecturas if l["n"] in self.seleccion]

    @staticmethod
    def _lamparas_usadas(lecturas: list[dict]) -> list[str]:
        return list(dict.fromkeys(f for l in lecturas for f in l["resultado"].get("fuentes", [])))

    def datos_reporte(self) -> dict | None:
        if not self.resultados or not self.equipo:
            return None
        estado = self.estado()
        equipo = estado["equipo"]
        firmware = equipo.pop("firmware")  # solo va en el reporte con «Paquete completo»
        lecturas = self.lecturas_del_reporte()
        resultados = self.resultados
        if lecturas:  # coherente con la selección: la primera es el antes y la última el después
            resultados = {"inicial": lecturas[0]["resultado"]}
            if len(lecturas) > 1:
                resultados["verificacion"] = lecturas[-1]["resultado"]
        completo = self.informe["paquete_completo"]
        paquete = None
        if completo:
            paquete = {
                "firmware": firmware or self.informe["firmware"],
                "firmware_leido": bool(firmware),
                "codigo_interno": self.informe["codigo_interno"],
                "lamparas": [{"lampara": l, **self.informe["lamparas"].get(l, {"modelo": "", "serie": ""})}
                             for l in self._lamparas_usadas(lecturas)],
                "anexos": self._anexos()[0],
            }
        return {
            "version_calcampo": self.version,
            "formato": dict(self.formato),
            "informe": {k: v for k, v in self.informe.items() if k not in ("firmware", "codigo_interno", "lamparas")},
            "paquete": paquete,
            "numero_reporte": self.numero_reporte,
            "fecha_reporte": datetime.now().isoformat(timespec="seconds"),
            "equipo": equipo,
            "resolucion": estado["resolucion"],
            "condiciones": dict(self.condiciones),
            "lampara": resultados["inicial"].get("lampara") or self.lampara,
            "factor_tolerancia": self.config.factor_tolerancia,
            "resultados": resultados,
            "espectros": {} if lecturas else self.espectros,
            "lecturas": lecturas,
            "lecturas_sesion": len(self.lecturas),
            "coeficientes_fabrica": self.coeficientes_fabrica(),
            "simulado": self.simulado,
        }

    def _anexos(self) -> tuple[list[dict], dict[str, bytes]]:
        return anexos.crear(self.numero_reporte, self.crudos, [l["n"] for l in self.lecturas_del_reporte()])

    def html_reporte(self) -> str | None:
        datos = self.datos_reporte()
        return None if datos is None else reporte.generar_html(datos)

    def guardar_reporte(self) -> Path | None:
        datos = self.datos_reporte()
        if datos is None:
            return None
        try:
            self.ultimo_reporte = reporte.guardar(
                datos, self.carpeta_reportes, self._anexos()[1] if datos["paquete"] else None)
            self.reporte_pendiente = False
            return self.ultimo_reporte
        except OSError as e:
            self.error = f"No se pudo guardar el reporte: {e}"
            return None

    # -- carpeta de reportes ----------------------------------------------
    def _leer_ajustes(self) -> dict:
        if self.archivo_ajustes is None or not self.archivo_ajustes.is_file():
            return {}
        try:
            return json.loads(self.archivo_ajustes.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _guardar_ajustes(self, **cambios) -> None:
        """Recuerda ajustes para la próxima vez, sin tocar los demás."""
        if self.archivo_ajustes is None:
            return
        try:
            self.archivo_ajustes.write_text(json.dumps({**self._leer_ajustes(), **cambios}, ensure_ascii=False, indent=1),
                                            encoding="utf-8")
        except OSError:
            pass  # no impide guardar el reporte; solo no se recordará

    def cambiar_carpeta_reportes(self, ruta: str) -> Path:
        """Fija la carpeta (en el computador que corre la app) donde se guardan los reportes.

        La crea si no existe, comprueba que se pueda escribir, la recuerda para la próxima vez
        y, si ya hay un resultado, guarda allí el reporte actual."""
        texto = str(ruta or "").strip().strip('"')
        if not texto:
            raise ValueError("Escriba la carpeta donde guardar el reporte")
        carpeta = Path(os.path.expandvars(os.path.expanduser(texto)))
        if not carpeta.is_absolute():
            carpeta = self.carpeta_reportes.parent / carpeta
        carpeta = carpeta.resolve()
        try:
            carpeta.mkdir(parents=True, exist_ok=True)
            prueba = carpeta / ".calcampo_prueba"
            prueba.write_text("ok", encoding="utf-8")
            prueba.unlink()
        except OSError as e:
            raise ValueError(f"No se puede guardar en {carpeta}: {e.strerror or e}") from None
        self.carpeta_reportes = carpeta
        self.carpetas_recientes = ([str(carpeta)] + [c for c in self.carpetas_recientes if c != str(carpeta)])[:6]
        self._guardar_ajustes(carpeta_reportes=str(carpeta), carpetas_recientes=self.carpetas_recientes)
        return carpeta  # el reporte solo se guarda cuando el usuario lo pide (guardar_reporte_pedido)

    def guardar_reporte_pedido(self) -> Path:
        """Guarda el reporte porque el usuario lo pidió con el botón (nunca se guarda solo)."""
        with self._candado:
            self._exigir_libre()
            if not self.resultados:
                raise RuntimeError("Todavía no hay mediciones para el reporte")
            self.error = None
            ruta = self.guardar_reporte()
            if ruta is None:
                raise RuntimeError(self.error or "No se pudo guardar el reporte")
            return ruta

    @staticmethod
    def _resumen_lectura(l: dict) -> dict:
        r = l["resultado"]
        return {"n": l["n"], "tipo": l["tipo"], "fecha": r.get("fecha"), "veredicto": r.get("veredicto"),
                "rms_nm": r.get("rms_actual_nm"), "coeficientes": l["coeficientes_equipo"]}

    # -- parámetros de adquisición ----------------------------------------
    def _adquisicion(self, info) -> dict:
        reco = med.recomendada(info)
        return {
            "config": med.config_a_dict(self.config_medicion),
            "recomendada": med.config_a_dict(reco),
            "es_recomendada": med.config_a_dict(self.config_medicion) == med.config_a_dict(reco),
            "fijos": med.AJUSTES_FIJOS,
            "tiempo_equipo_ms": None if info is None else [info.tiempo_min_us / 1000, info.tiempo_max_us / 1000],
        }

    def configurar_adquisicion(self, datos: dict | None = None, recomendada: bool = False):
        """Cambia los parámetros de adquisición (o vuelve a los recomendados para el equipo)."""
        with self._candado:
            self._exigir_libre()
            info = self.equipo.info if self.equipo else None
            if recomendada:
                self.config_medicion = med.recomendada(info)
            else:
                self.config_medicion = med.config_desde_dict(datos or {}, self.config_medicion, info)
            self._serie_config = None if info is None else info.numero_serie
            if self.etapa == LISTO_OSCURO:  # la lámpara se midió con los parámetros anteriores
                self.plan = None
                self.etapa = LISTO_LAMPARA
                self.mensaje = "Parámetros de adquisición cambiados: mida de nuevo la lámpara."

    def _resolucion(self, info) -> dict:
        """Resolución del equipo: la medida con la lámpara y, mientras tanto, el límite por píxeles."""
        lam = info.longitudes_onda
        dispersion = float(abs(lam[-1] - lam[0]) / max(len(lam) - 1, 1))
        datos = {
            "dispersion_nm_px": dispersion,
            # Ocean: la línea más fina ocupa ≈ 3,0 píxeles (ranura de 5 µm); ver fundamentos.py.
            "limite_pixeles_nm": 3.0 * dispersion,
            "medida": self.resoluciones.get(info.numero_serie),
        }
        return datos

    def _cobertura_lamparas(self, info) -> list[dict]:
        """Qué cubre cada lámpara en este equipo (se calcula una vez por equipo y resolución)."""
        medida = self.resoluciones.get(info.numero_serie)
        resol = medida["fwhm_nm"] if medida else self._resolucion(info)["limite_pixeles_nm"]
        clave = (info.numero_serie, round(float(resol), 3), tuple(float(c) for c in info.coeficientes[:4]))
        if getattr(self, "_cache_cobertura", (None,))[0] != clave:
            self._cache_cobertura = (clave, cobertura_lamparas(info.longitudes_onda, resol))
        return self._cache_cobertura[1]

    def _registrar_resolucion(self, resultado) -> None:
        lineas = [c for c in resultado.comparaciones if c.estado == "normal"]
        if not lineas or resultado.resolucion_medida_nm is None:
            return
        fwhm = np.array([c.fwhm_nm for c in lineas])
        ref = np.array([c.referencia_nm for c in lineas])
        self.resoluciones[self.equipo.info.numero_serie] = {
            "fwhm_nm": float(resultado.resolucion_medida_nm),
            "fwhm_min_nm": float(fwhm.min()),
            "fwhm_max_nm": float(fwhm.max()),
            "lineas": int(len(lineas)),
            "rango_nm": [float(ref.min()), float(ref.max())],
            "por_linea": [{"referencia_nm": float(r), "fwhm_nm": float(f)} for r, f in zip(ref, fwhm)],
            "fecha": datetime.now().isoformat(timespec="seconds"),
        }

    def espectro(self, tipo: str) -> dict | None:
        return self.espectros.get(tipo)

    def _coeficientes_cambiados(self):
        """En la verificación: ¿el equipo tiene ya los coeficientes recomendados?"""
        inicial = self.resultados.get(INICIAL)
        if not inicial or not inicial["coeficientes_recomendados"] or not self.equipo:
            return None
        actuales = np.asarray(self.equipo.info.coeficientes[:4], float)
        recomendados = np.asarray(inicial["coeficientes_recomendados"], float)
        p = np.arange(self.equipo.info.n_pixeles)
        diferencia = np.polynomial.polynomial.polyval(p, actuales) - np.polynomial.polynomial.polyval(p, recomendados)
        return bool(np.abs(diferencia).max() < 0.01)

    # -- acciones -------------------------------------------------------
    def configurar(self, factor_tolerancia=None, resolucion_esperada_nm=None, condiciones=None,
                   regla_decision=None):
        with self._candado:
            if regla_decision is not None:
                if regla_decision not in REGLAS_DECISION:
                    raise ValueError("Regla de decisión desconocida")
                self.config.regla_decision = regla_decision
            for clave, valor in (condiciones or {}).items():
                if clave in ("fibra", "ranura", "responsable"):
                    self.condiciones[clave] = str(valor or "")[:80]
                elif clave == "observaciones":
                    self.condiciones[clave] = str(valor or "")[:1000]
                elif clave in ("horas_lampara", "temperatura_ambiente_c"):
                    self.condiciones[clave] = None if valor in (None, "") else float(valor)
            if factor_tolerancia is not None:
                if not 0.05 <= float(factor_tolerancia) <= 5:
                    raise ValueError("El factor de tolerancia debe estar entre 0,05 y 5")
                self.config.factor_tolerancia = float(factor_tolerancia)
            if resolucion_esperada_nm is not None:
                valor = float(resolucion_esperada_nm)
                self.config.resolucion_esperada_nm = valor if valor > 0 else None
        if condiciones and self.resultados:
            self.reporte_pendiente = True

    def configurar_informe(self, informe: dict | None = None, formato: dict | None = None) -> None:
        """Datos del reporte que escribe el técnico y encabezado del SGC."""
        with self._candado:
            nuevo_informe = ficha.actualizar_informe(self.informe, informe or {})
            nuevo_formato = ficha.actualizar_formato(self.formato, formato or {})
            if (nuevo_informe, nuevo_formato) == (self.informe, self.formato):
                return
            self.informe = nuevo_informe
            if nuevo_formato != self.formato:
                self.formato = nuevo_formato
                self._guardar_ajustes(formato_sgc=nuevo_formato)
            if self.resultados:
                self.reporte_pendiente = True

    def conectar(self, simulado: bool = False, numero_serie: str | None = None, **opciones_simulador):
        with self._candado:
            self._exigir_libre()
            self._cerrar()
            try:
                if simulado:
                    opciones = {"coef_equipo": (340.4, 0.36, -1.5e-5, -1.0e-9)}
                    opciones.update(opciones_simulador)
                    self.equipo = self._observar(EquipoSimulado(**opciones))
                else:
                    self.equipo = self._observar(EquipoOceanDirect(numero_serie))
            except Exception as e:  # al usuario solo se le dice que no hay equipo; el detalle va al registro
                print(f"[calcampo] No se pudo conectar: {type(e).__name__}: {e}", file=sys.stderr)
                self.etapa, self.error, self.mensaje = SIN_EQUIPO, NO_SE_DETECTA, NO_SE_DETECTA
                return
            self.simulado = simulado
            self.error = None
            # Por defecto, la configuración recomendada para este equipo; se conserva la del usuario
            # si se reconecta el mismo equipo (por ejemplo, al releer los coeficientes).
            if self._serie_config != self.equipo.info.numero_serie:
                self.lampara = None  # otro equipo, quizá otro cliente: se vuelve a preguntar
                self.informe = ficha.informe_vacio()
                self.config_medicion = med.recomendada(self.equipo.info)
                self._serie_config = self.equipo.info.numero_serie
            self.etapa = LISTO_LAMPARA
            self.mensaje = MENSAJE_ENCENDER
            self._registrar_fabrica()

    def _registrar_fabrica(self) -> None:
        """La primera vez que se conecta un equipo, guarda sus coeficientes como «de fábrica»."""
        self.aviso_fabrica = None
        if self.fabrica is None or not self.equipo or self.simulado:
            return
        info = self.equipo.info
        try:
            if self.fabrica.obtener(info.numero_serie) is not None:
                return
            antiguos = mas_antiguos_en_reportes(self.carpeta_reportes, info.numero_serie)
            if antiguos:
                coef, fecha = antiguos
                origen = f"reporte más antiguo de Calcampo ({fecha.replace('T', ' ')})"
            else:
                coef, fecha, origen = info.coeficientes[:4], None, "primera conexión con Calcampo"
            self.fabrica.registrar(info.numero_serie, coef, info.modelo, info.n_pixeles, origen, fecha)
        except (RegistroCorrupto, OSError) as e:
            self.aviso_fabrica = str(e)

    def coeficientes_fabrica(self) -> dict | None:
        if self.fabrica is None or not self.equipo:
            return None
        try:
            registro = self.fabrica.obtener(self.equipo.info.numero_serie)
        except RegistroCorrupto:
            return None
        if registro is None:
            return None
        actuales = np.asarray(self.equipo.info.coeficientes[:4], float)
        p = np.arange(self.equipo.info.n_pixeles)
        dif = np.abs(np.polynomial.polynomial.polyval(p, actuales)
                     - np.polynomial.polynomial.polyval(p, np.asarray(registro["coeficientes"], float))).max()
        return dict(registro, diferencia_max_nm=float(dif), iguales=bool(dif < 1e-6))

    def liberar(self):
        """Cierra el equipo para que otro programa pueda escribir los coeficientes."""
        with self._candado:
            self._exigir_libre()
            if not self.equipo:
                raise RuntimeError("No hay equipo conectado")
            self._serie_liberada = self.equipo.info.numero_serie
            if not self.simulado:
                self.equipo.cerrar()
            self.etapa = LIBERADO
            self.mensaje = ("Equipo liberado. Ingrese los coeficientes recomendados con el programa de Ocean "
                            "(por ejemplo OceanView), ciérrelo y pulse «Releer coeficientes».")

    def releer_equipo(self):
        """Reabre el equipo para leer los coeficientes nuevos (para la verificación)."""
        if not self.equipo:
            raise RuntimeError("No hay equipo conectado")
        serie, simulado = self.equipo.info.numero_serie, self.simulado
        if simulado:
            # El simulador "recibe" los coeficientes recomendados como si el usuario los hubiera ingresado.
            inicial = self.resultados.get(INICIAL)
            reales = self.equipo.coef_reales
            coef = inicial["coeficientes_recomendados"] if inicial and inicial["coeficientes_recomendados"] else None
            with self._candado:
                self._exigir_libre()
                self.equipo = self._observar(EquipoSimulado(coef_reales=reales, coef_equipo=coef or reales))
        else:
            if self.etapa != LIBERADO:
                self.liberar()
            self.etapa = SIN_EQUIPO
            self.equipo = None
            self.conectar(False, serie)
        with self._candado:
            self.resultados.pop(VERIFICACION, None)
            self.espectros.pop(VERIFICACION, None)
            if self.equipo:
                self.tipo = VERIFICACION
                self.etapa = LISTO_LAMPARA
                self.plan = None
                self.mensaje = "Coeficientes releídos. Encienda la lámpara y mida para verificar."

    def nueva_verificacion(self):
        """Vuelve a empezar desde la medición inicial con el mismo equipo."""
        with self._candado:
            self._exigir_libre()
            self.tipo = INICIAL
            self.numero_reporte = None
            self.ultimo_reporte = None
            self.reporte_pendiente = False
            self.lecturas.clear()
            self.crudos.clear()
            self.informe = ficha.informe_siguiente(self.informe)
            self.lampara = None  # se vuelve a preguntar
            self.seleccion = None
            self.resultados.clear()
            self.espectros.clear()
            self.plan = None
            self.etapa = LISTO_LAMPARA if self.equipo else SIN_EQUIPO
            self.mensaje = MENSAJE_ENCENDER

    def elegir_lampara(self, lampara: str) -> None:
        """Lámpara de calibración que tiene el cliente; solo se usan las líneas de sus elementos."""
        with self._candado:
            self._exigir_libre()
            self.lampara = normalizar_lampara(lampara)
            self.config.lampara = self.lampara

    def agregar_fuente(self) -> None:
        """Prepara la medición de otra fuente de luz para la misma lectura (se combinan las líneas)."""
        with self._candado:
            if self.etapa != RESULTADO or not self.fuentes:
                raise RuntimeError("Primero termine la medición de una fuente de luz")
            self.agregando = True
            self.lampara = None  # se pregunta cuál es la nueva fuente
            self.plan = None
            self.error = None
            self.etapa = LISTO_LAMPARA
            self.mensaje = ("Cambie la fuente de luz: conecte la fibra a la otra lámpara, enciéndala y espere unos "
                            "5 minutos. Al pulsar «Medir lámpara» se pregunta cuál es. Ya medidas: "
                            + ", ".join(l for l, _ in self.fuentes) + ".")

    def cancelar_fuente(self) -> None:
        """Vuelve al resultado sin agregar otra fuente."""
        with self._candado:
            self._exigir_libre()
            if not self.agregando:
                return
            self.agregando = False
            self.lampara = self.fuentes[-1][0] if self.fuentes else self.lampara
            self.plan = None
            self.etapa = RESULTADO if self.resultados.get(self.tipo) else LISTO_LAMPARA
            self.mensaje = "Medición terminada. Guarde el reporte con el botón cuando quiera."

    def medir_lampara(self, esperar: bool = False):
        if self.lampara is None:
            raise ValueError("Indique qué lámpara de calibración tiene (Hg-Ar, Hg, Ar o Xe) antes de medir.")
        self._lanzar(LISTO_LAMPARA, self._tarea_lampara, "Midiendo la lámpara…", esperar)

    def medir_oscuro(self, esperar: bool = False):
        self._lanzar(LISTO_OSCURO, self._tarea_oscuro, "Midiendo el oscuro…", esperar)

    # -- internos -------------------------------------------------------
    def _exigir_libre(self):
        if self.etapa == TRABAJANDO:
            raise RuntimeError("Hay una medición en curso")

    def _cerrar(self):
        if self.equipo:
            self.equipo.cerrar()
        self.equipo = None
        self.plan = None
        self.etapa = SIN_EQUIPO

    def _lanzar(self, etapa_requerida, tarea, mensaje, esperar):
        with self._candado:
            if self.etapa != etapa_requerida:
                raise RuntimeError(f"No se puede hacer esto en la etapa '{self.etapa}'")
            anterior = self.etapa
            self.etapa, self.mensaje, self.error = TRABAJANDO, mensaje, None

        def correr():
            try:
                tarea()
            except (EspectroInvalido, RuntimeError, ValueError) as e:
                self.etapa, self.error = anterior, str(e)
                self.mensaje = "La medición falló."
            except Exception as e:  # cualquier fallo del SDK no debe dejar la sesión colgada
                traceback.print_exc()
                self.etapa, self.error = anterior, f"Error inesperado: {e}"
                self.mensaje = "La medición falló."

        self._hilo = threading.Thread(target=correr, daemon=True)
        self._hilo.start()
        if esperar:
            self._hilo.join()

    def _tarea_lampara(self):
        if not self.agregando:
            self.fuentes = []  # lectura nueva: se empieza con esta fuente
            self._crudos_fuentes = []
        self._config_plan = ConfigMedicion(**med.config_a_dict(self.config_medicion))
        self.config.lampara = self.lampara
        if self.simulado:  # el simulador emite las líneas de la lámpara elegida
            self.equipo.cambiar_lampara(self.lampara)
        c = self._config_plan
        self._correcciones = self.equipo.aplicar_correcciones(c.correccion_oscuro_electrico,
                                                              c.correccion_no_linealidad, c.boxcar)
        plan = planificar(self.equipo, self._config_plan)
        plan.avisos[:0] = self._correcciones["avisos"]
        if not plan.grupos and self.agregando:  # no se pierde el resultado de las fuentes ya medidas
            self.plan = None
            self.etapa = LISTO_LAMPARA
            self.error = " ".join([h.mensaje for h in plan.hallazgos] + plan.avisos) or "No se encontraron picos."
            self.mensaje = "No se pudo medir esta fuente: revise los mensajes, o cancele para quedarse con el resultado anterior."
            return
        if not plan.grupos:
            self.plan = None
            self.resultados[self.tipo] = {
                "veredicto": "no_concluyente", "lineas": [], "coeficientes_recomendados": None,
                "coeficientes_actuales": [float(c) for c in self.equipo.info.coeficientes[:4]],
                "hallazgos": [{"codigo": h.codigo, "gravedad": h.gravedad, "mensaje": h.mensaje} for h in plan.hallazgos],
                "avisos": plan.avisos, "numero_serie": self.equipo.info.numero_serie, "lampara": self.lampara,
            }
            self.etapa = LISTO_LAMPARA
            self.mensaje = "No se pudo medir: revise los mensajes y repita."
            return
        medir_lampara(self.equipo, plan, self._config_plan)
        self.plan = plan
        self.etapa = LISTO_OSCURO
        self.mensaje = "Lámpara medida. Apague o tape la lámpara (sin desconectar la fibra) y mida el oscuro."

    def _tarea_oscuro(self):
        if self.simulado:
            self.equipo.lampara_encendida = False
        try:
            medir_oscuro(self.equipo, self.plan)
        finally:
            if self.simulado:
                self.equipo.lampara_encendida = True
        medicion = combinar(self.equipo, self.plan, self._config_plan)
        # Medir otra vez la misma lámpara la reemplaza; una distinta se suma.
        self.fuentes = [f for f in self.fuentes if f[0] != self.lampara] + [(self.lampara, medicion)]
        resultado = analizar_fuentes(self.fuentes, self.config)
        self._registrar_resolucion(resultado)
        datos = resultado_a_dict(resultado)
        datos["fecha"] = datetime.now().isoformat(timespec="seconds")
        self._crudos_fuentes = [c for c in self._crudos_fuentes if c[0] != self.lampara] + [
            (self.lampara, anexos.capturar(self.equipo.info, self.plan, self._correcciones["aplicadas"], datos["fecha"]))]
        datos["version_calcampo"] = self.version
        datos["fuentes"] = [l for l, _ in self.fuentes]
        datos["grupos"] = [dict(g, fuente=l) for l, m in self.fuentes for g in m.espectro.metadatos["grupos"]]
        reco = med.config_a_dict(med.recomendada(self.equipo.info))
        usada = med.config_a_dict(self._config_plan)
        datos["adquisicion"] = dict(config=usada, recomendada=reco, es_recomendada=usada == reco,
                                    fijos=med.AJUSTES_FIJOS,
                                    correcciones_aplicadas=self._correcciones["aplicadas"],
                                    exploracion_ms=self.plan.exploracion_tiempo_us / 1000,
                                    tiempo_total_s=round(sum(g["tiempo_us"] * g["promedios"] * g.get("repeticiones", 1)
                                                               for g in datos["grupos"]) / 1e6, 2))
        # Se muestran solo los grupos con picos usados en la calibración (el tiempo total incluye todos)
        datos["grupos"] = med.grupos_usados(datos["lineas"], datos["grupos"])
        datos["condiciones"] = dict(self.condiciones, temperatura_equipo_c=self.equipo.temperatura_c())
        self.resultados[self.tipo] = datos
        self.espectros[self.tipo] = self._espectro_para_grafico([m for _, m in self.fuentes])
        lectura = {"n": len(self.lecturas) + 1, "tipo": self.tipo, "resultado": datos,
                   "coeficientes_equipo": [float(c) for c in self.equipo.info.coeficientes[:4]],
                   "espectro": self.espectros[self.tipo]}
        if self.agregando and self.lecturas and self.lecturas[-1]["tipo"] == self.tipo:
            lectura["n"] = self.lecturas[-1]["n"]
            self.lecturas[-1] = lectura  # la misma lectura, ahora con una fuente más
        else:
            self.lecturas.append(lectura)
        self.crudos[lectura["n"]] = list(self._crudos_fuentes)
        self.agregando = False
        self.medicion = medicion
        if self.numero_reporte is None:
            self.numero_reporte = reporte.numero_nuevo(self.equipo.info.numero_serie)
        self.reporte_pendiente = True  # se guarda solo con el botón
        self.mensaje = "Medición terminada. Guarde el reporte con el botón cuando quiera."
        self.etapa = RESULTADO

    def _espectro_para_grafico(self, mediciones) -> dict:
        """Espectro neto normalizado por grupo (de todas las fuentes), reducido a ~800 puntos."""
        mediciones = mediciones if isinstance(mediciones, list) else [mediciones]
        lam = mediciones[0].espectro.longitudes_onda
        compuesto = np.zeros(len(lam))
        for g in (g for m in mediciones for g in m.grupos):
            neto = g.neto / max(g.tiempo_us, 1)
            compuesto = np.maximum(compuesto, neto)
        compuesto = compuesto / max(compuesto.max(), 1e-12)
        paso = max(1, len(lam) // 800)
        idx = np.arange(0, len(lam), paso)
        # Conserva los máximos locales al reducir
        y = np.array([compuesto[i: i + paso].max() for i in idx])
        return {"lambda_nm": [round(float(v), 3) for v in lam[idx]], "intensidad": [round(float(v), 4) for v in y]}
