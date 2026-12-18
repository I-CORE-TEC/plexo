"""
Tickets del afiliado en el portal del paciente (#358), bajo `/api/mi/tickets/`.

Usan la sesión del portal (`CuentaPaciente`) con identidad validada, nunca un
usuario del sistema. Convenciones del portal: ninguna vista recibe ids que no
sean del paciente y un ticket o adjunto ajeno responde 404, igual que uno que
no existe; los errores son `{detail, codigo}`.

- La obra social sale de la cobertura vigente del documento validado, con la
  misma regla de «Mi cobertura» (`portal.views_datos.afiliaciones_de`). Solo ahí
  se cargan tickets; los ya cargados se siguen viendo aunque la cobertura termine.
- El ticket es del tipo «afiliado» y llega al área del motivo (`motor.crear_desde_portal`).
- El afiliado ve solo lo no interno y no ve nombres del personal: el lado área
  firma con el nombre de la obra social.
"""
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.financiadores.models import Financiador
from apps.portal.views import ETIQUETA, _error
from apps.portal.views_datos import _DelPaciente, afiliaciones_de

from . import adjuntos, catalogo, motor
from .models import AdjuntoTicket, ComentarioTicket, MotivoTicket, Ticket, TipoSolicitante

NO_ENCONTRADO = "No encontramos esa consulta."


def financiadores_de(cuenta):
    """Obras sociales donde la cuenta tiene hoy una cobertura vigente, por nombre."""
    vistos = {}
    for afiliado in afiliaciones_de(cuenta)[0]:
        vistos.setdefault(afiliado.financiador_id, afiliado.financiador)
    return list(vistos.values())


