from collections import defaultdict

from django.core.exceptions import ValidationError as ErrorModelo
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import AvisoSurge, ParametrosSurge, PrestacionSurge, VersionPrestacionSurge, VersionRequisitosSurge
from .permisos import PuedeConfigurarSurge, puede_configurar_apelaciones


class PrestacionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PrestacionSurge
        fields = ("id", "codigo", "nombre")


class VersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = VersionPrestacionSurge
        fields = (
            "id", "numero", "grupo", "categoria", "tipo", "norma_origen",
            "vigente_desde", "vigente_hasta", "requiere_reintegro", "meses_empadronamiento",
            "meses_seguimiento", "campos", "documentos", "items", "reglas", "publicada_en",
        )

    def guardar(self, prestacion):
        version = self.instance or VersionPrestacionSurge(prestacion=prestacion)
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
        prestaciones = PrestacionSurge.objects.prefetch_related("versiones")
        configuraciones = VersionRequisitosSurge.objects.filter(financiador_id=financiador_id)
        por_base = defaultdict(list)
        for config in configuraciones.order_by("-pk"):
            por_base[config.base_id].append(RequisitosSerializer(config).data)
        hoy = timezone.localdate()
        resultado = []
        for prestacion in prestaciones:
            version = next((fila for fila in sorted(
                prestacion.versiones.all(), key=lambda fila: fila.numero or 0, reverse=True
            ) if fila.publicada_en and fila.vigente_desde <= hoy and (
                fila.vigente_hasta is None or hoy <= fila.vigente_hasta
            )), None)
            if version:
                resultado.append({
                    "id": version.pk, "nombre": prestacion.nombre, "numero": version.numero,
                    "campos": version.campos, "documentos": version.documentos,
                    "versiones": por_base[version.pk],
                })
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
