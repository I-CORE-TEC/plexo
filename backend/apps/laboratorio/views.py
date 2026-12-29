from django.conf import settings
from django.db.models import Count, Prefetch, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.auditoria.mixins import AuditaLecturaClinica, registrar_acceso
from apps.auditoria.models import AccesoClinico
from apps.common import BaseModelViewSet
from apps.registros import reglas
from apps.registros.identidad import DISCREPANCIAS, discrepancias
from apps.registros.models import Ciudadano, Estudio, normalizar_documento
from apps.simulacion.contexto import usuario_real

from . import hl7v2, recepcion, resultados
from .models import CodigoLoinc, MensajeHL7, PrestadorLaboratorio, ResultadoLaboratorio
from .serializers import (
    AsignacionSerializer, CodigoLoincSerializer, ConfirmarVariosSerializer, CorreccionSerializer,
    EstudioPorConfirmarSerializer, EventoMensajeSerializer,
    MensajeHL7Serializer, MotivoSerializer, ReprocesoSerializer, ResultadoLaboratorioSerializer,
)
from .texto import plano


@extend_schema_view(list=extend_schema(parameters=[
    OpenApiParameter("search", OpenApiTypes.STR, description="Código, nombre oficial o término de búsqueda."),
]))
class CodigoLoincViewSet(BaseModelViewSet):
    """Catálogo LOINC activo. Se carga con `importar_loinc`; por API sólo se consulta."""

    queryset = CodigoLoinc.objects.exclude(estado__in=["DEPRECATED", "DISCOURAGED"]).order_by(
        "-frecuente", "nombre_usual", "nombre", "codigo")
    serializer_class = CodigoLoincSerializer
    capacidad_requerida = "historia_clinica"
    protege_lectura = True
    http_method_names = ["get", "head", "options"]

    def get_queryset(self):
        qs = super().get_queryset()
        # Cada palabra tiene que estar: «glucosa orina» no devuelve toda la glucosa.
        for palabra in plano(self.request.query_params.get("search")).split()[:8]:
            qs = qs.filter(busqueda__contains=palabra)
        return qs


