"""Bandeja paginada y ficha de Compras en el ámbito del financiador."""
from django.db import transaction
from django.db.models import Case, Exists, IntegerField, OuterRef, Q, Value, When
from django.utils import timezone
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from . import models as m
from .compras import dias_amparo, registrar_evento
from . import entrega_compra
from .permisos import puede_consultar_prescripciones, requerir_financiador
from .proveedores import puede_tesoreria
from . import ordenes_compra as servicio
from .ordenes_compra import perfil_compras, requerir_perfil


class CasoCompraSerializer(serializers.ModelSerializer):
    afiliado = serializers.CharField(source="pedido.solicitud.afiliado.nombre")
    numero_afiliado = serializers.CharField(source="pedido.solicitud.afiliado.numero")
    autorizacion = serializers.IntegerField(source="pedido.solicitud_id")
    tipo_producto = serializers.CharField(source="pedido.tipo_producto")
    producto = serializers.SerializerMethodField()
    con_recupero = serializers.BooleanField(source="pedido.tiene_recupero")
    urgente = serializers.BooleanField(source="pedido.urgente")
    amparo_limite = serializers.DateField(source="pedido.amparo_limite")
    dias_amparo = serializers.SerializerMethodField()
    aviso_cobertura = serializers.SerializerMethodField()
    aviso_manual_pendiente = serializers.BooleanField(default=False)

    class Meta:
        model = m.CasoCompra
        fields = (
            "id", "afiliado", "numero_afiliado", "autorizacion", "tipo_producto", "producto",
            "con_recupero", "urgente", "amparo_limite", "dias_amparo", "periodo", "cantidad",
            "fecha_retiro", "estado", "aviso_cobertura", "aviso_manual_pendiente", "creado",
        )

    def get_producto(self, obj) -> str:
        pedido = obj.pedido
        return f"{pedido.droga} · {pedido.nombre_comercial}" if pedido.droga else pedido.descripcion_tecnica

    def get_dias_amparo(self, obj) -> int | None:
        return dias_amparo(obj.pedido)

    def get_aviso_cobertura(self, obj) -> bool:
        fin = obj.pedido.solicitud.afiliado.fin_prestacional
        return bool(fin and fin < obj.fecha_retiro)


class EventoCompraSerializer(serializers.ModelSerializer):
    usuario = serializers.CharField(source="usuario.nombre")

    class Meta:
        model = m.EventoCasoCompra
        fields = ("id", "usuario", "creado", "anterior", "nuevo", "motivo", "accion")


class FichaCompraSerializer(CasoCompraSerializer):
    resolucion_recupero = serializers.CharField(source="pedido.resolucion_recupero")
    matricula_numero = serializers.CharField(source="pedido.matricula_numero")
    matricula_tipo = serializers.CharField(source="pedido.matricula_tipo")
    matricula_provincia = serializers.CharField(source="pedido.matricula_provincia")
    tiene_oficio = serializers.BooleanField(source="pedido.oficio_ruta")
    motivo_anulacion = serializers.CharField()
    historial = EventoCompraSerializer(many=True)

    class Meta(CasoCompraSerializer.Meta):
        fields = CasoCompraSerializer.Meta.fields + (
            "resolucion_recupero", "matricula_numero", "matricula_tipo", "matricula_provincia",
            "tiene_oficio", "motivo_anulacion", "requiere_gerencia", "historial",
        )


class MarcaGerenciaSerializer(serializers.Serializer):
    requiere_gerencia = serializers.BooleanField()
    motivo = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class AnularCasoCompraSerializer(serializers.Serializer):
    motivo = serializers.ChoiceField(choices=m.CasoCompra.MotivoAnulacion.choices)


class FiltrosCompraSerializer(serializers.Serializer):
    search = serializers.CharField(max_length=160, required=False, allow_blank=True)
    estado = serializers.ChoiceField(choices=m.CasoCompra.Estado.choices, required=False)
    tipo = serializers.ChoiceField(choices=m.TipoProductoCompra.choices, required=False)
    recupero = serializers.BooleanField(required=False)


def casos_financiador(org):
    return m.CasoCompra.objects.filter(pedido__solicitud__financiador=org).select_related(
        "pedido", "pedido__solicitud", "pedido__solicitud__afiliado",
    )


