"""
Ticketera: mesa de entradas digital de una organización (#345).

Cada área, motivo, contador y ticket pertenece a UNA organización: un
financiador o una institución, exactamente uno de los dos. La API resuelve
los dos tipos (#367); `organizacion.py` concentra lo que cambia entre ellos.

Lo carga un usuario del sistema o, desde el portal del paciente (#358), la
cuenta del afiliado: cada autoría (ticket, comentario, adjunto, evento) guarda
exactamente uno de los dos.

Ningún código fuera de `motor.py` cambia `estado`, `area`, `prioridad`, `tomado_*`,
`en_area_desde` ni `alerta_sin_tomar_en` de un ticket. El historial (`EventoTicket`) y los comentarios no se editan ni se
borran: el modelo lo rechaza.
"""
from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Now
from django.utils import timezone


def _una_autoria(usuario, paciente, nombre):
    """Exactamente uno: un usuario del sistema o una cuenta del portal del paciente (#358)."""
    return models.CheckConstraint(
        condition=(Q(**{f"{usuario}__isnull": False, f"{paciente}__isnull": True})
                   | Q(**{f"{usuario}__isnull": True, f"{paciente}__isnull": False})),
        name=nombre,
    )


class TipoSolicitante(models.Model):
    """Catálogo global: afiliado, prestador, otro, personal interno."""

    AFILIADO = "afiliado"
    PRESTADOR = "prestador"
    OTRO = "otro"
    PERSONAL_INTERNO = "personal_interno"

    codigo = models.CharField(max_length=30, unique=True)
    nombre = models.CharField(max_length=80)
    activo = models.BooleanField(default=True)
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["orden", "id"]
        verbose_name = "tipo de solicitante"
        verbose_name_plural = "tipos de solicitante"

    def __str__(self):
        return self.nombre


class DeOrganizacion(models.Model):
    """Dueño del registro: un financiador o una institución, nunca ambos."""

    financiador = models.ForeignKey(
        "financiadores.Financiador", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    institucion = models.ForeignKey(
        "instituciones.Institucion", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )

    class Meta:
        abstract = True
        constraints = [
            models.CheckConstraint(
                condition=(Q(financiador__isnull=False, institucion__isnull=True)
                           | Q(financiador__isnull=True, institucion__isnull=False)),
                name="%(app_label)s_%(class)s_un_solo_dueno",
            ),
        ]

    @property
    def dueno(self):
        """Filtro ORM que identifica a la organización dueña."""
        if self.financiador_id:
            return {"financiador_id": self.financiador_id}
        return {"institucion_id": self.institucion_id}


def _unico_por_dueno(campos, nombre, condicion=None):
    """Un UniqueConstraint por cada tipo de dueño (NULL no choca en PostgreSQL)."""
    extra = {"condition": condicion} if condicion is not None else {}
    return [
        models.UniqueConstraint(fields=["financiador", *campos], name=f"{nombre}_fin", **extra),
        models.UniqueConstraint(fields=["institucion", *campos], name=f"{nombre}_inst", **extra),
    ]


class AreaTicketera(DeOrganizacion):
    """Área que atiende tickets. Se desactiva, nunca se borra."""

    nombre = models.CharField(max_length=120)
    activa = models.BooleanField(default=True)
    es_mesa_entradas = models.BooleanField(default=False)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre", "id"]
        verbose_name = "área de ticketera"
        verbose_name_plural = "áreas de ticketera"
        constraints = [
            *DeOrganizacion.Meta.constraints,
            *_unico_por_dueno(["nombre"], "ticketera_area_nombre"),
            *_unico_por_dueno([], "ticketera_area_mesa", Q(es_mesa_entradas=True)),
        ]

    def __str__(self):
        return self.nombre


class RolArea(models.Model):
    """Rol genérico del área (NN1, NN2, Coordinación…): una etiqueta de datos, sin permisos.

    Ningún ticket ni evento lo referencia: cambiar quién lo ocupa no toca el historial.
    """

    area = models.ForeignKey(AreaTicketera, on_delete=models.CASCADE, related_name="roles")
    nombre = models.CharField(max_length=60)
    coordinador = models.BooleanField(default=False)

    class Meta:
        ordering = ["-coordinador", "nombre", "id"]
        verbose_name = "rol de área"
        verbose_name_plural = "roles de área"
        constraints = [
            models.UniqueConstraint(fields=["area", "nombre"], name="ticketera_rol_nombre"),
            models.UniqueConstraint(fields=["area"], condition=Q(coordinador=True), name="ticketera_rol_coordinador"),
        ]

    def __str__(self):
        return self.nombre


class IntegranteArea(models.Model):
    """Persona asignada a un área; el referente además marca prioridad."""

    area = models.ForeignKey(AreaTicketera, on_delete=models.CASCADE, related_name="integrantes")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="areas_ticketera")
    referente = models.BooleanField(default=False)
    rol = models.ForeignKey(RolArea, null=True, blank=True, on_delete=models.SET_NULL, related_name="integrantes")

    class Meta:
        ordering = ["area_id", "id"]
        verbose_name = "integrante de área"
        verbose_name_plural = "integrantes de área"
        constraints = [
            models.UniqueConstraint(fields=["area", "usuario"], name="ticketera_integrante_unico"),
        ]

    def __str__(self):
        return f"{self.usuario} en {self.area}"


