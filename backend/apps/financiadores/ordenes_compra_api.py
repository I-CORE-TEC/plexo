"""Cotización, aprobación y documentos comerciales del financiador."""
from decimal import Decimal
from textwrap import wrap

from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.documentos_pdf import pdf_una_pagina
from . import models as m
from . import ordenes_compra as servicio
from .compras import archivos_compra, validar_pdf
from .permisos import requerir_admin_real, requerir_financiador
from .prescripciones_autorizacion import almacenamiento
from .services import auditar


class ParametrosCompraSerializer(serializers.ModelSerializer):
    minimo_presupuestos = serializers.IntegerField(min_value=0, max_value=5)
    motivos_excepcion = serializers.ListField(child=serializers.CharField(max_length=160), max_length=50)
    vigencia_entrega_dias = serializers.IntegerField(min_value=1, max_value=365, required=False)
    aviso_entrega_email = serializers.BooleanField(required=False)

    class Meta:
        model = m.ParametrosCompras
        fields = ("minimo_presupuestos", "motivos_excepcion", "vigencia_entrega_dias", "aviso_entrega_email")

    def validate_motivos_excepcion(self, valores):
        if len({v.casefold() for v in valores}) != len(valores):
            raise serializers.ValidationError("Los motivos no se pueden repetir.")
        return valores


class CargarPresupuestoSerializer(serializers.Serializer):
    proveedor_id = serializers.IntegerField(min_value=1)
    total = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    plazo_entrega = serializers.IntegerField(min_value=0, max_value=32767)
    modalidad = serializers.ChoiceField(choices=m.Proveedor.Modalidad.choices)
    plazo_pago = serializers.IntegerField(min_value=1, max_value=32767, required=False, allow_null=True)
    documento = serializers.FileField(validators=[validar_pdf])


class PresupuestoCompraSerializer(serializers.ModelSerializer):
    proveedor_nombre = serializers.CharField(source="proveedor.razon_social")
    cargado_por = serializers.CharField(source="cargado_por.nombre_completo")

    class Meta:
        model = m.PresupuestoCompra
        fields = ("id", "proveedor", "proveedor_nombre", "total", "plazo_entrega", "modalidad", "plazo_pago", "directo", "cargado_por", "creado")


class ElegirPresupuestoSerializer(serializers.Serializer):
    presupuesto_id = serializers.IntegerField(min_value=1, required=False)
    proveedor_id = serializers.IntegerField(min_value=1, required=False)
    total = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"), required=False)
    plazo_entrega = serializers.IntegerField(min_value=0, max_value=32767, required=False)
    modalidad = serializers.ChoiceField(choices=m.Proveedor.Modalidad.choices, required=False)
    plazo_pago = serializers.IntegerField(min_value=1, max_value=32767, required=False, allow_null=True)
    motivo_eleccion = serializers.ChoiceField(choices=m.MotivoEleccionCompra.choices, error_messages={
        "required": "Indicá el motivo de elección.", "invalid_choice": "Indicá el motivo de elección."})
    motivo_eleccion_detalle = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    motivo_excepcion = serializers.CharField(max_length=160, required=False, allow_blank=True, default="")
    motivo_otro_precio = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")

    def validate(self, datos):
        if (("presupuesto_id" in datos) == ("proveedor_id" in datos)):
            raise serializers.ValidationError("Elegí un presupuesto cargado o un proveedor, pero no ambos.")
        if "proveedor_id" in datos:
            faltan = [c for c in ("total", "plazo_entrega", "modalidad") if c not in datos]
            if faltan:
                raise serializers.ValidationError({c: "Este campo es requerido." for c in faltan})
        if datos["motivo_eleccion"] == m.MotivoEleccionCompra.OTRO and not datos["motivo_eleccion_detalle"].strip():
            raise serializers.ValidationError({"motivo_eleccion_detalle": "Detallá el motivo de elección."})
        return datos


class DecisionSeleccionSerializer(serializers.Serializer):
    seleccion_id = serializers.IntegerField(min_value=1)
    aprobar = serializers.BooleanField()
    motivo = serializers.CharField(max_length=500)


class RetirarSeleccionSerializer(serializers.Serializer):
    seleccion_id = serializers.IntegerField(min_value=1)
    motivo = serializers.CharField(max_length=500)


