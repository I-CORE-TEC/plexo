"""Cobertura administrativa. No constituye una historia clínica compartida."""
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.signals import post_delete
from django.dispatch import receiver


class Financiador(models.Model):
    nombre = models.CharField(max_length=160)
    tipo = models.CharField(max_length=20, choices=[("obra_social", "Obra social"), ("mutual", "Mutual"), ("otro", "Otro financiador")])
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nombre", "id"]


class VistaPadron(models.Model):
    """Preferencia personal; no modifica datos ni permisos del padrón."""

    financiador = models.ForeignKey(Financiador, on_delete=models.CASCADE, related_name="+")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    columnas = models.JSONField(default=list)
    filtros = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["usuario", "financiador"], name="fin_vista_padron_usuario_unica")]


class ConfiguracionFiltrosPadron(models.Model):
    """Campos ofrecidos en el panel de filtros de un financiador."""

    financiador = models.OneToOneField(Financiador, on_delete=models.CASCADE, related_name="+")
    campos = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name = "configuración de filtros del padrón"
        verbose_name_plural = "configuraciones de filtros del padrón"

    def clean(self):
        from .padron_filtros import validar_campos

        super().clean()
        validar_campos(self.campos)

    def __str__(self):
        return f"Filtros del padrón · {self.financiador}"


class MembresiaFinanciadorManager(models.Manager):
    """Oculta al actor sus pertenencias con una baja posterior al inicio de su sesión.

    Misma regla que `accounts.MembresiaManager` (#172, decisión 5 del 19/10): una
    baja en el financiador A cierra A para las sesiones anteriores aunque se
    reactive. Los filtros por join (`membresiafinanciador__...`) no pasan por acá.
    """

    def get_queryset(self):
        from apps.accounts.sesiones import aplicar_corte_financiadores

        return aplicar_corte_financiadores(super().get_queryset())


class PerfilCompras(models.TextChoices):
    OPERADOR = "operador", "Operador de Compras"
    JEFE = "jefe", "Jefe de Compras"
    GERENCIA = "gerencia", "Gerencia"


class MembresiaFinanciador(models.Model):
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    rol = models.CharField(max_length=10, choices=[("admin", "Administrador"), ("operador", "Operador"), ("auditor", "Auditor")])
    activo = models.BooleanField(default=True)
    creo_cuenta = models.BooleanField(default=False, editable=False)
    resuelve_autorizaciones = models.BooleanField(default=False)
    # Perfiles exclusivos por financiador. No otorgan acceso clínico fuera de SURGE.
    perfil_surge = models.CharField(max_length=7, blank=True, default="", db_default="",
                                    choices=[("medico", "Auditoría SURGE"), ("externo", "Auditoría 2")])
    auditoria_medica = models.BooleanField(default=False, db_default=False)
    acceso_padron_salud = models.BooleanField(default=False, db_default=False)
    acceso_padron_cobranza = models.BooleanField(default=False, db_default=False)
    tesoreria_proveedores = models.BooleanField(default=False, db_default=False)
    perfil_compras = models.CharField(max_length=12, choices=PerfilCompras.choices, blank=True, default="", db_default="")
    # Áreas del circuito de autorizaciones (#383). La médica es `auditoria_medica`.
    auditoria_administrativa = models.BooleanField(default=False, db_default=False)
    auditoria_odontologica = models.BooleanField(default=False, db_default=False)
    auditoria_servicio_social = models.BooleanField(default=False, db_default=False)
    auditoria_gerencia = models.BooleanField(default=False, db_default=False)
    # Áreas propias de Reintegros (#508); la auditoría reutiliza las de arriba.
    reintegros_mesa = models.BooleanField(default=False, db_default=False)
    reintegros_autorizacion = models.BooleanField(default=False, db_default=False)
    reintegros_liquidacion = models.BooleanField(default=False, db_default=False)

    objects = MembresiaFinanciadorManager()
    objects_sin_corte = models.Manager()

    class Meta:
        base_manager_name = "objects_sin_corte"
        constraints = [
            models.UniqueConstraint(fields=["financiador", "usuario"], name="fin_membresia_unica"),
            models.CheckConstraint(
                name="fin_perfil_surge_exclusivo",
                condition=Q(perfil_surge="") | Q(
                    perfil_surge__in=["medico", "externo"], rol="auditor", auditoria_medica=False,
                    resuelve_autorizaciones=False, acceso_padron_salud=False, acceso_padron_cobranza=False,
                    tesoreria_proveedores=False, perfil_compras="", auditoria_administrativa=False,
                    auditoria_odontologica=False, auditoria_servicio_social=False, auditoria_gerencia=False,
                    reintegros_mesa=False, reintegros_autorizacion=False, reintegros_liquidacion=False,
                ),
            ),
        ]

    def save(self, *args, **kwargs):
        # Igual que `accounts.Membresia`: se compara contra la fila guardada.
        # `.update()` masivo no pasa por acá.
        anterior = None
        if self.pk is not None:
            anterior = MembresiaFinanciador.objects_sin_corte.filter(pk=self.pk).values("activo", "financiador_id", "rol").first()
        super().save(*args, **kwargs)
        if anterior and anterior["activo"] and (
            not self.activo or anterior["financiador_id"] != self.financiador_id or anterior["rol"] != self.rol
        ):
            BajaMembresiaFinanciador.objects.create(usuario_id=self.usuario_id, financiador_id=anterior["financiador_id"])


class BajaMembresiaFinanciador(models.Model):
    """Registro append-only de bajas de pertenencia a un financiador.

    Una sesión institucional creada en o antes de la baja ya no ve ese
    financiador. Tabla propia y no una FK más en `accounts.BajaMembresia`: allí
    `institucion` nula significa alcance global y `accounts` no depende de
    `financiadores` en sus migraciones.
    """
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    financiador = models.ForeignKey(Financiador, on_delete=models.CASCADE, related_name="+")
    momento = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["usuario", "momento"], name="fin_baja_usuario_idx")]
        verbose_name = "baja de membresía de financiador"
        verbose_name_plural = "bajas de membresía de financiador"


@receiver(post_delete, sender=MembresiaFinanciador, dispatch_uid="financiadores_baja_por_borrado")
def registrar_baja_por_borrado(sender, instance, **kwargs):
    # Borrar y volver a crear no rehabilita sesiones anteriores. Usuario y
    # Financiador protegen la membresía: no hay cascada que excluir.
    if instance.activo:
        BajaMembresiaFinanciador.objects.create(usuario_id=instance.usuario_id, financiador_id=instance.financiador_id)


class TipoProductoCompra(models.TextChoices):
    MEDICAMENTO = "medicamento", "Medicamento"
    PROTESIS = "protesis", "Prótesis"
    ORTESIS = "ortesis", "Órtesis"


class PrestacionComun(models.Model):
    codigo = models.CharField(max_length=60, unique=True)
    nombre = models.CharField(max_length=160)
    categoria = models.CharField(max_length=80)
    tipo_producto_compra = models.CharField(max_length=16, choices=TipoProductoCompra.choices, blank=True, default="", db_default="")
    activo = models.BooleanField(default=True)
    # Alta por importación del Nomenclador (#385); nulo para lo cargado a mano.
    importacion_nomenclador = models.ForeignKey("financiadores.ImportacionNomenclador", null=True, blank=True, on_delete=models.PROTECT, related_name="altas")

    class Meta:
        ordering = ["codigo"]


class VinculoPrestacion(models.Model):
    prestacion = models.OneToOneField("finanzas.Prestacion", on_delete=models.PROTECT)
    comun = models.ForeignKey(PrestacionComun, on_delete=models.PROTECT)


class Plan(models.Model):
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    codigo = models.CharField(max_length=60)
    nombre = models.CharField(max_length=160)
    activo = models.BooleanField(default=True)
    tipo = models.CharField(max_length=12, blank=True, choices=[("base", "Base"), ("superador", "Superador"), ("privado", "Privado")], default='', db_default='')

    class Meta:
        ordering = ["codigo", "id"]
        constraints = [models.UniqueConstraint(fields=["financiador", "codigo"], name="fin_plan_codigo")]


