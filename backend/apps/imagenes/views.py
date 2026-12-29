from django.conf import settings
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.auditoria.mixins import AuditaLecturaClinica
from apps.auditoria.models import AccesoClinico
from apps.common import BaseModelViewSet, tiene_capacidad
from apps.registros import reglas
from apps.registros.identidad import DISCREPANCIAS
from apps.registros.models import Estudio

from . import servicios
from .models import ReferenciaDicom
from .serializers import (
    CandidatoSerializer, ComparacionSerializer, DisponibleSerializer, ReferenciaDicomSerializer, RevisionSerializer, UrlVisorSerializer,
)


class ReferenciaDicomViewSet(AuditaLecturaClinica, BaseModelViewSet):
    """Imágenes asociadas a los estudios de la historia clínica."""

    ciudadano_path = "estudio__historia__ciudadano"
    queryset = ReferenciaDicom.objects.select_related(
        "estudio__historia__ciudadano__institucion", "asociada_por", "revisada_por")
    serializer_class = ReferenciaDicomSerializer
    capacidad_requerida = "historia_clinica"
    capacidad_por_accion = {"create": "solicitud_estudios", "revisar": "config_institucional"}
    protege_lectura = True
    institucion_path = "estudio__historia__ciudadano__institucion"
    filter_fields = ("estudio", "estado")
    http_method_names = ["get", "head", "options", "post"]

    def get_queryset(self):
        qs = super().get_queryset()
        ciudadano = self.request.query_params.get("ciudadano")
        if ciudadano:
            qs = qs.filter(estudio__historia__ciudadano_id=ciudadano) if ciudadano.isdigit() else qs.none()
        return qs

    def _estudio_visible(self, pk):
        estudio = get_object_or_404(
            Estudio.objects.select_related("historia__ciudadano__institucion"), pk=pk if str(pk or "").isdigit() else None)
        if not tiene_capacidad(self.request.user, "solicitud_estudios", estudio.historia.ciudadano.institucion_id):
            raise PermissionDenied()
        reglas.exigir_clinico(estudio.historia.ciudadano.institucion, self.request.user)
        return estudio

    def perform_create(self, serializer):
        estudio = self._estudio_visible(serializer.validated_data["estudio"].pk)
        referencia = servicios.asociar(self.request, estudio, serializer.validated_data["study_uid"])
        if referencia is None:
            raise serializers.ValidationError({"study_uid": ["Ese estudio no está en el servidor de imágenes."]})
        serializer.instance = referencia

    @extend_schema(parameters=[OpenApiParameter("institucion", OpenApiTypes.INT, required=True)],
                   responses=DisponibleSerializer)
    @action(detail=False, methods=["get"], pagination_class=None, filter_backends=[])
    def disponible(self, request):
        """Si la institución tiene un servidor de imágenes, para mostrar u ocultar los botones."""
        institucion = request.query_params.get("institucion", "")
        return Response({"disponible": institucion.isdigit() and servicios.habilitado(int(institucion))})

    @extend_schema(parameters=[OpenApiParameter("estudio", OpenApiTypes.INT, required=True),
                               OpenApiParameter("uid", OpenApiTypes.STR)],
                   responses=CandidatoSerializer(many=True))
    @action(detail=False, methods=["get"], pagination_class=None, filter_backends=[])
    def candidatos(self, request):
        """Estudios del PACS con el documento del paciente, o el que tenga ese UID."""
        estudio = self._estudio_visible(request.query_params.get("estudio"))
        filas = servicios.candidatos(estudio, (request.query_params.get("uid") or "").strip())
        self._anotar(AccesoClinico.Tipo.LISTADO, ciudadano=estudio.historia.ciudadano,
                     detalle="búsqueda en el servidor de imágenes", resultados=len(filas))
        return Response([{
            "study_uid": e.uid, "modalidad": e.modalidad, "descripcion": e.descripcion, "fecha": e.fecha,
            "diferencias": [DISCREPANCIAS[d] for d in distinto], "ya_asociado": usado,
        } for e, distinto, usado in filas])

    @extend_schema(responses=ComparacionSerializer)
    @action(detail=True, methods=["get"])
    def comparar(self, request, pk=None):
        """Los datos del paciente en las imágenes y en la ficha, para decidir la revisión."""
        referencia = self.get_object()
        ciudadano = self._ciudadano_de(referencia)
        # Muestra datos de la persona que figura en las imágenes, que puede ser otra.
        if not tiene_capacidad(request.user, "config_institucional", ciudadano.institucion_id):
            raise PermissionDenied()
        recibido = servicios.comparar(referencia)
        self._anotar(AccesoClinico.Tipo.DETALLE, ciudadano=ciudadano, objeto_id=referencia.pk,
                     detalle="comparación de datos del paciente")
        return Response(ComparacionSerializer({"recibido": recibido, "ficha": {
            "documento": ciudadano.documento, "apellido": ciudadano.apellido, "nombre": ciudadano.nombre,
            "nacimiento": ciudadano.fecha_nacimiento}}).data)

    @extend_schema(request=RevisionSerializer, responses=ReferenciaDicomSerializer)
    @action(detail=True, methods=["post"])
    def revisar(self, request, pk=None):
        """Un administrador confirma o descarta la asociación, con motivo."""
        referencia = self.get_object()
        entrada = RevisionSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        servicios.revisar(request, referencia, **entrada.validated_data)
        return Response(self.get_serializer(self.get_object()).data)

    @extend_schema(request=None, responses=UrlVisorSerializer)
    @action(detail=True, methods=["post"])
    def abrir(self, request, pk=None):
        """Emite un enlace de un solo uso al visor. Cada apertura queda registrada."""
        referencia = self.get_object()
        url = servicios.abrir(request, referencia)
        self._anotar(AccesoClinico.Tipo.DETALLE, ciudadano=self._ciudadano_de(referencia),
                     objeto_id=referencia.pk, detalle="apertura del visor de imágenes")
        respuesta = Response({"url": url}, status=status.HTTP_200_OK)
        respuesta["Cache-Control"] = "no-store"
        return respuesta


