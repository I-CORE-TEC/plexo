"""Envíos POST de integraciones: «enviar y seguir» (#172 AUD-006, #31).

Un POST a un sistema externo no se puede deshacer con un rollback ni se debe
esperar con el caso en la mano. Por eso el motor sólo GUARDA la intención
(`EntregaIntegracion`) dentro de la transacción del avance, y el envío sale
recién después del commit:

- si el avance se deshace, la intención se deshace con él y no sale nada;
- si el envío falla o la respuesta se pierde, el reintento viaja con la misma
  `clave_idempotencia` en el header `Idempotency-Key` y el destino deduplica;
- los reintentos son acotados (intentos y vigencia) con backoff exponencial, y
  lo que se agota queda `fallido`, visible en la traza del caso y en el Admin,
  hasta que un operador lo concilie con `procesar_integraciones --reintentar`.

La cola sobrevive a reinicios (es una tabla); la toma usa `skip_locked` y una
reserva con vencimiento, igual que la cola de repartos. Nunca se guarda ni se
registra el cuerpo de la respuesta del destino.
"""
import json
import logging
import threading
import uuid
from datetime import timedelta
from urllib.error import HTTPError, URLError
from urllib.request import Request

from django.conf import settings
from django.db import close_old_connections, transaction
from django.db.models import Q
from django.utils import timezone

from apps.http_seguro import abrir_sin_redirecciones as urlopen

from .models import EntregaIntegracion, EventoCaso

log = logging.getLogger(__name__)
SERVICIO = "integraciones"
Estado = EntregaIntegracion.Estado

# HTTP que puede cambiar si se reintenta; el resto de los 4xx y los 3xx no.
CODIGOS_TRANSITORIOS = {408, 409, 425, 429}


def _ajuste(nombre, defecto):
    return getattr(settings, nombre, defecto)


def _evento(entrega, titulo, detalle=""):
    # Nunca el cuerpo de la respuesta: puede traer datos clínicos o personales.
    EventoCaso.objects.create(
        caso_id=entrega.caso_id, nodo_id=entrega.nodo_id, titulo=titulo[:200], detalle=detalle[:255],
    )


def programar(caso, nodo, url, metodo, cuerpo):
    """
    Guarda la intención de envío. Se llama DENTRO de la transacción del avance.

    El despacho inmediato se agenda con `on_commit`: si la transacción se
    deshace, el callback se descarta y la fila desaparece con ella.
    """
    ahora = timezone.now()
    entrega = EntregaIntegracion.objects.create(
        caso=caso, nodo=nodo, titulo=(nodo.titulo or "")[:200], url=url, metodo=metodo,
        cuerpo=cuerpo or None,
        vence=ahora + timedelta(seconds=_ajuste("INTEGRACIONES_ENTREGA_VIGENCIA_SEGUNDOS", 86400)),
        disponible_en=ahora,
    )
    _evento(entrega, nodo.titulo or "Integración", "envío programado")
    if _ajuste("INTEGRACIONES_ENTREGA_INMEDIATA", True):
        transaction.on_commit(_despachar_en_segundo_plano)
    return entrega


def _despachar_en_segundo_plano():
    """Un intento fuera del hilo del pedido; lo que falle lo toma el worker."""
    threading.Thread(target=_pasada_inmediata, daemon=True).start()


def _pasada_inmediata():
    try:
        procesar_siguiente()
    except Exception:  # noqa: BLE001 - el worker lo recupera; acá no hay a quién avisar
        log.exception("integraciones: falló el envío inmediato")
    finally:
        close_old_connections()


def _espera(intentos):
    inicial = _ajuste("INTEGRACIONES_ENTREGA_BACKOFF_INICIAL_SEGUNDOS", 30)
    maximo = _ajuste("INTEGRACIONES_ENTREGA_BACKOFF_MAXIMO_SEGUNDOS", 3600)
    return timedelta(seconds=min(maximo, inicial * (2 ** max(intentos - 1, 0))))


def _agotada(entrega, ahora):
    return entrega.vence <= ahora or entrega.intentos >= _ajuste("INTEGRACIONES_ENTREGA_MAX_INTENTOS", 8)


def tomar():
    """Reserva la próxima entrega lista (o con reserva vencida). None si no hay."""
    while True:
        ahora = timezone.now()
        with transaction.atomic():
            entrega = (
                EntregaIntegracion.objects.select_for_update(skip_locked=True)
                .filter(estado__in=[Estado.PENDIENTE, Estado.ENVIADO], disponible_en__lte=ahora)
                .filter(Q(reserva__isnull=True) | Q(reservado_hasta__lt=ahora))
                .order_by("disponible_en", "id").first()
            )
            if entrega is None:
                return None
            if _agotada(entrega, ahora):
                # Cerrar una vencida no es «no hay trabajo»: se sigue con la próxima.
                _cerrar(entrega, Estado.FALLIDO, "agotada",
                        "plazo vencido" if entrega.vence <= ahora else "intentos agotados")
                continue
            entrega.reserva = uuid.uuid4()
            entrega.reservado_hasta = ahora + timedelta(
                seconds=_ajuste("INTEGRACIONES_ENTREGA_LEASE_SEGUNDOS", 120))
            entrega.intentos += 1
            entrega.estado = Estado.ENVIADO
            entrega.save(update_fields=["reserva", "reservado_hasta", "intentos", "estado"])
            return entrega


