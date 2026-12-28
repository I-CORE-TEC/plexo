"""Catálogo de prestaciones y versiones del formulario base de SURGE."""

import unicodedata

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.db.models import Max, Q
from django.utils import timezone

from .configuracion import validar_campos, validar_documentos, validar_documentos_del_financiador, validar_visibilidad
from .permisos import puede_configurar_apelaciones, puede_configurar_surge


def clave_grupo(nombre):
    texto = unicodedata.normalize("NFD", " ".join(nombre.split()).casefold())
    return "".join(c for c in texto if not unicodedata.combining(c))


class PreguntaSurge(models.Model):
    """Plantilla independiente. Cada versión conserva su propia copia."""
    clave = models.CharField(max_length=120, unique=True)
    campo = models.JSONField()
    activa = models.BooleanField(default=True)


class GrupoSurge(models.Model):
    nombre = models.CharField(max_length=100)
    clave = models.CharField(max_length=300, unique=True, editable=False)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nombre", "pk"]

    def save(self, *args, **kwargs):
        self.nombre = " ".join(self.nombre.split())
        self.clave = clave_grupo(self.nombre)
        if not self.clave:
            raise ValidationError({"nombre": "Ingresá un nombre de grupo."})
        if kwargs.get("update_fields") and "nombre" in kwargs["update_fields"]:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"clave"}
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.nombre


class PrestacionSurge(models.Model):
    codigo = models.SlugField(max_length=80, unique=True)
    nombre = models.CharField(max_length=160)

    class Meta:
        ordering = ["nombre", "pk"]
        permissions = [("configurar_surge", "Puede configurar el catálogo SURGE")]

    def __str__(self):
        return self.nombre

    def version_vigente(self, fecha=None):
        return VersionPrestacionSurge.vigentes(fecha).filter(prestacion=self).first()


