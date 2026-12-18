"""Endpoints de la pantalla P6 «Parámetros de auditoría» (#385).

Lectura: cualquier miembro del financiador (las bandejas usan motivos y plazos).
Escritura: administrador del financiador.
"""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from . import auditoria_parametros as servicio, models as m
from .permisos import rol_financiador


def _drf(exc):
    if hasattr(exc, "message_dict"):
        return ValidationError(exc.message_dict)
    return ValidationError(exc.messages)


class ContratoCapitadoSerializer(serializers.ModelSerializer):
    institucion_nombre = serializers.CharField(source="institucion.nombre", read_only=True)
    prestaciones = serializers.SerializerMethodField()
    vigente = serializers.SerializerMethodField()

    class Meta:
        model = m.ContratoCapitado
        fields = ["id", "institucion", "institucion_nombre", "zona", "prestaciones", "vigente_desde", "vigente_hasta", "activo", "vigente", "observaciones", "creado"]

    def get_prestaciones(self, obj) -> list:
        return [{"id": p.pk, "codigo": p.codigo, "nombre": p.nombre} for p in sorted(obj.prestaciones.all(), key=lambda p: p.codigo)]

    def get_vigente(self, obj) -> bool:
        return obj.vigente_en(self.context["hoy"])


class ContratoEntradaSerializer(serializers.Serializer):
    institucion = serializers.IntegerField(min_value=1)
    zona = serializers.CharField(max_length=80)
    prestaciones = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=500)
    vigente_desde = serializers.DateField()
    vigente_hasta = serializers.DateField(required=False, allow_null=True)
    activo = serializers.BooleanField(required=False)
    observaciones = serializers.CharField(max_length=255, required=False, allow_blank=True)


class ImportacionNomencladorSerializer(serializers.ModelSerializer):
    usuario_nombre = serializers.CharField(source="creado_por.nombre_completo", read_only=True)

    class Meta:
        model = m.ImportacionNomenclador
        fields = ["id", "nombre", "version", "creado", "usuario_nombre", "nuevas", "equivalencias", "existentes"]


def _opciones(pares):
    return [{"valor": valor, "etiqueta": etiqueta} for valor, etiqueta in pares]


