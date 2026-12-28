"""
Laboratorio: catálogo LOINC, resultados estructurados y mensajes HL7 v2.

- `CodigoLoinc`: qué se midió, en un código común a todos los laboratorios.
- `ResultadoLaboratorio`: cuánto dio. Varios por `registros.Estudio`.
- `PrestadorLaboratorio` y `MensajeHL7`: quién manda resultados y qué mandó.

Un resultado confirmado no se edita ni se borra: se corrige con otro que lo
referencia (`corrige`) y quedan los dos. El vigente es el que nadie corrigió.
"""
import hashlib
import secrets

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .texto import plano


class CodigoLoinc(models.Model):
    """
    Un código del catálogo LOINC, con los nombres oficiales sin modificar.

    `nombre_usual` y `terminos` son propios de PLEXO y no una traducción: LOINC
    publica sus nombres en español aparte y se importan en `nombre_es`.
    """

    codigo = models.CharField("código", max_length=20, unique=True)
    version = models.CharField("versión del catálogo", max_length=20)
    nombre = models.CharField("nombre oficial", max_length=500)
    nombre_es = models.CharField("nombre oficial en español", max_length=500, blank=True)
    # Cómo se lo llama en un informe argentino; precarga el nombre del análisis.
    nombre_usual = models.CharField(max_length=120, blank=True)
    componente = models.CharField(max_length=300, blank=True)
    propiedad = models.CharField(max_length=40, blank=True)
    tiempo = models.CharField(max_length=40, blank=True)
    muestra = models.CharField("tipo de muestra", max_length=120, blank=True)
    escala = models.CharField(max_length=20, blank=True)
    metodo = models.CharField("método", max_length=120, blank=True)
    unidad_sugerida = models.CharField(max_length=80, blank=True)
    # ACTIVE, TRIAL, DISCOURAGED o DEPRECATED, como lo publica LOINC.
    estado = models.CharField(max_length=20, default="ACTIVE")
    # Subconjunto que ofrece el buscador antes de pedir el catálogo entero.
    frecuente = models.BooleanField(default=False)
    terminos = models.CharField("términos de búsqueda", max_length=300, blank=True)
    # Todo lo buscable en minúsculas y sin acentos; lo arma `save` y el importador.
    busqueda = models.TextField(blank=True, editable=False)

    class Meta:
        verbose_name = "código LOINC"
        verbose_name_plural = "códigos LOINC"
        ordering = ["nombre", "codigo"]
        indexes = [models.Index(fields=["frecuente", "nombre"], name="lab_loinc_frecuente_idx")]

    @property
    def activo(self):
        return self.estado not in ("DEPRECATED", "DISCOURAGED")

    def armar_busqueda(self):
        return plano(" ".join((self.codigo, self.nombre, self.nombre_es, self.nombre_usual, self.componente, self.terminos)))

    def save(self, *args, **kwargs):
        self.busqueda = self.armar_busqueda()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.codigo} · {self.nombre_usual or self.nombre_es or self.nombre}"


