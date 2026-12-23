"""Acceso al espectrómetro.

`Equipo` es la interfaz que usa el resto del programa. Hay dos
implementaciones:

- `EquipoOceanDirect`: un equipo real por USB con el SDK OceanDirect
  (paquete de Python `oceandirect`, que se instala con el SDK de Ocean).
- `EquipoSimulado`: una lámpara de calibración simulada (Hg-Ar por defecto), para probar sin hardware.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .espectro import coeficientes_desde_eje, evaluar_polinomio
from .lineas import LAMPARA_POR_DEFECTO, cargar_lineas


@dataclass
class InfoEquipo:
    numero_serie: str
    modelo: str
    n_pixeles: int
    longitudes_onda: np.ndarray  # eje que da el equipo con sus coeficientes vigentes
    coeficientes: np.ndarray  # (c0, c1, c2, c3) vigentes
    saturacion: float  # cuentas máximas del detector
    tiempo_min_us: int
    tiempo_max_us: int
    tiempo_incremento_us: int = 1
    avisos: tuple[str, ...] = ()
    firmware: str = ""  # vacío si el equipo no lo informa


class Equipo:
    """Interfaz mínima de un espectrómetro."""

    info: InfoEquipo

    def configurar(self, tiempo_us: int, promedios: int) -> None:
        raise NotImplementedError

    def adquirir(self) -> np.ndarray:
        """Un espectro crudo (cuentas, promediado según `configurar`)."""
        raise NotImplementedError

    def cerrar(self) -> None:
        pass

    # Correcciones del propio equipo: el usuario las elige antes de medir (por defecto, apagadas).
    correcciones = {"oscuro_electrico": False, "no_linealidad": False, "boxcar": 0}

    def aplicar_correcciones(self, oscuro_electrico: bool, no_linealidad: bool, boxcar: int) -> dict:
        """Activa o desactiva las correcciones del equipo. Devuelve lo que quedó aplicado
        (None si el equipo no admite esa corrección) y una lista de avisos."""
        self.correcciones = {"oscuro_electrico": bool(oscuro_electrico), "no_linealidad": bool(no_linealidad),
                             "boxcar": int(boxcar)}
        return {"aplicadas": dict(self.correcciones), "avisos": []}

    def temperatura_c(self) -> float | None:
        """Temperatura del equipo, si la informa."""
        return None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.cerrar()


class SinEquipo(RuntimeError):
    pass


class EspectroInvalido(RuntimeError):
    pass


def validar_crudo(y: np.ndarray, saturacion: float, correcciones: dict | None = None) -> None:
    """Un espectro crudo debe estar entre 0 y la saturación del detector.

    Con la resta de oscuro eléctrico se admiten valores algo negativos, y con la corrección de
    no linealidad algo por encima de la saturación; valores muy fuera de eso indican que la
    corrección del equipo está deformando los datos (pasó con el SR2)."""
    c = correcciones or {}
    abajo = (0.10 if c.get("oscuro_electrico") else 0.01) * saturacion
    arriba = (1.0 if c.get("no_linealidad") else 0.01) * saturacion
    if y.min() < -abajo or y.max() > saturacion + arriba:
        activas = [n for n, k in (("oscuro eléctrico", "oscuro_electrico"), ("no linealidad", "no_linealidad")) if c.get(k)]
        raise EspectroInvalido(
            f"El equipo entregó valores fuera de rango ({y.min():.0f} a {y.max():.0f}; se esperaba "
            f"0 a {saturacion:.0f}). "
            + (f"Está activa la corrección de {' y de '.join(activas)}: desactívela y repita."
               if activas else "Revise que no haya correcciones activas en el equipo.")
        )


# Carpetas donde el instalador del SDK OceanDirect deja su paquete de Python (Windows).
CARPETAS_SDK = [
    r"C:\Program Files\Ocean Optics\OceanDirect SDK\Python",
    r"C:\Program Files\Ocean Insight\OceanDirect SDK\Python",
    r"C:\Program Files (x86)\Ocean Optics\OceanDirect SDK\Python",
]


def _importar_oceandirect():
    """Importa OceanDirect; si no está en el Python en uso (por ejemplo, en el .exe), lo busca
    en la carpeta de instalación del SDK (o en la variable de entorno OCEANDIRECT_SDK)."""
    import os
    import sys

    try:
        from oceandirect.OceanDirectAPI import OceanDirectAPI, OceanDirectError
        return OceanDirectAPI, OceanDirectError
    except ImportError:
        pass
    candidatas = [os.environ.get("OCEANDIRECT_SDK")] + CARPETAS_SDK
    for carpeta in filter(None, candidatas):
        if os.path.isdir(os.path.join(carpeta, "oceandirect")) and carpeta not in sys.path:
            sys.path.append(carpeta)
            try:
                from oceandirect.OceanDirectAPI import OceanDirectAPI, OceanDirectError
                return OceanDirectAPI, OceanDirectError
            except ImportError:
                sys.path.remove(carpeta)
    raise SinEquipo(
        "No se encontró el SDK OceanDirect de Ocean. Instálelo (queda en "
        "C:\\Program Files\\Ocean Optics\\OceanDirect SDK) o indique su carpeta Python en la "
        "variable de entorno OCEANDIRECT_SDK."
    )


class EquipoOceanDirect(Equipo):
    """Espectrómetro Ocean conectado por USB, mediante OceanDirect."""

    def __init__(self, numero_serie: str | None = None):
        OceanDirectAPI, OceanDirectError = _importar_oceandirect()
        self._error = OceanDirectError
        self._api = OceanDirectAPI()
        if self._api.find_usb_devices() == 0:
            raise SinEquipo("No se encontró ningún espectrómetro conectado por USB.")
        self._dispositivo = None
        for id_ in self._api.get_device_ids():
            d = self._api.open_device(id_)
            if numero_serie is None or d.get_serial_number() == numero_serie:
                self._dispositivo = d
                break
            self._api.close_device(id_)
        if self._dispositivo is None:
            raise SinEquipo(f"No se encontró el equipo {numero_serie}.")
        self.info = self._leer_info()

    def _leer_info(self) -> InfoEquipo:
        d = self._dispositivo
        avisos = []
        lambdas = np.asarray(d.get_wavelengths(), float)
        n = len(lambdas)

        # Coeficientes vigentes: se leen del equipo y se comprueba que
        # reproducen su eje de λ; si no se pueden leer, se deducen del eje.
        coef_eje = coeficientes_desde_eje(lambdas)
        coef = coef_eje
        try:
            leidos = np.asarray(d.Advanced.get_wavelength_coeffs(), float)
            if len(leidos) and np.abs(evaluar_polinomio(leidos, np.arange(n)) - lambdas).max() < 1e-3:
                coef = leidos
            else:
                avisos.append("Los coeficientes leídos no reproducen el eje de λ del equipo; se usan los deducidos del eje.")
        except (self._error, AttributeError):
            avisos.append("El equipo no permite leer los coeficientes; se deducen de su eje de λ.")

        def opcional(funcion, defecto):
            try:
                return funcion()
            except (self._error, AttributeError):
                return defecto

        # Por defecto se trabaja con cuentas crudas: el programa hace su propia resta de
        # oscuro, y la corrección de no linealidad no mejora los centros de los picos y, si
        # los coeficientes guardados en el equipo están mal, deforma el espectro (valores
        # negativos o que divergen). El usuario puede activarlas antes de medir.
        self.aplicar_correcciones(False, False, 0)

        return InfoEquipo(
            numero_serie=d.get_serial_number(),
            modelo=opcional(d.get_model, ""),
            n_pixeles=n,
            longitudes_onda=lambdas,
            coeficientes=coef,
            saturacion=float(d.get_max_intensity()),
            tiempo_min_us=int(d.get_minimum_integration_time()),
            tiempo_max_us=int(d.get_maximum_integration_time()),
            tiempo_incremento_us=int(opcional(d.get_integration_time_increment, 1) or 1),
            avisos=tuple(avisos),
            firmware=self._leer_firmware(),
        )

    def _leer_firmware(self) -> str:
        try:
            return str(self._dispositivo.Advanced.get_revision_firmware() or "").strip("\x00 \r\n")
        except Exception:  # es un dato informativo: nunca debe impedir la conexión
            return ""

    def aplicar_correcciones(self, oscuro_electrico: bool, no_linealidad: bool, boxcar: int) -> dict:
        d = self._dispositivo
        aplicadas, avisos = {}, []
        for clave, nombre, pedido, poner in (
            ("oscuro_electrico", "corrección de oscuro eléctrico", bool(oscuro_electrico), "set_electric_dark_correction_usage"),
            ("no_linealidad", "corrección de no linealidad", bool(no_linealidad), "set_nonlinearity_correction_usage"),
            ("boxcar", "boxcar", int(boxcar), "set_boxcar_width"),
        ):
            try:
                getattr(d, poner)(pedido)
                aplicadas[clave] = pedido
            except (self._error, AttributeError):
                aplicadas[clave] = None
                if pedido:  # solo importa si se pidió activarla
                    avisos.append(f"El equipo no admite cambiar la {nombre}: se mide sin ella.")
        self.correcciones = {k: (int(v or 0) if k == "boxcar" else bool(v)) for k, v in aplicadas.items()}
        return {"aplicadas": aplicadas, "avisos": avisos}

    def configurar(self, tiempo_us: int, promedios: int) -> None:
        self._dispositivo.set_integration_time(int(tiempo_us))
        self._dispositivo.set_scans_to_average(int(promedios))

    def adquirir(self) -> np.ndarray:
        y = np.asarray(self._dispositivo.get_formatted_spectrum(), float)
        validar_crudo(y, self.info.saturacion, self.correcciones)
        return y

    def temperatura_c(self) -> float | None:
        try:
            return float(self._dispositivo.Advanced.get_tec_temperature_degrees_C())
        except Exception:
            return None

    def cerrar(self) -> None:
        try:
            self._dispositivo.close_device()
        except Exception:
            pass


class EquipoSimulado(Equipo):
    """Lámpara de calibración simulada con respuesta lineal en el tiempo y saturación.

    - coef_reales: relación píxel → λ verdadera (la que la calibración debe hallar).
    - coef_equipo: la que tiene grabada el equipo (posiblemente desajustada).
    - lampara_encendida: se puede apagar para medir el oscuro.
    """

    def __init__(
        self,
        coef_reales=(340.0, 0.36, -1.5e-5, -1.0e-9),
        coef_equipo=None,
        n_pixeles: int = 2048,
        fwhm_pixeles: float = 3.0,
        saturacion: float = 65535.0,
        oscuro: float = 1500.0,
        ruido_lectura: float = 8.0,
        tiempo_min_us: int = 10,
        tiempo_max_us: int = 10_000_000,
        intensidad_por_ms: float = 400.0,
        semilla: int = 0,
        lineas=None,
        lampara: str = LAMPARA_POR_DEFECTO,
        continuo_por_ms: float = 0.0,
        pixeles_calientes: dict | None = None,
    ):
        """`lineas`: lista de (λ nm, intensidad relativa) para simular otra
        lámpara; por defecto las de `lampara` (ver lineas.LAMPARAS). `continuo_por_ms`: amplitud de un
        fondo continuo (halógena, luz ambiente). `factor_intensidad` se puede
        cambiar en cualquier momento para simular una lámpara inestable."""
        self.coef_reales = np.asarray(coef_reales, float)
        coef_equipo = self.coef_reales if coef_equipo is None else np.asarray(coef_equipo, float)
        p = np.arange(n_pixeles, dtype=float)
        lam_real = evaluar_polinomio(self.coef_reales, p)
        self._rng = np.random.default_rng(semilla)
        self._saturacion = saturacion
        self._oscuro = oscuro
        self._ruido = ruido_lectura
        self._tiempo_us = 100_000
        self._promedios = 1
        self.lampara_encendida = True
        self.factor_intensidad = 1.0
        self.adquisiciones = 0

        self._lam_real, self._fwhm_pixeles = lam_real, fwhm_pixeles
        self._intensidad_por_ms, self._continuo_por_ms = intensidad_por_ms, continuo_por_ms
        self.lampara = lampara if lineas is None else None
        self._perfil = self._calcular_perfil(lineas if lineas is not None else self._lineas_de(lampara))
        # {píxel: cuentas por ms} que se suman aunque la lámpara esté apagada
        self._calientes = np.zeros(n_pixeles)
        for i, tasa in (pixeles_calientes or {}).items():
            self._calientes[i] = tasa

        self.info = InfoEquipo(
            numero_serie="SIM0001",
            modelo="Simulado",
            firmware="SIM-1.0",
            n_pixeles=n_pixeles,
            longitudes_onda=evaluar_polinomio(coef_equipo, p),
            coeficientes=coef_equipo,
            saturacion=saturacion,
            tiempo_min_us=tiempo_min_us,
            tiempo_max_us=tiempo_max_us,
        )

    @staticmethod
    def _lineas_de(lampara):
        # Intensidad relativa a la mediana de su elemento: comparable entre los gases de la lámpara.
        return [(l.longitud_onda, 1000.0 * (l.intensidad_relativa or 0.1)) for l in cargar_lineas(lampara)]

    def _calcular_perfil(self, lineas):
        """Perfil de la lámpara en cuentas por ms: intensidad relativa comprimida
        (raíz) para tener un rango dinámico realista."""
        lam_real = self._lam_real
        p = np.arange(len(lam_real), dtype=float)
        sigma = self._fwhm_pixeles / 2.3548
        perfil = np.zeros(len(lam_real))
        for lam, intensidad in lineas:
            if lam_real.min() < lam < lam_real.max():
                c = np.interp(lam, lam_real, p)
                rel = np.sqrt(intensidad / 1000.0)
                perfil += self._intensidad_por_ms * rel * np.exp(-0.5 * ((p - c) / sigma) ** 2)
        if self._continuo_por_ms:
            centro = (lam_real.min() + lam_real.max()) / 2
            ancho = (lam_real.max() - lam_real.min()) / 3
            perfil += self._continuo_por_ms * np.exp(-0.5 * ((lam_real - centro) / ancho) ** 2)
        return perfil

    def cambiar_lampara(self, lampara: str) -> None:
        """Simula que se conectó otra lámpara (la que el usuario eligió)."""
        if lampara != self.lampara:
            self.lampara = lampara
            self._perfil = self._calcular_perfil(self._lineas_de(lampara))

    def configurar(self, tiempo_us: int, promedios: int) -> None:
        if not self.info.tiempo_min_us <= tiempo_us <= self.info.tiempo_max_us:
            raise ValueError(f"Tiempo de integración fuera de rango: {tiempo_us} µs")
        self._tiempo_us = int(tiempo_us)
        self._promedios = max(int(promedios), 1)

    def adquirir(self) -> np.ndarray:
        self.adquisiciones += 1
        senal = self._perfil * self.factor_intensidad * (self._tiempo_us / 1000.0) if self.lampara_encendida else 0.0
        suma = np.zeros(len(self._perfil))
        for _ in range(self._promedios):
            lectura = self._oscuro + senal + self._calientes * (self._tiempo_us / 1000.0)
            ruido = np.sqrt(self._ruido**2 + np.maximum(senal, 0) * 0.5)  # lectura + disparo
            lectura = lectura + self._rng.normal(0, 1, len(suma)) * ruido
            suma += np.clip(lectura, 0, self._saturacion)
        y = suma / self._promedios
        if self.correcciones.get("oscuro_electrico"):
            y = y - self._oscuro  # resta el nivel de oscuro, como los píxeles ópticamente negros
        if self.correcciones.get("boxcar"):
            ancho = 2 * int(self.correcciones["boxcar"]) + 1  # boxcar n: promedia 2n+1 píxeles
            y = np.convolve(y, np.ones(ancho) / ancho, mode="same")
        return y