class ReglaCobertura(models.Model):
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    plan = models.ForeignKey(Plan, null=True, blank=True, on_delete=models.PROTECT)
    prestacion = models.ForeignKey(PrestacionComun, null=True, blank=True, on_delete=models.PROTECT)
    categoria = models.CharField(max_length=80, blank=True)
    porcentaje = models.DecimalField(max_digits=5, decimal_places=2)
    cupo = models.PositiveIntegerField(null=True, blank=True)
    periodo = models.CharField(max_length=4, choices=[("mes", "Mes calendario"), ("anio", "Año calendario")], default="anio")
    vigente_desde = models.DateField()
    requiere_autorizacion = models.BooleanField(default=False)
    # #385 (R10, D3): Auditoría Administrativa resuelve sola; si no, dictamina el área (vacío = Auditoría Médica).
    sin_dictamen = models.BooleanField(default=False, db_default=False)
    area_dictamen = models.CharField(max_length=20, blank=True, default="", db_default="", choices=[("medica", "Auditoría Médica"), ("odontologica", "Auditoría Odontológica"), ("servicio_social", "Servicio Social")])
    creado = models.DateTimeField(auto_now_add=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        ordering = ["-vigente_desde", "-id"]
        constraints = [models.CheckConstraint(condition=Q(porcentaje__gte=0, porcentaje__lte=100), name="fin_porcentaje_valido")]


class Convenio(models.Model):
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    institucion = models.ForeignKey("instituciones.Institucion", on_delete=models.PROTECT)
    estado = models.CharField(max_length=12, default="propuesto", choices=[("propuesto", "Propuesto"), ("activo", "Activo"), ("rechazado", "Rechazado"), ("finalizado", "Finalizado")])
    propuesto_por = models.CharField(max_length=12, choices=[("hospital", "Hospital"), ("financiador", "Financiador"), ("plataforma", "Plataforma")])
    porcentaje_default = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    plazo_autorizacion_horas = models.PositiveIntegerField(null=True, blank=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="convenios_creados")
    aceptado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="convenios_aceptados")
    aceptado_en = models.DateTimeField(null=True)
    cerrado_en = models.DateTimeField(null=True, blank=True)
    cerrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="convenios_cerrados")
    motivo_cierre = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["financiador", "institucion"], condition=Q(estado__in=["propuesto", "activo"]), name="fin_convenio_abierto_unico")]


class ReglaFinCobertura(models.Model):
    """Regla versionada de fin de cobertura tras una baja (#321). Nunca se edita el cálculo en el lugar:
    cambiarla cierra la versión vigente (`vigente_hasta`, exclusivo) y crea otra."""
    CALCULOS = [("mismo_dia", "El mismo día"), ("fin_de_mes", "Fin de mes"), ("fin_de_mes_mas_n", "Fin de mes + N meses"), ("segun_motivo_notificado", "Según el motivo notificado")]
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT, related_name="reglas_fin_cobertura")
    motivo = models.CharField(max_length=40, blank=True, default="", db_default="")
    regimen = models.CharField(max_length=12, blank=True, choices=[(x, x) for x in ("dependencia", "monotributo", "pasivo", "desempleo", "adherente")], default="", db_default="")
    calculo = models.CharField(max_length=24, choices=CALCULOS)
    meses = models.PositiveSmallIntegerField(default=0, db_default=0)
    vigente_desde = models.DateField()
    vigente_hasta = models.DateField(null=True, blank=True)
    motivo_cambio = models.CharField(max_length=255, blank=True, default="", db_default="")
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reglas_fin_cobertura_creadas")
    creado = models.DateTimeField(auto_now_add=True)
    cerrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="reglas_fin_cobertura_cerradas")
    cerrado_en = models.DateTimeField(null=True, blank=True)
    reemplaza = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reemplazada_por")

    class Meta:
        ordering = ["-vigente_desde", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["financiador", "motivo", "regimen"], condition=Q(vigente_hasta__isnull=True), name="fin_regla_fin_abierta_unica"),
            models.CheckConstraint(condition=(Q(calculo="fin_de_mes_mas_n", meses__gte=1, meses__lte=120) | (~Q(calculo="fin_de_mes_mas_n") & Q(meses=0))), name="fin_regla_fin_meses"),
            models.CheckConstraint(condition=Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gt=models.F("vigente_desde")), name="fin_regla_fin_intervalo"),
        ]


class Afiliado(models.Model):
    """Identidad estable del pagador; cambiar el número/plan no reinicia su cupo."""
    class CategoriaOstel(models.TextChoices):
        ACTIVO = "activo", "Activo"
        PASIVO = "pasivo", "Pasivo"

    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    geografia = models.ForeignKey("geografia.Ubicacion", null=True, blank=True, on_delete=models.PROTECT, related_name="afiliados")
    geografia_laboral = models.ForeignKey("geografia.Ubicacion", null=True, blank=True, on_delete=models.PROTECT, related_name="afiliados_laboral")
    numero = models.CharField(max_length=80)
    numero_interno = models.CharField(max_length=80, blank=True, default="", db_default="")
    # El registro administrativo puede existir sin habilitar usos prestacionales.
    cobertura_habilitada = models.BooleanField(default=True, db_default=True)
    documento = models.CharField(max_length=80)
    nombre = models.CharField(max_length=160)
    plan = models.ForeignKey(Plan, null=True, blank=True, on_delete=models.PROTECT)
    desde = models.DateField()
    finalizado_en = models.DateTimeField(null=True, blank=True)
    finalizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="afiliaciones_finalizadas")
    motivo_finalizacion = models.CharField(max_length=255, blank=True)
    revision = models.PositiveIntegerField(default=1, db_default=1)
    tipo_documento = models.CharField(max_length=5, blank=True, choices=[(x, x) for x in ("DNI", "LE", "LC", "CI", "PAS", "OTRO", "DU", "ET", "CM")], default='', db_default='')
    cuil = models.CharField(max_length=11, blank=True, default='', db_default='')
    nombres = models.CharField(max_length=160, blank=True, default='', db_default='')
    apellidos = models.CharField(max_length=160, blank=True, default='', db_default='')
    sexo = models.CharField(max_length=1, blank=True, choices=[(x, x) for x in ("F", "M", "X")], default='', db_default='')
    fecha_nacimiento = models.DateField(null=True, blank=True)
    nacionalidad = models.CharField(max_length=80, blank=True, default='', db_default='')
    estado_civil = models.CharField(max_length=40, blank=True, default='', db_default='')
    calle = models.CharField(max_length=160, blank=True, default='', db_default='')
    altura = models.CharField(max_length=20, blank=True, default='', db_default='')
    piso = models.CharField(max_length=20, blank=True, default='', db_default='')
    departamento = models.CharField(max_length=20, blank=True, default='', db_default='')
    codigo_postal = models.CharField(max_length=20, blank=True, default='', db_default='')
    localidad = models.CharField(max_length=100, blank=True, default='', db_default='')
    partido = models.CharField(max_length=100, blank=True, default='', db_default='')
    provincia = models.CharField(max_length=100, blank=True, default='', db_default='')
    telefono = models.CharField(max_length=60, blank=True, default='', db_default='')
    celular = models.CharField(max_length=60, blank=True, default='', db_default='')
    email = models.EmailField(blank=True, default='', db_default='')
    regimen = models.CharField(max_length=12, blank=True, choices=[(x, x) for x in ("dependencia", "monotributo", "pasivo", "desempleo", "adherente")], default='', db_default='')
    empleador = models.CharField(max_length=160, blank=True, default='', db_default='')
    actividad_laboral = models.CharField(max_length=160, blank=True, default='', db_default='')
    cuit_empleador = models.CharField(max_length=11, blank=True, default='', db_default='')
    domicilio_laboral = models.CharField(max_length=255, blank=True, default='', db_default='')
    telefono_laboral = models.CharField(max_length=60, blank=True, default='', db_default='')
    email_laboral = models.EmailField(blank=True, default='', db_default='')
    subsidio_desde = models.DateField(null=True, blank=True)
    subsidio_hasta = models.DateField(null=True, blank=True)
    alta_administrativa = models.DateField(null=True, blank=True)
    delegacion = models.CharField(max_length=100, blank=True, default='', db_default='')
    estado_tramite = models.CharField(max_length=12, default="pendiente", choices=[(x, x) for x in ("pendiente", "en_revision", "observado", "completo")], db_default='pendiente')
    credencial_tipo = models.CharField(max_length=80, blank=True, default='', db_default='')
    credencial_fecha = models.DateField(null=True, blank=True)
    solicitud_baja = models.DateField(null=True, blank=True)
    baja_efectiva = models.DateField(null=True, blank=True)
    fin_prestacional_informado = models.DateField(null=True, blank=True)
    # Calculado al registrar la baja (#321); no es editable desde la ficha.
    fin_prestacional = models.DateField(null=True, blank=True)
    fin_prestacional_regla = models.ForeignKey(ReglaFinCobertura, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    fin_prestacional_origen = models.CharField(max_length=8, blank=True, choices=[("regla", "Regla"), ("defecto", "Por defecto"), ("titular", "Titular")], default="", db_default="")
    motivo_baja_codigo = models.CharField(max_length=40, blank=True, default="", db_default="")
    motivo_notificado = models.CharField(max_length=40, blank=True, default="", db_default="")
    motivo_baja = models.CharField(max_length=255, blank=True, default='', db_default='')
    causa_baja = models.CharField(max_length=16, blank=True, choices=[(x, x) for x in ("cese_laboral", "traspaso", "fallecimiento", "edad", "renuncia", "mora", "judicial", "otra")], default='', db_default='')
    titular = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="familiares")
    parentesco = models.CharField(max_length=12, blank=True, choices=[(x, x) for x in ("conyuge", "hijo", "hija", "conviviente", "otro")], default='', db_default='')
    # Identidad OSTEL (#320): sin restricción de unicidad a propósito; ninguna
    # combinación asegura unicidad histórica, así que se conserva el historial.
    codemp = models.CharField(max_length=40, blank=True, default='', db_default='')
    carnet = models.CharField(max_length=40, blank=True, default='', db_default='')
    niv = models.CharField(max_length=10, blank=True, default='', db_default='')
    # TIPO en lotes OSTEL aplicados. No expresa régimen laboral ni vigencia.
    categoria_ostel = models.CharField(max_length=6, choices=CategoriaOstel.choices, blank=True, default="", db_default="")
    # Cambio de titular (#320): vencimiento puntual de 3 meses; no termina la afiliación.
    vence_cambio_titular = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["nombre", "id"]
        constraints = [
            models.UniqueConstraint(fields=["financiador", "documento"], name="fin_afiliado_documento"),
            models.UniqueConstraint(fields=["financiador", "numero_interno"], condition=~Q(numero_interno=""), name="fin_afiliado_numero_interno"),
            models.UniqueConstraint(fields=["financiador", "cuil"], condition=~Q(cuil=""), name="fin_afiliado_cuil"),
            models.CheckConstraint(condition=~Q(titular=models.F("pk")), name="fin_familia_no_autovinculo"),
        ]
        indexes = [
            models.Index(fields=["financiador", "alta_administrativa"], name="fin_padron_alta"),
            models.Index(fields=["financiador", "baja_efectiva"], name="fin_padron_baja"),
            models.Index(fields=["financiador", "regimen"], name="fin_padron_regimen"),
        ]