def _entero(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _ref(objeto):
    return {"id": objeto.pk, "nombre": objeto.nombre}


def _adjunto(adjunto):
    return {"id": adjunto.pk, "nombre": adjunto.nombre, "tamano": adjunto.tamano,
            "content_type": adjunto.content_type, "creado": adjunto.creado}


def _item(ticket):
    return {
        "id": ticket.pk, "codigo": ticket.codigo, "estado": ticket.estado,
        "estado_etiqueta": ticket.get_estado_display(), "financiador": _ref(ticket.financiador),
        "motivo": _ref(ticket.motivo), "area": _ref(ticket.area), "creado": ticket.creado,
        "actualizado": ticket.actualizado, "cerrado": ticket.cerrado,
        "esperando_respuesta": ticket.estado == Ticket.Estado.ESPERANDO_DATO,
    }


def _detalle(ticket):
    """Lo que ve el afiliado: nada interno y el personal firma como la obra social."""
    visibles = AdjuntoTicket.objects.filter(ticket=ticket, comentario__isnull=True)
    por_comentario = {}
    for adjunto in AdjuntoTicket.objects.filter(ticket=ticket, comentario__interno=False):
        por_comentario.setdefault(adjunto.comentario_id, []).append(_adjunto(adjunto))
    comentarios = []
    for comentario in ComentarioTicket.objects.filter(ticket=ticket, interno=False):
        propio = comentario.autor_paciente_id == ticket.cuenta_paciente_id
        comentarios.append({
            "id": comentario.pk, "lado": "afiliado" if propio else "obra_social",
            "autor": "Vos" if propio else ticket.financiador.nombre, "texto": comentario.texto,
            "es_pedido_dato": comentario.es_pedido_dato, "creado": comentario.creado,
            "adjuntos": por_comentario.get(comentario.pk, []),
        })
    return {
        **_item(ticket), "descripcion": ticket.descripcion,
        "adjuntos": [_adjunto(a) for a in visibles], "comentarios": comentarios,
        "acciones": {"comentar": ticket.estado != Ticket.Estado.SOLUCIONADO},
    }


class _TicketsDelPaciente(_DelPaciente):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def handle_exception(self, exc):
        if isinstance(exc, motor.ErrorTicket):
            return _error(str(exc), "regla", status.HTTP_400_BAD_REQUEST)
        if isinstance(exc, PermissionDenied):
            return _error(NO_ENCONTRADO, "no_encontrado", status.HTTP_404_NOT_FOUND)
        return super().handle_exception(exc)

    def _propios(self, request):
        return Ticket.objects.filter(cuenta_paciente=request.user).select_related(
            "financiador", "motivo", "area")

    def _propio(self, request, pk):
        return self._propios(request).filter(pk=_entero(pk)).first()

    @staticmethod
    def _con_archivos(request, financiador_id, operacion):
        """Guarda los archivos y corre la operación; si falla, no quedan archivos huérfanos."""
        descriptores = adjuntos.guardar(financiador_id, request.FILES.getlist("archivos"))
        try:
            return operacion(descriptores)
        except BaseException:
            adjuntos.borrar(descriptores)
            raise


class ContextoTicketsView(_TicketsDelPaciente):
    @extend_schema(tags=ETIQUETA, operation_id="portal_tickets_contexto", summary="Obras sociales y motivos para cargar una consulta",
                   responses=OpenApiTypes.OBJECT)
    def get(self, request):
        catalogo.asegurar_tipos()
        afiliado = TipoSolicitante.objects.get(codigo=TipoSolicitante.AFILIADO)
        financiadores = []
        for financiador in financiadores_de(request.user):
            catalogo.asegurar_catalogo(financiador)
            motivos = motor.motivos_para(financiador.pk, afiliado).order_by("orden", "id")
            financiadores.append({**_ref(financiador), "motivos": [_ref(m) for m in motivos]})
        return Response({
            "financiadores": financiadores,
            "adjuntos": {
                "max_bytes": settings.TICKETERA_ADJUNTO_MAX_BYTES,
                "extensiones": list(settings.TICKETERA_ADJUNTO_TIPOS),
                "max_por_envio": settings.TICKETERA_ADJUNTOS_POR_ENVIO,
            },
        })


class TicketsView(_TicketsDelPaciente):
    @extend_schema(tags=ETIQUETA, operation_id="portal_tickets_listar", summary="Mis consultas y reclamos", responses=OpenApiTypes.OBJECT)
    def get(self, request):
        tickets = self._propios(request).order_by("-actualizado", "-id")
        return Response({"tickets": [_item(t) for t in tickets]})

    @extend_schema(tags=ETIQUETA, operation_id="portal_tickets_crear", summary="Cargar una consulta o reclamo", request=OpenApiTypes.OBJECT,
                   responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        financiador_id = _entero(request.data.get("financiador"))
        financiador = next((f for f in financiadores_de(request.user) if f.pk == financiador_id), None)
        if financiador is None:
            return _error("No encontramos una cobertura vigente en esa obra social.", "no_encontrado",
                          status.HTTP_404_NOT_FOUND)
        motivo = MotivoTicket.objects.filter(pk=_entero(request.data.get("motivo")), financiador=financiador).first()
        if motivo is None:
            raise motor.ErrorTicket("El motivo no está disponible.")
        ticket = self._con_archivos(request, financiador.pk, lambda descriptores: motor.crear_desde_portal(
            financiador=financiador, cuenta=request.user, motivo=motivo,
            descripcion=request.data.get("descripcion", ""), adjuntos=descriptores,
        ))
        return Response(_detalle(self._propio(request, ticket.pk)), status=status.HTTP_201_CREATED)


class TicketView(_TicketsDelPaciente):
    @extend_schema(tags=ETIQUETA, operation_id="portal_ticket_detalle", summary="Detalle de una consulta", responses=OpenApiTypes.OBJECT)
    def get(self, request, pk):
        ticket = self._propio(request, pk)
        if ticket is None:
            return _error(NO_ENCONTRADO, "no_encontrado", status.HTTP_404_NOT_FOUND)
        return Response(_detalle(ticket))


class ComentarTicketView(_TicketsDelPaciente):
    @extend_schema(tags=ETIQUETA, operation_id="portal_ticket_comentar", summary="Responder una consulta", request=OpenApiTypes.OBJECT,
                   responses=OpenApiTypes.OBJECT)
    def post(self, request, pk):
        ticket = self._propio(request, pk)
        if ticket is None:
            return _error(NO_ENCONTRADO, "no_encontrado", status.HTTP_404_NOT_FOUND)
        self._con_archivos(request, ticket.financiador_id, lambda descriptores: motor.comentar_desde_portal(
            ticket, request.user, request.data.get("texto", ""), adjuntos=descriptores,
        ))
        return Response(_detalle(self._propio(request, pk)))


class AdjuntoTicketView(_TicketsDelPaciente):
    @extend_schema(tags=ETIQUETA, operation_id="portal_ticket_adjunto", summary="Descargar un adjunto de mi consulta",
                   responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    def get(self, request, pk):
        adjunto = AdjuntoTicket.objects.filter(
            pk=_entero(pk), ticket__cuenta_paciente=request.user,
        ).exclude(comentario__interno=True).first()
        if adjunto is None:
            return _error("No encontramos ese archivo.", "no_encontrado", status.HTTP_404_NOT_FOUND)
        try:
            archivo = default_storage.open(adjunto.ruta, "rb")
        except OSError:
            return _error("No encontramos ese archivo.", "no_encontrado", status.HTTP_404_NOT_FOUND)
        respuesta = FileResponse(archivo, as_attachment=True, filename=adjunto.nombre,
                                 content_type=adjunto.content_type)
        respuesta["Cache-Control"] = "private, no-store"
        return respuesta