class VersionPrestacionSurge(models.Model):
    class Categoria(models.TextChoices):
        MEDICAMENTO = "medicamento", "Medicamentos"
        TRATAMIENTO = "tratamiento", "Tratamientos y sesiones"
        DISCAPACIDAD = "discapacidad", "Discapacidad"

    class PeriodoTope(models.TextChoices):
        MES = "mes", "Mes calendario"
        ANIO = "anio", "Año calendario"
        TRATAMIENTO = "tratamiento", "Tratamiento"

    class Tipo(models.TextChoices):
        CRONICA = "cronica", "Crónica"
        USO_UNICO = "uso_unico", "Uso único"

    prestacion = models.ForeignKey(PrestacionSurge, on_delete=models.PROTECT, related_name="versiones")
    numero = models.PositiveIntegerField(null=True, editable=False)
    # El texto conserva el nombre al publicar. El vínculo identifica al grupo aunque se renombre.
    grupo = models.CharField(max_length=100)
    grupo_catalogo = models.ForeignKey(
        # Durante el despliegue los procesos anteriores sólo escriben el nombre.
        GrupoSurge, on_delete=models.PROTECT, related_name="versiones", blank=True, null=True,
    )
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
        if "items" not in errores:
            claves = [item.get("clave") for item in self.items]
            if any(not isinstance(clave, str) or not clave.strip() or len(clave) > 120 for clave in claves):
                errores["items"] = "Cada ítem necesita un identificador interno de hasta 120 caracteres."
            elif len(claves) != len(set(claves)):
                errores["items"] = "Hay ítems con el mismo identificador interno."
        if not isinstance(self.reglas, dict):
            errores["reglas"] = "Ingresá un objeto con las reglas de la prestación."
        else:
            tope = self.reglas.get("tope_por_afiliado")
            periodo = self.reglas.get("periodo_tope")
            if tope is not None and (type(tope) is not int or tope < 1):
                errores["reglas"] = "El tope por afiliado debe ser una cantidad entera positiva."
            elif periodo is not None and periodo not in self.PeriodoTope.values:
                errores["reglas"] = "Elegí un período válido para el tope por afiliado."
            elif tope is not None and self.publicada_en and not self.items and "campos" not in errores and not any(
                campo.get("clave") == "pedido" and campo.get("tipo") == "numero" for campo in self.campos
            ):
                errores["reglas"] = "Para publicar con tope, agregá un ítem o una pregunta de tipo «Cantidad solicitada»."
        for campo, validar in (("campos", validar_campos), ("documentos", validar_documentos)):
            if campo not in errores:
                try:
                    validar(getattr(self, campo))
                except ValidationError as error:
                    errores[campo] = error.messages
        if not ({"campos", "documentos", "reglas", "items"} & errores.keys()):
            try:
                validar_visibilidad(self.campos, self.documentos, self.reglas.get("secciones", []), self.items)
            except ValidationError as error:
                errores["campos"] = error.messages
        if errores:
            raise ValidationError(errores)

    @transaction.atomic
    def save(self, *args, **kwargs):
        if not self.grupo_catalogo_id:
            self.grupo_catalogo, _ = GrupoSurge.objects.get_or_create(
                clave=clave_grupo(self.grupo), defaults={"nombre": self.grupo},
            )
        if self.pk:
            with transaction.atomic():
                anterior = type(self).objects.select_for_update().get(pk=self.pk)
                if anterior.publicada_en:
                    raise ValidationError("La versión publicada se conserva. Creá un nuevo borrador.")
                return super().save(*args, **kwargs)
        return super().save(*args, **kwargs)

    @classmethod
    def vigentes(cls, fecha=None):
        """Una versión posterior ya iniciada reemplaza a la anterior incluso si luego vence."""
        fecha = fecha or timezone.localdate()
        iniciadas = cls.objects.filter(publicada_en__isnull=False, vigente_desde__lte=fecha)
        posteriores = iniciadas.filter(
            prestacion_id=models.OuterRef("prestacion_id"), numero__gt=models.OuterRef("numero"),
        )
        return iniciadas.filter(
            ~models.Exists(posteriores), Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gte=fecha),
        )

    @classmethod
    @transaction.atomic
    def publicar(cls, version_id, usuario):
        if not puede_configurar_surge(usuario):
            raise PermissionDenied
        version = cls.objects.select_for_update().get(pk=version_id)
        if version.publicada_en:
            return version
        grupos = GrupoSurge.objects.select_for_update()
        if version.grupo_catalogo_id:
            grupo = grupos.get(pk=version.grupo_catalogo_id)
        else:
            grupo, _ = grupos.get_or_create(
                clave=clave_grupo(version.grupo), defaults={"nombre": version.grupo},
            )
            version.grupo_catalogo = grupo
        if not grupo.activo:
            raise ValidationError({"grupo": "Seleccioná un grupo activo antes de publicar."})
        version.grupo = grupo.nombre
        prestacion = PrestacionSurge.objects.select_for_update().get(pk=version.prestacion_id)
        version.numero = (prestacion.versiones.aggregate(ultimo=Max("numero"))["ultimo"] or 0) + 1
        version.publicada_en = timezone.now()
        version.publicada_por = usuario
        version.full_clean()
        version.save(update_fields=["grupo", "grupo_catalogo", "numero", "publicada_en", "publicada_por"])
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