class RegistroFactura(models.Model):
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    direccion = models.CharField(max_length=10, choices=[("recibida", "Recibida"), ("emitida", "Emitida por el financiador")])
    contraparte_tipo = models.CharField(max_length=12, choices=[("institucion", "Institución"), ("afiliado", "Afiliado")])
    convenio = models.ForeignKey(Convenio, null=True, blank=True, on_delete=models.PROTECT)
    afiliado = models.ForeignKey(Afiliado, null=True, blank=True, on_delete=models.PROTECT)
    contraparte_nombre = models.CharField(max_length=160)
    contraparte_identificador = models.CharField(max_length=80, blank=True)
    tipo = models.CharField(max_length=16, choices=[("factura", "Factura"), ("nota_credito", "Nota de crédito"), ("nota_debito", "Nota de débito"), ("otro", "Otro")])
    letra = models.CharField(max_length=1, blank=True, choices=[("", "Ninguna"), ("A", "A"), ("B", "B"), ("C", "C"), ("M", "M")])
    numero = models.CharField(max_length=120)
    fecha = models.DateField()
    importe = models.DecimalField(max_digits=14, decimal_places=2)
    periodo = models.CharField(max_length=100, blank=True)
    concepto = models.CharField(max_length=255, blank=True)
    observaciones = models.TextField(blank=True)
    clave_duplicado = models.CharField(max_length=64)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="facturas_registradas")
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)
    adjunto_ruta = models.CharField(max_length=255, blank=True)
    adjunto_nombre = models.CharField(max_length=255, blank=True)
    adjunto_content_type = models.CharField(max_length=80, blank=True)
    adjunto_tamano = models.PositiveIntegerField(null=True, blank=True)
    adjunto_sha256 = models.CharField(max_length=64, blank=True)
    adjunto_subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="facturas_adjuntadas")
    adjunto_fecha = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-fecha", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["financiador", "clave_duplicado"], name="fin_factura_duplicado"),
            models.CheckConstraint(condition=Q(importe__gt=0), name="fin_factura_importe_positivo"),
        ]


class HistorialAfiliacion(models.Model):
    afiliado = models.ForeignKey(Afiliado, on_delete=models.PROTECT, related_name="historial")
    numero = models.CharField(max_length=80)
    documento = models.CharField(max_length=80, blank=True)
    plan = models.ForeignKey(Plan, null=True, blank=True, on_delete=models.PROTECT)
    desde = models.DateField()
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    registrado = models.DateTimeField(auto_now_add=True)
    tipo = models.CharField(max_length=15, default="actualizacion", choices=[("actualizacion", "Actualización"), ("finalizacion", "Finalización"), ("reactivacion", "Reactivación")])
    motivo = models.CharField(max_length=255, blank=True)
    cambios = models.JSONField(default=dict, db_default={})
    origen = models.CharField(max_length=20, default="manual", db_default='manual')
    lote = models.ForeignKey("Importacion", null=True, blank=True, on_delete=models.PROTECT)


class DocumentoLegajo(models.Model):
    """Presentación administrativa registrada; sin adjunto binario ni datos de salud."""
    afiliado = models.ForeignKey(Afiliado, on_delete=models.PROTECT, related_name="legajo")
    tipo = models.CharField(max_length=12, choices=[(x, x) for x in ("dni", "cuil", "domicilio", "laboral", "estudio", "matrimonio", "nacimiento")])
    estado = models.CharField(max_length=12, default="pendiente", choices=[(x, x) for x in ("pendiente", "presentado", "observado", "verificado", "exento")])
    presentado_en = models.DateField(null=True, blank=True)
    verificado_en = models.DateField(null=True, blank=True)
    vence_en = models.DateField(null=True, blank=True)
    referencia = models.CharField(max_length=255, blank=True)


class SaludPadron(models.Model):
    """Condiciones declaradas del padrón. No modifica ni amplía historia clínica."""
    afiliado = models.OneToOneField(Afiliado, on_delete=models.PROTECT, related_name="salud_padron")
    revision = models.PositiveIntegerField(default=1)
    # Código de origen, no clasificación ni evidencia de elegibilidad.
    codpar_ostel = models.CharField(max_length=40, blank=True, default="", db_default="")
    cud = models.BooleanField(null=True, blank=True)
    cud_numero = models.CharField(max_length=80, blank=True)
    cud_presentado_en = models.DateField(null=True, blank=True)
    cud_vencimiento = models.DateField(null=True, blank=True)
    cud_referencia = models.CharField(max_length=255, blank=True)
    dbt = models.BooleanField(null=True, blank=True)
    cronicas = models.CharField(max_length=1000, blank=True)
    parentesco_sensible = models.CharField(max_length=12, blank=True, choices=[("discapacidad", "Discapacidad")])


class CobranzaPadron(models.Model):
    """Información administrativa declarada, sin saldo contable ni verificación bancaria."""
    afiliado = models.OneToOneField(Afiliado, on_delete=models.PROTECT, related_name="cobranza_padron")
    revision = models.PositiveIntegerField(default=1)
    situacion = models.CharField(max_length=12, default="sin_informar", choices=[(x, x) for x in ("sin_informar", "al_dia", "deuda", "plan_pago", "exento")])
    fuente = models.CharField(max_length=160, blank=True)
    informado_en = models.DateField(null=True, blank=True)
    modalidad = models.CharField(max_length=14, blank=True, choices=[(x, x) for x in ("efectivo", "transferencia", "debito_cbu", "tarjeta", "cupon", "recibo_sueldo")])
    banco = models.CharField(max_length=120, blank=True)
    proveedor_cupon = models.CharField(max_length=80, blank=True)
    dia_vencimiento = models.PositiveSmallIntegerField(null=True, blank=True)
    cupon = models.CharField(max_length=120, blank=True)
    cbu = models.CharField(max_length=22, blank=True)
    cuit_titular = models.CharField(max_length=11, blank=True)
    titular_cuenta = models.CharField(max_length=160, blank=True)
    emisor_tarjeta = models.CharField(max_length=80, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(dia_vencimiento__isnull=True) | Q(dia_vencimiento__gte=1, dia_vencimiento__lte=31), name="fin_padron_dia_vencimiento")]


class HistorialPadronProtegido(models.Model):
    """Sólo se consulta con la designación correspondiente al bloque."""
    afiliado = models.ForeignKey(Afiliado, on_delete=models.PROTECT)
    bloque = models.CharField(max_length=10, choices=[("salud", "Salud"), ("cobranza", "Cobranza")])
    revision = models.PositiveIntegerField()
    cambios = models.JSONField(default=dict)
    motivo = models.CharField(max_length=255)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    registrado = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["afiliado", "bloque", "-id"], name="fin_padron_hist_protegido")]


