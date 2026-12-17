"""Alerta al coordinador del área cuando un ticket no se toma en N días (#380)."""
import datetime

from django.db import transaction
from django.utils import timezone

from apps.casos.models import Notificacion
from apps.financiadores.models import MembresiaFinanciador

from . import motor
from .models import ConfiguracionTicketera, IntegranteArea, Ticket

DIAS_POR_DEFECTO = ConfiguracionTicketera._meta.get_field("dias_alerta_sin_tomar").default


def _destinatarios(ticket):
    """Integrantes con el rol coordinador del área; si no hay, los admin activos."""
    activos = MembresiaFinanciador.objects.filter(
        financiador_id=ticket.financiador_id, activo=True, usuario__is_active=True)
    coordinadores = IntegranteArea.objects.filter(
        area_id=ticket.area_id, rol__coordinador=True,
        usuario_id__in=activos.values("usuario_id"), usuario__is_active=True,
    ).select_related("usuario")
    usuarios = [i.usuario for i in coordinadores]
    if usuarios:
        return usuarios
    return [m.usuario for m in activos.filter(rol="admin").select_related("usuario")]


def _dias(n):
    return f"{n} día" if n == 1 else f"{n} días"


def alertar_sin_tomar(ahora=None):
    """Avisa de los tickets sin tomar pasado el plazo; devuelve cuántos tickets avisó.

    Idempotente: una sola alerta por llegada al área (`alerta_sin_tomar_en`).
    """
    ahora = ahora or timezone.now()
    dias = dict(ConfiguracionTicketera.objects.filter(financiador__isnull=False)
                .values_list("financiador_id", "dias_alerta_sin_tomar"))
    pendientes = Ticket.objects.filter(
        financiador__isnull=False, estado=Ticket.Estado.RECIBIDO, tomado_por__isnull=True,
        alerta_sin_tomar_en__isnull=True,
    ).select_related("area").order_by("pk")
    avisados = 0
    for ticket in pendientes:
        plazo = datetime.timedelta(days=dias.get(ticket.financiador_id, DIAS_POR_DEFECTO))
        if ticket.en_area_desde > ahora - plazo:
            continue
        with transaction.atomic():
            destinatarios = _destinatarios(ticket)
            llegada = ticket.en_area_desde
            if not destinatarios or motor.registrar_alerta_sin_tomar(
                    ticket, ahora, llegada_esperada=llegada) is None:
                continue
            transcurridos = max((ahora - ticket.en_area_desde).days, 0)
            Notificacion.objects.bulk_create([
                Notificacion(
                    usuario=u, titulo=f"Ticket {ticket.codigo} sin tomar",
                    enlace=f"/financiadores/tickets/{ticket.pk}",
                    detalle=f"Lleva {_dias(transcurridos)} en {ticket.area.nombre} sin que nadie lo tome."[:255])
                for u in destinatarios
            ])
        avisados += 1
    return avisados