class MotivoTicket(DeOrganizacion):
    """Motivo de consulta: quién lo ve y a qué área llega."""

    nombre = models.CharField(max_length=160)
    area_destino = models.ForeignKey(AreaTicketera, on_delete=models.PROTECT, related_name="motivos")
    tipos = models.ManyToManyField(TipoSolicitante, related_name="motivos")
    activo = models.BooleanField(default=True)
    es_otros = models.BooleanField(default=False)
    orden = models.PositiveSmallIntegerField(default=0)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["orden", "id"]
        verbose_name = "motivo de ticket"
        verbose_name_plural = "motivos de ticket"
        constraints = [
            *DeOrganizacion.Meta.constraints,
            *_unico_por_dueno(["nombre"], "ticketera_motivo_nombre"),
            *_unico_por_dueno([], "ticketera_motivo_otros", Q(es_otros=True)),
        ]

    def __str__(self):
        return self.nombre


class ContadorTicket(DeOrganizacion):
    """Último número emitido por la organización. Se bloquea en cada alta."""

    ultimo = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "contador de tickets"
        verbose_name_plural = "contadores de tickets"
        constraints = [
            *DeOrganizacion.Meta.constraints,
            *_unico_por_dueno([], "ticketera_contador"),
        ]


class ConfiguracionTicketera(DeOrganizacion):
    """Parámetros de la ticketera de una organización (uno por organización)."""

    dias_alerta_sin_tomar = models.PositiveSmallIntegerField(
        default=5, db_default=5, validators=[MaxValueValidator(365)],
    )

    class Meta:
        verbose_name = "configuración de ticketera"
        verbose_name_plural = "configuraciones de ticketera"
        constraints = [
            *DeOrganizacion.Meta.constraints,
            *_unico_por_dueno([], "ticketera_configuracion"),
        ]


class Ticket(DeOrganizacion):
    class Estado(models.TextChoices):
        RECIBIDO = "recibido", "Recibido"
        EN_ANALISIS = "en_analisis", "En análisis"
        ESPERANDO_DATO = "esperando_dato", "Esperando un dato tuyo"
        SOLUCIONADO = "solucionado", "Solucionado"

    class Prioridad(models.TextChoices):
        NORMAL = "normal", "Normal"
        ALTA = "alta", "Alta"

    class Canal(models.TextChoices):
        WEB = "web", "Web"
        PAPEL = "papel", "Papel"
        MAIL = "mail", "Mail"
        TELEFONO = "telefono", "Teléfono"
        PORTAL = "portal", "Portal del paciente"

    numero = models.PositiveIntegerField()
    tipo_solicitante = models.ForeignKey(TipoSolicitante, on_delete=models.PROTECT, related_name="+")
    motivo = models.ForeignKey(MotivoTicket, on_delete=models.PROTECT, related_name="tickets")
    area = models.ForeignKey(AreaTicketera, on_delete=models.PROTECT, related_name="tickets")
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.RECIBIDO)
    prioridad = models.CharField(max_length=10, choices=Prioridad.choices, default=Prioridad.NORMAL)
    descripcion = models.TextField()
    solicitante_nombre = models.CharField(max_length=160)
    solicitante_identificacion = models.CharField(max_length=60, blank=True)
    solicitante_contacto = models.CharField(max_length=160, blank=True)
    canal = models.CharField(max_length=10, choices=Canal.choices, default=Canal.WEB)
    # Quién lo cargó: un usuario del sistema o, desde el portal, la cuenta del afiliado (#358).
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="tickets_cargados",
    )
    cuenta_paciente = models.ForeignKey(
        "portal.CuentaPaciente", null=True, blank=True, on_delete=models.PROTECT, related_name="tickets",
    )
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)
    cerrado = models.DateTimeField(null=True, blank=True)
    # Quién lo tomó del área y cuándo; vacío hasta que alguien lo toma (#380).
    tomado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="tickets_tomados",
    )
    tomado_en = models.DateTimeField(null=True, blank=True)
    # Llegada al área actual (alta o última derivación) y aviso de «sin tomar».
    en_area_desde = models.DateTimeField(default=timezone.now, db_default=Now())
    alerta_sin_tomar_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creado", "-id"]
        verbose_name = "ticket"
        verbose_name_plural = "tickets"
        constraints = [
            *DeOrganizacion.Meta.constraints,
            *_unico_por_dueno(["numero"], "ticketera_ticket_numero"),
            _una_autoria("creado_por", "cuenta_paciente", "ticketera_ticket_una_autoria"),
        ]
        indexes = [
            models.Index(fields=["financiador", "area", "estado"], name="ticketera_ticket_bandeja"),
            models.Index(fields=["institucion", "area", "estado"], name="ticketera_ticket_bandeja_inst"),
        ]

    def __str__(self):
        return self.codigo

    @property
    def codigo(self):
        return formatear_codigo(self.numero)