class VersionRequisitosSurge(models.Model):
    """Cambios de un financiador sobre una versión del catálogo."""

    financiador = models.ForeignKey("financiadores.Financiador", on_delete=models.PROTECT)
    base = models.ForeignKey(VersionPrestacionSurge, on_delete=models.PROTECT, related_name="requisitos")
    numero = models.PositiveIntegerField(null=True, editable=False)
    campos_extra = models.JSONField(default=list, blank=True)
    campos_quitados = models.JSONField(default=list, blank=True)
    documentos_extra = models.JSONField(default=list, blank=True)
    documentos_quitados = models.JSONField(default=list, blank=True)
    publicada_en = models.DateTimeField(null=True, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["financiador", "base", "numero"],
                name="surge_requisitos_version_unica",
            ),
        ]

    def __str__(self):
        return f"{self.financiador} · {self.base} · {self.numero or 'Borrador'}"

    @classmethod
    def version_publicada(cls, base, financiador):
        return cls.objects.filter(
            base=base, financiador=financiador, publicada_en__isnull=False
        ).order_by("-numero").first()

    @staticmethod
    def combinar(base, extras, quitados):
        reemplazos = {extra["clave"]: extra for extra in extras}
        efectivos = {
            campo["clave"]: reemplazos.pop(campo["clave"], campo)
            for campo in base
            if campo["clave"] not in quitados
        }
        efectivos.update(reemplazos)
        return list(efectivos.values())

    @property
    def campos(self):
        return self.combinar(self.base.campos, self.campos_extra, self.campos_quitados)

    @property
    def documentos(self):
        return self.combinar(self.base.documentos, self.documentos_extra, self.documentos_quitados)

    def clean(self):
        super().clean()
        errores = {}
        if self.base_id and not self.base.publicada_en:
            errores["base"] = "Seleccioná una versión base publicada."
        for tipo, validar in (
            ("campos", validar_campos), ("documentos", validar_documentos_del_financiador)
        ):
            campo_extra, campo_quitado = f"{tipo}_extra", f"{tipo}_quitados"
            extras, quitados = getattr(self, campo_extra), getattr(self, campo_quitado)
            if not isinstance(extras, list) or not all(isinstance(extra, dict) for extra in extras):
                errores[campo_extra] = "Ingresá una lista de objetos."
                continue
            try:
                validar(extras)
            except ValidationError as error:
                errores[campo_extra] = error.messages
                continue
            if not isinstance(quitados, list) or not all(isinstance(clave, str) for clave in quitados):
                errores[campo_quitado] = "Seleccioná los requisitos de la versión base que querés quitar."
                continue
            if self.base_id and set(quitados) - {campo["clave"] for campo in getattr(self.base, tipo)}:
                errores[campo_quitado] = "Solo podés quitar requisitos de la versión base."
            if set(quitados) & {extra["clave"] for extra in extras}:
                errores[campo_quitado] = "No podés quitar y reemplazar el mismo requisito."
        if not errores and self.base_id:
            try:
                validar_visibilidad(self.campos, self.documentos, self.base.reglas.get("secciones", []), self.base.items)
            except ValidationError as error:
                errores["campos_extra"] = error.messages
        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        if self.pk:
            with transaction.atomic():
                anterior = type(self).objects.select_for_update().get(pk=self.pk)
                if anterior.publicada_en:
                    raise ValidationError("La configuración publicada se conserva. Creá un nuevo borrador.")
                return super().save(*args, **kwargs)
        return super().save(*args, **kwargs)

    @classmethod
    @transaction.atomic
    def publicar(cls, version_id, usuario):
        version = cls.objects.select_for_update().get(pk=version_id)
        if not puede_configurar_surge(usuario) and not puede_configurar_apelaciones(usuario, version.financiador_id):
            raise PermissionDenied
        if version.publicada_en:
            return version
        base = VersionPrestacionSurge.objects.select_for_update().get(pk=version.base_id)
        versiones = base.requisitos.filter(financiador=version.financiador)
        version.numero = (versiones.aggregate(ultimo=Max("numero"))["ultimo"] or 0) + 1
        version.publicada_en = timezone.now()
        version.full_clean()
        version.save(update_fields=["numero", "publicada_en"])
        return version


