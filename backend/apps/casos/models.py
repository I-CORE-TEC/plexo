"""
Casos: el mundo de ejecución.

Un `Caso` es una instancia de una `VersionFlujo` corriendo con datos reales.
Avanza nodo a nodo; cada formulario completado se guarda como `ValorCampo`;
cada paso queda asentado en `EventoCaso` (trazabilidad); los nodos de espera
encolan el caso como `ItemFila`.
"""
import uuid

from django.db import models


class Caso(models.Model):
    """Instancia de un flujo en ejecución."""

    class Estado(models.TextChoices):
        RECIBIDO = "recibido", "Recibido"
        EN_EVALUACION = "en_evaluacion", "En evaluación"
        EN_ESPERA = "en_espera", "En espera"
        DERIVADO = "derivado", "Derivado"
        ATENDIDO = "atendido", "Atendido"
        CERRADO = "cerrado", "Cerrado"
        CANCELADO = "cancelado", "Cancelado"

    ESTADOS_FINALIZADOS = (Estado.CERRADO, Estado.CANCELADO)

    class Prioridad(models.TextChoices):
        NORMAL = "normal", "Normal"
        ALTA = "alta", "Alta"
        URGENTE = "urgente", "Urgente"

    institucion = models.ForeignKey(
        "instituciones.Institucion", on_delete=models.CASCADE, related_name="casos"
    )
    version = models.ForeignKey(
        "flujos.VersionFlujo", on_delete=models.PROTECT, related_name="casos"
    )
    ciudadano = models.ForeignKey(
        "registros.Ciudadano",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="casos",
    )

    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.RECIBIDO)
    prioridad = models.CharField(max_length=20, choices=Prioridad.choices, default=Prioridad.NORMAL)

    # Posición actual en el grafo.
    nodo_actual = models.ForeignKey(
        "flujos.Nodo",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="casos_en_paso",
    )
    area_actual = models.ForeignKey(
        "instituciones.Area",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="casos",
    )
    asignado_a = models.ForeignKey(
        "accounts.Usuario",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="casos_asignados",
    )

    # Caso que originó éste por una derivación entre flujos (ingreso → especialidad).
    origen = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="derivados",
    )
    # Sub-proceso con retorno (ej. solicitud de estudio a otra área):
    #  - `bloquea_origen`: al cerrarse este caso, reactiva a su `origen`.
    #  - `esperando`: el caso está pausado esperando que vuelva un sub-proceso.
    #  - `estudio`: el estudio que este sub-caso viene a realizar.
    bloquea_origen = models.BooleanField(default=False)
    esperando = models.BooleanField(default=False)
    # Espera administrativa del intento actual, independiente de subprocesos y tiempos.
    # Levantarla habilita la acción clínica pendiente; no realiza una prestación.
    espera_autorizacion = models.JSONField(default=dict, blank=True)
    estudio = models.ForeignKey(
        "registros.Estudio",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="casos_estudio",
    )

    # --- Tiempos del paso actual ------------------------------------------ #
    # `actualizado` no sirve para medir demora: cualquier cambio lo toca. Estos
    # dos marcan el reloj del PASO, que es lo que un SLA mide.
    paso_desde = models.DateTimeField(
        "en este paso desde", null=True, blank=True,
        help_text="Cuándo entró al nodo actual. Base del SLA.",
    )
    # Cuándo vence una «espera por tiempo». Indexado porque el proceso periódico
    # busca justamente por acá, y va a correr cada pocos minutos.
    reactivar_en = models.DateTimeField(
        "reactivar en", null=True, blank=True, db_index=True,
        help_text="Vencimiento de la espera por tiempo. Lo consume `correr_tiempos`.",
    )
    # Evita que el aviso por demora se repita en cada pasada del proceso.
    sla_avisado = models.BooleanField("ya se avisó la demora", default=False)

    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "caso"
        verbose_name_plural = "casos"
        ordering = ["-creado"]

    def __str__(self):
        return f"Caso #{self.pk} · {self.version.flujo.titulo}"


class ValorCampo(models.Model):
    """Valor cargado para un campo de formulario en un caso concreto."""

    caso = models.ForeignKey(Caso, on_delete=models.CASCADE, related_name="valores")
    campo = models.ForeignKey(
        "formularios.Campo", on_delete=models.CASCADE, related_name="valores"
    )
    nodo = models.ForeignKey(
        "flujos.Nodo",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="valores",
    )
    valor = models.TextField(blank=True)
    cargado = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Orden explícito: sin él la paginación es inestable y un registro
        # puede salir en dos páginas o en ninguna.
        ordering = ["id"]
        verbose_name = "valor de campo"
        verbose_name_plural = "valores de campo"
        unique_together = [("caso", "campo")]

    def __str__(self):
        return f"{self.campo.label} = {self.valor[:40]}"


