"""Saldo a favor de una contraparte: libro mayor inmutable y fila de bloqueo.

El libro (`MovimientoSaldo`) sólo se agrega: un error se corrige con otro
asiento, nunca reescribiendo historia. `SaldoContraparte` guarda el saldo como
suma de los asientos y sirve de punto de serialización: toda operación bloquea
esa fila (`select_for_update`) antes de leer o escribir. La restricción
`saldo >= 0` impide en la base que el saldo quede negativo aunque falle la lógica.
"""
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from .models import RegistroDineroInmutable


class SaldoContraparte(models.Model):
    class Direccion(models.TextChoices):
        COBRAR = "cobrar", "A cobrar"
        PAGAR = "pagar", "A pagar"

    class TipoContraparte(models.TextChoices):
        FINANCIADOR = "financiador", "Financiador"
        CIUDADANO = "ciudadano", "Ciudadano"

    institucion = models.ForeignKey("instituciones.Institucion", on_delete=models.PROTECT, related_name="saldos_contraparte")
    direccion = models.CharField(max_length=6, choices=Direccion.choices)
    tipo_contraparte = models.CharField(max_length=12, choices=TipoContraparte.choices)
    contraparte_id = models.PositiveBigIntegerField()
    contraparte_nombre = models.CharField(max_length=160)
    saldo = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    moneda = models.CharField(max_length=3, default="ARS", editable=False)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["contraparte_nombre", "id"]
        constraints = [
            models.UniqueConstraint(fields=["institucion", "direccion", "tipo_contraparte", "contraparte_id"], name="saldo_contraparte_unico"),
            models.CheckConstraint(condition=Q(saldo__gte=0), name="saldo_contraparte_no_negativo"),
        ]

    def delete(self, *args, **kwargs):
        raise ValidationError("Un saldo a favor no se elimina.")


class MovimientoSaldo(RegistroDineroInmutable):
    """Asiento del saldo: ORIGEN y REVERSION suman; APLICACION resta."""

    class Tipo(models.TextChoices):
        ORIGEN = "origen", "Origen (excedente aprobado)"
        APLICACION = "aplicacion", "Aplicación a una obligación"
        REVERSION = "reversion", "Reversión de una aplicación rechazada"

    SUMAN = ("origen", "reversion")

    saldo = models.ForeignKey(SaldoContraparte, on_delete=models.PROTECT, related_name="asientos")
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    importe = models.DecimalField(max_digits=14, decimal_places=2)
    movimiento_origen = models.ForeignKey("finanzas.MovimientoDinero", on_delete=models.PROTECT, null=True, blank=True, related_name="asientos_origen")
    movimiento_aplicacion = models.ForeignKey("finanzas.MovimientoDinero", on_delete=models.PROTECT, null=True, blank=True, related_name="asientos_aplicacion")
    revierte = models.OneToOneField("self", on_delete=models.PROTECT, null=True, blank=True, related_name="reversion")
    autor = models.ForeignKey("accounts.Usuario", on_delete=models.PROTECT)
    registrado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["registrado", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(importe__gt=0), name="asiento_saldo_importe_positivo"),
            models.CheckConstraint(condition=(
                Q(tipo="origen", movimiento_origen__isnull=False, movimiento_aplicacion__isnull=True, revierte__isnull=True)
                | Q(tipo="aplicacion", movimiento_origen__isnull=True, movimiento_aplicacion__isnull=False, revierte__isnull=True)
                | Q(tipo="reversion", movimiento_origen__isnull=True, movimiento_aplicacion__isnull=False, revierte__isnull=False)
            ), name="asiento_saldo_vinculos_validos"),
            # Una aprobación repetida nunca acredita dos veces el mismo excedente.
            models.UniqueConstraint(fields=["movimiento_origen"], condition=Q(tipo="origen"), name="asiento_saldo_origen_unico"),
            models.UniqueConstraint(fields=["movimiento_aplicacion"], condition=Q(tipo="aplicacion"), name="asiento_saldo_aplicacion_unica"),
        ]

    @property
    def importe_firmado(self):
        return self.importe if self.tipo in self.SUMAN else -self.importe

    def clean(self):
        super().clean()
        if self.movimiento_origen_id and self.movimiento_origen.institucion_id != self.saldo.institucion_id:
            raise ValidationError("El asiento debe pertenecer a la institución del saldo.")
        if self.movimiento_aplicacion_id and self.movimiento_aplicacion.institucion_id != self.saldo.institucion_id:
            raise ValidationError("El asiento debe pertenecer a la institución del saldo.")