class VinculoCiudadano(models.Model):
    afiliado = models.ForeignKey(Afiliado, on_delete=models.PROTECT)
    ciudadano = models.ForeignKey("registros.Ciudadano", on_delete=models.PROTECT)
    verificado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["afiliado", "ciudadano"], name="fin_vinculo_ciudadano")]


class AfiliacionCaso(models.Model):
    caso = models.ForeignKey("casos.Caso", on_delete=models.PROTECT, related_name="afiliaciones_financieras")
    afiliado = models.ForeignKey(Afiliado, null=True, on_delete=models.PROTECT)
    plan = models.ForeignKey(Plan, null=True, on_delete=models.PROTECT)
    estado = models.CharField(max_length=12, choices=[("verificada", "Verificada"), ("pendiente", "Pendiente"), ("particular", "Particular")])
    declaracion = models.CharField(max_length=160, blank=True)
    hecho_revision = models.ForeignKey("finanzas.HechoAtencionCosteable", null=True, blank=True, on_delete=models.PROTECT)
    motivo = models.CharField(max_length=255)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]


class ConfiguracionHospital(models.Model):
    institucion = models.OneToOneField("instituciones.Institucion", on_delete=models.PROTECT)
    activo = models.BooleanField(default=False)
    dias_reserva_antigua = models.PositiveIntegerField(default=7)


class ArancelConvenio(models.Model):
    convenio = models.ForeignKey(Convenio, on_delete=models.PROTECT)
    prestacion = models.ForeignKey("finanzas.Prestacion", on_delete=models.PROTECT)
    # None registra la vuelta deliberada al arancel general. No es un precio
    # pendiente ni una negociación: el hospital carga acuerdos ya definidos.
    importe = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    vigente_desde = models.DateField()
    creado = models.DateTimeField(auto_now_add=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        ordering = ["-vigente_desde", "-id"]
        constraints = [models.CheckConstraint(condition=Q(importe__isnull=True) | Q(importe__gt=0), name="fin_arancel_excepcion_positivo")]


class ReservaCobertura(models.Model):
    caso = models.ForeignKey("casos.Caso", on_delete=models.PROTECT)
    afiliacion = models.ForeignKey(AfiliacionCaso, on_delete=models.PROTECT)
    afiliado = models.ForeignKey(Afiliado, null=True, on_delete=models.PROTECT)
    prestacion = models.ForeignKey("finanzas.Prestacion", on_delete=models.PROTECT)
    comun = models.ForeignKey(PrestacionComun, on_delete=models.PROTECT)
    fecha = models.DateField()
    cantidad = models.PositiveIntegerField()
    cubiertas = models.PositiveIntegerField(default=0)
    estado = models.CharField(max_length=12, default="reservada", choices=[("reservada", "Reservada"), ("realizada", "Realizada"), ("liberada", "Liberada")])
    evaluacion = models.JSONField()
    aceptacion = models.JSONField(default=dict)
    discrepancia = models.BooleanField(default=False)
    clave = models.UUIDField(default=uuid.uuid4, unique=True)
    solicitud = models.JSONField(default=dict)
    hecho = models.ForeignKey("finanzas.HechoAtencionCosteable", null=True, on_delete=models.PROTECT)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="reservas_cobertura")
    creado = models.DateTimeField(auto_now_add=True)
    cerrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="cierres_cobertura")
    cerrado_en = models.DateTimeField(null=True)
    motivo = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(cantidad__gt=0) & Q(cubiertas__lte=models.F("cantidad")), name="fin_reserva_cantidades")]
        indexes = [models.Index(fields=["afiliado", "comun", "fecha", "estado"])]


class ConsumoExterno(models.Model):
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    afiliado = models.ForeignKey(Afiliado, on_delete=models.PROTECT)
    prestacion = models.ForeignKey(PrestacionComun, on_delete=models.PROTECT)
    fecha = models.DateField()
    cantidad = models.IntegerField()
    referencia = models.CharField(max_length=120, blank=True)
    corrige = models.OneToOneField("self", null=True, on_delete=models.PROTECT, related_name="correccion")
    motivo = models.CharField(max_length=255, blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha", "-id"]
        constraints = [models.UniqueConstraint(fields=["financiador", "referencia"], condition=~Q(referencia=""), name="fin_consumo_referencia")]
        indexes = [models.Index(fields=["afiliado", "prestacion", "fecha"])]


class DistribucionCobro(models.Model):
    reserva = models.OneToOneField(ReservaCobertura, on_delete=models.PROTECT, related_name="distribucion")
    importe_financiador = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    importe_paciente = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    estado = models.CharField(max_length=25, default="pendiente", choices=[("pendiente", "Pendiente de resolución administrativa"), ("resuelta", "Resuelta"), ("arancel_pendiente", "Arancel pendiente"), ("evaluacion_pendiente", "Pendiente de evaluación"), ("autorizacion_pendiente", "Responsabilidad pendiente de autorización"), ("sin_cobro", "Sin cobro")])
    obligacion_financiador = models.OneToOneField("finanzas.ObligacionFinanciera", null=True, on_delete=models.PROTECT, related_name="distribucion_financiador")
    obligacion_paciente = models.OneToOneField("finanzas.ObligacionFinanciera", null=True, on_delete=models.PROTECT, related_name="distribucion_paciente")


class ResolucionSaldo(models.Model):
    distribucion = models.ForeignKey(DistribucionCobro, on_delete=models.PROTECT, related_name="resoluciones")
    parte = models.CharField(max_length=12, default="paciente", choices=[("paciente", "Saldo del paciente"), ("financiador", "Responsabilidad pendiente de autorización")])
    decision = models.CharField(max_length=12, choices=[("rechazar", "Rechazar asunción"), ("asumir", "Asumir hospital"), ("paciente", "Aceptación paciente"), ("financiador", "Aceptación financiador")])
    importe = models.DecimalField(max_digits=14, decimal_places=2)
    motivo = models.CharField(max_length=255)
    evidencia = models.TextField(blank=True)
    obligacion = models.OneToOneField("finanzas.ObligacionFinanciera", null=True, on_delete=models.PROTECT)
    clave = models.UUIDField(unique=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)


class Importacion(models.Model):
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    tipo = models.CharField(max_length=10)
    version = models.PositiveSmallIntegerField(default=1, db_default=1)
    clave = models.UUIDField()
    huella = models.CharField(max_length=64)
    filas = models.JSONField(default=list)
    estado = models.CharField(max_length=20, default="preview")
    resumen = models.JSONField(default=dict)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["financiador", "clave"], name="fin_importacion_clave")]


class CodigoFinanciador(models.Model):
    """Diccionario de códigos propio de un financiador (por ejemplo, OSTEL).

    Es un catálogo de consulta: no asigna parentescos, familias, planes ni
    derechos por sí mismo. Atributos guarda las columnas propias de cada tabla
    (VENCE, MOTIVO, TITULAR, CODSSS, etc.) tal como las informa el financiador.
    """
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT, related_name="codigos")
    tabla = models.CharField(max_length=40)
    codigo = models.CharField(max_length=40)
    descripcion = models.CharField(max_length=160, blank=True)
    activo = models.BooleanField(default=True)
    atributos = models.JSONField(default=dict, blank=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["financiador", "tabla", "codigo"]
        constraints = [models.UniqueConstraint(fields=["financiador", "tabla", "codigo"], name="fin_codigo_tabla_unico")]
        verbose_name = "código del financiador"
        verbose_name_plural = "códigos del financiador"

    def __str__(self):
        return f"{self.tabla} {self.codigo}: {self.descripcion}"


class EventoCobertura(models.Model):
    """Auditoría administrativa mínima, sin datos de la historia clínica."""
    financiador = models.ForeignKey(Financiador, null=True, on_delete=models.PROTECT)
    institucion = models.ForeignKey("instituciones.Institucion", null=True, on_delete=models.PROTECT)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    accion = models.CharField(max_length=60)
    objeto = models.CharField(max_length=80)
    motivo = models.CharField(max_length=255, blank=True)
    creado = models.DateTimeField(auto_now_add=True)


class RevisionContexto(models.Model):
    hecho = models.OneToOneField("finanzas.HechoAtencionCosteable", on_delete=models.PROTECT)
    contexto = models.JSONField()
    motivo = models.CharField(max_length=255)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)