class ResultadoLaboratorioViewSet(AuditaLecturaClinica, BaseModelViewSet):
    """
    Resultados de laboratorio por estudio.

    Sin PUT, PATCH ni DELETE: un resultado se confirma, se corrige con otro o,
    si nadie lo confirmó, se anula.
    """

    ciudadano_path = "estudio__historia__ciudadano"
    queryset = ResultadoLaboratorio.objects.select_related(
        "estudio__historia__ciudadano__institucion", "loinc", "autor", "confirmado_por", "corregido_por",
        "mensaje__prestador", "estudio__informe_laboratorio",
    ).order_by("-estudio__fecha", "-estudio_id", "id")
    serializer_class = ResultadoLaboratorioSerializer
    capacidad_requerida = "historia_clinica"
    capacidad_por_accion = {
        "create": "solicitud_estudios", "corregir": "solicitud_estudios", "anular": "solicitud_estudios",
    }
    protege_lectura = True
    institucion_path = "estudio__historia__ciudadano__institucion"
    filter_fields = ("estudio", "loinc")
    http_method_names = ["get", "head", "options", "post"]

    def get_queryset(self):
        qs = super().get_queryset()
        ciudadano = self.request.query_params.get("ciudadano")
        if ciudadano:
            # Con este filtro la lectura queda registrada a nombre del paciente.
            qs = qs.filter(estudio__historia__ciudadano_id=ciudadano) if ciudadano.isdigit() else qs.none()
        return qs

    def _ciudadano_filtrado(self, filtros):
        estudio = filtros.get("estudio", "")
        if estudio.isdigit():
            return Ciudadano.objects.filter(
                pk__in=self.get_queryset().filter(estudio=estudio).values("estudio__historia__ciudadano")).first()
        return super()._ciudadano_filtrado(filtros)

    def perform_create(self, serializer):
        serializer.instance = resultados.cargar(self.request, serializer.validated_data)

    def _responder(self, resultado, estado=status.HTTP_200_OK):
        fresco = self.queryset.all().get(pk=resultado.pk)
        return Response(ResultadoLaboratorioSerializer(fresco, context=self.get_serializer_context()).data, estado)

    @extend_schema(request=None, responses=ResultadoLaboratorioSerializer)
    @action(detail=True, methods=["post"])
    def confirmar(self, request, pk=None):
        """Lo confirma un profesional con matrícula. Desde ahí no se modifica."""
        return self._responder(resultados.confirmar(request, self.get_object()))

    @extend_schema(request=ConfirmarVariosSerializer, responses=ResultadoLaboratorioSerializer(many=True))
    @action(detail=False, methods=["post"], url_path="confirmar-varios", pagination_class=None, filter_backends=[])
    def confirmar_varios(self, request):
        """Confirma varios resultados de un mismo estudio. Si uno no se puede, no se confirma ninguno."""
        entrada = ConfirmarVariosSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        ids = set(entrada.validated_data["ids"])
        elegidos = list(self.get_queryset().filter(pk__in=ids))
        if len(elegidos) != len(ids):
            raise NotFound("Alguno de los resultados ya no está disponible.")
        if len({r.estudio_id for r in elegidos}) != 1:
            raise ValidationError({"ids": ["Los resultados tienen que ser de un mismo estudio."]})
        resultados.confirmar_varios(request, elegidos)
        frescos = self.queryset.all().filter(pk__in=ids)
        return Response(self.get_serializer(frescos, many=True).data)

    @extend_schema(request=CorreccionSerializer, responses={201: ResultadoLaboratorioSerializer})
    @action(detail=True, methods=["post"])
    def corregir(self, request, pk=None):
        """Carga el valor correcto como resultado nuevo. El anterior queda registrado."""
        anterior = self.get_object()
        entrada = CorreccionSerializer(data=request.data, context=self.get_serializer_context())
        entrada.is_valid(raise_exception=True)
        datos = dict(entrada.validated_data)
        motivo = datos.pop("motivo")
        return self._responder(resultados.corregir(request, anterior, datos, motivo), status.HTTP_201_CREATED)

    @extend_schema(request=MotivoSerializer, responses=ResultadoLaboratorioSerializer)
    @action(detail=True, methods=["post"])
    def anular(self, request, pk=None):
        """Anula un resultado sin confirmar, con motivo."""
        entrada = MotivoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        return self._responder(resultados.anular(request, self.get_object(), entrada.validated_data["motivo"]))

    @extend_schema(responses=ResultadoLaboratorioSerializer(many=True))
    @action(detail=True, methods=["get"], pagination_class=None)
    def evolucion(self, request, pk=None):
        """Serie del mismo código y la misma unidad. Vacía si el resultado no tiene código."""
        resultado = self.get_object()
        serie = sorted(
            resultados.evolucion(resultado).select_related(
                "estudio", "loinc", "autor", "confirmado_por", "corregido_por", "mensaje__prestador",
                "estudio__informe_laboratorio"),
            key=lambda r: (momento_de(r), r.pk),
        )
        self._anotar(AccesoClinico.Tipo.LISTADO, ciudadano=self._ciudadano_de(resultado),
                     detalle="evolución", resultados=len(serie))
        return Response(self.get_serializer(serie, many=True).data)


def momento_de(resultado):
    """Día y hora de un resultado para ordenarlo, tenga o no fecha de muestra."""
    from django.utils import timezone

    if resultado.fecha_muestra:
        return timezone.localtime(resultado.fecha_muestra).isoformat()
    return resultado.estudio.fecha.isoformat()


@extend_schema_view(list=extend_schema(parameters=[OpenApiParameter("institucion", OpenApiTypes.INT)]))
class EstudioPorConfirmarViewSet(AuditaLecturaClinica, BaseModelViewSet):
    """
    Estudios con resultados que nadie confirmó: lo que hay que mirar.

    Primero los que traen un valor crítico; después, los más viejos.
    """

    ciudadano_path = "historia__ciudadano"
    queryset = Estudio.objects.select_related("historia__ciudadano", "informe_laboratorio__prestador")
    serializer_class = EstudioPorConfirmarSerializer
    capacidad_requerida = "historia_clinica"
    protege_lectura = True
    institucion_path = "historia__ciudadano__institucion"
    http_method_names = ["get", "head", "options"]

    def get_queryset(self):
        pendientes = ResultadoLaboratorio.objects.filter(
            estado=ResultadoLaboratorio.Estado.PRELIMINAR, corregido_por__isnull=True)
        institucion = self.request.query_params.get("institucion", "")
        qs = super().get_queryset().filter(pk__in=pendientes.values("estudio"))
        if institucion:
            qs = qs.filter(historia__ciudadano__institucion=institucion) if institucion.isdigit() else qs.none()
        sin_confirmar = Q(resultados__estado=ResultadoLaboratorio.Estado.PRELIMINAR,
                          resultados__corregido_por__isnull=True)
        return qs.annotate(
            sin_confirmar=Count("resultados", filter=sin_confirmar),
            criticos=Count("resultados", filter=sin_confirmar & Q(
                resultados__bandera__in=ResultadoLaboratorio.MARCAS_CRITICAS)),
        ).prefetch_related(Prefetch("resultados", queryset=pendientes, to_attr="por_confirmar")).order_by(
            "-criticos", "fecha", "id")


