"""Comprobante de autorización y nota de negativa (#387, F3, P4, R14–R16).

Se emiten al cerrar la solicitud (aprobada o rechazada) y guardan una copia de
los datos impresos (`datos`): el PDF se regenera siempre igual aunque después
cambien el afiliado, el prestador o los parámetros. La numeración AUT-AAAA-NNNN
es correlativa por financiador y año de emisión; la negativa no lleva número.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q

from .models import Financiador, SolicitudAutorizacion

__all__ = ["SecuenciaComprobanteAutorizacion", "ComprobanteAutorizacion"]


class SecuenciaComprobanteAutorizacion(models.Model):
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    anio = models.PositiveSmallIntegerField()
    ultimo = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["financiador", "anio"], name="fin_comprobante_aut_secuencia")]


class ComprobanteAutorizacion(models.Model):
    class Tipo(models.TextChoices):
        AUTORIZACION = "autorizacion", "Comprobante de autorización"
        NEGATIVA = "negativa", "Nota de negativa"

    solicitud = models.OneToOneField(SolicitudAutorizacion, related_name="comprobante", on_delete=models.PROTECT)
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    numero = models.CharField(max_length=24, blank=True, default="")
    datos = models.JSONField()
    emitido_en = models.DateTimeField(auto_now_add=True)
    emitido_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-emitido_en", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["financiador", "numero"], condition=~Q(numero=""), name="fin_comprobante_aut_numero"),
            models.CheckConstraint(condition=Q(tipo="autorizacion", numero__startswith="AUT-") | Q(tipo="negativa", numero=""),
                                   name="fin_comprobante_aut_tipo_numero"),
        ]
