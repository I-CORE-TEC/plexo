"""
Monitor de la condición de `/api/estado/` (#30).

`/api/estado/` dice qué proceso periódico se quedó callado o falló, pero alguien
tiene que mirarlo. Este módulo es ese alguien: cada pasada evalúa la misma
condición que el endpoint (`latidos.estado()`), consulta además `/api/health/`
del backend y avisa cuando algo pasa a estar mal, mientras siga mal y cuando
se recupera.

Qué NO cubre: si el propio monitor muere, nadie avisa. Eso se vigila desde
afuera con un chequeo de disponibilidad sobre `/api/health/` (ver
docs/DESPLIEGUE.md). Por eso su latido (`vigilar_estado`) no integra
`latidos.ESPERADOS`: sería un proceso alertándose a sí mismo.
"""
import json
import os
import sys
import time
import urllib.request
from urllib.parse import urlparse

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from . import latidos

SERVICIO = "vigilar_estado"
TIMEOUT_RED = 10  # segundos, tanto para el health como para el webhook


def _abrir(pedido, timeout):
    # El esquema se valida antes de llamar (sólo http/https).
    return urllib.request.urlopen(pedido, timeout=timeout)  # noqa: S310


class Monitor:
    def __init__(self, url_health, correos=(), webhook="", repetir_min=60, reloj=None,
                 abrir=None, salida=None, evaluar_estado=None):
        self.url_health, self.correos, self.webhook = url_health, list(correos), webhook
        self.repetir = repetir_min * 60
        self.reloj = reloj or time.monotonic
        self.abrir = abrir or _abrir
        self.salida = salida or sys.stdout
        self.evaluar_estado = evaluar_estado or latidos.estado
        self.problemas = {}  # nombre -> detalle, de lo ya avisado
        self.avisado_en = None

    @classmethod
    def desde_entorno(cls, **kw):
        correos = [c.strip() for c in os.environ.get("ALERTA_ESTADO_CORREOS", "").split(",") if c.strip()]
        try:
            repetir = int(os.environ.get("ALERTA_ESTADO_REPETIR_MIN") or "60")
        except ValueError:
            repetir = 60
        return cls(
            os.environ.get("MONITOR_HEALTH_URL") or "http://backend:8000/api/health/",
            correos, os.environ.get("ALERTA_ESTADO_WEBHOOK", "").strip(), max(1, repetir), **kw)

    def _log(self, nivel, texto):
        self.salida.write(f"{timezone.now():%Y-%m-%d %H:%M:%S} {nivel} [vigilar_estado] {texto}\n")
        self.salida.flush()

    # --- evaluación ------------------------------------------------------- #
    def evaluar(self) -> dict:
        """Lo que está mal ahora: nombre -> detalle. Vacío si todo está bien."""
        problemas = {}
        try:
            datos = self.evaluar_estado()
            for nombre in datos["atrasados"]:
                s = datos["servicios"].get(nombre, {})
                problemas[nombre] = f"{s.get('estado', 'atrasado')}: {s.get('detalle') or 'sin detalle'}"
        except Exception as exc:  # noqa: BLE001 - que no se pueda evaluar ya es una alerta
            problemas["estado"] = f"No se pudo evaluar el estado ({type(exc).__name__}: {exc})"
        try:
            if urlparse(self.url_health).scheme not in ("http", "https"):
                raise ValueError("MONITOR_HEALTH_URL debe ser http(s)")
            with self.abrir(urllib.request.Request(self.url_health), TIMEOUT_RED) as r:
                if r.status != 200:
                    problemas["health"] = f"/api/health/ respondió {r.status}"
        except Exception as exc:  # noqa: BLE001
            problemas["health"] = f"/api/health/ no responde ({type(exc).__name__}: {exc})"
        return problemas

    # --- avisos ----------------------------------------------------------- #
    def _enviar(self, estado, problemas):
        detalle = "; ".join(f"{n} ({d})" for n, d in problemas.items()) or "todo en orden"
        atrasados = sorted(problemas)
        self._log("INFO" if estado == "recuperado" else "ERROR", f"{estado}: {detalle}")
        momento = timezone.now().isoformat()
        if self.correos:
            try:
                send_mail(
                    f"[{settings.NOMBRE_SISTEMA}] {estado.upper()}: procesos periódicos",
                    f"Estado: {estado}\nProblemas: {', '.join(atrasados) or 'ninguno'}\n"
                    f"Detalle: {detalle}\nMomento: {momento}\n",
                    None, self.correos, fail_silently=False)
            except Exception as exc:  # noqa: BLE001
                self._log("ERROR", f"no se pudo enviar el correo: {type(exc).__name__}: {exc}")
        if self.webhook:
            try:
                if urlparse(self.webhook).scheme not in ("http", "https"):
                    raise ValueError("ALERTA_ESTADO_WEBHOOK debe ser http(s)")
                cuerpo = json.dumps({"estado": estado, "atrasados": atrasados,
                                     "detalle": detalle, "momento": momento}).encode()
                pedido = urllib.request.Request(
                    self.webhook, data=cuerpo, headers={"Content-Type": "application/json"},
                    method="POST")
                with self.abrir(pedido, TIMEOUT_RED):
                    pass
            except Exception as exc:  # noqa: BLE001
                self._log("ERROR", f"no se pudo llamar al webhook: {type(exc).__name__}: {exc}")

    def pasada(self) -> dict:
        """Una evaluación y, si corresponde, un aviso. Devuelve los problemas."""
        problemas = self.evaluar()
        ahora = self.reloj()
        if problemas:
            nuevos = set(problemas) - set(self.problemas)
            if not self.problemas or nuevos:
                self._enviar("alerta", problemas)
                self.avisado_en = ahora
            elif ahora - self.avisado_en >= self.repetir:
                self._enviar("alerta (sigue sin resolverse)", problemas)
                self.avisado_en = ahora
        elif self.problemas:
            self._enviar("recuperado", {})
            self.avisado_en = None
        self.problemas = problemas
        latidos.latir(SERVICIO, "alerta" if problemas else "ok")
        return problemas
