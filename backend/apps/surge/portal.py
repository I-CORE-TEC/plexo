"""Ingreso de SURGE desde una cuenta con identidad validada en /mi."""

import re

from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from apps.portal.autenticacion import IdentidadValidada
from apps.portal.limites import limites
from apps.portal.red import patron_documento
from apps.portal.views import _ConCuenta
from apps.portal.views_datos import afiliaciones_de

from .models import PrestacionSurge, VersionPrestacionSurge, VersionRequisitosSurge


class IngresoSurgeSerializer(serializers.Serializer):
    documento = serializers.RegexField(r"^[0-9. ]+$", max_length=30)
    numero_afiliado = serializers.CharField(max_length=80)

    def validate_documento(self, documento):
        normalizado = documento.replace(".", "").replace(" ", "")
        if not normalizado:
            raise serializers.ValidationError("Ingresá el DNI.")
        return normalizado


def afiliacion_para_surge(cuenta, documento, numero):
    patron = patron_documento(cuenta.documento)
    if patron is not None and re.fullmatch(patron, documento):
        afiliaciones, _ = afiliaciones_de(cuenta)
        coincidencias = [
            afiliacion for afiliacion in afiliaciones
            if afiliacion.financiador.activo and afiliacion.numero.casefold() == numero.casefold()
        ]
        if len(coincidencias) == 1:
            return coincidencias[0]
    raise PermissionDenied(
        "No pudimos validar una afiliación activa con esos datos. Revisá el DNI y el número de afiliado."
    )


@method_decorator(never_cache, name="dispatch")
class IngresoSurgeView(_ConCuenta):
    permission_classes = [IdentidadValidada]
    throttle_classes = limites(ip="portal_surge_ingreso_ip", cuenta="portal_surge_ingreso_cuenta")

    def post(self, request):
        serializer = IngresoSurgeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        afiliacion = afiliacion_para_surge(
            request.user, serializer.validated_data["documento"], serializer.validated_data["numero_afiliado"]
        )
        hoy = timezone.localdate()
        versiones = (
            VersionPrestacionSurge.objects.filter(publicada_en__isnull=False)
            .filter(vigente_desde__lte=hoy)
            .filter(Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gte=hoy))
            .select_related("prestacion").order_by("prestacion__nombre", "prestacion_id", "-numero")
        )
        catalogo = {}
        for version in versiones:
            if version.prestacion_id not in catalogo:
                catalogo[version.prestacion_id] = {
                    "id": version.prestacion_id,
                    "nombre": version.prestacion.nombre,
                    "categoria": version.categoria,
                    "tipo": version.tipo,
                }
        return Response({"financiador": afiliacion.financiador.nombre, "prestaciones": list(catalogo.values())})


@method_decorator(never_cache, name="dispatch")
class FormularioSurgeView(IngresoSurgeView):
    throttle_classes = limites(ip="portal_surge_formulario_ip", cuenta="portal_surge_formulario_cuenta")

    def post(self, request, prestacion_id):
        serializer = IngresoSurgeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        afiliacion = afiliacion_para_surge(
            request.user, serializer.validated_data["documento"], serializer.validated_data["numero_afiliado"]
        )
        prestacion = get_object_or_404(PrestacionSurge, pk=prestacion_id)
        version = prestacion.version_vigente()
        if version is None:
            raise NotFound("La prestación no está disponible.")
        requisitos = VersionRequisitosSurge.version_publicada(version, afiliacion.financiador)
        config = requisitos or version
        return Response({
            "nombre": prestacion.nombre,
            "version": version.numero,
            "campos": [
                {
                    clave: campo[clave]
                    for clave in ("clave", "tipo", "etiqueta", "ayuda", "obligatorio", "opciones",
                                  "minimo", "maximo", "grupo", "visible_si")
                    if clave in campo
                }
                for campo in config.campos if campo["responsable"] == "afiliado"
            ],
            "documentos": [
                {
                    clave: documento[clave]
                    for clave in ("clave", "etiqueta", "formatos", "obligatorio", "limite_mb", "grupo", "visible_si")
                    if clave in documento
                }
                for documento in config.documentos
            ],
        })
