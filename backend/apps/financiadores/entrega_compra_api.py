"""API de autorización de entrega y confirmaciones de retiro."""
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from . import entrega_compra as servicio, models as m
from .ordenes_compra import bloquear_operacion, perfil_compras
from .permisos import requerir_financiador
from .proveedores import puede_tesoreria


class EmitirEntregaSerializer(serializers.Serializer):
    orden_id = serializers.IntegerField(min_value=1)
    anterior_id = serializers.IntegerField(min_value=1, required=False)


class PagoAnticipadoSerializer(serializers.Serializer):
    orden_id = serializers.IntegerField(min_value=1)
    fecha = serializers.DateField()


class AvisoEntregaSerializer(serializers.Serializer):
    entrega_id = serializers.IntegerField(min_value=1)
    medio = serializers.ChoiceField(choices=m.TareaAvisoEntregaCompra.Medio.choices)


class TareaAvisoSerializer(serializers.ModelSerializer):
    avisado_por = serializers.CharField(source="avisado_por.nombre_completo", allow_null=True)

    class Meta:
        model = m.TareaAvisoEntregaCompra
        fields = ("creada", "avisado_en", "avisado_por", "medio")


class EntregaSerializer(serializers.ModelSerializer):
    vencida = serializers.SerializerMethodField()
    estado_correo_proveedor = serializers.CharField(source="correo_proveedor.estado", allow_null=True)
    estado_correo_afiliado = serializers.CharField(source="correo_afiliado.estado", allow_null=True)
    tarea_aviso = TareaAvisoSerializer(allow_null=True)
    orden_numero = serializers.CharField(source="orden.numero")
    producto = serializers.CharField(source="datos_emitidos.producto")
    lugar = serializers.CharField(source="datos_emitidos.lugar")

    class Meta:
        model = m.AutorizacionEntregaCompra
        fields = (
            "id", "orden_numero", "numero", "fecha", "vence", "retiro_desde", "vencida", "aviso_publicado_en",
            "cerrada_en", "estado_correo_proveedor", "estado_correo_afiliado", "tarea_aviso", "producto", "lugar",
        )

    def get_vencida(self, obj) -> bool:
        return servicio.vencida(obj)


class EntregaCompraMixin:
    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"], url_path=r"compras/(?P<compra_id>\d+)/entrega")
    def ficha_entrega_compra(self, request, pk=None, compra_id=None):
        from .compras_api import casos_financiador
        org = self.get_object()
        rol = requerir_financiador(request.user, org.pk)
        caso = get_object_or_404(casos_financiador(org), pk=compra_id)
        orden = servicio.orden_vigente(caso)
        entrega = servicio.entrega_vigente(orden)
        perfil = perfil_compras(request.user, org)
        jefe = perfil == m.PerfilCompras.JEFE
        espera = caso.estado == m.CasoCompra.Estado.ESPERANDO_PAGO
        para_retirar = caso.estado == m.CasoCompra.Estado.PARA_RETIRAR
        tarea = getattr(entrega, "tarea_aviso", None)
        ordenes = caso.ordenes.values_list("pk", flat=True)
        historial = m.AutorizacionEntregaCompra.objects.filter(orden_id__in=ordenes, cerrada_en__isnull=False).select_related(
            "orden", "correo_proveedor", "correo_afiliado", "tarea_aviso__avisado_por",
        )
        return Response({
            "orden_id": orden.pk if orden else None,
            "pago_anticipado": bool(orden and orden.modalidad == m.Proveedor.Modalidad.ANTICIPADO),
            "fecha_pago": orden.pago_anticipado_fecha if orden else None,
            "entrega": EntregaSerializer(entrega).data if entrega else None,
            "historial": EntregaSerializer(historial, many=True).data,
            "puede_emitir": bool(jefe and orden and not entrega and caso.estado == m.CasoCompra.Estado.ORDEN_EMITIDA),
            "puede_renovar": bool(jefe and entrega and (espera or para_retirar) and servicio.vencida(entrega)),
            "puede_informar_pago": bool(espera and orden and not orden.pago_anticipado_fecha and puede_tesoreria(request.user, org.pk)),
            "puede_avisar": bool(
                tarea and not tarea.avisado_en and para_retirar and not servicio.vencida(entrega)
                and perfil in (m.PerfilCompras.OPERADOR, m.PerfilCompras.JEFE)
            ),
            "puede_descargar": rol in ("operador", "admin"),
        })

    def mutar_entrega(self, entrada, operacion, compra_id):
        from .compras_api import casos_financiador
        org = self.get_object()
        requerir_financiador(self.request.user, org.pk, escritura=True)
        serializer = entrada(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        entrega = bloquear_operacion(org, casos_financiador(org), compra_id,
            lambda caso: operacion(org, caso, self.request.user, **serializer.validated_data))
        return Response(EntregaSerializer(entrega).data)

    @extend_schema(request=EmitirEntregaSerializer, responses=EntregaSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/emitir-entrega")
    def emitir_entrega_compra(self, request, pk=None, compra_id=None):
        return self.mutar_entrega(EmitirEntregaSerializer, servicio.emitir_entrega, compra_id)

    @extend_schema(request=PagoAnticipadoSerializer, responses=EntregaSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/pago-anticipado")
    def pago_anticipado_compra(self, request, pk=None, compra_id=None):
        return self.mutar_entrega(PagoAnticipadoSerializer, servicio.informar_pago, compra_id)

    @extend_schema(request=AvisoEntregaSerializer, responses=EntregaSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/aviso-entrega")
    def aviso_entrega_compra(self, request, pk=None, compra_id=None):
        return self.mutar_entrega(AvisoEntregaSerializer, servicio.registrar_aviso_manual, compra_id)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path=r"compras/(?P<compra_id>\d+)/entregas/(?P<entrega_id>\d+)/pdf")
    def pdf_entrega_compra(self, request, pk=None, compra_id=None, entrega_id=None):
        from .services import auditar
        org = self.get_object()
        rol = requerir_financiador(request.user, org.pk)
        if rol == "auditor":
            raise PermissionDenied("La descarga de la autorización corresponde a Compras y Tesorería.")
        entrega = get_object_or_404(m.AutorizacionEntregaCompra.objects.select_related("orden"),
                                     financiador=org, pk=entrega_id, orden__caso_id=compra_id)
        auditar(request.user, "descargar_autorizacion_entrega", entrega.pk, financiador=org)
        respuesta = HttpResponse(servicio.documento_entrega(entrega), content_type="application/pdf")
        respuesta["Content-Disposition"] = f'attachment; filename="{entrega.numero}.pdf"'
        return respuesta
