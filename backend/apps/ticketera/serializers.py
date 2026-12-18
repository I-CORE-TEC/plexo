"""
Serializers de la API de la ticketera (contrato S29 con el frontend).

Los nombres de clase llevan el prefijo `Ticketera` para que los componentes de
OpenAPI no choquen con los de otros módulos. La visibilidad de comentarios,
adjuntos y eventos nunca se decide acá: siempre sale de `permisos.*_visibles`.
"""
from collections import defaultdict

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from . import motor, permisos
from .models import EventoTicket, Ticket


def nombre_de(usuario):
    return usuario.nombre_completo or usuario.email


def ref_actor(usuario, paciente):
    """`{id, nombre}` de quien actuó; la cuenta del portal (#358) va sin id y marcada como afiliado."""
    if usuario is not None:
        return {"id": usuario.pk, "nombre": nombre_de(usuario)}
    if paciente is not None:
        return {"id": None, "nombre": f"{motor._nombre_paciente(paciente)} (afiliado)"}
    return None


# --- Piezas comunes ------------------------------------------------------ #

class TicketeraReferenciaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()


class TicketeraUsuarioRefSerializer(serializers.Serializer):
    id = serializers.IntegerField(allow_null=True)
    nombre = serializers.SerializerMethodField()

    def get_nombre(self, usuario) -> str:
        return nombre_de(usuario)


class TicketeraActorRefSerializer(serializers.Serializer):
    """Usuario del sistema o cuenta del portal del paciente (`id` nulo)."""

    id = serializers.IntegerField(allow_null=True)
    nombre = serializers.CharField()


class TicketeraTipoSolicitanteSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    codigo = serializers.CharField()
    nombre = serializers.CharField()


class TicketeraOpcionSerializer(serializers.Serializer):
    valor = serializers.CharField()
    etiqueta = serializers.CharField()


class TicketeraAdjuntoSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    tamano = serializers.IntegerField()
    content_type = serializers.CharField()
    creado = serializers.DateTimeField()


# --- Tickets ------------------------------------------------------------- #

class TicketeraTicketItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    codigo = serializers.CharField()
    estado = serializers.ChoiceField(choices=Ticket.Estado.choices)
    estado_etiqueta = serializers.CharField(source="get_estado_display")
    prioridad = serializers.ChoiceField(choices=Ticket.Prioridad.choices)
    motivo = TicketeraReferenciaSerializer()
    area = TicketeraReferenciaSerializer()
    tipo_solicitante = TicketeraTipoSolicitanteSerializer()
    solicitante_nombre = serializers.CharField()
    canal = serializers.ChoiceField(choices=Ticket.Canal.choices)
    creado = serializers.DateTimeField()
    actualizado = serializers.DateTimeField()
    cerrado = serializers.DateTimeField(allow_null=True)
    tomado_por = TicketeraUsuarioRefSerializer(allow_null=True)
    tomado_en = serializers.DateTimeField(allow_null=True)
    en_area_desde = serializers.DateTimeField()


class TicketeraComentarioSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    autor = serializers.SerializerMethodField()
    lado = serializers.SerializerMethodField()
    texto = serializers.CharField()
    interno = serializers.BooleanField()
    es_pedido_dato = serializers.BooleanField()
    creado = serializers.DateTimeField()
    adjuntos = serializers.SerializerMethodField()

    @extend_schema_field(TicketeraActorRefSerializer())
    def get_autor(self, comentario):
        return ref_actor(comentario.autor, comentario.autor_paciente)

    def get_lado(self, comentario) -> str:
        return motor.lado(self.context["ticket"], comentario.autor_id, comentario.autor_paciente_id)

    @extend_schema_field(TicketeraAdjuntoSerializer(many=True))
    def get_adjuntos(self, comentario):
        return TicketeraAdjuntoSerializer(self.context["adjuntos"].get(comentario.pk, []), many=True).data


class TicketeraEventoSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    tipo = serializers.ChoiceField(choices=EventoTicket.Tipo.choices)
    actor = serializers.SerializerMethodField()
    creado = serializers.DateTimeField()
    estado_anterior = serializers.CharField(allow_blank=True)
    estado_nuevo = serializers.CharField(allow_blank=True)
    area_anterior = TicketeraReferenciaSerializer(allow_null=True)
    area_nueva = TicketeraReferenciaSerializer(allow_null=True)
    detalle = serializers.CharField(allow_blank=True)

    @extend_schema_field(TicketeraActorRefSerializer())
    def get_actor(self, evento):
        return ref_actor(evento.actor, evento.actor_paciente)


class TicketeraAccionesSerializer(serializers.Serializer):
    tomar = serializers.BooleanField()
    comentar = serializers.BooleanField()
    comentar_interno = serializers.BooleanField()
    pedir_dato = serializers.BooleanField()
    solucionar = serializers.BooleanField()
    derivar = serializers.BooleanField()
    marcar_prioridad = serializers.BooleanField()