class MensajeHL7ViewSet(AuditaLecturaClinica, BaseModelViewSet):
    """
    Bandeja de mensajes de laboratorio.

    El listado no trae datos de pacientes. El detalle sí, para poder decidir de
    quién es el resultado, y por eso cada apertura queda registrada.
    """

    queryset = MensajeHL7.objects.select_related("prestador", "institucion", "ciudadano").defer("contenido")
    serializer_class = MensajeHL7Serializer
    capacidad_requerida = "historia_clinica"
    protege_lectura = True
    institucion_path = "institucion"
    filter_fields = ("estado", "institucion")
    http_method_names = ["get", "head", "options", "post"]

    def create(self, request, *args, **kwargs):
        # Los mensajes entran por la recepción HL7, no por acá.
        self.http_method_not_allowed(request)

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get("pendientes"):
            qs = qs.filter(estado__in=[MensajeHL7.Estado.REVISION, MensajeHL7.Estado.ERROR])
        return qs

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def retrieve(self, request, *args, **kwargs):
        # La institución va aparte: un mensaje sin paciente también es una lectura.
        mensaje = self.get_object()
        datos, mostrado = self._detalle(mensaje)
        registrar_acceso(
            request, AccesoClinico.Tipo.DETALLE, "mensajehl7", ciudadano=mostrado,
            objeto_id=mensaje.pk, institucion_id=mensaje.institucion_id,
        )
        return Response(datos)

    def _detalle(self, mensaje):
        """Los datos y el paciente de la ficha que se muestra, si hay uno."""
        datos = self.get_serializer(mensaje).data
        datos["eventos"] = EventoMensajeSerializer(mensaje.eventos.select_related("usuario"), many=True).data
        datos["paciente"], datos["informes"], datos["candidato"] = None, [], None
        try:
            leido = recepcion.leer(mensaje)
            paciente = leido.paciente(mensaje.prestador.tipos_documento)
            informes = leido.informes()
        except hl7v2.MensajeInvalido:
            return datos, mensaje.ciudadano
        datos["paciente"] = {
            "documento": paciente.documento, "apellido": paciente.apellido, "nombre": paciente.nombre,
            "nacimiento": paciente.nacimiento,
        }
        datos["informes"] = [{
            "numero": i.numero, "nombre": i.nombre, "nota": i.nota,
            "lineas": [{
                "analisis": x.analisis, "unidad": x.unidad, "rango": x.rango, "bandera": x.bandera,
                "valor": f"{x.comparador}{x.numerico}" if x.numerico is not None else x.texto,
            } for x in i.lineas],
        } for i in informes]
        documento = normalizar_documento(paciente.documento)
        candidato = mensaje.ciudadano or (Ciudadano.objects.filter(
            institucion=mensaje.institucion, documento=documento).first()
            if documento and mensaje.institucion_id else None)
        self._agregar_vigentes(mensaje, candidato, informes, datos["informes"])
        if candidato:
            datos["candidato"] = {
                "id": candidato.pk, "nombre": f"{candidato.apellido}, {candidato.nombre}".strip(", "),
                "documento": candidato.documento, "nacimiento": candidato.fecha_nacimiento,
                "diferencias": [DISCREPANCIAS[d] for d in discrepancias(
                    candidato, documento=paciente.documento, apellido=paciente.apellido,
                    nombre=paciente.nombre, nacimiento=paciente.nacimiento)],
            }
        return datos, candidato

    @staticmethod
    def _agregar_vigentes(mensaje, candidato, informes, salida):
        """Junto a cada valor recibido, el que hoy tiene ese informe en la historia."""
        for informe, datos in zip(informes, salida, strict=True):
            previo = recepcion.informe_previo(mensaje, informe)
            # Si ese informe está cargado a otra persona, sus valores no se muestran acá.
            propio = previo and candidato and previo.estudio.historia.ciudadano_id == candidato.pk
            vigentes = {r.clave_origen: r for r in recepcion.ultimos(previo.estudio)} if propio else {}
            for linea, fila in zip(informe.lineas, datos["lineas"], strict=True):
                r = vigentes.get(linea.clave)
                fila["actual"] = None if r is None or r.estado == r.Estado.ANULADO else {
                    "valor": f"{r.comparador}{r.valor_numerico}" if r.valor_numerico is not None else r.valor_texto,
                    "unidad": r.unidad, "estado": r.get_estado_display()}

    def _resolver(self, request, serializador, accion):
        mensaje = self.get_object()
        if mensaje.institucion_id is None:
            raise NotFound()
        # Decidir de quién es un resultado es un acto clínico.
        reglas.exigir_clinico(mensaje.institucion, request.user)
        entrada = serializador(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            accion(mensaje, entrada.validated_data, usuario_real(request))
        except recepcion.AccionInvalida as error:
            raise reglas.RegistroInviolable(str(error)) from None
        return Response(self.get_serializer(self.get_object()).data)

    @extend_schema(request=AsignacionSerializer, responses=MensajeHL7Serializer)
    @action(detail=True, methods=["post"])
    def asignar(self, request, pk=None):
        """Decide de quién es el resultado y lo procesa."""
        return self._resolver(request, AsignacionSerializer, lambda m, d, u: recepcion.asignar(
            m.pk, get_object_or_404(Ciudadano, pk=d["ciudadano"].pk, institucion=m.institucion), d["motivo"], u))

    @extend_schema(request=ReprocesoSerializer, responses=MensajeHL7Serializer)
    @action(detail=True, methods=["post"])
    def reprocesar(self, request, pk=None):
        """Vuelve a intentar, por ejemplo después de corregir la ficha del paciente."""
        return self._resolver(request, ReprocesoSerializer, lambda m, d, u: recepcion.reprocesar(
            m.pk, u, motivo=d["motivo"], aceptar_cambios=d["aceptar_cambios"]))

    @extend_schema(request=MotivoSerializer, responses=MensajeHL7Serializer)
    @action(detail=True, methods=["post"])
    def descartar(self, request, pk=None):
        """Lo saca de la bandeja sin cargar resultados. El mensaje se conserva."""
        return self._resolver(request, MotivoSerializer, lambda m, d, u: recepcion.descartar(m.pk, d["motivo"], u))


@method_decorator(csrf_exempt, name="dispatch")
class RecepcionHL7View(APIView):
    """
    `POST /api/hl7v2/mensajes/`: recibe un ORU^R01 y contesta el ACK.

    Sin sesión de PLEXO: cada laboratorio usa su credencial en
    `Authorization: Bearer`. La credencial sólo sirve para enviar.
    """

    authentication_classes = ()
    permission_classes = ()
    # El cuerpo es texto HL7, no un formulario: se lee crudo.
    parser_classes = ()

    @staticmethod
    def _prestador(request):
        esquema, _, credencial = request.META.get("HTTP_AUTHORIZATION", "").partition(" ")
        if esquema.lower() != "bearer" or not credencial.strip():
            return None
        return PrestadorLaboratorio.objects.filter(
            credencial_hash=PrestadorLaboratorio.huella(credencial.strip()), activo=True).first()

    @extend_schema(
        tags=["laboratorio"], request={"application/hl7-v2": OpenApiTypes.STR},
        responses={(200, "application/hl7-v2"): OpenApiTypes.STR, (400, "application/hl7-v2"): OpenApiTypes.STR,
                   401: OpenApiTypes.NONE, 413: OpenApiTypes.NONE},
        auth=[{"bearerAuth": []}], summary="Recibir un mensaje HL7 v2 ORU^R01",
    )
    def post(self, request):
        prestador = self._prestador(request)
        if prestador is None:
            return HttpResponse(status=401, headers={"WWW-Authenticate": "Bearer"})
        largo = request.META.get("CONTENT_LENGTH") or "0"
        if largo.isdigit() and int(largo) > settings.HL7_MENSAJE_MAX_BYTES:
            return HttpResponse(status=413)
        contenido = request._request.body
        if len(contenido) > settings.HL7_MENSAJE_MAX_BYTES:
            return HttpResponse(status=413)
        aceptado, ack = recepcion.recibir(prestador, contenido)
        return HttpResponse(ack, status=200 if aceptado else 400, content_type="application/hl7-v2; charset=utf-8")