class ParametrosAuditoriaMixin:
    def _parametros_respuesta(self, request, org, actual):
        return {
            "vigencia_indicacion_dias": actual.vigencia_indicacion_dias,
            "vigencia_autorizacion_dias": actual.vigencia_autorizacion_dias,
            "plazo_posteriori_dias_habiles": actual.plazo_posteriori_dias_habiles,
            "plazo_respuesta_areas": {**m.plazos_area_iniciales(), **actual.plazo_respuesta_areas},
            "motivos": {**m.motivos_auditoria_iniciales(), **actual.motivos},
            "zonas": actual.zonas,
            "areas": _opciones(m.AREAS_AUDITORIA),
            "areas_dictamen": _opciones(m.AREAS_DICTAMEN),
            "tipos_motivo": _opciones(m.TIPOS_MOTIVO),
            "puede_editar": rol_financiador(request.user, org.pk) == "admin",
        }

    @extend_schema(methods=["GET", "PUT"], request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get", "put"], url_path="auditoria/parametros")
    def parametros_auditoria(self, request, pk=None):
        org = self.organizacion()
        if request.method == "GET":
            return Response(self._parametros_respuesta(request, org, servicio.parametros(org)))
        if not isinstance(request.data, dict):
            raise ValidationError("Enviá los parámetros como objeto.")
        try:
            actual = servicio.guardar_parametros(org, request.user, dict(request.data))
        except DjangoValidationError as exc:
            raise _drf(exc)
        return Response(self._parametros_respuesta(request, org, actual))

    @extend_schema(methods=["GET", "PUT"], request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get", "put"], url_path="auditoria/prestadores")
    def prestadores_auditoria(self, request, pk=None):
        org = self.organizacion()
        if request.method == "GET":
            zonas = dict(m.ZonaPrestador.objects.filter(financiador=org).values_list("institucion_id", "zona"))
            return Response([{"institucion": i.pk, "nombre": i.nombre, "zona": zonas.get(i.pk, "")} for i in servicio.prestadores(org)])
        entrada = serializers.Serializer()
        entrada.fields.update(institucion=serializers.IntegerField(min_value=1), zona=serializers.CharField(max_length=80, allow_blank=True))
        datos = entrada.run_validation(request.data)
        try:
            institucion, zona = servicio.asignar_zona(org, request.user, datos["institucion"], datos["zona"])
        except DjangoValidationError as exc:
            raise _drf(exc)
        return Response({"institucion": institucion.pk, "nombre": institucion.nombre, "zona": zona})

    def _contratos(self, org):
        return m.ContratoCapitado.objects.filter(financiador=org).select_related("institucion").prefetch_related("prestaciones")

    def _contexto(self):
        from django.utils import timezone
        return {"hoy": timezone.localdate()}

    @extend_schema(methods=["GET", "POST"], request=ContratoEntradaSerializer, responses=ContratoCapitadoSerializer(many=True))
    @action(detail=True, methods=["get", "post"], url_path="auditoria/contratos-capitados")
    def contratos_capitados(self, request, pk=None):
        org = self.organizacion()
        if request.method == "GET":
            return Response(ContratoCapitadoSerializer(self._contratos(org), many=True, context=self._contexto()).data)
        entrada = ContratoEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            contrato = servicio.guardar_contrato(org, request.user, entrada.validated_data)
        except DjangoValidationError as exc:
            raise _drf(exc)
        return Response(ContratoCapitadoSerializer(self._contratos(org).get(pk=contrato.pk), context=self._contexto()).data, status=201)

    @extend_schema(request=ContratoEntradaSerializer, responses=ContratoCapitadoSerializer)
    @action(detail=True, methods=["patch"], url_path=r"auditoria/contratos-capitados/(?P<contrato_id>\d+)")
    def contrato_capitado(self, request, pk=None, contrato_id=None):
        org = self.organizacion(admin=True)
        contrato = get_object_or_404(m.ContratoCapitado, pk=contrato_id, financiador=org)
        entrada = ContratoEntradaSerializer(data=request.data, partial=True)
        entrada.is_valid(raise_exception=True)
        try:
            servicio.guardar_contrato(org, request.user, entrada.validated_data, contrato=contrato)
        except DjangoValidationError as exc:
            raise _drf(exc)
        return Response(ContratoCapitadoSerializer(self._contratos(org).get(pk=contrato.pk), context=self._contexto()).data)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"], url_path="auditoria/nomenclador")
    def nomenclador(self, request, pk=None):
        org = self.organizacion()
        historial = m.ImportacionNomenclador.objects.filter(financiador=org).select_related("creado_por")[:50]
        return Response({"importaciones": ImportacionNomencladorSerializer(historial, many=True).data,
                         "total_catalogo": m.PrestacionComun.objects.filter(activo=True).count()})

    def _archivo(self, request):
        archivo = request.FILES.get("archivo")
        if not archivo:
            raise ValidationError({"archivo": "Adjuntá el archivo .xlsx del nomenclador."})
        return archivo

    @extend_schema(request={"multipart/form-data": {"type": "object", "properties": {"archivo": {"type": "string", "format": "binary"}}}}, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path="auditoria/nomenclador/previsualizar")
    def previsualizar_nomenclador(self, request, pk=None):
        org = self.organizacion(admin=True)
        try:
            filas, resumen = servicio.previsualizar_nomenclador(org, request.user, self._archivo(request))
        except DjangoValidationError as exc:
            raise _drf(exc)
        return Response({"filas": filas, "resumen": resumen})

    @extend_schema(request={"multipart/form-data": {"type": "object", "properties": {
        "archivo": {"type": "string", "format": "binary"}, "nombre": {"type": "string"}, "version": {"type": "string"}}}}, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path="auditoria/nomenclador/importar")
    def importar_nomenclador(self, request, pk=None):
        org = self.organizacion(admin=True)
        try:
            importacion, resumen = servicio.importar_nomenclador(org, request.user, self._archivo(request),
                                                                 request.data.get("nombre", ""), request.data.get("version", ""))
        except DjangoValidationError as exc:
            raise _drf(exc)
        return Response({"importacion": ImportacionNomencladorSerializer(importacion).data, "resumen": resumen}, status=201)