class EtapaAutorizacion(models.TextChoices):
    """Área donde está la solicitud (#383). El estado dice cómo terminó."""
    INGRESADA = "ingresada", "Ingresada"
    ADMINISTRATIVA = "administrativa", "Auditoría Administrativa"
    MEDICA = "medica", "Auditoría Médica"
    ODONTOLOGICA = "odontologica", "Auditoría Odontológica"
    SERVICIO_SOCIAL = "servicio_social", "Servicio Social"
    GERENCIA = "gerencia", "Gerencia"
    CIERRE = "cierre", "En cierre"


class CierreAutorizacion(models.TextChoices):
    AUTORIZADA = "autorizada", "Autorizada"
    AUTORIZADA_PARCIAL = "autorizada_parcial", "Autorizada parcial"
    RECHAZADA = "rechazada", "Rechazada"
    DERIVADA_INTEGRACION = "derivada_integracion", "Derivada a Integración"


class SolicitudAutorizacion(models.Model):
    """Permiso administrativo; no acredita realización ni asunción de otro importe."""
    ESTADOS = [(x, titulo) for x, titulo in (
        ("pendiente", "Pendiente"), ("observada", "Observada"), ("aprobada", "Aprobada"),
        ("rechazada", "Rechazada"), ("vencida", "Vencida"), ("anulada", "Anulada"),
    )]
    ABIERTAS = ("pendiente", "observada")
    ORIGENES = [("institucion", "Institución"), ("manual", "Manual"), ("ticket", "Ticket")]
    origen = models.CharField(max_length=12, choices=ORIGENES, default="institucion")
    # Sólo el origen `ticket` nace sin prestador; se completa al elegirlo (#387).
    institucion = models.ForeignKey("instituciones.Institucion", null=True, blank=True, on_delete=models.PROTECT)
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    convenio = models.ForeignKey(Convenio, null=True, blank=True, on_delete=models.PROTECT)
    pedido = models.ForeignKey("PedidoAutorizacion", null=True, blank=True, on_delete=models.PROTECT, related_name="solicitudes")
    afiliado = models.ForeignKey(Afiliado, on_delete=models.PROTECT)
    afiliacion = models.ForeignKey(AfiliacionCaso, null=True, blank=True, on_delete=models.PROTECT)
    comun = models.ForeignKey(PrestacionComun, on_delete=models.PROTECT)
    prestacion = models.ForeignKey("finanzas.Prestacion", null=True, blank=True, on_delete=models.PROTECT)
    caso = models.ForeignKey("casos.Caso", null=True, blank=True, on_delete=models.PROTECT, related_name="autorizaciones")
    ciudadano = models.ForeignKey("registros.Ciudadano", null=True, on_delete=models.PROTECT)
    nodo = models.ForeignKey("flujos.Nodo", null=True, blank=True, on_delete=models.PROTECT)
    intento = models.UUIDField(null=True, blank=True)
    anterior = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reintentos")
    cantidad_solicitada = models.PositiveIntegerField()
    cantidad_aprobada = models.PositiveIntegerField(default=0)
    justificacion = models.CharField(max_length=1000)
    urgente = models.BooleanField(default=False)
    amparo_limite = models.DateField(null=True, blank=True)
    amparo_oficio_ruta = models.CharField(max_length=255, blank=True, db_default="")
    estado = models.CharField(max_length=12, choices=ESTADOS, default="pendiente")
    revision = models.PositiveIntegerField(default=1)
    plazo_respuesta = models.DateTimeField(null=True, blank=True)
    vigencia_desde = models.DateField(null=True, blank=True)
    vigencia_hasta = models.DateField(null=True, blank=True)
    numero_externo = models.CharField(max_length=120, blank=True)
    motivo_resolucion = models.CharField(max_length=255, blank=True)
    evidencia = models.CharField(max_length=1000, blank=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="autorizaciones_solicitadas")
    resuelto_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="autorizaciones_resueltas")
    resuelto_en = models.DateTimeField(null=True)
    # Circuito entre áreas (#383): dónde está, desde cuándo y hasta cuándo responde.
    etapa = models.CharField(max_length=16, choices=EtapaAutorizacion.choices, default=EtapaAutorizacion.ADMINISTRATIVA, db_default=EtapaAutorizacion.ADMINISTRATIVA)
    etapa_desde = models.DateTimeField(null=True, blank=True)
    plazo_etapa = models.DateTimeField(null=True, blank=True)
    # Área que observó: el reenvío vuelve a ella (S3).
    etapa_observo = models.CharField(max_length=16, choices=EtapaAutorizacion.choices, blank=True, default="", db_default="")
    # Separación de funciones: quien derivó a Gerencia no resuelve como Gerencia.
    derivo_gerencia_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="autorizaciones_derivadas_gerencia")
    cierre = models.CharField(max_length=24, choices=CierreAutorizacion.choices, blank=True, default="", db_default="")
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["creado", "pk"]
        constraints = [
            models.CheckConstraint(condition=Q(cantidad_solicitada__gt=0) & Q(cantidad_aprobada__lte=models.F("cantidad_solicitada")), name="fin_autorizacion_cantidades"),
            models.CheckConstraint(condition=~Q(estado="aprobada") | (Q(cantidad_aprobada__gt=0) & Q(vigencia_desde__isnull=False, vigencia_hasta__isnull=False) & Q(vigencia_hasta__gte=models.F("vigencia_desde"))), name="fin_autorizacion_vigencia"),
            models.UniqueConstraint(fields=["caso", "intento", "prestacion"], condition=Q(estado__in=["pendiente", "observada", "aprobada"]), name="fin_autorizacion_intento_activo"),
            models.CheckConstraint(condition=(
                Q(origen="institucion", caso__isnull=False, nodo__isnull=False, intento__isnull=False, afiliacion__isnull=False, prestacion__isnull=False, pedido__isnull=True)
                | Q(origen="manual", caso__isnull=True, nodo__isnull=True, intento__isnull=True, afiliacion__isnull=True, prestacion__isnull=True, pedido__isnull=True)
                | Q(origen="ticket", caso__isnull=True, nodo__isnull=True, intento__isnull=True, afiliacion__isnull=True, prestacion__isnull=True, pedido__isnull=False)
            ), name="fin_autorizacion_origen_coherente"),
            # Institución y manual nacen con prestador; ninguna solicitud se aprueba sin él.
            models.CheckConstraint(condition=Q(origen="ticket") | Q(institucion__isnull=False, convenio__isnull=False), name="fin_autorizacion_prestador_por_origen"),
            models.CheckConstraint(condition=~Q(estado="aprobada") | Q(institucion__isnull=False, convenio__isnull=False), name="fin_autorizacion_aprobada_con_prestador"),
            # La manual siempre tiene convenio (restricción anterior), así que su unicidad no cambia.
            models.UniqueConstraint(fields=["afiliado", "convenio", "comun"], condition=Q(origen="manual", estado__in=["pendiente", "observada"]), name="fin_autorizacion_manual_abierta"),
            models.UniqueConstraint(fields=["afiliado", "comun"], condition=Q(origen="ticket", estado__in=["pendiente", "observada"]), name="fin_autorizacion_ticket_abierta"),
        ]
        indexes = [models.Index(fields=["estado", "plazo_respuesta"]), models.Index(fields=["estado", "vigencia_hasta"]), models.Index(fields=["convenio", "afiliado", "comun", "estado"]),
            models.Index(fields=["financiador", "etapa", "plazo_etapa"], name="fin_autorizacion_etapa_idx")]

    @property
    def autorizada_parcial(self):
        """Vista de `aprobada` con menos cantidad que la pedida; no es un estado."""
        return self.estado == "aprobada" and 0 < self.cantidad_aprobada < self.cantidad_solicitada


class DictamenAutorizacion(models.Model):
    """Decisión de un área profesional o de Gerencia; el cierre la aplica (#383).

    Append-only: una solicitud puede volver a la misma área y cada paso queda.
    Los motivos son administrativos; no llevan datos clínicos (R22).
    """
    DECISIONES = [("autorizar", "Autorizar"), ("observar", "Observar"), ("rechazar", "Rechazar"),
                  ("derivar_gerencia", "Derivar a Gerencia"), ("integracion", "Derivar a Integración")]
    solicitud = models.ForeignKey(SolicitudAutorizacion, on_delete=models.PROTECT, related_name="dictamenes")
    area = models.CharField(max_length=16, choices=EtapaAutorizacion.choices)
    decision = models.CharField(max_length=20, choices=DECISIONES)
    cantidad = models.PositiveIntegerField(null=True, blank=True)
    vigencia_desde = models.DateField(null=True, blank=True)
    vigencia_hasta = models.DateField(null=True, blank=True)
    motivo_rechazo = models.CharField(max_length=160, blank=True, default="")
    motivo = models.CharField(max_length=255)
    # Pedido de compra de Auditoría Médica para medicamentos, prótesis y órtesis (#389, R18).
    # Dato clínico: no se serializa con el dictamen. El cierre lo convierte en casos de compra.
    compra = models.JSONField(null=True, blank=True)
    revision = models.PositiveIntegerField()
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        constraints = [models.CheckConstraint(condition=~Q(decision="autorizar") | Q(cantidad__gt=0, vigencia_desde__isnull=False, vigencia_hasta__isnull=False), name="fin_dictamen_autorizar_completo")]