class PrestadorLaboratorio(models.Model):
    """
    Un laboratorio que envía resultados por HL7 v2, con su propia credencial.

    De la credencial se guarda sólo la huella: se muestra una vez, al crearla.
    """

    nombre = models.CharField(max_length=160, unique=True)
    activo = models.BooleanField(default=True)
    credencial_hash = models.CharField(max_length=64, unique=True, editable=False)
    # Codificación si el mensaje no la declara en MSH-18.
    codificacion = models.CharField(max_length=20, default="utf-8")
    # Tipos de identificador de PID-3 que este laboratorio usa para el DNI.
    tipos_documento = models.JSONField(default=list, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "prestador de laboratorio"
        verbose_name_plural = "prestadores de laboratorio"
        ordering = ["nombre"]

    @staticmethod
    def huella(credencial):
        return hashlib.sha256(credencial.encode("utf-8")).hexdigest()

    def nueva_credencial(self):
        """Genera otra credencial, invalida la anterior y la devuelve en claro."""
        credencial = secrets.token_urlsafe(32)
        self.credencial_hash = self.huella(credencial)
        return credencial

    def __str__(self):
        return self.nombre


class HabilitacionPrestador(models.Model):
    """En qué institución puede cargar un prestador, y cómo la nombra en MSH-6."""

    prestador = models.ForeignKey(PrestadorLaboratorio, on_delete=models.CASCADE, related_name="habilitaciones")
    institucion = models.ForeignKey(
        "instituciones.Institucion", on_delete=models.CASCADE, related_name="laboratorios_habilitados",
    )
    codigo_receptor = models.CharField("código de la institución (MSH-6)", max_length=120)
    activa = models.BooleanField(default=True)

    class Meta:
        verbose_name = "habilitación de prestador"
        verbose_name_plural = "habilitaciones de prestadores"
        ordering = ["prestador_id", "codigo_receptor"]
        constraints = [
            models.UniqueConstraint(fields=["prestador", "codigo_receptor"], name="lab_habilitacion_unica"),
        ]

    def __str__(self):
        return f"{self.prestador} → {self.institucion}"


class EquivalenciaCodigo(models.Model):
    """
    Qué LOINC corresponde a un código propio de un laboratorio.

    Sólo se usa si está aprobada. Un LOINC equivocado es peor que ninguno.
    """

    prestador = models.ForeignKey(PrestadorLaboratorio, on_delete=models.CASCADE, related_name="equivalencias")
    codigo = models.CharField("código del laboratorio", max_length=80)
    sistema = models.CharField("sistema del código", max_length=80, blank=True)
    loinc = models.ForeignKey(CodigoLoinc, on_delete=models.PROTECT, related_name="equivalencias")
    aprobada_por = models.ForeignKey(
        "accounts.Usuario", on_delete=models.PROTECT, null=True, blank=True, related_name="equivalencias_aprobadas",
    )
    aprobada_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "equivalencia de código"
        verbose_name_plural = "equivalencias de códigos"
        ordering = ["prestador_id", "codigo"]
        constraints = [
            models.UniqueConstraint(fields=["prestador", "sistema", "codigo"], name="lab_equivalencia_unica"),
        ]

    def __str__(self):
        return f"{self.codigo} → {self.loinc.codigo}"


class MensajeHL7(models.Model):
    """
    Un mensaje recibido, tal como llegó, y qué pasó con él.

    `contenido` son los bytes originales: decodificar mal un acento no puede
    perder el dato. Nunca sale en listados, en el Admin ni en los logs.
    """

    class Estado(models.TextChoices):
        RECIBIDO = "recibido", "Recibido, sin procesar"
        PROCESADO = "procesado", "Procesado"
        REVISION = "revision", "Para revisar"
        ERROR = "error", "Con error"
        RECHAZADO = "rechazado", "Rechazado"
        DESCARTADO = "descartado", "Descartado"

    prestador = models.ForeignKey(PrestadorLaboratorio, on_delete=models.PROTECT, related_name="mensajes")
    institucion = models.ForeignKey(
        "instituciones.Institucion", on_delete=models.PROTECT, null=True, blank=True, related_name="mensajes_hl7",
    )
    control_id = models.CharField("identificador (MSH-10)", max_length=199, blank=True)
    contenido = models.BinaryField(editable=False)
    codificacion = models.CharField(max_length=20, blank=True)
    # Huella del contenido sin MSH-7, que cambia en cada reenvío.
    huella = models.CharField(max_length=64, editable=False)
    fecha_mensaje = models.DateTimeField("fecha del mensaje (MSH-7)", null=True, blank=True)
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.RECIBIDO)
    # Código estable (ver `hl7v2.MOTIVOS`); nunca texto del mensaje.
    motivo = models.CharField(max_length=40, blank=True)
    intentos = models.PositiveIntegerField(default=0)
    ciudadano = models.ForeignKey(
        "registros.Ciudadano", on_delete=models.PROTECT, null=True, blank=True, related_name="mensajes_hl7",
    )
    # Quien resolvió la bandeja decidió el paciente o aceptó el valor nuevo.
    paciente_asignado = models.BooleanField(default=False)
    acepta_cambios = models.BooleanField(default=False)
    recibido_at = models.DateTimeField(auto_now_add=True)
    procesado_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "mensaje HL7"
        verbose_name_plural = "mensajes HL7"
        ordering = ["-recibido_at", "-id"]
        indexes = [
            models.Index(fields=["estado", "recibido_at"], name="lab_mensaje_estado_idx"),
            models.Index(fields=["institucion", "estado"], name="lab_mensaje_inst_idx"),
        ]
        constraints = [
            # El mismo mensaje reenviado no entra dos veces. Un rechazado no
            # ocupa el identificador: el laboratorio lo corrige y lo reenvía.
            models.UniqueConstraint(
                fields=["prestador", "control_id"], condition=~Q(estado="rechazado"), name="lab_mensaje_unico",
            ),
        ]

    def __str__(self):
        return f"Mensaje {self.pk} · {self.prestador}"


