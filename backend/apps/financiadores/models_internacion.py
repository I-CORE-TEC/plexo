"""Expediente de internación, sin alterar el circuito de la autorización."""
from django.conf import settings
from django.db import models
from django.db.models import F, Q

from .models import AdjuntoPedidoAutorizacion, SolicitudAutorizacion

__all__ = ["InternacionFinanciador", "ProrrogaInternacion", "InformeTerreno", "RechazoInternacion"]


class InternacionFinanciador(models.Model):
    TIPOS_INSTITUCION = [("publica", "Pública"), ("privada", "Privada")]
    ingreso = models.OneToOneField(SolicitudAutorizacion, related_name="internacion_ingreso", on_delete=models.PROTECT)
    fecha_ingreso = models.DateField()
    tipo_institucion = models.CharField(max_length=7, choices=TIPOS_INSTITUCION)
    medico_solicitante = models.CharField(max_length=160)
    diagnostico_cie10 = models.CharField(max_length=10)
    capitada = models.BooleanField()
    rechazo_conformado = models.ForeignKey(AdjuntoPedidoAutorizacion, null=True, blank=True, on_delete=models.PROTECT)
    fecha_alta = models.DateField(null=True, blank=True)
    requiere_terreno_desde = models.DateTimeField(null=True, blank=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(fecha_alta__isnull=True) | Q(fecha_alta__gte=F("fecha_ingreso")),
                                   name="fin_internacion_alta_coherente"),
            models.CheckConstraint(condition=Q(capitada=True) | Q(rechazo_conformado__isnull=True),
                                   name="fin_internacion_rechazo_capitada"),
        ]


class ProrrogaInternacion(models.Model):
    internacion = models.ForeignKey(InternacionFinanciador, on_delete=models.PROTECT, related_name="prorrogas")
    solicitud = models.OneToOneField(SolicitudAutorizacion, on_delete=models.PROTECT, related_name="internacion_prorroga")


class InformeTerreno(models.Model):
    internacion = models.OneToOneField(InternacionFinanciador, on_delete=models.PROTECT, related_name="informe")
    fecha_visita = models.DateField()
    auditor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    observaciones = models.TextField()
    dias_reconocidos = models.PositiveIntegerField()


class RechazoInternacion(models.Model):
    """Constancia administrativa de ingreso manual, en almacenamiento privado."""

    internacion = models.OneToOneField(InternacionFinanciador, on_delete=models.PROTECT,
                                      related_name="rechazo_manual")
    ruta = models.CharField(max_length=255, unique=True)
    nombre = models.CharField(max_length=255)
    content_type = models.CharField(max_length=60)
    extension = models.CharField(max_length=8)
    tamano = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    creado = models.DateTimeField(auto_now_add=True)
