"""Donaciones: registro y consulta aparte del gasto (valor de referencia, #39)."""
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.instituciones.models import Area, Institucion
from .models import ConcesionFinanciera, Donacion
from .permisos import alcance_financiero_q, tiene_concesion_financiera
from .reportes import resumir_donaciones


class DonacionSerializer(serializers.ModelSerializer):
    area_nombre = serializers.CharField(source="area.nombre", read_only=True, default=None)

    class Meta:
        model = Donacion
        fields = [
            "id", "institucion", "area", "area_nombre", "periodo_economico", "valor_referencia", "moneda",
            "donante", "descripcion", "registrado_por", "registrado",
        ]
        read_only_fields = ["id", "moneda", "registrado_por", "registrado"]
        # Desconocido se declara con null: omitirlo sigue siendo un error de carga.
        extra_kwargs = {"valor_referencia": {"required": True, "allow_null": True}}

    def validate(self, attrs):
        if attrs["periodo_economico"].day != 1:
            raise serializers.ValidationError({"periodo_economico": "Indicá el primer día del mes económico."})
        if attrs["valor_referencia"] is None and self.initial_data.get("valor_referencia") is not None:
            # DRF convierte un texto vacío en null: un campo sin completar no declara nada.
            raise serializers.ValidationError({"valor_referencia": "Indicá el valor de referencia o declará que no se conoce."})
        if attrs["valor_referencia"] is not None and attrs["valor_referencia"] <= 0:
            raise serializers.ValidationError({"valor_referencia": "El valor de referencia debe ser mayor que cero."})
        if not attrs["donante"].strip():
            raise serializers.ValidationError({"donante": "Indicá quién donó."})
        area = attrs.get("area")
        if area is not None and area.institucion_id != attrs["institucion"].pk:
            raise serializers.ValidationError({"area": "El área no pertenece a la institución elegida."})
        return attrs


def donaciones_del_contexto(usuario, ctx, periodo=None):
    """Donaciones visibles del período y área del contexto de un reporte."""
    qs = Donacion.objects.filter(
        alcance_financiero_q(usuario, ConcesionFinanciera.Accion.VER_GASTOS, sensible_path=None),
        institucion_id=ctx["institucion"], periodo_economico=periodo or ctx["periodo_economico"],
    ).distinct()
    if ctx.get("area"):
        qs = qs.filter(area_id=ctx["area"])
    elif ctx.get("area_sin_asignar"):
        qs = qs.filter(area_id__isnull=True)
    return qs


class DonacionesReporteMixin:
    @action(detail=False, methods=["get", "post"], url_path="donaciones", serializer_class=DonacionSerializer)
    def donaciones(self, request):
        if request.method == "POST":
            return self._registrar_donacion(request)
        ctx, _ = self.fuentes(request)
        qs = donaciones_del_contexto(request.user, ctx).select_related("area").order_by("id")
        return Response({
            "resultados": DonacionSerializer(qs, many=True).data, "resumen": resumir_donaciones(qs),
            "institucion": ctx["institucion"], "periodo_economico": ctx["periodo_economico"],
        })

    def _registrar_donacion(self, request):
        entrada = DonacionSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        datos = entrada.validated_data
        area = datos.get("area")
        if not tiene_concesion_financiera(request.user, ConcesionFinanciera.Accion.REGISTRAR_GASTOS, datos["institucion"].pk, getattr(area, "pk", None)):
            raise PermissionDenied("No tenés autorización para registrar donaciones en esta institución o área.")
        try:
            donacion = Donacion.objects.create(**datos, registrado_por=request.user)
        except DjangoValidationError as error:
            raise serializers.ValidationError(getattr(error, "message_dict", error.messages)) from error
        return Response(DonacionSerializer(donacion).data, status=201)
