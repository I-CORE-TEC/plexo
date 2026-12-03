"""
Cupos de acciones caras de la API institucional (#172, AUD-010).

Exportar, importar un padrón o recorrer la búsqueda FHIR ocupan un worker y una
conexión mientras duran. Sin cupo, una sola cuenta (por error de un script o a
propósito) puede tomar todos los workers y frenar la atención.

El cupo es por persona autenticada y por alcance, no por IP: un hospital entero
sale a internet por la misma IP (NAT) y un cupo por IP bloquearía a todos sus
operadores por culpa de uno. Las tasas salen de `ACCIONES_THROTTLE_RATES` y se
ajustan por entorno (`SALUD_TASA_<ALCANCE>`).

Los contadores viven en el cache `portal` (`DatabaseCache`), compartido entre
workers como los del portal y el login. El incremento de `SimpleRateThrottle`
no es atómico (AUD-029): una ráfaga paralela puede pasar alguna solicitud de
más. Si el cache falla, la acción sigue y queda en el log: igual que el login,
un problema del contador no corta el trabajo de un hospital.
"""
import logging
import time

from django.conf import settings
from django.core.cache import caches
from rest_framework.exceptions import Throttled
from rest_framework.throttling import SimpleRateThrottle

log = logging.getLogger(__name__)


def _reloj():
    # Punto único para las pruebas: parchar `time.time` alteraría todo el proceso.
    return time.time()


TASAS_DE_FABRICA = {"exportacion": "60/hour", "importacion": "30/hour", "fhir_busqueda": "120/minute"}


class AccionLimitada(Throttled):
    default_detail = "Alcanzaste el máximo de solicitudes para esta acción."
    extra_detail_singular = "Volvé a intentar en {wait} segundo."
    extra_detail_plural = "Volvé a intentar en {wait} segundos."


class LimiteAccion(SimpleRateThrottle):
    def __init__(self, alcance):
        self.scope = f"accion_{alcance}"
        # Settings acotados (p. ej. los de las pruebas de geografía) pueden no
        # definir las tasas: se usan las de fábrica en vez de romper la vista.
        self.rate = getattr(settings, "ACCIONES_THROTTLE_RATES", {}).get(alcance, TASAS_DE_FABRICA[alcance])
        self.num_requests, self.duration = self.parse_rate(self.rate)

    @property
    def cache(self):
        return caches["portal"]

    def timer(self):
        return _reloj()

    def get_cache_key(self, request, view):
        usuario = getattr(request, "user", None)
        if not getattr(usuario, "is_authenticated", False):
            return None
        return self.cache_format % {"scope": self.scope, "ident": usuario.pk}


def espera(request, alcance):
    """Consume un lugar del cupo. Devuelve los segundos a esperar si no hay, o 0."""
    limite = LimiteAccion(alcance)
    try:
        if limite.allow_request(request, None):
            return 0
        return max(1, int(limite.wait() or 1))
    except Exception:
        log.exception("límite de la acción %s no disponible", alcance)
        return 0


def exigir_cupo(request, alcance):
    """Igual que `espera`, pero responde 429 (vía DRF) cuando no hay cupo."""
    segundos = espera(request, alcance)
    if segundos:
        raise AccionLimitada(wait=segundos)