class PedidoAutorizacion(models.Model):
    """Pedido cargado por Mesa de Entradas desde un ticket (#384).

    Agrupa una solicitud por prestación: cada una conserva su cantidad,
    dictamen, vigencia y uso. Acá quedan los datos comunes y los adjuntos.
    """
    TIPOS = [
        ("ambulatoria", "Práctica ambulatoria"), ("internacion", "Internación"),
        ("medicamento_alto_costo", "Medicamento de alto costo"), ("protesis_ortesis", "Prótesis u órtesis"),
        ("odontologia", "Odontología"), ("reintegro", "Reintegro"),
    ]
    ALERTAS = [("ninguna", "Sin alerta"), ("urgente", "Urgente"), ("amparo", "Amparo")]
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    ticket = models.ForeignKey("ticketera.Ticket", on_delete=models.PROTECT, related_name="pedidos_autorizacion")
    afiliado = models.ForeignKey(Afiliado, on_delete=models.PROTECT, related_name="pedidos_autorizacion")
    tipo = models.CharField(max_length=30, choices=TIPOS)
    fecha_solicitud = models.DateField()
    medico_solicitante = models.CharField(max_length=160)
    matricula = models.CharField(max_length=40)
    diagnostico_cie10 = models.CharField(max_length=10, blank=True)
    prestador_propuesto = models.ForeignKey("instituciones.Institucion", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    prestador_propuesto_texto = models.CharField(max_length=160, blank=True)
    alerta = models.CharField(max_length=10, choices=ALERTAS, default="ninguna")
    amparo_limite = models.DateField(null=True, blank=True)
    # #386 (R8): emisión de la indicación médica; las solicitudes anteriores no la tienen.
    fecha_indicacion = models.DateField(null=True, blank=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado", "pk"]
        constraints = [
            models.CheckConstraint(condition=Q(alerta="amparo", amparo_limite__isnull=False) | (~Q(alerta="amparo") & Q(amparo_limite__isnull=True)), name="fin_pedido_autorizacion_amparo"),
        ]


class AdjuntoPedidoAutorizacion(models.Model):
    """Documento protegido del pedido; el oficio de amparo es administrativo."""
    TIPOS = [("indicacion_medica", "Indicación médica"), ("documentacion", "Documentación"), ("oficio_amparo", "Oficio de amparo"),
             ("rechazo_conformado", "Rechazo conformado del prestador capitado")]
    CLINICOS = ("indicacion_medica", "documentacion")
    pedido = models.ForeignKey(PedidoAutorizacion, on_delete=models.PROTECT, related_name="adjuntos")
    tipo = models.CharField(max_length=20, choices=TIPOS)
    nombre = models.CharField(max_length=255)
    ruta = models.CharField(max_length=255, unique=True)
    content_type = models.CharField(max_length=60)
    extension = models.CharField(max_length=8)
    tamano = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]


class PrescripcionAutorizacion(models.Model):
    """Documento presentado, separado de los datos administrativos del expediente."""
    solicitud = models.OneToOneField(SolicitudAutorizacion, on_delete=models.PROTECT, related_name="prescripcion")
    ruta = models.CharField(max_length=255, unique=True)
    content_type = models.CharField(max_length=60)
    extension = models.CharField(max_length=8)
    tamano = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)


class EventoAutorizacion(models.Model):
    """Historia administrativa y claves de reintento, sin edición desde la API."""
    solicitud = models.ForeignKey(SolicitudAutorizacion, on_delete=models.PROTECT, related_name="historial")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    clave = models.UUIDField(unique=True)
    accion = models.CharField(max_length=20)
    anterior = models.CharField(max_length=12, blank=True)
    estado = models.CharField(max_length=12)
    revision = models.PositiveIntegerField()
    motivo = models.CharField(max_length=1000)
    peticion = models.JSONField()
    etapa_anterior = models.CharField(max_length=16, blank=True, default="", db_default="")
    etapa = models.CharField(max_length=16, blank=True, default="", db_default="")
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]


class UsoAutorizacion(models.Model):
    solicitud = models.ForeignKey(SolicitudAutorizacion, on_delete=models.PROTECT, related_name="usos")
    reserva = models.OneToOneField(ReservaCobertura, on_delete=models.PROTECT, related_name="uso_autorizacion")
    cantidad = models.PositiveIntegerField()
    estado = models.CharField(max_length=12, choices=[("comprometido", "Comprometido"), ("consumido", "Consumido"), ("liberado", "Liberado")], default="comprometido")
    hecho = models.ForeignKey("finanzas.HechoAtencionCosteable", null=True, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(cantidad__gt=0), name="fin_uso_autorizacion_positivo")]


class Proveedor(models.Model):
    class Rubro(models.TextChoices):
        MEDICAMENTOS = "medicamentos", "Medicamentos"
        PROTESIS = "protesis", "Prótesis"
        ORTESIS = "ortesis", "Órtesis"

    class Modalidad(models.TextChoices):
        ANTICIPADO = "anticipado", "Pago anticipado"
        CUENTA_CORRIENTE = "cuenta_corriente", "Cuenta corriente"

    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    razon_social = models.CharField(max_length=200)
    cuit = models.CharField(max_length=11)
    condicion_iva = models.CharField(max_length=80)
    rubros = models.JSONField(default=list)
    contacto = models.CharField(max_length=160, blank=True)
    ingresos_brutos = models.CharField(max_length=40, blank=True, default="", db_default="")
    # [{"area": "presupuesto"|"facturacion"|"tesoreria", "nombre", "telefono", "correo"}]
    contactos = models.JSONField(default=list, db_default=[], blank=True)
    correo_ordenes = models.EmailField()
    modalidad = models.CharField(max_length=20, choices=Modalidad.choices)
    plazo_dias = models.PositiveSmallIntegerField(null=True, blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["razon_social", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["financiador", "cuit"], name="fin_proveedor_cuit_unico"),
        ]


class PuntoRetiroProveedor(models.Model):
    proveedor = models.ForeignKey(Proveedor, related_name="puntos_retiro", on_delete=models.PROTECT)
    nombre = models.CharField(max_length=160)
    direccion = models.CharField(max_length=255)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["pk"]


class DatosBancariosProveedor(models.Model):
    proveedor = models.OneToOneField(Proveedor, related_name="datos_bancarios", on_delete=models.PROTECT)
    banco = models.CharField(max_length=120)
    titular = models.CharField(max_length=200)
    cbu = models.CharField(max_length=22)


class CambioProveedor(models.Model):
    proveedor = models.ForeignKey(Proveedor, related_name="cambios", on_delete=models.PROTECT)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)
    anterior = models.JSONField()
    nuevo = models.JSONField()
    bancario = models.BooleanField(default=False)

    class Meta:
        ordering = ["-creado", "-pk"]

class PedidoCompraAutorizado(models.Model):
    solicitud = models.OneToOneField(SolicitudAutorizacion, related_name="pedido_compra", on_delete=models.PROTECT)
    tipo_producto = models.CharField(max_length=16, choices=TipoProductoCompra.choices)
    droga = models.CharField(max_length=160, blank=True)
    nombre_comercial = models.CharField(max_length=160, blank=True)
    descripcion_tecnica = models.CharField(max_length=500, blank=True)
    tiene_recupero = models.BooleanField()
    resolucion_recupero = models.CharField(max_length=160, blank=True)
    cuir = models.CharField(max_length=100, blank=True)
    matricula_numero = models.CharField(max_length=40)
    matricula_tipo = models.CharField(max_length=12, choices=[("nacional", "Nacional"), ("provincial", "Provincial")])
    matricula_provincia = models.CharField(max_length=80, blank=True)
    diagnostico_sistema = models.CharField(max_length=12, blank=True)
    diagnostico_codigo = models.CharField(max_length=40, blank=True)
    diagnostico_descripcion = models.CharField(max_length=300, blank=True)
    urgente = models.BooleanField(default=False)
    amparo_limite = models.DateField(null=True, blank=True)
    oficio_ruta = models.CharField(max_length=255, blank=True)
    receta_papel_ruta = models.CharField(max_length=255, blank=True)