class EventoMensajeHL7(models.Model):
    """Lo ocurrido con un mensaje. Sólo se agrega; sin datos del paciente."""

    class Tipo(models.TextChoices):
        RECIBIDO = "recibido", "Recibido"
        REPETIDO = "repetido", "Recibido otra vez"
        RECHAZADO = "rechazado", "Rechazado"
        PROCESADO = "procesado", "Procesado"
        REVISION = "revision", "Enviado a revisión"
        ERROR = "error", "Error al procesar"
        ASIGNADO = "asignado", "Paciente asignado"
        REPROCESO = "reproceso", "Reproceso pedido"
        DESCARTADO = "descartado", "Descartado"
        OMITIDO = "omitido", "Contenido no incorporado"

    mensaje = models.ForeignKey(MensajeHL7, on_delete=models.CASCADE, related_name="eventos")
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    detalle = models.CharField(max_length=300, blank=True)
    usuario = models.ForeignKey(
        "accounts.Usuario", on_delete=models.PROTECT, null=True, blank=True, related_name="eventos_mensajes_hl7",
    )
    momento = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "evento de mensaje HL7"
        verbose_name_plural = "eventos de mensajes HL7"
        ordering = ["momento", "id"]


class InformeLaboratorio(models.Model):
    """Vincula un `Estudio` con el informe del laboratorio que lo originó (OBR-3)."""

    estudio = models.OneToOneField(
        "registros.Estudio", on_delete=models.PROTECT, related_name="informe_laboratorio",
    )
    prestador = models.ForeignKey(PrestadorLaboratorio, on_delete=models.PROTECT, related_name="informes")
    institucion = models.ForeignKey(
        "instituciones.Institucion", on_delete=models.PROTECT, related_name="informes_laboratorio",
    )
    numero = models.CharField("número de informe", max_length=199)
    # OBR-4: un mismo número puede traer varios paneles, y cada uno es un estudio.
    panel = models.CharField(max_length=80, blank=True)
    nota = models.TextField("observaciones del laboratorio", blank=True)

    class Meta:
        verbose_name = "informe de laboratorio"
        verbose_name_plural = "informes de laboratorio"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["prestador", "institucion", "numero", "panel"], name="lab_informe_unico"),
        ]

    def __str__(self):
        return f"Informe {self.numero} · {self.prestador}"


