"""Ingreso de SURGE desde una cuenta con identidad validada en /mi."""

import re

from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.portal.autenticacion import IdentidadValidada
from apps.portal.limites import limites
from apps.portal.red import patron_documento
from apps.portal.views import _ConCuenta
from apps.portal.views_datos import afiliaciones_de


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
        return Response({"financiador": afiliacion.financiador.nombre})