class CasoCompra(models.Model):
    class Estado(models.TextChoices):
        POR_COTIZAR = "por_cotizar", "Por cotizar"
        EN_APROBACION = "en_aprobacion", "En aprobación"
        ORDEN_EMITIDA = "orden_emitida", "Orden emitida"
        ESPERANDO_PAGO = "esperando_pago", "Esperando pago anticipado"
        PARA_RETIRAR = "para_retirar", "Para retirar"
        ENTREGADO = "entregado", "Entregado"
        FACTURA_OBSERVADA = "factura_observada", "Factura observada"
        ENVIADO_A_PAGO = "enviado_a_pago", "Enviado a pago"
        PAGADO = "pagado", "Pagado"
        ANULADO = "anulado", "Anulado"

    class MotivoAnulacion(models.TextChoices):
        DESISTIMIENTO = "desistimiento", "Desistimiento"
        BAJA = "baja_afiliado", "Baja del afiliado"
        FALLECIMIENTO = "fallecimiento", "Fallecimiento"
        CAMBIO = "cambio_indicacion", "Cambio de indicación"
        SIN_PRODUCTO = "proveedor_sin_producto", "Proveedor sin producto"

    pedido = models.ForeignKey(PedidoCompraAutorizado, related_name="casos_compra", on_delete=models.PROTECT)
    periodo = models.PositiveSmallIntegerField()
    cantidad = models.PositiveIntegerField()
    fecha_retiro = models.DateField()
    estado = models.CharField(max_length=24, choices=Estado.choices, default=Estado.POR_COTIZAR)
    # Auditoría decide por caso si la elección de proveedor pasa por Gerencia (#381).
    requiere_gerencia = models.BooleanField(default=False, db_default=False)
    motivo_anulacion = models.CharField(max_length=30, choices=MotivoAnulacion.choices, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["pedido", "periodo"], name="fin_compra_periodo_unico"),
            models.CheckConstraint(condition=Q(periodo__gt=0, cantidad__gt=0), name="fin_compra_periodo_cantidad"),
        ]


class EventoCasoCompra(models.Model):
    caso = models.ForeignKey(CasoCompra, related_name="historial", on_delete=models.PROTECT)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)
    anterior = models.CharField(max_length=24, blank=True)
    nuevo = models.CharField(max_length=24, choices=CasoCompra.Estado.choices)
    motivo = models.CharField(max_length=500, blank=True)
    accion = models.CharField(max_length=40, blank=True, default="", db_default="")

    class Meta:
        ordering = ["creado", "pk"]



def motivos_compra_iniciales():
    return ["Urgencia", "Amparo", "Proveedor único", "Producto sin alternativa", "Precio acordado"]


class ParametrosCompras(models.Model):
    financiador = models.OneToOneField(Financiador, related_name="parametros_compras", on_delete=models.PROTECT)
    minimo_presupuestos = models.PositiveSmallIntegerField(default=3)
    # Retirado en #381 (Gerencia ya no depende del monto). La columna queda sin uso
    # para no romper al código viejo durante el deploy rolling; se borra en un release posterior.
    umbral_gerencia = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    motivos_excepcion = models.JSONField(default=motivos_compra_iniciales)
    vigencia_entrega_dias = models.PositiveSmallIntegerField(default=30, db_default=30)
    aviso_entrega_email = models.BooleanField(default=True, db_default=True)


class PresupuestoCompra(models.Model):
    caso = models.ForeignKey(CasoCompra, related_name="presupuestos", on_delete=models.PROTECT)
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT)
    total = models.DecimalField(max_digits=14, decimal_places=2)
    plazo_entrega = models.PositiveSmallIntegerField()
    modalidad = models.CharField(max_length=20, choices=Proveedor.Modalidad.choices)
    plazo_pago = models.PositiveSmallIntegerField(null=True, blank=True)
    documento_ruta = models.CharField(max_length=255, blank=True)
    # Precio informado al elegir proveedor sin presupuestos cargados (mínimo 0 o urgencia).
    directo = models.BooleanField(default=False, db_default=False)
    cargado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["total", "pk"]


class MotivoEleccionCompra(models.TextChoices):
    PRECIO = "precio", "Precio"
    RAPIDEZ = "rapidez", "Rapidez"
    STOCK = "stock", "Stock"
    FARMACIA_CERCANA = "farmacia_cercana", "Farmacia cercana"
    OTRO = "otro", "Otro"


class SeleccionCompra(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente de Gerencia"
        HABILITADA = "habilitada", "Habilitada para emitir"
        RECHAZADA = "rechazada", "Rechazada"
        RETIRADA = "retirada", "Retirada por Compras"
        CONSUMIDA = "consumida", "Orden emitida"

    caso = models.ForeignKey(CasoCompra, related_name="selecciones", on_delete=models.PROTECT)
    presupuesto = models.ForeignKey(PresupuestoCompra, on_delete=models.PROTECT)
    estado = models.CharField(max_length=12, choices=Estado.choices)
    motivo_excepcion = models.CharField(max_length=160, blank=True)
    motivo_otro_precio = models.CharField(max_length=500, blank=True)
    motivo_eleccion = models.CharField(max_length=20, choices=MotivoEleccionCompra.choices, blank=True, db_default="")
    motivo_eleccion_detalle = models.CharField(max_length=300, blank=True, db_default="")
    # Histórico: la aprobación por monto se retiró en #381; las selecciones nuevas quedan en False.
    requiere_por_monto = models.BooleanField(default=False)
    requiere_por_precio = models.BooleanField()
    requiere_por_auditoria = models.BooleanField(default=False, db_default=False)
    elegida_por = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", on_delete=models.PROTECT)
    decidida_por = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", null=True, on_delete=models.PROTECT)
    motivo_decision = models.CharField(max_length=500, blank=True)
    preparada_por = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", null=True, on_delete=models.PROTECT)
    preparacion = models.JSONField(default=dict)
    decidido_en = models.DateTimeField(null=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]
        constraints = [models.UniqueConstraint(
            fields=["caso"], condition=Q(estado__in=["pendiente", "habilitada"]), name="fin_compra_seleccion_abierta",
        )]


class SecuenciaOrdenCompra(models.Model):
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    anio = models.PositiveSmallIntegerField()
    ultimo = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["financiador", "anio"], name="fin_orden_compra_secuencia")]


class OrdenCompra(models.Model):
    caso = models.ForeignKey(CasoCompra, related_name="ordenes", on_delete=models.PROTECT)
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    seleccion = models.OneToOneField(SeleccionCompra, on_delete=models.PROTECT)
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT)
    punto_retiro = models.ForeignKey(PuntoRetiroProveedor, null=True, blank=True, on_delete=models.PROTECT)
    numero = models.CharField(max_length=24)
    fecha = models.DateField()
    total = models.DecimalField(max_digits=14, decimal_places=2)
    modalidad = models.CharField(max_length=20, choices=Proveedor.Modalidad.choices)
    plazo_pago = models.PositiveSmallIntegerField(null=True, blank=True)
    entrega = models.CharField(max_length=420)
    datos_emitidos = models.JSONField()
    emitida_por = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", on_delete=models.PROTECT)
    anulada_en = models.DateTimeField(null=True)
    anulada_por = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", null=True, on_delete=models.PROTECT)
    motivo_anulacion = models.CharField(max_length=500, blank=True)
    pago_anticipado_fecha = models.DateField(null=True, blank=True)
    pago_anticipado_por = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", null=True, on_delete=models.PROTECT)

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.UniqueConstraint(fields=["financiador", "numero"], name="fin_orden_compra_numero"),
            models.UniqueConstraint(fields=["caso"], condition=Q(anulada_en__isnull=True), name="fin_orden_compra_activa"),
        ]



class SecuenciaEntregaCompra(models.Model):
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    anio = models.PositiveSmallIntegerField()
    ultimo = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["financiador", "anio"], name="fin_entrega_compra_secuencia")]


class AutorizacionEntregaCompra(models.Model):
    orden = models.ForeignKey(OrdenCompra, related_name="autorizaciones_entrega", on_delete=models.PROTECT)
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    anterior = models.OneToOneField("self", null=True, blank=True, related_name="renovacion", on_delete=models.PROTECT)
    numero = models.CharField(max_length=24)
    fecha = models.DateField()
    vence = models.DateField()
    retiro_desde = models.DateField(null=True)
    emitida_por = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", on_delete=models.PROTECT)
    datos_emitidos = models.JSONField()
    aviso_publicado_en = models.DateTimeField(null=True)
    cerrada_en = models.DateTimeField(null=True)
    correo_proveedor = models.OneToOneField("accounts.CorreoInstitucionalOutbox", related_name="+", null=True, on_delete=models.PROTECT)
    correo_afiliado = models.OneToOneField("accounts.CorreoInstitucionalOutbox", related_name="+", null=True, on_delete=models.PROTECT)

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.UniqueConstraint(fields=["financiador", "numero"], name="fin_entrega_compra_numero"),
            models.UniqueConstraint(fields=["orden"], condition=Q(cerrada_en__isnull=True), name="fin_entrega_compra_activa"),
        ]


