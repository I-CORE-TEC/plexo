from collections import defaultdict

from django.core.exceptions import ValidationError as ErrorModelo
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .configuracion import validar_campos
from .models import (
    AvisoSurge, GrupoSurge, ParametrosSurge, PreguntaSurge, PrestacionSurge, VersionPrestacionSurge,
    VersionRequisitosSurge, clave_grupo,
)
from .permisos import PuedeConfigurarSurge, puede_configurar_apelaciones


class PreguntaSerializer(serializers.ModelSerializer):
    class Meta:
        model = PreguntaSurge
        fields = ("id", "clave", "campo", "activa")

    def validate(self, attrs):
        campo = attrs.get("campo", getattr(self.instance, "campo", None))
        clave = attrs.get("clave", getattr(self.instance, "clave", None))
        if not isinstance(campo, dict) or campo.get("clave") != clave or campo.get("responsable") != "afiliado":
            raise serializers.ValidationError("Revisá la pregunta y quién debe responderla.")
        if not campo.get("etiqueta") or campo.get("tipo") == "informacion" or campo.get("visible_si") or campo.get("seccion"):
            raise serializers.ValidationError("Guardá una pregunta con etiqueta y sin dependencias de una prestación.")
        try:
            validar_campos([campo])
        except ErrorModelo as error:
            raise serializers.ValidationError(error.messages)
        return attrs


class PreguntasView(APIView):
    permission_classes = [PuedeConfigurarSurge]

    @extend_schema(tags=["SURGE"], responses=PreguntaSerializer(many=True))
    def get(self, request):
        return Response(PreguntaSerializer(PreguntaSurge.objects.order_by("clave"), many=True).data)

    @extend_schema(tags=["SURGE"], request=PreguntaSerializer, responses={201: PreguntaSerializer})
    def post(self, request):
        datos = PreguntaSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        datos.save()
        return Response(datos.data, status=201)


class PreguntaView(APIView):
    permission_classes = [PuedeConfigurarSurge]

    @extend_schema(tags=["SURGE"], request=PreguntaSerializer, responses=PreguntaSerializer)
    def patch(self, request, pregunta_id):
        datos = PreguntaSerializer(get_object_or_404(PreguntaSurge, pk=pregunta_id), data=request.data, partial=True)
        datos.is_valid(raise_exception=True)
        datos.save()
        return Response(datos.data)


class GrupoSurgeSerializer(serializers.ModelSerializer):
    cantidad = serializers.IntegerField(read_only=True)

    class Meta:
        model = GrupoSurge
        fields = ("id", "nombre", "activo", "cantidad")

    def validate_nombre(self, nombre):
        clave = clave_grupo(nombre)
        if not clave:
            raise serializers.ValidationError("Ingresá un nombre de grupo.")
        existentes = GrupoSurge.objects.filter(clave=clave)
        if self.instance:
            existentes = existentes.exclude(pk=self.instance.pk)
        if existentes.exists():
            raise serializers.ValidationError("Ya existe un grupo con ese nombre.")
        return " ".join(nombre.split())

    def guardar(self):
        self.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                self.save()
        except IntegrityError as error:
            raise serializers.ValidationError({"nombre": "Ya existe un grupo con ese nombre."}) from error
        return self.data


class GruposView(APIView):
    permission_classes = [PuedeConfigurarSurge]

    @extend_schema(tags=["SURGE"], responses=GrupoSurgeSerializer(many=True))
    def get(self, request):
        grupos = GrupoSurge.objects.annotate(cantidad=Count("versiones__prestacion", distinct=True))
        return Response(GrupoSurgeSerializer(grupos.order_by("nombre", "pk"), many=True).data)

    @extend_schema(tags=["SURGE"], request=GrupoSurgeSerializer, responses={201: GrupoSurgeSerializer})
    def post(self, request):
        return Response(GrupoSurgeSerializer(data=request.data).guardar(), status=201)


class GrupoView(APIView):
    permission_classes = [PuedeConfigurarSurge]

    @extend_schema(tags=["SURGE"], request=GrupoSurgeSerializer, responses=GrupoSurgeSerializer)
    @transaction.atomic
    def patch(self, request, grupo_id):
        grupo = get_object_or_404(GrupoSurge.objects.select_for_update(), pk=grupo_id)
        return Response(GrupoSurgeSerializer(grupo, data=request.data, partial=True).guardar())


class PrestacionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PrestacionSurge
        fields = ("id", "codigo", "nombre")