class SolicitudSurge(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        OBSERVADO = "observado", "Observado"
        CONFIRMACION = "confirmacion", "Esperando confirmación"
        APELACION = "apelacion", "En apelación"
        ACEPTADO = "aceptado", "Aceptado"
        RECHAZADO = "rechazado", "Rechazado"

    cuenta = models.ForeignKey("portal.CuentaPaciente", on_delete=models.PROTECT)
    afiliado = models.ForeignKey("financiadores.Afiliado", on_delete=models.PROTECT)
    version = models.ForeignKey(VersionPrestacionSurge, on_delete=models.PROTECT)
    requisitos = models.ForeignKey(VersionRequisitosSurge, null=True, on_delete=models.PROTECT)
    expediente_anterior = models.ForeignKey(
        "self", null=True, on_delete=models.PROTECT, related_name="pedidos_adicionales",
    )
    adjuntos_reutilizados = models.ManyToManyField("AdjuntoSurge", related_name="+", blank=True)
    empadronamiento = models.ForeignKey("financiadores.EmpadronamientoSurge", null=True, on_delete=models.PROTECT)
    clave_envio = models.UUIDField()
    huella_envio = models.CharField(max_length=64)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.PENDIENTE)
    respuestas = models.JSONField(default=dict)
    creada_en = models.DateTimeField(auto_now_add=True)
    plazo_auditoria = models.DateTimeField()
    plazo_afiliado = models.DateTimeField(null=True)
    autorizada_desde = models.DateField(null=True)
    autorizada_hasta = models.DateField(null=True)
    auditor_apelacion = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    apela_en_segunda_instancia = models.BooleanField(default=False, db_default=False)

    class Meta:
        ordering = ["-creada_en", "-pk"]
        constraints = [models.UniqueConstraint(fields=["cuenta", "clave_envio"], name="surge_solicitud_envio_unico")]


class AdjuntoSurge(models.Model):
    solicitud = models.ForeignKey(SolicitudSurge, on_delete=models.PROTECT, related_name="adjuntos")
    evento = models.ForeignKey(
        "EventoSolicitudSurge", null=True, on_delete=models.PROTECT, related_name="adjuntos",
    )
    clave = models.CharField(max_length=160)
    nombre = models.CharField(max_length=255)
    ruta = models.CharField(max_length=255, unique=True)
    content_type = models.CharField(max_length=100)
    tamano = models.PositiveIntegerField()
    vencimiento = models.DateField(null=True)


class EventoSolicitudSurge(models.Model):
    solicitud = models.ForeignKey(SolicitudSurge, on_delete=models.PROTECT, related_name="historial")
    auditor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    cuenta = models.ForeignKey("portal.CuentaPaciente", null=True, on_delete=models.PROTECT)
    accion = models.CharField(max_length=20)
    estado_anterior = models.CharField(max_length=20, choices=SolicitudSurge.Estado)
    estado_resultante = models.CharField(max_length=20, choices=SolicitudSurge.Estado)
    motivo = models.TextField(blank=True)
    cantidades = models.JSONField(default=dict)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado_en", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(auditor__isnull=False, cuenta__isnull=True) | Q(auditor__isnull=True, cuenta__isnull=False),
                name="surge_evento_un_autor",
            ),
        ]


class EnvioAvisoSurge(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        ENVIADO = "enviado", "Enviado"
        ERROR = "error", "Error de envío"

    solicitud = models.ForeignKey(SolicitudSurge, on_delete=models.PROTECT, related_name="avisos")
    evento = models.CharField(max_length=20, choices=AvisoSurge.Evento)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    creado_en = models.DateTimeField(auto_now_add=True)
    procesado_en = models.DateTimeField(null=True)
    vencimiento = models.DateField(null=True)

    class Meta:
        ordering = ["creado_en", "pk"]


class CircuitoApelacionSurge(models.Model):
    financiador = models.OneToOneField("financiadores.Financiador", on_delete=models.PROTECT, related_name="circuito_apelacion_surge")
    segunda_instancia_activa = models.BooleanField(default=False)
    integrantes = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="+", blank=True)
