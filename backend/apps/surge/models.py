"""Catálogo de prestaciones y versiones del formulario base de SURGE."""

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.db.models import Max, Q
from django.utils import timezone

from .configuracion import validar_campos, validar_documentos


class PrestacionSurge(models.Model):
    codigo = models.SlugField(max_length=80, unique=True)
    nombre = models.CharField(max_length=160)

    class Meta:
        ordering = ["nombre", "pk"]

    def __str__(self):
        return self.nombre

    def version_vigente(self, fecha=None):
        fecha = fecha or timezone.localdate()
        return (
            self.versiones.filter(publicada_en__isnull=False, vigente_desde__lte=fecha)
            .filter(Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gte=fecha))
            .order_by("-numero")
            .first()
        )


class VersionPrestacionSurge(models.Model):
    class Categoria(models.TextChoices):
        MEDICAMENTO = "medicamento", "Medicamentos"
        TRATAMIENTO = "tratamiento", "Tratamientos y sesiones"
        DISCAPACIDAD = "discapacidad", "Discapacidad"

    class Tipo(models.TextChoices):
        CRONICA = "cronica", "Crónica"
        USO_UNICO = "uso_unico", "Uso único"

    prestacion = models.ForeignKey(PrestacionSurge, on_delete=models.PROTECT, related_name="versiones")
    numero = models.PositiveIntegerField(null=True, editable=False)
    grupo = models.CharField(max_length=100)
    categoria = models.CharField(max_length=20, choices=Categoria.choices)
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    vigente_desde = models.DateField()
    vigente_hasta = models.DateField(null=True, blank=True)
    norma_origen = models.CharField(max_length=160)
    requiere_reintegro = models.BooleanField(default=False)
    meses_empadronamiento = models.PositiveSmallIntegerField(
        choices=[(6, "6 meses"), (12, "12 meses")], null=True, blank=True
    )
    meses_seguimiento = models.PositiveSmallIntegerField(null=True, blank=True)
    campos = models.JSONField(default=list, blank=True)
    documentos = models.JSONField(default=list, blank=True)
    items = models.JSONField(default=list, blank=True)
    reglas = models.JSONField(default=dict, blank=True)
    publicada_en = models.DateTimeField(null=True, editable=False)
    publicada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, editable=False, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["prestacion", "numero"], name="surge_version_numero_unico"),
        ]

    def __str__(self):
        return f"{self.prestacion} · {self.numero or 'Borrador'}"

    def clean(self):
        super().clean()
        errores = {}
        if self.vigente_desde and self.vigente_hasta and self.vigente_hasta < self.vigente_desde:
            errores["vigente_hasta"] = "La fecha de fin debe ser igual o posterior a la de inicio."
        if self.tipo == self.Tipo.CRONICA and not self.meses_empadronamiento:
            errores["meses_empadronamiento"] = "Indicá la vigencia del empadronamiento."
        if self.tipo == self.Tipo.USO_UNICO and (self.meses_empadronamiento or self.meses_seguimiento):
            errores["tipo"] = "El empadronamiento y el seguimiento corresponden a prestaciones crónicas."
        for campo in ("campos", "documentos", "items"):
            valor = getattr(self, campo)
            if not isinstance(valor, list) or not all(isinstance(fila, dict) for fila in valor):
                errores[campo] = "Ingresá una lista de objetos."
        if not isinstance(self.reglas, dict):
            errores["reglas"] = "Ingresá un objeto con las reglas de la prestación."
        for campo, validar in (("campos", validar_campos), ("documentos", validar_documentos)):
            if campo not in errores:
                try:
                    validar(getattr(self, campo))
                except ValidationError as error:
                    errores[campo] = error.messages
        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        if self.pk:
            with transaction.atomic():
                anterior = type(self).objects.select_for_update().get(pk=self.pk)
                if anterior.publicada_en:
                    raise ValidationError("La versión publicada se conserva. Creá un nuevo borrador.")
                return super().save(*args, **kwargs)
        return super().save(*args, **kwargs)

    @classmethod
    @transaction.atomic
    def publicar(cls, version_id, usuario):
        if not usuario.is_active or not usuario.is_superuser:
            raise PermissionDenied
        version = cls.objects.select_for_update().get(pk=version_id)
        if version.publicada_en:
            return version
        prestacion = PrestacionSurge.objects.select_for_update().get(pk=version.prestacion_id)
        version.numero = (prestacion.versiones.aggregate(ultimo=Max("numero"))["ultimo"] or 0) + 1
        version.publicada_en = timezone.now()
        version.publicada_por = usuario
        version.full_clean()
        version.save(update_fields=["numero", "publicada_en", "publicada_por"])
        return version


class ParametrosSurge(models.Model):
    """Valores generales editables, compartidos por las prestaciones."""

    clave = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    dias_habiles_auditor = models.PositiveSmallIntegerField()
    dias_responder_observacion = models.PositiveSmallIntegerField()
    dias_confirmar_o_apelar = models.PositiveSmallIntegerField()
    apelaciones_por_item = models.PositiveSmallIntegerField()
    meses_presentar_reintegro = models.PositiveSmallIntegerField()

    class Meta:
        verbose_name = "parámetros generales de SURGE"
        verbose_name_plural = "parámetros generales de SURGE"
        constraints = [
            models.CheckConstraint(condition=Q(clave=1), name="surge_parametros_clave_unica"),
            models.CheckConstraint(
                condition=Q(
                    dias_habiles_auditor__gt=0,
                    dias_responder_observacion__gt=0,
                    dias_confirmar_o_apelar__gt=0,
                    meses_presentar_reintegro__gt=0,
                ),
                name="surge_parametros_plazos_positivos",
            ),
        ]

    def __str__(self):
        return "Parámetros generales de SURGE"


class AvisoSurge(models.Model):
    class Evento(models.TextChoices):
        RECIBIDA = "recibida", "Solicitud recibida"
        OBSERVADA = "observada", "Observada"
        CONFIRMACION = "confirmacion", "Esperando confirmación"
        AUTORIZADA = "autorizada", "Autorizada"
        RECHAZADA = "rechazada", "Rechazada"
        VENCIMIENTO = "vencimiento", "Vence el empadronamiento"

    evento = models.CharField(max_length=20, choices=Evento.choices, unique=True)
    activo = models.BooleanField(default=False)
    asunto = models.CharField(max_length=160)
    plantilla = models.TextField(help_text="Variables disponibles: {estado} y {enlace}.")

    def __str__(self):
        return self.get_evento_display()