class VersionSerializer(serializers.ModelSerializer):
    grupo_id = serializers.IntegerField(source="grupo_catalogo_id", required=False, min_value=1)

    class Meta:
        model = VersionPrestacionSurge
        extra_kwargs = {"grupo": {"required": False, "allow_blank": True}}
        fields = (
            "id", "numero", "grupo", "grupo_id", "categoria", "tipo", "norma_origen",
            "vigente_desde", "vigente_hasta", "requiere_reintegro", "meses_empadronamiento",
            "meses_seguimiento", "campos", "documentos", "items", "reglas", "publicada_en",
        )

    @transaction.atomic
    def guardar(self, prestacion):
        version = self.instance or VersionPrestacionSurge(prestacion=prestacion)
        datos = self.validated_data
        grupos = GrupoSurge.objects.select_for_update()
        if "grupo_catalogo_id" in datos:
            grupo = grupos.filter(pk=datos["grupo_catalogo_id"]).first()
        elif datos.get("grupo"):
            # Compatibilidad con clientes que envían únicamente el nombre.
            grupo, _ = grupos.get_or_create(clave=clave_grupo(datos["grupo"]), defaults={"nombre": datos["grupo"]})
        else:
            grupo = None
        if not grupo or not grupo.activo:
            raise serializers.ValidationError({"grupo": "Seleccioná un grupo activo."})
        version.grupo_catalogo = grupo
        datos["grupo"] = grupo.nombre
        for campo, valor in self.validated_data.items():
            setattr(version, campo, valor)
        try:
            version.full_clean()
            version.save()
        except ErrorModelo as error:
            detalle = error.message_dict if hasattr(error, "error_dict") else {"detail": error.messages}
            raise serializers.ValidationError(detalle) from error
        return version