class EmitirOrdenSerializer(serializers.Serializer):
    seleccion_id = serializers.IntegerField(min_value=1)
    modalidad = serializers.ChoiceField(choices=m.Proveedor.Modalidad.choices)
    plazo_pago = serializers.IntegerField(min_value=1, max_value=32767, required=False, allow_null=True)
    punto_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    entrega = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class AnularOrdenSerializer(serializers.Serializer):
    orden_id = serializers.IntegerField(min_value=1)
    motivo = serializers.CharField(max_length=500)


class SeleccionCompraSerializer(serializers.ModelSerializer):
    presupuesto = PresupuestoCompraSerializer()
    decidida_por = serializers.CharField(source="decidida_por.nombre_completo", allow_null=True)

    class Meta:
        model = m.SeleccionCompra
        fields = ("id", "presupuesto", "estado", "motivo_excepcion", "motivo_otro_precio", "motivo_eleccion",
                  "motivo_eleccion_detalle", "requiere_por_monto", "requiere_por_precio", "requiere_por_auditoria", "decidida_por", "motivo_decision", "decidido_en", "preparacion")


class OrdenCompraSerializer(serializers.ModelSerializer):
    class Meta:
        model = m.OrdenCompra
        fields = ("id", "numero", "fecha", "proveedor", "total", "modalidad", "plazo_pago", "entrega",
                  "datos_emitidos", "anulada_en", "motivo_anulacion")


def datos_cotizacion(org, caso, usuario):
    config = servicio.parametros(org)
    perfil = servicio.perfil_compras(usuario, org)
    elegibles = servicio.proveedores_elegibles(org, caso)
    presupuestos = list(caso.presupuestos.select_related("proveedor", "cargado_por"))
    menor = min((p.total for p in presupuestos if p.proveedor_id in elegibles), default=None)
    seleccion = caso.selecciones.select_related("presupuesto__proveedor", "presupuesto__cargado_por", "decidida_por").first()
    abierto = seleccion and seleccion.estado in (m.SeleccionCompra.Estado.PENDIENTE, m.SeleccionCompra.Estado.HABILITADA)
    por_cotizar = caso.estado == m.CasoCompra.Estado.POR_COTIZAR
    jefe = perfil == m.PerfilCompras.JEFE
    puede_cargar = por_cotizar and not abierto and perfil in (m.PerfilCompras.OPERADOR, m.PerfilCompras.JEFE)
    proveedor_actual = elegibles.get(seleccion.presupuesto.proveedor_id) if abierto else None
    puede_preparar = bool(proveedor_actual and perfil in (m.PerfilCompras.OPERADOR, m.PerfilCompras.JEFE)
                         and seleccion.preparada_por_id in (None, usuario.pk) and seleccion.decidida_por_id != usuario.pk)
    return {
        "parametros": ParametrosCompraSerializer(config).data,
        "proveedores": [
            {"id": p.pk, "razon_social": p.razon_social, "modalidad": p.modalidad, "plazo_pago": p.plazo_dias}
            for p in elegibles.values()
        ] if puede_cargar else [],
        "presupuestos": [
            {**PresupuestoCompraSerializer(p).data, "elegible": p.proveedor_id in elegibles,
             "menor_precio": p.proveedor_id in elegibles and p.total == menor} for p in presupuestos
        ],
        "seleccion": SeleccionCompraSerializer(seleccion).data if seleccion else None,
        "ordenes": OrdenCompraSerializer(caso.ordenes.all(), many=True).data,
        "puntos": list(proveedor_actual.puntos_retiro.filter(activo=True).values("id", "nombre", "direccion"))
            if proveedor_actual and (jefe or puede_preparar) else [],
        "sin_presupuestos": not any(p.proveedor_id in elegibles and not p.directo for p in presupuestos),
        "puede_cargar": bool(puede_cargar),
        "puede_preparar": puede_preparar,
        "puede_elegir": bool(jefe and por_cotizar and not abierto),
        "puede_retirar": bool(jefe and abierto),
        "puede_decidir": bool(perfil == m.PerfilCompras.GERENCIA and abierto
                              and seleccion.estado == m.SeleccionCompra.Estado.PENDIENTE and servicio.puede_decidir(usuario, seleccion)),
        "puede_emitir": bool(jefe and por_cotizar and proveedor_actual and seleccion.estado == m.SeleccionCompra.Estado.HABILITADA),
        "puede_anular_orden": jefe and caso.estado == m.CasoCompra.Estado.ORDEN_EMITIDA,
    }