def formatear_codigo(numero):
    """`T-00001`: cinco dígitos con ceros, crece si hace falta."""
    return f"T-{numero:05d}"


class _SoloAlta(models.Model):
    """Registro que se crea y nunca se modifica ni se borra."""

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError(f"{self._meta.verbose_name.capitalize()} no se puede modificar.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError(f"{self._meta.verbose_name.capitalize()} no se puede borrar.")


class _SoloAltaQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValueError("Este registro no se puede modificar.")

    def delete(self):
        raise ValueError("Este registro no se puede borrar.")


class ComentarioTicket(_SoloAlta):
    ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, related_name="comentarios")
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    autor_paciente = models.ForeignKey(
        "portal.CuentaPaciente", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    texto = models.TextField()
    interno = models.BooleanField(default=False)
    es_pedido_dato = models.BooleanField(default=False)
    creado = models.DateTimeField(auto_now_add=True)

    objects = _SoloAltaQuerySet.as_manager()

    class Meta:
        ordering = ["creado", "id"]
        verbose_name = "comentario de ticket"
        verbose_name_plural = "comentarios de ticket"
        constraints = [_una_autoria("autor", "autor_paciente", "ticketera_comentario_una_autoria")]


class AdjuntoTicket(models.Model):
    """Archivo en el almacenamiento privado; se descarga solo por la API."""

    ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, related_name="adjuntos")
    comentario = models.ForeignKey(
        ComentarioTicket, null=True, blank=True, on_delete=models.PROTECT, related_name="adjuntos",
    )
    ruta = models.CharField(max_length=255, unique=True)
    nombre = models.CharField(max_length=255)
    content_type = models.CharField(max_length=80)
    tamano = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="+")
    subido_por_paciente = models.ForeignKey(
        "portal.CuentaPaciente", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado", "id"]
        verbose_name = "adjunto de ticket"
        verbose_name_plural = "adjuntos de ticket"
        constraints = [_una_autoria("subido_por", "subido_por_paciente", "ticketera_adjunto_una_autoria")]

    def __str__(self):
        return self.nombre


class EventoTicket(_SoloAlta):
    """Historial inmutable del ticket."""

    class Tipo(models.TextChoices):
        ALTA = "alta", "Alta"
        CAMBIO_ESTADO = "cambio_estado", "Cambio de estado"
        DERIVACION = "derivacion", "Derivación"
        COMENTARIO = "comentario", "Comentario"
        ADJUNTO = "adjunto", "Adjunto"
        PRIORIDAD = "prioridad", "Prioridad"

    ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, related_name="eventos")
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    actor_paciente = models.ForeignKey(
        "portal.CuentaPaciente", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    creado = models.DateTimeField(auto_now_add=True)
    estado_anterior = models.CharField(max_length=20, blank=True)
    estado_nuevo = models.CharField(max_length=20, blank=True)
    area_anterior = models.ForeignKey(
        AreaTicketera, null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    area_nueva = models.ForeignKey(
        AreaTicketera, null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    detalle = models.TextField(blank=True)
    comentario = models.ForeignKey(
        ComentarioTicket, null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    adjunto = models.ForeignKey(
        AdjuntoTicket, null=True, blank=True, on_delete=models.PROTECT, related_name="+",
    )
    interno = models.BooleanField(default=False)

    objects = _SoloAltaQuerySet.as_manager()

    class Meta:
        ordering = ["creado", "id"]
        verbose_name = "evento de ticket"
        verbose_name_plural = "eventos de ticket"
        constraints = [_una_autoria("actor", "actor_paciente", "ticketera_evento_una_autoria")]
