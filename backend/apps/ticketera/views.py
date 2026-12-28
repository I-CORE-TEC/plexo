"""
API de la ticketera (contrato S29, prefijo `/api/ticketera/`).

Las vistas solo leen el pedido, piden permiso a `permisos.py`, delegan en
`motor.py` / `catalogo.py` / `adjuntos.py` y serializan. Convenciones:

- `financiador=<id>` o `institucion=<id>` (exactamente uno) en listados, alta,
  contexto y configuración (#367). Sin organización, con las dos o sin número
  válido, 400; sin membresía activa (u organización inexistente o inactiva), 403.
- Las rutas de detalle resuelven la organización desde el objeto. Un ticket o
  adjunto que el usuario no puede ver responde 404, igual que uno inexistente.
- Regla violada (`motor.ErrorTicket`): 400 `{"detail": ...}`. Falta de
  permiso (`PermissionDenied` de Django): 403.
"""
import datetime
import re
from types import SimpleNamespace

from django.conf import settings
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, NotFound, PermissionDenied
from rest_framework.response import Response

from apps.accounts.models import Usuario

from . import adjuntos, catalogo, motor, permisos
from . import organizacion as org
from .models import AdjuntoTicket, AreaTicketera, MotivoTicket, Ticket, TipoSolicitante
from .serializers import (
    TicketeraAreaConfigSerializer, TicketeraAreaEscrituraSerializer, TicketeraComentarioCrearSerializer,
    TicketeraContextoSerializer, TicketeraDerivarSerializer, TicketeraMotivoConfigSerializer,
    TicketeraMotivoEscrituraSerializer, TicketeraParametrosSerializer, TicketeraPedirDatoSerializer, TicketeraPrioridadSerializer,
    TicketeraSolucionarSerializer, TicketeraTicketCrearSerializer, TicketeraTicketDetalleSerializer,
    TicketeraTicketItemSerializer, TicketeraUsuarioSerializer, nombre_de,
)

TAG = ["ticketera"]
VISTAS = ("mios", "bandeja")
ORGANIZACION = [
    OpenApiParameter("financiador", OpenApiTypes.INT, description="Id del financiador (o `institucion`, no ambos)."),
    OpenApiParameter("institucion", OpenApiTypes.INT, description="Id de la institución (o `financiador`, no ambos)."),
]
ETIQUETA_ORGANIZACION = {org.FINANCIADOR: "el financiador", org.INSTITUCION: "la institución"}