class ComprasMixin:
    @extend_schema(parameters=[FiltrosCompraSerializer], responses=CasoCompraSerializer(many=True))
    @action(detail=True, methods=["get"], url_path="compras")
    def compras(self, request, pk=None):
        org = self.get_object()
        requerir_financiador(request.user, org.pk)
        entrada = FiltrosCompraSerializer(data=request.query_params.dict())
        entrada.is_valid(raise_exception=True)
        filtros = entrada.validated_data
        qs = casos_financiador(org)
        if "estado" in filtros:
            qs = qs.filter(estado=filtros["estado"])
        if "tipo" in filtros:
            qs = qs.filter(pedido__tipo_producto=filtros["tipo"])
        if "recupero" in filtros:
            qs = qs.filter(pedido__tiene_recupero=filtros["recupero"])
        if texto := filtros.get("search"):
            condicion = Q(pedido__solicitud__afiliado__nombre__icontains=texto) | Q(pedido__solicitud__afiliado__numero__icontains=texto) | Q(ordenes__numero__icontains=texto)
            numero = texto.upper().removeprefix("CC-")
            if numero.isascii() and numero.isdecimal() and len(numero) <= 18:
                condicion |= Q(pk=int(numero)) | Q(pedido__solicitud__caso_id=int(numero))
            qs = qs.filter(condicion).distinct()
        pendientes = m.TareaAvisoEntregaCompra.objects.filter(
            entrega__orden__caso_id=OuterRef("pk"), entrega__cerrada_en__isnull=True,
            entrega__orden__anulada_en__isnull=True, entrega__vence__gte=timezone.localdate(),
            entrega__orden__caso__estado=m.CasoCompra.Estado.PARA_RETIRAR, avisado_en__isnull=True,
        )
        qs = qs.annotate(aviso_manual_pendiente=Exists(pendientes), prioridad=Case(
            When(pedido__amparo_limite__isnull=False, then=Value(0)),
            When(pedido__urgente=True, then=Value(1)),
            default=Value(2), output_field=IntegerField(),
        )).order_by("prioridad", "creado", "pk")
        pagina = self.paginate_queryset(qs)
        respuesta = self.get_paginated_response(CasoCompraSerializer(pagina, many=True).data)
        respuesta.data["puede_exportar_pagos"] = puede_tesoreria(request.user, org.pk)
        return respuesta

    @extend_schema(responses=FichaCompraSerializer)
    @action(detail=True, methods=["get"], url_path=r"compras/(?P<compra_id>\d+)")
    def ficha_compra(self, request, pk=None, compra_id=None):
        org = self.get_object()
        rol = requerir_financiador(request.user, org.pk)
        qs = casos_financiador(org).prefetch_related("historial__usuario")
        caso = get_object_or_404(qs, pk=compra_id)
        activa = entrega_compra.entrega_vigente(entrega_compra.orden_vigente(caso))
        puede_cancelar_entrega = activa and entrega_compra.vencida(activa) and caso.estado in (
            m.CasoCompra.Estado.ESPERANDO_PAGO, m.CasoCompra.Estado.PARA_RETIRAR,
        )
        return Response({
            **FichaCompraSerializer(caso).data,
            "puede_anular": perfil_compras(request.user, org) == m.PerfilCompras.JEFE
                and bool(puede_cancelar_entrega or (
                    caso.estado == m.CasoCompra.Estado.POR_COTIZAR
                    and not caso.selecciones.filter(estado__in=["pendiente", "habilitada"]).exists()
                )),
            "puede_descargar_oficio": rol in ("admin", "operador"),
            "puede_marcar_gerencia": puede_consultar_prescripciones(request.user, org.pk)
                and caso.estado == m.CasoCompra.Estado.POR_COTIZAR
                and not servicio.seleccion_abierta(caso),
        })

    @extend_schema(request=MarcaGerenciaSerializer, responses=FichaCompraSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/marca-gerencia")
    def marca_gerencia_compra(self, request, pk=None, compra_id=None):
        org = self.get_object()
        requerir_financiador(request.user, org.pk, escritura=True)
        entrada = MarcaGerenciaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        caso = servicio.bloquear_operacion(org, casos_financiador(org), compra_id,
            lambda caso: servicio.marcar_gerencia(org, caso, request.user, **entrada.validated_data))
        return Response(FichaCompraSerializer(caso).data)

    @extend_schema(request=AnularCasoCompraSerializer, responses=FichaCompraSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/anular")
    @transaction.atomic
    def anular_compra(self, request, pk=None, compra_id=None):
        org = self.get_object()
        m.Financiador.objects.select_for_update().get(pk=org.pk)
        requerir_perfil(request.user, org, m.PerfilCompras.JEFE)
        entrada = AnularCasoCompraSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        motivo = entrada.validated_data["motivo"]
        caso = get_object_or_404(casos_financiador(org).select_for_update(of=("self",)), pk=compra_id)
        if caso.estado == m.CasoCompra.Estado.ANULADO and caso.motivo_anulacion == motivo:
            return Response(FichaCompraSerializer(caso).data)
        anterior = caso.estado
        en_cotizacion = anterior == m.CasoCompra.Estado.POR_COTIZAR and not caso.selecciones.filter(
            estado__in=["pendiente", "habilitada"],
        ).exists()
        if not en_cotizacion and not entrega_compra.cerrar_entrega_vencida(caso, request.user, m.CasoCompra.MotivoAnulacion(motivo).label):
            raise ValidationError("Solo se puede anular un caso por cotizar sin selección o con una autorización vencida sin retiro.")
        caso.estado = m.CasoCompra.Estado.ANULADO
        caso.motivo_anulacion = motivo
        caso.save(update_fields=["estado", "motivo_anulacion"])
        registrar_evento(caso, request.user, anterior, motivo)
        return Response(FichaCompraSerializer(caso).data)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path=r"compras/(?P<compra_id>\d+)/oficio")
    def oficio_compra(self, request, pk=None, compra_id=None):
        from .prescripciones_autorizacion import almacenamiento
        from .services import auditar

        org = self.get_object()
        requerir_financiador(request.user, org.pk, escritura=True)
        caso = get_object_or_404(casos_financiador(org), pk=compra_id)
        if not caso.pedido.oficio_ruta:
            raise Http404()
        try:
            archivo = almacenamiento().open(caso.pedido.oficio_ruta, "rb")
        except FileNotFoundError as exc:
            raise Http404() from exc
        try:
            auditar(request.user, "descargar_oficio_compra", caso.pk, financiador=org)
            return FileResponse(archivo, as_attachment=True, filename=f"oficio-compra-{caso.pk}.pdf", content_type="application/pdf")
        except Exception:
            archivo.close()
            raise