class TicketeraTicketDetalleSerializer(TicketeraTicketItemSerializer):
    """El detalle se arma para un usuario: `context["alcance"]` decide qué ve."""

    descripcion = serializers.CharField()
    # Nulo cuando lo cargó el afiliado desde el portal (#358): el solicitante va en `solicitante_nombre`.
    creado_por = TicketeraUsuarioRefSerializer(allow_null=True)
    solicitante_identificacion = serializers.CharField(allow_blank=True)
    solicitante_contacto = serializers.CharField(allow_blank=True)
    comentarios = serializers.SerializerMethodField()
    adjuntos = serializers.SerializerMethodField()
    historial = serializers.SerializerMethodField()
    acciones = serializers.SerializerMethodField()

    def _adjuntos_por_comentario(self, ticket):
        if not hasattr(self, "_agrupados"):
            agrupados = defaultdict(list)
            for adjunto in permisos.adjuntos_visibles(self.context["alcance"], ticket):
                agrupados[adjunto.comentario_id].append(adjunto)
            self._agrupados = agrupados
        return self._agrupados

    @extend_schema_field(TicketeraComentarioSerializer(many=True))
    def get_comentarios(self, ticket):
        comentarios = permisos.comentarios_visibles(self.context["alcance"], ticket).select_related("autor", "autor_paciente")
        contexto = {"ticket": ticket, "adjuntos": self._adjuntos_por_comentario(ticket)}
        return TicketeraComentarioSerializer(comentarios, many=True, context=contexto).data

    @extend_schema_field(TicketeraAdjuntoSerializer(many=True))
    def get_adjuntos(self, ticket):
        """Los del alta; los de cada comentario viajan dentro de su comentario."""
        return TicketeraAdjuntoSerializer(self._adjuntos_por_comentario(ticket).get(None, []), many=True).data

    @extend_schema_field(TicketeraEventoSerializer(many=True))
    def get_historial(self, ticket):
        eventos = permisos.eventos_visibles(self.context["alcance"], ticket).select_related(
            "actor", "actor_paciente", "area_anterior", "area_nueva")
        return TicketeraEventoSerializer(eventos, many=True).data

    @extend_schema_field(TicketeraAccionesSerializer())
    def get_acciones(self, ticket):
        return TicketeraAccionesSerializer(motor.acciones(self.context["alcance"], ticket)).data


class TicketeraTicketCrearSerializer(serializers.Serializer):
    """Alta (multipart o JSON). Los archivos los valida `adjuntos.guardar`."""

    financiador = serializers.IntegerField(required=False)
    institucion = serializers.IntegerField(required=False)
    tipo_solicitante = serializers.IntegerField(required=False, allow_null=True)
    motivo = serializers.IntegerField()
    descripcion = serializers.CharField(required=False, allow_blank=True, default="")
    # El canal «portal» solo lo usa el portal del paciente (#358); en el core no se elige.
    canal = serializers.ChoiceField(
        choices=[c for c in Ticket.Canal.choices if c[0] != Ticket.Canal.PORTAL], default=Ticket.Canal.WEB,
    )
    solicitante_nombre = serializers.CharField(required=False, allow_blank=True, default="", max_length=160)
    solicitante_identificacion = serializers.CharField(required=False, allow_blank=True, default="", max_length=60)
    solicitante_contacto = serializers.CharField(required=False, allow_blank=True, default="", max_length=160)
    archivos = serializers.ListField(child=serializers.FileField(allow_empty_file=True), required=False)


class TicketeraComentarioCrearSerializer(serializers.Serializer):
    texto = serializers.CharField(required=False, allow_blank=True, default="")
    interno = serializers.BooleanField(required=False, default=False)
    archivos = serializers.ListField(child=serializers.FileField(allow_empty_file=True), required=False)


class TicketeraPedirDatoSerializer(serializers.Serializer):
    texto = serializers.CharField(required=False, allow_blank=True, default="")
    archivos = serializers.ListField(child=serializers.FileField(allow_empty_file=True), required=False)


class TicketeraSolucionarSerializer(serializers.Serializer):
    texto = serializers.CharField(required=False, allow_blank=True, default="")


class TicketeraDerivarSerializer(serializers.Serializer):
    area = serializers.IntegerField(required=False, allow_null=True, default=None)
    motivo = serializers.CharField(required=False, allow_blank=True, default="")


class TicketeraPrioridadSerializer(serializers.Serializer):
    prioridad = serializers.ChoiceField(choices=Ticket.Prioridad.choices)


# --- Contexto ------------------------------------------------------------ #

class TicketeraOrganizacionSerializer(serializers.Serializer):
    tipo = serializers.CharField()
    id = serializers.IntegerField()
    nombre = serializers.CharField()


class TicketeraAreaPropiaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    referente = serializers.BooleanField()
    puede_operar = serializers.BooleanField()


class TicketeraPermisosSerializer(serializers.Serializer):
    configurar = serializers.BooleanField()
    cargar_por_terceros = serializers.BooleanField()
    ve_todas_las_areas = serializers.BooleanField()
    areas = TicketeraAreaPropiaSerializer(many=True)


class TicketeraMotivoContextoSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    tipos = serializers.SerializerMethodField()
    area = TicketeraReferenciaSerializer(source="area_destino")
    es_otros = serializers.BooleanField()

    def get_tipos(self, motivo) -> list[int]:
        return [tipo.pk for tipo in motivo.tipos.all()]


class TicketeraAreaContextoSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    es_mesa_entradas = serializers.BooleanField()


class TicketeraAdjuntosConfigSerializer(serializers.Serializer):
    max_bytes = serializers.IntegerField()
    extensiones = serializers.ListField(child=serializers.CharField())
    max_por_envio = serializers.IntegerField()


class TicketeraContextoSerializer(serializers.Serializer):
    organizacion = TicketeraOrganizacionSerializer()
    permisos = TicketeraPermisosSerializer()
    tipos_solicitante = TicketeraTipoSolicitanteSerializer(many=True)
    motivos = TicketeraMotivoContextoSerializer(many=True)
    areas = TicketeraAreaContextoSerializer(many=True)
    canales = TicketeraOpcionSerializer(many=True)
    estados = TicketeraOpcionSerializer(many=True)
    prioridades = TicketeraOpcionSerializer(many=True)
    adjuntos = TicketeraAdjuntosConfigSerializer()


# --- Configuración ------------------------------------------------------- #

class TicketeraIntegranteSerializer(serializers.Serializer):
    usuario = serializers.IntegerField(source="usuario_id")
    nombre = serializers.SerializerMethodField()
    email = serializers.CharField(source="usuario.email")
    rol = serializers.SerializerMethodField()
    rol_area = serializers.SerializerMethodField()
    referente = serializers.BooleanField()

    def get_nombre(self, integrante) -> str:
        return nombre_de(integrante.usuario)

    def get_rol_area(self, integrante) -> str | None:
        return integrante.rol.nombre if integrante.rol_id else None

    def get_rol(self, integrante) -> str | None:
        return self.context.get("roles", {}).get(integrante.usuario_id)


class TicketeraRolAreaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    coordinador = serializers.BooleanField()


class TicketeraAreaConfigSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    activa = serializers.BooleanField()
    es_mesa_entradas = serializers.BooleanField()
    roles = serializers.SerializerMethodField()
    integrantes = serializers.SerializerMethodField()

    @extend_schema_field(TicketeraRolAreaSerializer(many=True))
    def get_roles(self, area):
        return TicketeraRolAreaSerializer(area.roles.all(), many=True).data

    @extend_schema_field(TicketeraIntegranteSerializer(many=True))
    def get_integrantes(self, area):
        integrantes = sorted(area.integrantes.all(), key=lambda i: i.pk)
        return TicketeraIntegranteSerializer(integrantes, many=True, context=self.context).data


class TicketeraIntegranteEscrituraSerializer(serializers.Serializer):
    usuario = serializers.IntegerField()
    referente = serializers.BooleanField(required=False, default=False)
    rol_area = serializers.CharField(required=False, allow_null=True, allow_blank=True)


class TicketeraRolEscrituraSerializer(serializers.Serializer):
    nombre = serializers.CharField(required=False, allow_blank=True, default="")
    coordinador = serializers.BooleanField(required=False, default=False)


class TicketeraParametrosSerializer(serializers.Serializer):
    dias_alerta_sin_tomar = serializers.IntegerField(min_value=0, max_value=365)


class TicketeraAreaEscrituraSerializer(serializers.Serializer):
    financiador = serializers.IntegerField(required=False)
    institucion = serializers.IntegerField(required=False)
    nombre = serializers.CharField(required=False, allow_blank=True)
    activa = serializers.BooleanField(required=False)
    roles = TicketeraRolEscrituraSerializer(many=True, required=False)
    integrantes = TicketeraIntegranteEscrituraSerializer(many=True, required=False)


class TicketeraMotivoConfigSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    area_destino = serializers.IntegerField(source="area_destino_id")
    tipos = serializers.SerializerMethodField()
    activo = serializers.BooleanField()
    es_otros = serializers.BooleanField()

    def get_tipos(self, motivo) -> list[int]:
        return [tipo.pk for tipo in motivo.tipos.all()]


class TicketeraMotivoEscrituraSerializer(serializers.Serializer):
    financiador = serializers.IntegerField(required=False)
    institucion = serializers.IntegerField(required=False)
    nombre = serializers.CharField(required=False, allow_blank=True)
    area_destino = serializers.IntegerField(required=False, allow_null=True)
    tipos = serializers.ListField(child=serializers.IntegerField(), required=False)
    activo = serializers.BooleanField(required=False)


class TicketeraUsuarioSerializer(serializers.Serializer):
    usuario = serializers.IntegerField(source="usuario_id")
    nombre = serializers.SerializerMethodField()
    email = serializers.CharField(source="usuario.email")
    rol = serializers.CharField()

    def get_nombre(self, membresia) -> str:
        return nombre_de(membresia.usuario)

