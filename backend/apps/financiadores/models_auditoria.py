"""Parámetros de auditoría de autorizaciones (#385, pantalla P6 del M3).

Lo que OSTEL configura sin tocar código: plazos y vigencias, motivos, zonas de
prestadores, contratos capitados e importaciones del Nomenclador. Los valores
iniciales son la propuesta ICORE (D2–D9, D12) y se confirman con el financiador.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q

from .models import Financiador, PrestacionComun

__all__ = [
    "AREAS_AUDITORIA", "AREAS_DICTAMEN", "TIPOS_MOTIVO", "plazos_area_iniciales", "motivos_auditoria_iniciales",
    "ParametrosAuditoria", "ZonaPrestador", "ContratoCapitado", "ImportacionNomenclador", "EquivalenciaNomenclador",
]

# Claves alineadas con la `etapa` de #383 para que plazos y bandejas compartan el mismo vocabulario.
AREAS_AUDITORIA = (
    ("administrativa", "Auditoría Administrativa"),
    ("medica", "Auditoría Médica"),
    ("odontologica", "Auditoría Odontológica"),
    ("servicio_social", "Servicio Social"),
    ("gerencia", "Gerencia"),
)
AREAS_DICTAMEN = (
    ("medica", "Auditoría Médica"),
    ("odontologica", "Auditoría Odontológica"),
    ("servicio_social", "Servicio Social"),
)
TIPOS_MOTIVO = (
    ("observacion", "Observación"),
    ("rechazo", "Rechazo"),
    ("derivacion_gerencia", "Derivación a Gerencia"),
    ("anulacion", "Anulación"),
    ("eleccion_prestador", "Elección de prestador"),
)


def plazos_area_iniciales():
    """D12: 2 días hábiles por área hasta que OSTEL informe los suyos."""
    return {clave: 2 for clave, _ in AREAS_AUDITORIA}


def motivos_auditoria_iniciales():
    """D9: listas iniciales editables; no reemplazan el texto libre del motivo."""
    return {
        "observacion": ["Falta la indicación médica", "Indicación médica incompleta", "Indicación médica vencida", "Falta documentación respaldatoria"],
        "rechazo": ["Prestación no cubierta por el plan", "Afiliación no vigente a la fecha de la solicitud", "Tope del período alcanzado", "Prestación capitada sin rechazo conformado", "No corresponde según auditoría"],
        "derivacion_gerencia": ["Excepción de cobertura", "Prestación capitada sin rechazo conformado", "Urgencia fuera de plazo", "Supera el tope del plan"],
        "anulacion": ["Pedido duplicado", "Error de carga", "Desistimiento del afiliado"],
        "eleccion_prestador": ["Preferencia del afiliado", "Disponibilidad de turno", "Continuidad del tratamiento", "Sin prestador en la zona"],
    }


class ParametrosAuditoria(models.Model):
    financiador = models.OneToOneField(Financiador, related_name="parametros_auditoria", on_delete=models.PROTECT)
    vigencia_indicacion_dias = models.PositiveSmallIntegerField(default=30)       # R8 / D4, desde la emisión
    vigencia_autorizacion_dias = models.PositiveSmallIntegerField(default=30)     # R15 / D5, desde la solicitud
    plazo_posteriori_dias_habiles = models.PositiveSmallIntegerField(default=1)   # R20 / D8
    plazo_respuesta_areas = models.JSONField(default=plazos_area_iniciales)       # D12, días hábiles por área
    motivos = models.JSONField(default=motivos_auditoria_iniciales)               # D9
    zonas = models.JSONField(default=list, blank=True)                            # D6 / D7
    actualizado = models.DateTimeField(auto_now=True)
    actualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name = "parámetros de auditoría"
        verbose_name_plural = "parámetros de auditoría"


class ZonaPrestador(models.Model):
    """Zona que el financiador asigna a un prestador; la institución es compartida entre financiadores."""
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT, related_name="zonas_prestadores")
    institucion = models.ForeignKey("instituciones.Institucion", on_delete=models.PROTECT, related_name="zonas_financiador")
    zona = models.CharField(max_length=80)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["financiador", "institucion"], name="fin_zona_prestador_unica")]


class ContratoCapitado(models.Model):
    """Contrato capitado (R7, D7). `vigente_hasta` es inclusivo; nulo = sin fecha de fin."""
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT, related_name="contratos_capitados")
    institucion = models.ForeignKey("instituciones.Institucion", on_delete=models.PROTECT, related_name="contratos_capitados")
    zona = models.CharField(max_length=80)
    prestaciones = models.ManyToManyField(PrestacionComun, related_name="contratos_capitados")
    vigente_desde = models.DateField()
    vigente_hasta = models.DateField(null=True, blank=True)
    activo = models.BooleanField(default=True)
    observaciones = models.CharField(max_length=255, blank=True, default="")
    creado = models.DateTimeField(auto_now_add=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-vigente_desde", "-pk"]
        constraints = [models.CheckConstraint(condition=Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gte=models.F("vigente_desde")), name="fin_capitado_vigencia")]
        indexes = [models.Index(fields=["financiador", "activo", "vigente_desde"])]

    def vigente_en(self, fecha):
        return self.activo and self.vigente_desde <= fecha and (self.vigente_hasta is None or fecha <= self.vigente_hasta)


class ImportacionNomenclador(models.Model):
    """Versión importada del Nomenclador; las altas quedan en el catálogo común."""
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT, related_name="importaciones_nomenclador")
    nombre = models.CharField(max_length=120)
    version = models.CharField(max_length=40)
    huella = models.CharField(max_length=64)
    nuevas = models.PositiveIntegerField(default=0)
    equivalencias = models.PositiveIntegerField(default=0)
    existentes = models.PositiveIntegerField(default=0)
    creado = models.DateTimeField(auto_now_add=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-creado", "-pk"]


class EquivalenciaNomenclador(models.Model):
    """Código del Nomenclador que corresponde a una prestación ya cargada con otro código."""
    codigo = models.CharField(max_length=60, unique=True)
    descripcion = models.CharField(max_length=160)
    comun = models.ForeignKey(PrestacionComun, on_delete=models.PROTECT, related_name="equivalencias_nomenclador")
    importacion = models.ForeignKey(ImportacionNomenclador, on_delete=models.PROTECT, related_name="equivalencias_registradas")

    class Meta:
        ordering = ["codigo"]