def documento_orden(orden, aviso=False):
    item = orden.datos_emitidos
    titulo = "Aviso de anulación" if aviso else "Orden de compra"
    lineas = [
        f"{titulo} {orden.numero}", item["financiador"],
        f"Fecha de emisión: {orden.fecha:%d/%m/%Y}", f"Proveedor: {item['proveedor']} · CUIT {item['cuit']}",
        f"Correo del proveedor: {item['correo']}",
    ]
    if aviso:
        lineas.extend([
            f"Anulada el {orden.anulada_en:%d/%m/%Y}.",
            f"Motivo: {orden.motivo_anulacion}",
            "Por favor, no prepare ni entregue productos contra esta orden.",
        ])
    else:
        lineas.extend([
            f"Afiliado: {item['afiliado']} · {item['afiliado_numero']}",
            f"Producto: {item['producto']}",
            f"Cantidad: {item['cantidad']} · Precio unitario ARS {item['precio_unitario']} · Total ARS {orden.total}",
            f"Modalidad: {orden.get_modalidad_display()}" + (f" · {orden.plazo_pago} días" if orden.plazo_pago else ""),
            f"Lugar de entrega: {orden.entrega}", f"Caso CC-{orden.caso_id:04d} · Autorización {item['autorizacion']}",
            f"Recupero: {'Sí' if item['recupero'] else 'No'}",
            f"Firma de emisión: {item['emitida_por']} · Jefatura de Compras",
        ])
        if orden.anulada_en:
            lineas.insert(1, "ORDEN ANULADA")
    texto = [
        (15 if i == 0 else 10, parte.encode("cp1252", errors="replace").decode("cp1252"))
        for i, linea in enumerate(lineas) for parte in wrap(linea, width=88)
    ]
    nombre = f"aviso-anulacion-{orden.numero}.pdf" if aviso else f"{orden.numero}.pdf"
    respuesta = HttpResponse(pdf_una_pagina(texto), content_type="application/pdf")
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre}"'
    return respuesta