class ResultadoLaboratorio(models.Model):
    """Un valor medido: análisis, valor, unidad y el rango que informó el laboratorio."""

    class Estado(models.TextChoices):
        PRELIMINAR = "preliminar", "Sin confirmar"
        CONFIRMADO = "confirmado", "Confirmado"
        ANULADO = "anulado", "Anulado"

    class Origen(models.TextChoices):
        MANUAL = "manual", "Carga manual"
        HL7 = "hl7", "Mensaje del laboratorio"

    COMPARADORES = [("<", "<"), ("<=", "≤"), (">", ">"), (">=", "≥")]

    # PROTECT: borrar un estudio no puede llevarse sus resultados en silencio.
    estudio = models.ForeignKey("registros.Estudio", on_delete=models.PROTECT, related_name="resultados")
    analisis = models.CharField("análisis", max_length=200)
    loinc = models.ForeignKey(
        CodigoLoinc, on_delete=models.PROTECT, null=True, blank=True, related_name="resultados",
    )
    valor_numerico = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    comparador = models.CharField(max_length=2, choices=COMPARADORES, blank=True)
    valor_texto = models.TextField(blank=True)
    unidad = models.CharField(max_length=80, blank=True)
    rango_minimo = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    rango_maximo = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    rango_texto = models.CharField("rango informado", max_length=200, blank=True)
    # OBX-8 tal como vino (H, L, A…). Vacía en la carga manual.
    bandera = models.CharField("marca del laboratorio", max_length=20, blank=True)
    fecha_muestra = models.DateTimeField(null=True, blank=True)
    nota = models.TextField("observaciones", blank=True)

    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.PRELIMINAR)
    origen = models.CharField(max_length=8, choices=Origen.choices, default=Origen.MANUAL)
    corrige = models.OneToOneField(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="corregido_por",
    )
    motivo = models.CharField("motivo de la corrección o anulación", max_length=300, blank=True)
    autor = models.ForeignKey(
        "accounts.Usuario", on_delete=models.PROTECT, null=True, blank=True, related_name="resultados_cargados",
    )
    confirmado_por = models.ForeignKey(
        "accounts.Usuario", on_delete=models.PROTECT, null=True, blank=True, related_name="resultados_confirmados",
    )
    confirmado_at = models.DateTimeField(null=True, blank=True)
    # Matrícula al confirmar, como en las atenciones firmadas.
    matricula = models.CharField("matrícula", max_length=60, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    # Procedencia de un resultado automático.
    mensaje = models.ForeignKey(
        MensajeHL7, on_delete=models.PROTECT, null=True, blank=True, related_name="resultados",
    )
    codigo_origen = models.CharField("código del laboratorio", max_length=80, blank=True)
    sistema_origen = models.CharField(max_length=80, blank=True)
    # MSH-7 del último mensaje que habló de este análisis, aunque repita el valor.
    # Sigue valiendo si después lo corrige una persona.
    fecha_origen = models.DateTimeField(null=True, blank=True, editable=False)
    # OBX-11: lo que el laboratorio dice de su propio resultado (F, P, C…).
    estado_origen = models.CharField(max_length=1, blank=True)
    # Identifica la línea dentro del informe: código, sistema y subidentificador.
    clave_origen = models.CharField(max_length=240, blank=True, editable=False)

    class Meta:
        verbose_name = "resultado de laboratorio"
        verbose_name_plural = "resultados de laboratorio"
        ordering = ["id"]
        indexes = [
            models.Index(fields=["estudio", "clave_origen"], name="lab_resultado_origen_idx"),
            # Lo que falta confirmar es siempre una parte chica de la tabla.
            models.Index(fields=["estudio"], condition=Q(estado="preliminar"), name="lab_resultado_pendiente_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(valor_numerico__isnull=False) | ~Q(valor_texto=""), name="lab_resultado_con_valor",
            ),
            models.CheckConstraint(
                condition=Q(rango_minimo__isnull=True) | Q(rango_maximo__isnull=True)
                | Q(rango_minimo__lte=models.F("rango_maximo")),
                name="lab_resultado_rango_ordenado",
            ),
        ]

    @property
    def vigente(self):
        return self.estado != self.Estado.ANULADO and not hasattr(self, "corregido_por")

    # OBX-8 de valor crítico: muy alto, muy bajo o muy anormal (tabla HL7 0078).
    MARCAS_CRITICAS = ("HH", "LL", "AA")

    @property
    def critico(self):
        """El laboratorio lo informó como crítico. PLEXO no lo deduce del valor."""
        return self.bandera.strip().upper() in self.MARCAS_CRITICAS

    @property
    def fuera_de_rango(self):
        """
        "alto", "bajo", "alterado", "" (dentro) o None si no se puede decir.

        Sólo con lo que informó el laboratorio: sus límites o su marca. Si se
        contradicen gana el aviso, porque callarlo es el error más caro.
        """
        marca = {"H": "alto", "HH": "alto", ">": "alto", "L": "bajo", "LL": "bajo", "<": "bajo",
                 "A": "alterado", "AA": "alterado"}.get(self.bandera.strip().upper())
        valor = self.valor_numerico
        if valor is not None:
            # Con comparador sólo se afirma lo que el valor permite: «<5» no
            # dice si está por debajo de un mínimo de 3.
            baja = self.comparador in ("", "<", "<=")
            sube = self.comparador in ("", ">", ">=")
            # Un rango informado «<5» o «>3» excluye el límite.
            estricto = self.rango_texto.strip()[:2]
            sin_minimo = estricto[:1] == ">" and estricto != ">="
            sin_maximo = estricto[:1] == "<" and estricto != "<="
            if self.rango_minimo is not None and baja and (
                    valor < self.rango_minimo
                    or (valor == self.rango_minimo and (self.comparador == "<" or sin_minimo))):
                return "bajo"
            if self.rango_maximo is not None and sube and (
                    valor > self.rango_maximo
                    or (valor == self.rango_maximo and (self.comparador == ">" or sin_maximo))):
                return "alto"
            if marca is None and not self.comparador and (
                    self.rango_minimo is not None or self.rango_maximo is not None):
                return ""
        if marca:
            return marca
        return "" if self.bandera.strip().upper() == "N" else None

    def save(self, *args, **kwargs):
        # Vale para cualquier camino (API, Admin, shell): lo confirmado o
        # anulado queda como se registró. Se mira la fila, no la instancia.
        if self.pk is not None:
            guardado = type(self).objects.filter(pk=self.pk).values_list("estado", flat=True).first()
            if guardado in (self.Estado.CONFIRMADO, self.Estado.ANULADO):
                raise ValidationError("Un resultado confirmado o anulado no se modifica: se corrige con uno nuevo.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Un resultado no se borra: se corrige o se anula.")

    def confirmar(self, usuario, matricula):
        self.estado = self.Estado.CONFIRMADO
        self.confirmado_por = usuario
        self.confirmado_at = timezone.now()
        self.matricula = matricula

    def __str__(self):
        return f"{self.analisis} · estudio {self.estudio_id}"
