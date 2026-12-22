from django.core.exceptions import ValidationError as ErrorModelo
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import AvisoSurge, PrestacionSurge, VersionPrestacionSurge
from .permisos import PuedeConfigurarSurge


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

    def post(self, request, prestacion_id):
        prestacion = get_object_or_404(PrestacionSurge, pk=prestacion_id)
        serializer = VersionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        version = serializer.guardar(prestacion)
        return Response(VersionSerializer(version).data, status=status.HTTP_201_CREATED)


class VersionView(APIView):
    permission_classes = [PuedeConfigurarSurge]

    @transaction.atomic
    def put(self, request, version_id):
        version = get_object_or_404(VersionPrestacionSurge.objects.select_for_update(), pk=version_id)
        if version.publicada_en:
            return Response({"detail": "La versión ya está publicada."}, status=status.HTTP_409_CONFLICT)
        serializer = VersionSerializer(version, data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(VersionSerializer(serializer.guardar(version.prestacion)).data)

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

    def get(self, request, evento=None):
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

    def put(self, request, evento=None):
        if evento not in AvisoSurge.Evento.values:
            raise NotFound("El evento de aviso no existe.")
        serializer = AvisoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        aviso, _ = AvisoSurge.objects.update_or_create(evento=evento, defaults=serializer.validated_data)
        return Response(AvisoSerializer(aviso).data)