def _cerrar(entrega, estado, resultado, detalle="", codigo=None):
    entrega.estado = estado
    entrega.resultado = resultado
    entrega.codigo_http = codigo
    entrega.terminado_en = timezone.now()
    entrega.reserva = None
    entrega.reservado_hasta = None
    entrega.save(update_fields=["estado", "resultado", "codigo_http", "terminado_en", "reserva", "reservado_hasta"])
    if estado == Estado.CONFIRMADO:
        _evento(entrega, f"Integración confirmada: {entrega.titulo}", f"HTTP {codigo}" if codigo else "")
    else:
        _evento(entrega, f"Integración fallida: {entrega.titulo}",
                detalle + (f" (HTTP {codigo})" if codigo else ""))


def _emitir(entrega):
    """Hace el POST. Devuelve (codigo|None, resultado) sin guardar la respuesta."""
    from . import motor  # la lista blanca vive en el motor; import tardío por el ciclo

    if not motor._host_permitido(entrega.url):
        return None, "destino_no_habilitado"
    datos = json.dumps(entrega.cuerpo).encode() if entrega.cuerpo else None
    pedido = Request(entrega.url, data=datos, method=entrega.metodo)
    pedido.add_header("Content-Type", "application/json")
    pedido.add_header("Accept", "application/json")
    # Misma clave en TODOS los reintentos: es lo que permite al destino deduplicar.
    pedido.add_header("Idempotency-Key", str(entrega.clave_idempotencia))
    try:
        with urlopen(pedido, timeout=_ajuste("INTEGRACIONES_TIMEOUT", 6)) as r:
            return getattr(r, "status", None) or r.getcode(), "ok"
    except HTTPError as e:
        return e.code, "http"
    except (URLError, TimeoutError, OSError) as e:
        return None, f"red_{type(e).__name__}"[:40]


def procesar_siguiente():
    """Toma y envía una entrega. False si no había ninguna lista."""
    entrega = tomar()
    if entrega is None:
        return False
    token = entrega.reserva
    codigo, resultado = _emitir(entrega)

    with transaction.atomic():
        actual = EntregaIntegracion.objects.select_for_update().filter(pk=entrega.pk, reserva=token).first()
        if actual is None:  # la reserva venció y otro worker la tomó: su resultado manda
            return True
        if resultado == "destino_no_habilitado":
            _cerrar(actual, Estado.FALLIDO, resultado,
                    "el destino no está habilitado en SALUD_INTEGRACIONES_PERMITIDAS")
        elif codigo is not None and 200 <= codigo < 300:
            _cerrar(actual, Estado.CONFIRMADO, "ok", codigo=codigo)
        elif codigo is not None and codigo not in CODIGOS_TRANSITORIOS and codigo < 500:
            _cerrar(actual, Estado.FALLIDO, "rechazada", "el destino rechazó el envío", codigo)
        elif _agotada(actual, timezone.now()):
            _cerrar(actual, Estado.FALLIDO, "agotada", "se agotaron los reintentos", codigo)
        else:
            # Transitorio: sin respuesta, timeout, 5xx, 408/409/425/429.
            actual.codigo_http = codigo
            actual.resultado = "http" if codigo is not None else resultado
            actual.disponible_en = timezone.now() + _espera(actual.intentos)
            actual.reserva = None
            actual.reservado_hasta = None
            actual.save(update_fields=["codigo_http", "resultado", "disponible_en", "reserva", "reservado_hasta"])
    return True


def conteo_por_estado():
    return {e: EntregaIntegracion.objects.filter(estado=e).count() for e, _ in Estado.choices}


def reintentar(entrega_id):
    """Concilia: devuelve una entrega `fallido` a `pendiente`, con la MISMA clave.

    Devuelve None si no existe y False si no estaba `fallido` (no se pisa un
    envío en curso ni se reenvía uno ya confirmado).
    """
    ahora = timezone.now()
    with transaction.atomic():
        entrega = EntregaIntegracion.objects.select_for_update().filter(pk=entrega_id).first()
        if entrega is None:
            return None
        if entrega.estado != Estado.FALLIDO:
            return False
        entrega.estado = Estado.PENDIENTE
        entrega.intentos = 0
        entrega.disponible_en = ahora
        entrega.vence = ahora + timedelta(seconds=_ajuste("INTEGRACIONES_ENTREGA_VIGENCIA_SEGUNDOS", 86400))
        entrega.reserva = None
        entrega.reservado_hasta = None
        entrega.terminado_en = None
        entrega.save(update_fields=["estado", "intentos", "disponible_en", "vence", "reserva",
                                    "reservado_hasta", "terminado_en"])
        _evento(entrega, f"Integración reprogramada: {entrega.titulo}", "reintento manual, misma clave")
    return True