# --------------------------------------------------------------------------- #
# Lo que consulta la pasarela del visor. Sin sesión de PLEXO: valen el ticket y
# la cookie, que sólo existen después de `abrir`.
# --------------------------------------------------------------------------- #
@require_GET
def canje(request):
    resultado = servicios.canjear(request.GET.get("ticket", ""))
    if resultado is None:
        respuesta = HttpResponse(
            "<!doctype html><html lang=es><meta charset=utf-8><title>Enlace vencido</title>"
            "<body style='font-family:sans-serif;max-width:32rem;margin:4rem auto;padding:0 1rem'>"
            "<h1>Este enlace ya no sirve</h1><p>Los enlaces al visor se usan una sola vez y vencen al minuto. "
            "Volvé a la historia clínica y abrí las imágenes de nuevo.</p>", status=403)
    else:
        acceso, cookie = resultado
        uid = acceso.referencia.study_uid
        respuesta = HttpResponseRedirect(f"/viewer?StudyInstanceUIDs={uid}")
        respuesta.set_cookie(
            servicios.nombre_cookie(uid), cookie, max_age=settings.IMAGENES_SESION_MINUTOS * 60, path="/dicom-web/",
            httponly=True, samesite="Strict", secure=settings.IMAGENES_VISOR_URL.startswith("https://"),
        )
    respuesta["Cache-Control"] = "no-store"
    respuesta["Referrer-Policy"] = "no-referrer"
    return respuesta


@require_GET
def autorizar(request):
    permitido = servicios.autorizar(request.headers.get("X-Estudio-Uid", ""), request.COOKIES)
    return HttpResponse(status=204 if permitido else 403)