class ItemFila(models.Model):
    """Un caso encolado en un nodo de Espera de fila (FIFO, urgentes primero)."""

    caso = models.ForeignKey(Caso, on_delete=models.CASCADE, related_name="en_filas")
    nodo = models.ForeignKey(
        "flujos.Nodo", on_delete=models.CASCADE, related_name="fila"
    )
    # Número de ticket de la fila («A-042»). NO es un turno agendado: eso es
    # `agenda.Turno`. Se llamaba `turno` y con la agenda de por medio dos
    # cosas muy distintas compartían nombre en la misma pantalla.
    ticket = models.CharField(max_length=20, blank=True)
    urgente = models.BooleanField(default=False)
    orden = models.PositiveIntegerField(default=0)
    atendido = models.BooleanField(default=False)
    # Box desde el que se llamó a esta persona (se completa al llamar).
    box = models.ForeignKey(
        "instituciones.Box", on_delete=models.SET_NULL, null=True, blank=True, related_name="llamados"
    )
    ingreso = models.DateTimeField(auto_now_add=True)
    # Marcas de tiempo para métricas (se completan al llamar / al atender):
    #  - espera real   = llamado_at − ingreso
    #  - atención real = atendido_at − llamado_at
    llamado_at = models.DateTimeField("llamado", null=True, blank=True)
    atendido_at = models.DateTimeField("atención", null=True, blank=True)
    # Rellamado: el paciente fue llamado pero no se presentó y se lo vuelve a
    # llamar. `llamado_at` se conserva (métrica de espera); `rellamado_at` marca
    # el último llamado y `veces_llamado` cuántas veces se lo llamó en total.
    rellamado_at = models.DateTimeField("rellamado", null=True, blank=True)
    veces_llamado = models.PositiveIntegerField(default=1)
    # No se presentó. Sale de la cola (`atendido=True`, que en todo el código es
    # el predicado «ya no está en la cola») pero SIN `atendido_at`, así no
    # contamina el promedio de tiempo de atención. La espera sí cuenta: esperó.
    ausente = models.BooleanField("no se presentó", default=False)
    ausente_at = models.DateTimeField("marcado ausente", null=True, blank=True)

    class Meta:
        verbose_name = "ítem de fila"
        verbose_name_plural = "ítems de fila"
        ordering = ["-urgente", "orden", "ingreso"]

    def __str__(self):
        return f"{self.ticket or self.caso} en {self.nodo.titulo}"


class EventoCaso(models.Model):
    """Línea de tiempo / trazabilidad de un caso."""

    caso = models.ForeignKey(Caso, on_delete=models.CASCADE, related_name="eventos")
    titulo = models.CharField("título", max_length=200)
    detalle = models.CharField(max_length=255, blank=True)
    # Autor: usuario o "Sistema" (si autor es null).
    autor = models.ForeignKey(
        "accounts.Usuario",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos",
    )
    nodo = models.ForeignKey(
        "flujos.Nodo",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="eventos",
    )
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "evento de caso"
        verbose_name_plural = "eventos de caso"
        ordering = ["fecha"]

    def __str__(self):
        return f"{self.titulo} · caso #{self.caso_id}"


class Notificacion(models.Model):
    """Aviso personal para un usuario (ej.: «volvió el estudio que pediste»)."""

    usuario = models.ForeignKey(
        "accounts.Usuario", on_delete=models.CASCADE, related_name="notificaciones"
    )
    titulo = models.CharField("título", max_length=200)
    detalle = models.CharField(max_length=255, blank=True)
    caso = models.ForeignKey(
        Caso, on_delete=models.CASCADE, null=True, blank=True, related_name="notificaciones"
    )
    # Ruta interna del frontend a la que lleva el aviso (p. ej. un ticket).
    enlace = models.CharField(max_length=200, blank=True, default="", db_default="")
    leida = models.BooleanField(default=False)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "notificación"
        verbose_name_plural = "notificaciones"
        ordering = ["-creada"]

    def __str__(self):
        return f"{self.titulo} → {self.usuario_id}"


class EntregaIntegracion(models.Model):
    """
    Intención durable de un envío (POST) a un sistema externo (#172 AUD-006, #31).

    Se crea en la MISMA transacción que el avance del caso y sale recién después
    del commit: si el avance se deshace, no queda nada que enviar; si el envío
    falla o la respuesta se pierde, el reintento viaja con la misma
    `clave_idempotencia` (cabecera `Idempotency-Key`) para que el destino no
    duplique la orden. Nunca guarda la respuesta del destino.
    """

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente de envío"
        ENVIADO = "enviado", "Enviado, sin confirmar"
        CONFIRMADO = "confirmado", "Confirmado por el destino"
        FALLIDO = "fallido", "Fallido"

    caso = models.ForeignKey(Caso, on_delete=models.CASCADE, related_name="entregas_integracion")
    nodo = models.ForeignKey(
        "flujos.Nodo", on_delete=models.SET_NULL, null=True, blank=True, related_name="entregas_integracion",
    )
    titulo = models.CharField("título", max_length=200, blank=True)
    clave_idempotencia = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    url = models.TextField()
    metodo = models.CharField(max_length=10)
    cuerpo = models.JSONField(null=True, blank=True)
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.PENDIENTE)
    creado = models.DateTimeField(auto_now_add=True)
    vence = models.DateTimeField()
    disponible_en = models.DateTimeField()
    reserva = models.UUIDField(null=True, blank=True)
    reservado_hasta = models.DateTimeField(null=True, blank=True)
    intentos = models.PositiveIntegerField(default=0)
    codigo_http = models.PositiveSmallIntegerField(null=True, blank=True)
    resultado = models.CharField(max_length=40, blank=True)
    terminado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "entrega de integración"
        verbose_name_plural = "entregas de integración"
        ordering = ["id"]
        indexes = [
            models.Index(fields=["estado", "disponible_en"], name="casos_entrega_lista_idx"),
            models.Index(fields=["estado", "reservado_hasta"], name="casos_entrega_lease_idx"),
        ]

    def __str__(self):
        return f"{self.metodo} {self.titulo} · caso #{self.caso_id} · {self.estado}"


# Nombre estable para el esquema OpenAPI: hay tres modelos con un campo
# «estado» distinto y sin esto quedan documentados como «Estado719Enum».
ESTADOS_CASO = Caso.Estado.choices