class TareaAvisoEntregaCompra(models.Model):
    class Medio(models.TextChoices):
        TELEFONO = "telefono", "Teléfono"
        WHATSAPP = "whatsapp", "WhatsApp"

    entrega = models.OneToOneField(AutorizacionEntregaCompra, related_name="tarea_aviso", on_delete=models.PROTECT)
    creada = models.DateTimeField(auto_now_add=True)
    avisado_en = models.DateTimeField(null=True)
    avisado_por = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", null=True, on_delete=models.PROTECT)
    medio = models.CharField(max_length=12, choices=Medio.choices, blank=True)


class RemitoCompra(models.Model):
    orden = models.OneToOneField(OrdenCompra, related_name="remito", on_delete=models.PROTECT)
    entrega = models.ForeignKey(AutorizacionEntregaCompra, on_delete=models.PROTECT)
    numero = models.CharField(max_length=80)
    fecha = models.DateField()
    cuit_proveedor = models.CharField(max_length=11)
    producto = models.CharField(max_length=500)
    cantidad = models.PositiveIntegerField()
    implantable = models.BooleanField(default=False)
    trazable = models.BooleanField(default=False)
    trazabilidad = models.JSONField(default=list)
    pdf_ruta = models.CharField(max_length=255)
    certificado_ruta = models.CharField(max_length=255, blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)


class FacturaProveedorCompra(models.Model):
    class Tipo(models.TextChoices):
        FACTURA = "factura", "Factura"
        FACTURA_CREDITO = "factura_credito", "Factura de crédito"

    orden = models.ForeignKey(OrdenCompra, related_name="facturas_proveedor", on_delete=models.PROTECT)
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    cuit_proveedor = models.CharField(max_length=11)
    tipo = models.CharField(max_length=16, choices=Tipo.choices)
    letra = models.CharField(max_length=1, choices=[(letra, letra) for letra in ("A", "B", "C", "M")])
    punto_venta = models.CharField(max_length=5)
    numero = models.CharField(max_length=8)
    fecha = models.DateField()
    producto = models.CharField(max_length=500)
    cantidad = models.PositiveIntegerField()
    importe = models.DecimalField(max_digits=14, decimal_places=2)
    cae = models.CharField(max_length=14)
    identificacion_afiliado = models.CharField(max_length=80, blank=True)
    trazable = models.BooleanField(default=False)
    trazabilidad = models.JSONField(default=list)
    pdf_ruta = models.CharField(max_length=255)
    cargada_por = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", on_delete=models.PROTECT)
    creada = models.DateTimeField(auto_now_add=True)
    enviada_en = models.DateTimeField(null=True)
    enviada_por = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", null=True, on_delete=models.PROTECT)
    rechazada_en = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.UniqueConstraint(fields=["orden"], condition=Q(rechazada_en__isnull=True),
                                    name="fin_factura_proveedor_activa"),
            models.UniqueConstraint(
                fields=["financiador", "cuit_proveedor", "tipo", "letra", "punto_venta", "numero"],
                condition=Q(rechazada_en__isnull=True), name="fin_factura_proveedor_duplicada",
            ),
            models.CheckConstraint(condition=Q(cantidad__gt=0, importe__gt=0), name="fin_factura_proveedor_valores"),
        ]

    def referencia(self):
        return f"{self.get_tipo_display()} {self.letra} {self.punto_venta}-{self.numero}"


class RevisionFacturaProveedorCompra(models.Model):
    class Decision(models.TextChoices):
        NOTA_CREDITO = "nota_credito", "Pedir nota de crédito"
        ACEPTAR = "aceptar", "Aceptar diferencia o advertencia"
        RECHAZAR = "rechazar", "Rechazar factura"

    factura = models.ForeignKey(FacturaProveedorCompra, related_name="revisiones", on_delete=models.PROTECT)
    decision = models.CharField(max_length=16, choices=Decision.choices)
    motivo = models.CharField(max_length=500)
    control = models.JSONField()
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]


class PagoFacturaProveedorCompra(models.Model):
    factura = models.OneToOneField(FacturaProveedorCompra, related_name="pago", on_delete=models.PROTECT)
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    fecha = models.DateField()
    numero_orden_pago = models.CharField(max_length=120)
    comprobante_ruta = models.CharField(max_length=255)
    comprobante_sha256 = models.CharField(max_length=64)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)


def alertas_vencimiento_surge():
    return [90, 30, 7]


class ConfiguracionSurge(models.Model):
    financiador = models.OneToOneField(Financiador, on_delete=models.PROTECT)
    plazo_meses = models.PositiveSmallIntegerField(default=18)
    avisos_dias = models.JSONField(default=alertas_vencimiento_surge)
    sin_novedad_dias = models.PositiveSmallIntegerField(default=60)
    renovacion_meses = models.PositiveSmallIntegerField(default=6)


class ChecklistSurge(models.Model):
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    tipo_producto = models.CharField(max_length=16, choices=TipoProductoCompra.choices)
    diagnostico_sistema = models.CharField(max_length=12, blank=True)
    diagnostico_codigo = models.CharField(max_length=40, blank=True)
    requisitos = models.JSONField(default=list)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["financiador", "tipo_producto", "diagnostico_sistema", "diagnostico_codigo"],
            name="fin_surge_checklist_unico",
        )]


class TopeSurge(models.Model):
    financiador = models.ForeignKey(Financiador, on_delete=models.PROTECT)
    prestacion = models.ForeignKey(PrestacionComun, on_delete=models.PROTECT)
    vigente_desde = models.DateField()
    importe = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["-vigente_desde", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["financiador", "prestacion", "vigente_desde"], name="fin_surge_tope_unico"),
            models.CheckConstraint(condition=Q(importe__gt=0), name="fin_surge_tope_positivo"),
        ]


class EmpadronamientoSurge(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        PRESENTADO = "presentado", "Presentado"
        ACEPTADO = "aceptado", "Aceptado"
        RECHAZADO = "rechazado", "Rechazado"

    afiliado = models.ForeignKey(Afiliado, on_delete=models.PROTECT)
    diagnostico_sistema = models.CharField(max_length=12)
    diagnostico_codigo = models.CharField(max_length=40)
    estado = models.CharField(max_length=12, choices=Estado.choices)
    estado_fecha = models.DateField()
    ultimo_legajo_medico = models.DateField(null=True, blank=True)
    actualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["afiliado", "diagnostico_sistema", "diagnostico_codigo"], name="fin_surge_empadronamiento_unico",
        )]


class LegajoSurge(models.Model):
    class Estado(models.TextChoices):
        INCOMPLETO = "incompleto", "Documentación incompleta"
        LISTO = "listo", "Listo para presentar"
        PRESENTADO = "presentado", "Presentado"
        ACEPTADO = "aceptado", "Aceptado"
        OTORGADO = "otorgado", "Recupero otorgado"
        RECHAZADO_TOTAL = "rechazado_total", "Rechazado total"
        VENCIDO = "vencido", "Vencido"

    caso = models.OneToOneField(CasoCompra, related_name="legajo_surge", on_delete=models.PROTECT)
    estado = models.CharField(max_length=16, choices=Estado.choices, default=Estado.INCOMPLETO)
    cronico = models.BooleanField(default=False)
    ultimo_mes_tratamiento = models.DateField(null=True, blank=True)
    requiere_subsanar = models.BooleanField(default=False)
    numero_surge = models.CharField(max_length=120, blank=True)
    presentado_en = models.DateField(null=True)
    fecha_otorgado = models.DateField(null=True)
    importe_otorgado = models.DecimalField(max_digits=14, decimal_places=2, null=True)
    motivo = models.CharField(max_length=500, blank=True)
    creado = models.DateTimeField(auto_now_add=True)


class DocumentoLegajoSurge(models.Model):
    legajo = models.ForeignKey(LegajoSurge, related_name="documentos", on_delete=models.PROTECT)
    clave = models.SlugField(max_length=60)
    ruta = models.CharField(max_length=255)
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]


class EventoLegajoSurge(models.Model):
    legajo = models.ForeignKey(LegajoSurge, related_name="eventos", on_delete=models.PROTECT)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    accion = models.CharField(max_length=32)
    datos = models.JSONField(default=dict)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]


# Parámetros de auditoría (#385) en su propio módulo para no pisar a las ramas hermanas del M3.
from .models_auditoria import *  # noqa: E402,F401,F403
from .models_comprobante import *  # noqa: E402,F401,F403

from .models_internacion import *  # noqa: E402,F401,F403
