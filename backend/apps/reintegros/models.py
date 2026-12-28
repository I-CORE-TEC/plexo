"""Trámites de reintegro al afiliado. No son liquidaciones a prestadores."""
from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Estado(models.TextChoices):
    MESA = "mesa", "Mesa de Entradas"
    DOCUMENTACION = "documentacion", "Documentación pedida"
    ADMINISTRATIVA = "administrativa", "Auditoría administrativa"
    MEDICA = "medica", "Auditoría médica"
    GERENCIA = "gerencia", "En Gerencia"
    AUTORIZAR = "autorizar", "Para autorizar"
    LIQUIDACION = "liquidacion", "En liquidación"
    TESORERIA = "tesoreria", "En Tesorería"
    RECHAZADO = "rechazado", "Rechazado"


class Area(models.TextChoices):
    MESA = "mesa", "Mesa de Entradas"
    ADMINISTRATIVA = "administrativa", "Auditoría administrativa"
    MEDICA = "medica", "Auditoría médica"
    GERENCIA = "gerencia", "Gerencia"
    AUTORIZACION = "autorizacion", "Autorización"
    LIQUIDACION = "liquidacion", "Liquidación"


class Reintegro(models.Model):
    financiador = models.ForeignKey("financiadores.Financiador", on_delete=models.PROTECT, related_name="reintegros")
    afiliado = models.ForeignKey("financiadores.Afiliado", on_delete=models.PROTECT, related_name="reintegros")
    cuenta = models.ForeignKey("portal.CuentaPaciente", on_delete=models.PROTECT, related_name="reintegros")
    clave_envio = models.UUIDField()
    huella_envio = models.CharField(max_length=64)
    revision = models.PositiveIntegerField(default=1)
    estado = models.CharField(max_length=16, choices=Estado.choices, default=Estado.MESA)
    # Paso que retoma el trámite cuando el afiliado responde.
    estado_retorno = models.CharField(max_length=16, choices=Estado.choices, blank=True, default="")
    creado = models.DateTimeField(auto_now_add=True)

    # El padrón cambia: se conserva lo que decía al presentar.
    afiliado_nombre = models.CharField(max_length=160)
    afiliado_numero = models.CharField(max_length=80)
    afiliado_documento = models.CharField(max_length=80)
    plan_nombre = models.CharField(max_length=160, blank=True, default="")

    motivo = models.TextField()
    prestador = models.CharField(max_length=160)
    fecha_factura = models.DateField()
    numero_factura = models.CharField(max_length=20)
    importe = models.DecimalField(max_digits=14, decimal_places=2)
    terminos_version = models.CharField(max_length=40)
    terminos_aceptados_en = models.DateTimeField()

    # Los completa la obra social (D10).
    cuit_emisor = models.CharField(max_length=11, blank=True, default="")
    punto_venta = models.CharField(max_length=5, blank=True, default="")
    numero_comprobante = models.CharField(max_length=8, blank=True, default="")
    cae = models.CharField(max_length=14, blank=True, default="")
    importe_fiscal = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    cbu = models.CharField(max_length=22, blank=True, default="")

    importe_reconocido = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    observacion_liquidacion = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-pk"]
        indexes = [models.Index(fields=["financiador", "estado"], name="reint_financiador_estado")]
        constraints = [
            models.UniqueConstraint(fields=["cuenta", "clave_envio"], name="reint_envio_unico"),
            models.CheckConstraint(condition=Q(importe__gt=0), name="reint_importe_positivo"),
            models.CheckConstraint(
                condition=Q(importe_reconocido__isnull=True)
                | Q(importe_reconocido__gt=0, importe_reconocido__lte=F("importe_fiscal")),
                name="reint_reconocido_valido",
            ),
            models.CheckConstraint(
                condition=~Q(estado="tesoreria") | Q(importe_reconocido__isnull=False), name="reint_tesoreria_con_importe",
            ),
        ]

    @property
    def numero(self):
        return f"REI-{self.pk:06d}"

    @property
    def autorizacion(self):
        """La autorización que vale hoy. Si el trámite volvió a auditoría, la anterior ya no vale."""
        if Estado.LIQUIDACION not in (self.estado, self.estado_retorno) and self.estado != Estado.TESORERIA:
            return None
        return next(reversed(self.autorizaciones.all()), None)


class EventoReintegro(models.Model):
    """Historial append-only. `clave` evita repetir una acción reintentada."""

    reintegro = models.ForeignKey(Reintegro, on_delete=models.PROTECT, related_name="historial")
    clave = models.UUIDField()
    huella = models.CharField(max_length=64)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    cuenta = models.ForeignKey("portal.CuentaPaciente", null=True, on_delete=models.PROTECT, related_name="+")
    area = models.CharField(max_length=16, choices=Area.choices, blank=True, default="")
    accion = models.CharField(max_length=24)
    estado_anterior = models.CharField(max_length=16, choices=Estado.choices, blank=True, default="")
    estado_resultante = models.CharField(max_length=16, choices=Estado.choices)
    motivo = models.TextField(blank=True, default="")
    documentos = models.JSONField(default=list)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["reintegro", "clave"], name="reint_evento_clave_unica"),
            models.CheckConstraint(
                condition=Q(usuario__isnull=False, cuenta__isnull=True) | Q(usuario__isnull=True, cuenta__isnull=False),
                name="reint_evento_un_autor",
            ),
        ]


class AdjuntoReintegro(models.Model):
    reintegro = models.ForeignKey(Reintegro, on_delete=models.PROTECT, related_name="adjuntos")
    # Evento con el que llegó: la presentación o la respuesta a un pedido.
    evento = models.ForeignKey(EventoReintegro, on_delete=models.PROTECT, related_name="adjuntos")
    clave = models.CharField(max_length=20)
    documento = models.CharField(max_length=80)
    nombre = models.CharField(max_length=255)
    ruta = models.CharField(max_length=255, unique=True)
    content_type = models.CharField(max_length=60)
    tamano = models.PositiveIntegerField()
    legible = models.BooleanField(null=True)
    controlado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    controlado_en = models.DateTimeField(null=True)

    class Meta:
        ordering = ["pk"]


class EvaluacionMedica(models.Model):
    """Información de salud: sólo la lee Auditoría médica."""

    reintegro = models.ForeignKey(Reintegro, on_delete=models.PROTECT, related_name="evaluaciones")
    medico = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    patologia = models.CharField(max_length=255)
    prestacion = models.CharField(max_length=255)
    fundamento = models.TextField()
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]


class AutorizacionReintegro(models.Model):
    """Puede haber más de una: un CBU o una factura nuevos obligan a autorizar otra vez."""

    reintegro = models.ForeignKey(Reintegro, on_delete=models.PROTECT, related_name="autorizaciones")
    autorizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    # Copia de los datos autorizados: el documento no cambia después.
    datos = models.JSONField()
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]

    @property
    def numero(self):
        return f"AUT-REI-{self.pk:06d}"


class AvisoReintegro(models.Model):
    class Envio(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        ENVIADO = "enviado", "Enviado"
        ERROR = "error", "Error de envío"

    reintegro = models.ForeignKey(Reintegro, on_delete=models.PROTECT, related_name="avisos")
    evento = models.OneToOneField(EventoReintegro, on_delete=models.PROTECT, related_name="aviso")
    envio = models.CharField(max_length=10, choices=Envio.choices, default=Envio.PENDIENTE)
    creado = models.DateTimeField(auto_now_add=True)
    procesado_en = models.DateTimeField(null=True)

    class Meta:
        ordering = ["pk"]