class ErrorPedido(APIException):
    """Pedido mal formado o regla incumplida: 400 `{"detail": ...}`."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El pedido no es válido."


def _entero(valor):
    if isinstance(valor, bool):
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _cuerpo(request):
    """`request.data`; un cuerpo que no es un objeto JSON es un 400."""
    if not hasattr(request.data, "get"):
        raise ErrorPedido("El cuerpo del pedido debe ser un objeto JSON.")
    return request.data


def _organizacion(request, origen):
    """La organización pedida en `origen` y el `Alcance` del usuario en ella (400 / 403).

    `origen` son los parámetros de la URL o el cuerpo: lleva `financiador` o
    `institucion`, exactamente uno.
    """
    pedidas = [tipo for tipo in org.TIPOS if origen.get(tipo) not in (None, "")]
    if not pedidas:
        raise ErrorPedido("Indicá el financiador o la institución.")
    if len(pedidas) > 1:
        raise ErrorPedido("Indicá una sola organización.")
    tipo = pedidas[0]
    organizacion_id = _entero(origen.get(tipo))
    if organizacion_id is None:
        raise ErrorPedido(f"Indicá {ETIQUETA_ORGANIZACION[tipo]}.")
    organizacion = org.Organizacion(tipo, organizacion_id)
    if org.activa(organizacion) is None:
        raise PermissionDenied("No tenés acceso a la ticketera de esta organización.")
    return organizacion, permisos.requerir_alcance(request.user, organizacion)


def _organizacion_admin(request, origen):
    organizacion, alcance = _organizacion(request, origen)
    if not alcance.configura:
        raise PermissionDenied("Solo la administración configura la ticketera.")
    return organizacion


def _opciones(enumeracion):
    return [{"valor": valor, "etiqueta": etiqueta} for valor, etiqueta in enumeracion.choices]


def _validar(clase, request, partial=False):
    serializador = clase(data=request.data, partial=partial)
    serializador.is_valid(raise_exception=True)
    return serializador.validated_data


def _roles(organizacion):
    """usuario id → nivel de su membresía activa en la organización."""
    return org.niveles_de_miembros(organizacion, cuentas_activas=False)


class _VistaTicketera:
    """Traduce las reglas de la ticketera a 400 sin repetirlo en cada acción."""

    def handle_exception(self, exc):
        if isinstance(exc, motor.ErrorTicket):
            exc = ErrorPedido(str(exc))
        return super().handle_exception(exc)


# --- Contexto ------------------------------------------------------------- #

class TicketeraContextoViewSet(_VistaTicketera, viewsets.GenericViewSet):
    serializer_class = TicketeraContextoSerializer
    http_method_names = ["get", "head", "options"]

    @extend_schema(tags=TAG, summary="Contexto de la ticketera para armar las pantallas",
                   parameters=ORGANIZACION, responses=TicketeraContextoSerializer)
    def list(self, request):
        organizacion, alcance = _organizacion(request, request.query_params)
        catalogo.asegurar_catalogo(organizacion)
        areas = list(AreaTicketera.objects.filter(**organizacion.filtro, activa=True))
        motivos = MotivoTicket.objects.filter(
            **organizacion.filtro, activo=True, area_destino__activa=True,
        ).select_related("area_destino").prefetch_related("tipos")
        datos = {
            "organizacion": {"tipo": organizacion.tipo, "id": organizacion.id, "nombre": org.nombre(organizacion)},
            "permisos": {
                "configurar": alcance.configura,
                "cargar_por_terceros": alcance.carga_por_terceros,
                "ve_todas_las_areas": alcance.ve_todas_las_areas,
                "areas": [
                    {"id": a.pk, "nombre": a.nombre, "referente": alcance.areas[a.pk],
                     "puede_operar": alcance.opera_area(a.pk)}
                    for a in areas if a.pk in alcance.areas
                ],
            },
            "tipos_solicitante": TipoSolicitante.objects.filter(activo=True),
            "motivos": motivos,
            "areas": areas,
            "canales": _opciones(Ticket.Canal),
            "estados": _opciones(Ticket.Estado),
            "prioridades": _opciones(Ticket.Prioridad),
            "adjuntos": {
                "max_bytes": settings.TICKETERA_ADJUNTO_MAX_BYTES,
                "extensiones": list(settings.TICKETERA_ADJUNTO_TIPOS),
                "max_por_envio": settings.TICKETERA_ADJUNTOS_POR_ENVIO,
            },
        }
        return Response(TicketeraContextoSerializer(datos).data)


# --- Tickets -------------------------------------------------------------- #

def _fecha(valor, nombre):
    try:
        return datetime.date.fromisoformat(valor)
    except ValueError:
        raise ErrorPedido(f"La fecha «{nombre}» no es válida (AAAA-MM-DD).") from None


def _filtrar(qs, parametros):
    """Filtros exactos del listado; fechas inclusivas sobre el día local de alta."""
    for campo in ("estado", "prioridad"):
        if parametros.get(campo):
            qs = qs.filter(**{campo: parametros[campo]})
    for campo in ("area", "motivo"):
        if parametros.get(campo):
            valor = _entero(parametros[campo])
            if valor is None:
                raise ErrorPedido(f"El filtro «{campo}» debe ser un número.")
            qs = qs.filter(**{f"{campo}_id": valor})
    if parametros.get("tomado"):
        if parametros["tomado"] not in ("si", "no"):
            raise ErrorPedido("El filtro «tomado» debe ser «si» o «no».")
        qs = qs.filter(tomado_por__isnull=parametros["tomado"] == "no")
    if parametros.get("desde"):
        qs = qs.filter(creado__date__gte=_fecha(parametros["desde"], "desde"))
    if parametros.get("hasta"):
        qs = qs.filter(creado__date__lte=_fecha(parametros["hasta"], "hasta"))
    busqueda = (parametros.get("search") or "").strip()
    if busqueda:
        condicion = Q(solicitante_nombre__icontains=busqueda) | Q(descripcion__icontains=busqueda)
        codigo = re.fullmatch(r"(?:t-?)?0*(\d+)", busqueda, re.IGNORECASE)
        if codigo:
            condicion |= Q(numero=int(codigo.group(1)))
        qs = qs.filter(condicion)
    return qs


PARAMETROS_LISTADO = [
    *ORGANIZACION,
    OpenApiParameter("vista", OpenApiTypes.STR, description="`mios` (por defecto) o `bandeja`."),
    OpenApiParameter("estado", OpenApiTypes.STR, description="`recibido`, `en_analisis`, `esperando_dato` o `solucionado`."),
    OpenApiParameter("prioridad", OpenApiTypes.STR, description="`normal` o `alta`."),
    OpenApiParameter("area", OpenApiTypes.INT),
    OpenApiParameter("motivo", OpenApiTypes.INT),
    OpenApiParameter("tomado", OpenApiTypes.STR, description="`si` (tomados) o `no` (sin tomar)."),
    OpenApiParameter("desde", OpenApiTypes.DATE, description="Día de alta, inclusive."),
    OpenApiParameter("hasta", OpenApiTypes.DATE, description="Día de alta, inclusive."),
    OpenApiParameter("search", OpenApiTypes.STR, description="Código (`T-00012`, `12`), solicitante o descripción."),
]


def CUERPO_ARCHIVOS(clase):
    """Cuerpo que acepta multipart (con archivos) o JSON (sin archivos)."""
    return {"multipart/form-data": clase, "application/json": clase}


class TicketeraTicketViewSet(_VistaTicketera, viewsets.GenericViewSet):
    # Solo documenta el modelo para OpenAPI: nunca se consulta. Los tickets salen
    # de `permisos.tickets_visibles` (listado) y `permisos.alcance_de_ticket` (objeto).
    queryset = Ticket.objects.none()
    serializer_class = TicketeraTicketItemSerializer
    http_method_names = ["get", "post", "head", "options"]

    def _cargar(self, pk):
        return Ticket.objects.select_related(
            "motivo", "area", "tipo_solicitante", "creado_por", "tomado_por",
        ).filter(pk=_entero(pk)).first()

    def _del_usuario(self, request, pk):
        """El ticket y el alcance del usuario sobre él; si no lo ve, 404."""
        ticket = self._cargar(pk)
        alcance = permisos.alcance_de_ticket(request.user, ticket) if ticket else None
        if alcance is None:
            raise NotFound()
        return ticket, alcance

    def _detalle(self, pk, alcance, codigo=status.HTTP_200_OK):
        ticket = self._cargar(pk)
        return Response(TicketeraTicketDetalleSerializer(ticket, context={"alcance": alcance}).data, status=codigo)

    @staticmethod
    def _con_archivos(request, organizacion, operacion):
        """Guarda los archivos y corre la operación; si falla, no quedan archivos huérfanos."""
        descriptores = adjuntos.guardar(organizacion, request.FILES.getlist("archivos"))
        try:
            return operacion(descriptores)
        except BaseException:
            adjuntos.borrar(descriptores)
            raise

    @extend_schema(tags=TAG, summary="Lista de tickets (Mis tickets o bandeja)", parameters=PARAMETROS_LISTADO,
                   responses=TicketeraTicketItemSerializer(many=True))
    def list(self, request):
        _, alcance = _organizacion(request, request.query_params)
        vista = request.query_params.get("vista") or "mios"
        if vista not in VISTAS:
            raise ErrorPedido("La vista debe ser «mios» o «bandeja».")
        qs = _filtrar(permisos.tickets_visibles(alcance, vista), request.query_params)
        qs = qs.select_related("motivo", "area", "tipo_solicitante", "tomado_por").annotate(
            _alta=Case(When(prioridad=Ticket.Prioridad.ALTA, then=Value(0)), default=Value(1),
                       output_field=IntegerField()),
        ).order_by("_alta", "-creado", "-id")
        pagina = self.paginate_queryset(qs)
        return self.get_paginated_response(TicketeraTicketItemSerializer(pagina, many=True).data)

    @extend_schema(tags=TAG, summary="Alta de un ticket", request=CUERPO_ARCHIVOS(TicketeraTicketCrearSerializer),
                   responses={201: TicketeraTicketDetalleSerializer})
    def create(self, request):
        organizacion, alcance = _organizacion(request, _cuerpo(request))
        datos = _validar(TicketeraTicketCrearSerializer, request)
        motivo = MotivoTicket.objects.filter(pk=datos["motivo"], **organizacion.filtro).first()
        if motivo is None:
            raise motor.ErrorTicket("El motivo no está disponible.")
        tipo = None
        if datos.get("tipo_solicitante") is not None:
            tipo = TipoSolicitante.objects.filter(pk=datos["tipo_solicitante"]).first()
            if tipo is None:
                raise motor.ErrorTicket("El tipo de solicitante no existe.")
        ticket = self._con_archivos(request, organizacion, lambda archivos: motor.crear(
            **{organizacion.tipo: organizacion}, usuario=request.user, motivo=motivo, tipo_solicitante=tipo,
            descripcion=datos["descripcion"], canal=datos["canal"],
            solicitante_nombre=datos["solicitante_nombre"],
            solicitante_identificacion=datos["solicitante_identificacion"],
            solicitante_contacto=datos["solicitante_contacto"], adjuntos=archivos,
        ))
        return self._detalle(ticket.pk, alcance, status.HTTP_201_CREATED)

    @extend_schema(tags=TAG, summary="Detalle de un ticket", responses=TicketeraTicketDetalleSerializer)
    def retrieve(self, request, pk=None):
        ticket, alcance = self._del_usuario(request, pk)
        return self._detalle(ticket.pk, alcance)

    @extend_schema(tags=TAG, summary="Tomar un ticket recibido", request=None, responses=TicketeraTicketDetalleSerializer)
    @action(detail=True, methods=["post"])
    def tomar(self, request, pk=None):
        ticket, alcance = self._del_usuario(request, pk)
        motor.tomar(ticket, request.user)
        return self._detalle(ticket.pk, alcance)

    @extend_schema(tags=TAG, summary="Comentar un ticket", request=CUERPO_ARCHIVOS(TicketeraComentarioCrearSerializer),
                   responses=TicketeraTicketDetalleSerializer)
    @action(detail=True, methods=["post"])
    def comentarios(self, request, pk=None):
        ticket, alcance = self._del_usuario(request, pk)
        datos = _validar(TicketeraComentarioCrearSerializer, request)
        self._con_archivos(request, org.de(ticket), lambda archivos: motor.comentar(
            ticket, request.user, datos["texto"], interno=datos["interno"], adjuntos=archivos))
        return self._detalle(ticket.pk, alcance)

    @extend_schema(tags=TAG, summary="Pedir un dato al solicitante", request=CUERPO_ARCHIVOS(TicketeraPedirDatoSerializer),
                   responses=TicketeraTicketDetalleSerializer)
    @action(detail=True, methods=["post"], url_path="pedir-dato")
    def pedir_dato(self, request, pk=None):
        ticket, alcance = self._del_usuario(request, pk)
        datos = _validar(TicketeraPedirDatoSerializer, request)
        self._con_archivos(request, org.de(ticket), lambda archivos: motor.pedir_dato(
            ticket, request.user, datos["texto"], adjuntos=archivos))
        return self._detalle(ticket.pk, alcance)

    @extend_schema(tags=TAG, summary="Solucionar un ticket", request=TicketeraSolucionarSerializer,
                   responses=TicketeraTicketDetalleSerializer)
    @action(detail=True, methods=["post"])
    def solucionar(self, request, pk=None):
        ticket, alcance = self._del_usuario(request, pk)
        datos = _validar(TicketeraSolucionarSerializer, request)
        motor.solucionar(ticket, request.user, datos["texto"])
        return self._detalle(ticket.pk, alcance)

    @extend_schema(tags=TAG, summary="Derivar un ticket a otra área", request=TicketeraDerivarSerializer,
                   responses=TicketeraTicketDetalleSerializer)
    @action(detail=True, methods=["post"])
    def derivar(self, request, pk=None):
        ticket, alcance = self._del_usuario(request, pk)
        datos = _validar(TicketeraDerivarSerializer, request)
        area = AreaTicketera.objects.filter(pk=datos["area"], **org.de(ticket).filtro).first()
        motor.derivar(ticket, request.user, area, datos["motivo"])
        return self._detalle(ticket.pk, alcance)

    @extend_schema(tags=TAG, summary="Marcar la prioridad de un ticket", request=TicketeraPrioridadSerializer,
                   responses=TicketeraTicketDetalleSerializer)
    @action(detail=True, methods=["post"])
    def prioridad(self, request, pk=None):
        ticket, alcance = self._del_usuario(request, pk)
        datos = _validar(TicketeraPrioridadSerializer, request)
        motor.marcar_prioridad(ticket, request.user, datos["prioridad"])
        return self._detalle(ticket.pk, alcance)


# --- Adjuntos ------------------------------------------------------------- #

class TicketeraAdjuntoViewSet(_VistaTicketera, viewsets.GenericViewSet):
    queryset = AdjuntoTicket.objects.none()
    http_method_names = ["get", "head", "options"]

    @extend_schema(tags=TAG, summary="Descarga un adjunto", request=None,
                   responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path="descargar")
    def descargar(self, request, pk=None):
        adjunto = AdjuntoTicket.objects.select_related("ticket").filter(pk=_entero(pk)).first()
        if adjunto is None or not permisos.puede_descargar(request.user, adjunto):
            raise NotFound()
        try:
            archivo = default_storage.open(adjunto.ruta, "rb")
        except OSError:
            raise NotFound() from None
        respuesta = FileResponse(archivo, as_attachment=True, filename=adjunto.nombre,
                                 content_type=adjunto.content_type)
        respuesta["Cache-Control"] = "private, no-store"
        return respuesta


# --- Configuración (solo administración) ---------------------------------- #

class TicketeraAreaViewSet(_VistaTicketera, viewsets.GenericViewSet):
    queryset = AreaTicketera.objects.none()
    serializer_class = TicketeraAreaConfigSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    @staticmethod
    def _salida(areas, many=False):
        areas = AreaTicketera.objects.filter(pk__in=[a.pk for a in areas] if many else [areas.pk]) \
            .prefetch_related("integrantes__usuario", "integrantes__rol", "roles")
        areas = list(areas)
        roles = _roles(org.de(areas[0])) if areas else {}
        datos = TicketeraAreaConfigSerializer(areas, many=True, context={"roles": roles}).data
        return datos if many else datos[0]

    def _del_admin(self, request, pk):
        area = AreaTicketera.objects.filter(pk=_entero(pk)).first()
        if area is None:
            raise NotFound()
        if not permisos.requerir_alcance(request.user, org.de(area)).configura:
            raise PermissionDenied("Solo la administración configura la ticketera.")
        return area

    @extend_schema(tags=TAG, summary="Áreas de la ticketera (incluye inactivas)", parameters=ORGANIZACION,
                   responses=TicketeraAreaConfigSerializer(many=True))
    def list(self, request):
        organizacion = _organizacion_admin(request, request.query_params)
        catalogo.asegurar_catalogo(organizacion)
        areas = AreaTicketera.objects.filter(**organizacion.filtro)
        return Response(self._salida(areas, many=True))

    @extend_schema(tags=TAG, summary="Crea un área", request=TicketeraAreaEscrituraSerializer,
                   responses={201: TicketeraAreaConfigSerializer})
    def create(self, request):
        organizacion = _organizacion_admin(request, _cuerpo(request))
        datos = _validar(TicketeraAreaEscrituraSerializer, request)
        catalogo.asegurar_catalogo(organizacion)
        with transaction.atomic():
            area = catalogo.crear_area(organizacion, nombre=datos.get("nombre"), activa=datos.get("activa", True))
            if datos.get("integrantes") is not None or datos.get("roles") is not None:
                catalogo.actualizar_area(area, integrantes=datos.get("integrantes"), roles=datos.get("roles"))
        return Response(self._salida(area), status=status.HTTP_201_CREATED)

    @extend_schema(tags=TAG, summary="Detalle de un área", responses=TicketeraAreaConfigSerializer)
    def retrieve(self, request, pk=None):
        return Response(self._salida(self._del_admin(request, pk)))

    @extend_schema(tags=TAG, summary="Edita un área; `integrantes` reemplaza el conjunto",
                   request=TicketeraAreaEscrituraSerializer, responses=TicketeraAreaConfigSerializer)
    def partial_update(self, request, pk=None):
        area = self._del_admin(request, pk)
        datos = _validar(TicketeraAreaEscrituraSerializer, request, partial=True)
        area = catalogo.actualizar_area(
            area, nombre=datos.get("nombre"), activa=datos.get("activa"), integrantes=datos.get("integrantes"),
            roles=datos.get("roles"))
        return Response(self._salida(area))


class TicketeraParametrosViewSet(_VistaTicketera, viewsets.GenericViewSet):
    """Parámetros de la organización (hoy: días para avisar de un ticket sin tomar)."""

    serializer_class = TicketeraParametrosSerializer
    http_method_names = ["get", "post", "head", "options"]

    @extend_schema(tags=TAG, summary="Parámetros de la ticketera (solo administración)", parameters=ORGANIZACION,
                   responses=TicketeraParametrosSerializer)
    def list(self, request):
        organizacion = _organizacion_admin(request, request.query_params)
        return Response({"dias_alerta_sin_tomar": catalogo.dias_alerta_sin_tomar(organizacion)})

    @extend_schema(tags=TAG, summary="Cambia los parámetros de la ticketera (reemplaza el registro)", parameters=ORGANIZACION,
                   request=TicketeraParametrosSerializer, responses=TicketeraParametrosSerializer)
    def create(self, request):
        organizacion = _organizacion_admin(request, request.query_params)
        datos = _validar(TicketeraParametrosSerializer, request)
        dias = catalogo.actualizar_parametros(organizacion, datos["dias_alerta_sin_tomar"])
        return Response({"dias_alerta_sin_tomar": dias})


class TicketeraMotivoViewSet(_VistaTicketera, viewsets.GenericViewSet):
    queryset = MotivoTicket.objects.none()
    serializer_class = TicketeraMotivoConfigSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    @staticmethod
    def _salida(motivos, many=False):
        ids = [m.pk for m in motivos] if many else [motivos.pk]
        datos = TicketeraMotivoConfigSerializer(
            MotivoTicket.objects.filter(pk__in=ids).prefetch_related("tipos"), many=True).data
        return datos if many else datos[0]

    def _del_admin(self, request, pk):
        motivo = MotivoTicket.objects.filter(pk=_entero(pk)).first()
        if motivo is None:
            raise NotFound()
        if not permisos.requerir_alcance(request.user, org.de(motivo)).configura:
            raise PermissionDenied("Solo la administración configura la ticketera.")
        return motivo

    @staticmethod
    def _area(datos, organizacion):
        """El área pedida dentro de la organización; None si no se pidió ninguna."""
        if datos.get("area_destino") is None:
            return None
        area = AreaTicketera.objects.filter(pk=datos["area_destino"], **organizacion.filtro).first()
        if area is None:
            raise ErrorPedido("El área de destino no existe en esta organización.")
        return area

    @extend_schema(tags=TAG, summary="Motivos de la ticketera (incluye inactivos)", parameters=ORGANIZACION,
                   responses=TicketeraMotivoConfigSerializer(many=True))
    def list(self, request):
        organizacion = _organizacion_admin(request, request.query_params)
        catalogo.asegurar_catalogo(organizacion)
        return Response(self._salida(MotivoTicket.objects.filter(**organizacion.filtro), many=True))

    @extend_schema(tags=TAG, summary="Crea un motivo", request=TicketeraMotivoEscrituraSerializer,
                   responses={201: TicketeraMotivoConfigSerializer})
    def create(self, request):
        organizacion = _organizacion_admin(request, _cuerpo(request))
        datos = _validar(TicketeraMotivoEscrituraSerializer, request)
        catalogo.asegurar_catalogo(organizacion)
        motivo = catalogo.crear_motivo(
            organizacion, nombre=datos.get("nombre"), area_destino=self._area(datos, organizacion),
            tipos=datos.get("tipos"), activo=datos.get("activo", True))
        return Response(self._salida(motivo), status=status.HTTP_201_CREATED)

    @extend_schema(tags=TAG, summary="Detalle de un motivo", responses=TicketeraMotivoConfigSerializer)
    def retrieve(self, request, pk=None):
        return Response(self._salida(self._del_admin(request, pk)))

    @extend_schema(tags=TAG, summary="Edita un motivo", request=TicketeraMotivoEscrituraSerializer,
                   responses=TicketeraMotivoConfigSerializer)
    def partial_update(self, request, pk=None):
        motivo = self._del_admin(request, pk)
        datos = _validar(TicketeraMotivoEscrituraSerializer, request, partial=True)
        motivo = catalogo.actualizar_motivo(
            motivo, nombre=datos.get("nombre"), area_destino=self._area(datos, org.de(motivo)),
            tipos=datos.get("tipos"), activo=datos.get("activo"))
        return Response(self._salida(motivo))


class TicketeraUsuarioViewSet(_VistaTicketera, viewsets.GenericViewSet):
    """Miembros activos de la organización, para elegir integrantes de un área."""

    serializer_class = TicketeraUsuarioSerializer
    http_method_names = ["get", "head", "options"]

    @extend_schema(tags=TAG, summary="Miembros activos de la organización (solo administración)",
                   parameters=ORGANIZACION, responses=TicketeraUsuarioSerializer(many=True))
    def list(self, request):
        organizacion = _organizacion_admin(request, request.query_params)
        niveles = org.niveles_de_miembros(organizacion)
        miembros = [
            SimpleNamespace(usuario_id=usuario.pk, usuario=usuario, rol=niveles[usuario.pk])
            for usuario in Usuario.objects.filter(pk__in=niveles)
        ]
        miembros.sort(key=lambda m: (nombre_de(m.usuario).lower(), m.usuario_id))
        return Response(TicketeraUsuarioSerializer(miembros, many=True).data)