class PrestacionesView(APIView):
    permission_classes = [PuedeConfigurarSurge]

    @extend_schema(
        operation_id="surge_listar_prestaciones_configuradas",
        tags=["SURGE"],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request):
        prestaciones = PrestacionSurge.objects.prefetch_related("versiones")
        return Response([
            {
                **PrestacionSerializer(prestacion).data,
                "versiones": VersionSerializer(
                    sorted(prestacion.versiones.all(), key=lambda version: version.pk, reverse=True),
                    many=True,
                ).data,
            }
            for prestacion in prestaciones
        ])

    @transaction.atomic
    @extend_schema(
        operation_id="surge_crear_prestacion",
        tags=["SURGE"],
        request=OpenApiTypes.OBJECT,
        responses={201: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        prestacion = PrestacionSerializer(data=request.data.get("prestacion", {}))
        version = VersionSerializer(data=request.data.get("version", {}))
        prestacion.is_valid(raise_exception=True)
        version.is_valid(raise_exception=True)
        creada = prestacion.save()
        borrador = version.guardar(creada)
        return Response(
            {**PrestacionSerializer(creada).data, "versiones": [VersionSerializer(borrador).data]},
            status=status.HTTP_201_CREATED,
        )


class VersionesView(APIView):
    permission_classes = [PuedeConfigurarSurge]

    @extend_schema(
        operation_id="surge_crear_version",
        tags=["SURGE"],
        request=VersionSerializer,
        responses={201: VersionSerializer},
    )
    def post(self, request, prestacion_id):
        prestacion = get_object_or_404(PrestacionSurge, pk=prestacion_id)
        serializer = VersionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        version = serializer.guardar(prestacion)
        return Response(VersionSerializer(version).data, status=status.HTTP_201_CREATED)


class VersionView(APIView):
    permission_classes = [PuedeConfigurarSurge]

    @transaction.atomic
    @extend_schema(
        operation_id="surge_editar_version",
        tags=["SURGE"],
        request=VersionSerializer,
        responses=VersionSerializer,
    )
    def put(self, request, version_id):
        version = get_object_or_404(VersionPrestacionSurge.objects.select_for_update(), pk=version_id)
        if version.publicada_en:
            return Response({"detail": "La versión ya está publicada."}, status=status.HTTP_409_CONFLICT)
        serializer = VersionSerializer(version, data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(VersionSerializer(serializer.guardar(version.prestacion)).data)

    @extend_schema(
        operation_id="surge_publicar_version",
        tags=["SURGE"],
        request=None,
        responses=VersionSerializer,
    )
    def post(self, request, version_id):
        get_object_or_404(VersionPrestacionSurge, pk=version_id)
        try:
            version = VersionPrestacionSurge.publicar(version_id, request.user)
        except ErrorModelo as error:
            detalle = error.message_dict if hasattr(error, "error_dict") else {"detail": error.messages}
            raise serializers.ValidationError(detalle) from error
        return Response(VersionSerializer(version).data)


class AvisoSerializer(serializers.ModelSerializer):
    class Meta:
        model = AvisoSurge
        fields = ("activo", "asunto", "plantilla")

    def validate_asunto(self, asunto):
        if "\n" in asunto or "\r" in asunto:
            raise serializers.ValidationError("El asunto debe estar en una sola línea.")
        return asunto


class AvisosSurgeView(APIView):
    permission_classes = [PuedeConfigurarSurge]

    @extend_schema(
        operation_id="surge_listar_avisos",
        tags=["SURGE"],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request):
        configurados = {aviso.evento: aviso for aviso in AvisoSurge.objects.all()}
        return Response([
            {
                "evento": codigo, "nombre": nombre,
                **AvisoSerializer(configurados.get(codigo) or AvisoSurge(
                    evento=codigo, asunto="Actualización de tu solicitud",
                    plantilla="Estado: {estado}\n\nConsultá tu solicitud: {enlace}",
                )).data,
            }
            for codigo, nombre in AvisoSurge.Evento.choices
        ])

class AvisoSurgeView(APIView):
    permission_classes = [PuedeConfigurarSurge]

    @extend_schema(
        operation_id="surge_configurar_aviso",
        tags=["SURGE"],
        request=AvisoSerializer,
        responses=AvisoSerializer,
    )
    def put(self, request, evento):
        if evento not in AvisoSurge.Evento.values:
            raise NotFound("El evento de aviso no existe.")
        serializer = AvisoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        aviso, _ = AvisoSurge.objects.update_or_create(evento=evento, defaults=serializer.validated_data)
        return Response(AvisoSerializer(aviso).data)

class ParametrosSerializer(serializers.ModelSerializer):
    class Meta:
        model = ParametrosSurge
        fields = (
            "dias_habiles_auditor", "dias_responder_observacion", "dias_confirmar_o_apelar",
            "apelaciones_por_item", "meses_presentar_reintegro",
        )
        extra_kwargs = {
            "dias_habiles_auditor": {"min_value": 1},
            "dias_responder_observacion": {"min_value": 1},
            "dias_confirmar_o_apelar": {"min_value": 1},
            "meses_presentar_reintegro": {"min_value": 1},
        }


class ParametrosSurgeView(APIView):
    permission_classes = [PuedeConfigurarSurge]

    @extend_schema(
        operation_id="surge_obtener_parametros",
        tags=["SURGE"],
        responses=ParametrosSerializer,
    )
    def get(self, request):
        parametros = ParametrosSurge.objects.filter(pk=1).first()
        return Response(ParametrosSerializer(parametros).data if parametros else None)

    @extend_schema(
        operation_id="surge_guardar_parametros",
        tags=["SURGE"],
        request=ParametrosSerializer,
        responses=ParametrosSerializer,
    )
    def put(self, request):
        serializer = ParametrosSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        parametros, _ = ParametrosSurge.objects.update_or_create(pk=1, defaults=serializer.validated_data)
        return Response(ParametrosSerializer(parametros).data)


class RequisitosSerializer(serializers.ModelSerializer):
    class Meta:
        model = VersionRequisitosSurge
        fields = (
            "id", "numero", "publicada_en", "campos_extra", "campos_quitados",
            "documentos_extra", "documentos_quitados",
        )


@method_decorator(never_cache, name="dispatch")
class RequisitosFinanciadorView(APIView):
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.financiador_id = kwargs["financiador_id"]
        if getattr(request, "simulacion", None) is not None or not puede_configurar_apelaciones(
            request.user, self.financiador_id
        ):
            raise PermissionDenied("La administración del financiador gestiona sus requisitos.")

    @extend_schema(
        operation_id="surge_listar_requisitos_financiador",
        tags=["SURGE"],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request, financiador_id):
        versiones = VersionPrestacionSurge.vigentes().select_related("prestacion").order_by("prestacion__nombre", "prestacion_id")
        configuraciones = VersionRequisitosSurge.objects.filter(financiador_id=financiador_id)
        por_base = defaultdict(list)
        for config in configuraciones.order_by("-pk"):
            por_base[config.base_id].append(RequisitosSerializer(config).data)
        resultado = [
            {
                "id": version.pk, "nombre": version.prestacion.nombre, "numero": version.numero,
                "campos": version.campos, "documentos": version.documentos,
                "versiones": por_base[version.pk],
            }
            for version in versiones
        ]
        return Response(resultado)

    @transaction.atomic
    @extend_schema(
        operation_id="surge_guardar_requisitos_financiador",
        tags=["SURGE"],
        request=OpenApiTypes.OBJECT,
        responses=RequisitosSerializer,
    )
    def post(self, request, financiador_id):
        entrada = RequisitosEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        valores = entrada.validated_data
        base = get_object_or_404(VersionPrestacionSurge, pk=valores["base_id"], publicada_en__isnull=False)
        if base.prestacion.version_vigente() != base:
            raise serializers.ValidationError({"base_id": "La versión base ya no está vigente."})
        version_id = valores.get("version_id")
        if version_id:
            version = get_object_or_404(
                VersionRequisitosSurge.objects.select_for_update(), pk=version_id, base=base,
                financiador_id=financiador_id, publicada_en__isnull=True,
            )
        else:
            version = VersionRequisitosSurge(base=base, financiador_id=financiador_id)
        for campo, valor in valores["requisitos"].items():
            setattr(version, campo, valor)
        try:
            version.full_clean()
            version.save()
            if valores["publicar"]:
                version = VersionRequisitosSurge.publicar(version.pk, request.user)
        except ErrorModelo as error:
            detalle = error.message_dict if hasattr(error, "error_dict") else {"detail": error.messages}
            raise serializers.ValidationError(detalle) from error
        return Response(RequisitosSerializer(version).data)


class RequisitosEntradaSerializer(serializers.Serializer):
    base_id = serializers.IntegerField(min_value=1)
    version_id = serializers.IntegerField(min_value=1, required=False)
    requisitos = RequisitosSerializer()
    publicar = serializers.BooleanField(default=False)