class OrdenesCompraMixin:
    @extend_schema(methods=["GET"], responses=ParametrosCompraSerializer)
    @extend_schema(methods=["PUT"], request=ParametrosCompraSerializer, responses=ParametrosCompraSerializer)
    @action(detail=True, methods=["get", "put"], url_path="compras/parametros")
    def parametros_compras(self, request, pk=None):
        org = self.get_object()
        if request.method == "GET":
            requerir_financiador(request.user, org.pk, admin=True)
            return Response(ParametrosCompraSerializer(servicio.parametros(org)).data)
        entrada = ParametrosCompraSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        with transaction.atomic():
            m.Financiador.objects.select_for_update().get(pk=org.pk)
            requerir_admin_real(request.user, org.pk)
            configuracion, _ = m.ParametrosCompras.objects.update_or_create(financiador=org, defaults=entrada.validated_data)
            auditar(request.user, "configurar_compras", configuracion.pk, financiador=org)
        return Response(ParametrosCompraSerializer(configuracion).data)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"], url_path=r"compras/(?P<compra_id>\d+)/cotizacion")
    def cotizacion_compra(self, request, pk=None, compra_id=None):
        from .compras_api import casos_financiador
        org = self.get_object()
        requerir_financiador(request.user, org.pk)
        caso = get_object_or_404(casos_financiador(org), pk=compra_id)
        return Response(datos_cotizacion(org, caso, request.user))

    @extend_schema(request={"multipart/form-data": CargarPresupuestoSerializer}, responses={201: PresupuestoCompraSerializer})
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/presupuestos")
    def cargar_presupuesto_compra(self, request, pk=None, compra_id=None):
        from .compras_api import casos_financiador
        org = self.get_object()
        entrada = CargarPresupuestoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        datos = dict(entrada.validated_data)
        documento = datos.pop("documento")
        with archivos_compra({"documento_ruta": documento}) as carga:
            obj = servicio.bloquear_operacion(org, casos_financiador(org), compra_id,
                lambda caso: servicio.cargar_presupuesto(org, caso, request.user, datos, carga))
        return Response(PresupuestoCompraSerializer(obj).data, status=201)

    def mutar_cotizacion(self, entrada, operacion, salida, compra_id):
        from .compras_api import casos_financiador
        org = self.get_object()
        requerir_financiador(self.request.user, org.pk)
        serializer = entrada(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        obj = servicio.bloquear_operacion(org, casos_financiador(org), compra_id,
            lambda caso: operacion(org, caso, self.request.user, **serializer.validated_data))
        return Response(salida(obj).data)

    @extend_schema(request=ElegirPresupuestoSerializer, responses=SeleccionCompraSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/elegir-presupuesto")
    def elegir_presupuesto_compra(self, request, pk=None, compra_id=None):
        return self.mutar_cotizacion(ElegirPresupuestoSerializer, servicio.elegir_presupuesto, SeleccionCompraSerializer, compra_id)

    @extend_schema(request=DecisionSeleccionSerializer, responses=SeleccionCompraSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/decision-gerencia")
    def decision_compra(self, request, pk=None, compra_id=None):
        return self.mutar_cotizacion(DecisionSeleccionSerializer, servicio.decidir_seleccion, SeleccionCompraSerializer, compra_id)

    @extend_schema(request=RetirarSeleccionSerializer, responses=SeleccionCompraSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/retirar-seleccion")
    def retirar_seleccion_compra(self, request, pk=None, compra_id=None):
        return self.mutar_cotizacion(RetirarSeleccionSerializer, servicio.retirar_seleccion, SeleccionCompraSerializer, compra_id)

    @extend_schema(request=EmitirOrdenSerializer, responses=SeleccionCompraSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/preparar-orden")
    def preparar_orden_compra(self, request, pk=None, compra_id=None):
        return self.mutar_cotizacion(EmitirOrdenSerializer, servicio.preparar_orden, SeleccionCompraSerializer, compra_id)

    @extend_schema(request=EmitirOrdenSerializer, responses=OrdenCompraSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/emitir-orden")
    def emitir_orden_compra(self, request, pk=None, compra_id=None):
        return self.mutar_cotizacion(EmitirOrdenSerializer, servicio.emitir_orden, OrdenCompraSerializer, compra_id)

    @extend_schema(request=AnularOrdenSerializer, responses=OrdenCompraSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/anular-orden")
    def anular_orden_compra(self, request, pk=None, compra_id=None):
        return self.mutar_cotizacion(AnularOrdenSerializer, servicio.anular_orden, OrdenCompraSerializer, compra_id)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path=r"compras/(?P<compra_id>\d+)/presupuestos/(?P<presupuesto_id>\d+)/pdf")
    def pdf_presupuesto_compra(self, request, pk=None, compra_id=None, presupuesto_id=None):
        org = self.get_object()
        requerir_financiador(request.user, org.pk)
        obj = get_object_or_404(m.PresupuestoCompra, pk=presupuesto_id, caso_id=compra_id,
                                caso__pedido__solicitud__financiador=org)
        if obj.directo or not obj.documento_ruta:
            raise Http404()
        try:
            archivo = almacenamiento().open(obj.documento_ruta, "rb")
        except FileNotFoundError as exc:
            raise Http404() from exc
        return FileResponse(archivo, as_attachment=True, filename=f"presupuesto-{obj.pk}.pdf", content_type="application/pdf")

    def pdf_orden(self, request, compra_id, orden_id, *, aviso=False):
        org = self.get_object()
        requerir_financiador(request.user, org.pk)
        orden = get_object_or_404(m.OrdenCompra, pk=orden_id, caso_id=compra_id, financiador=org)
        if aviso and not orden.anulada_en:
            raise Http404()
        return documento_orden(orden, aviso=aviso)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path=r"compras/(?P<compra_id>\d+)/ordenes/(?P<orden_id>\d+)/pdf")
    def pdf_orden_compra(self, request, pk=None, compra_id=None, orden_id=None):
        return self.pdf_orden(request, compra_id, orden_id)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path=r"compras/(?P<compra_id>\d+)/ordenes/(?P<orden_id>\d+)/aviso-anulacion")
    def pdf_aviso_anulacion(self, request, pk=None, compra_id=None, orden_id=None):
        return self.pdf_orden(request, compra_id, orden_id, aviso=True)
