"""Archivos privados y operaciones de factura de proveedor."""
from decimal import Decimal
from tempfile import SpooledTemporaryFile

from django.core.exceptions import PermissionDenied, ValidationError as DjangoValidationError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiTypes, extend_schema
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from . import entrega_compra, factura_compra as servicio, models as m
from .compras import archivos_compra, validar_pdf
from .ordenes_compra import bloquear_operacion, perfil_compras
from .padron import validar_cuit
from .permisos import requerir_financiador
from .prescripciones_autorizacion import almacenamiento
from .proveedores import MIME_XLSX, puede_tesoreria
from .services import auditar


class TrazabilidadSerializer(serializers.Serializer):
    gtin = serializers.RegexField(r"\A(?:[0-9]{8}|[0-9]{12,14})\Z")
    serie = serializers.CharField(max_length=80)

    def validate_gtin(self, valor):
        aporte = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(valor[:-1])))
        if len(valor) not in (8, 12, 13, 14) or (10 - aporte % 10) % 10 != int(valor[-1]):
            raise serializers.ValidationError("GTIN con dígito verificador inválido.")
        return valor


class DocumentoCompraSerializer(serializers.Serializer):
    cuit_proveedor = serializers.CharField(max_length=16)
    producto = serializers.CharField(max_length=500)
    cantidad = serializers.IntegerField(min_value=1, max_value=100000)
    fecha = serializers.DateField()
    trazable = serializers.BooleanField(required=False, allow_null=True, default=None)
    trazabilidad = serializers.JSONField(required=False, default=list)
    pdf = serializers.FileField(validators=[validar_pdf])

    def validate_cuit_proveedor(self, valor):
        valor = valor.replace("-", "").replace(" ", "")
        if not valor:
            raise serializers.ValidationError("Ingresá el CUIT del proveedor.")
        try:
            validar_cuit(valor, "cuit")
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict["cuit"]) from exc
        return valor

    def validate_trazabilidad(self, valor):
        entrada = TrazabilidadSerializer(data=valor, many=True, max_length=5000)
        entrada.is_valid(raise_exception=True)
        return list(entrada.validated_data)


class RegistrarRemitoSerializer(DocumentoCompraSerializer):
    numero = serializers.CharField(max_length=80)
    implantable = serializers.BooleanField(required=False, allow_null=True, default=None)
    certificado = serializers.FileField(required=False, validators=[validar_pdf])


class CargarFacturaProveedorSerializer(DocumentoCompraSerializer):
    tipo = serializers.ChoiceField(choices=m.FacturaProveedorCompra.Tipo.choices)
    letra = serializers.ChoiceField(choices=["A", "B", "C", "M"])
    punto_venta = serializers.RegexField(r"\A[0-9]{1,5}\Z")
    numero = serializers.RegexField(r"\A[0-9]{1,8}\Z")
    importe = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    cae = serializers.RegexField(r"\A[0-9]{14}\Z")
    identificacion_afiliado = serializers.CharField(required=False, max_length=80, allow_blank=True, default="")

    def validate_punto_venta(self, valor):
        if not int(valor):
            raise serializers.ValidationError("Ingresá un punto de venta mayor a cero.")
        return valor.zfill(5)

    def validate_numero(self, valor):
        if not int(valor):
            raise serializers.ValidationError("Ingresá un número de factura mayor a cero.")
        return valor.zfill(8)


class RevisarFacturaProveedorSerializer(serializers.Serializer):
    factura_id = serializers.IntegerField(min_value=1)
    decision = serializers.ChoiceField(choices=m.RevisionFacturaProveedorCompra.Decision.choices)
    motivo = serializers.CharField(max_length=500)


class EnviarFacturaProveedorSerializer(serializers.Serializer):
    factura_id = serializers.IntegerField(min_value=1)


class RegistrarPagoProveedorSerializer(EnviarFacturaProveedorSerializer):
    fecha = serializers.DateField()
    numero_orden_pago = serializers.CharField(max_length=120)
    comprobante = serializers.FileField(validators=[validar_pdf])


class RemitoSerializer(serializers.ModelSerializer):
    tiene_certificado = serializers.BooleanField(source="certificado_ruta")

    class Meta:
        model = m.RemitoCompra
        fields = ("id", "numero", "fecha", "cuit_proveedor", "producto", "cantidad", "implantable", "trazable",
                  "trazabilidad", "tiene_certificado")


class RevisionFacturaSerializer(serializers.ModelSerializer):
    usuario = serializers.CharField(source="usuario.nombre_completo")

    class Meta:
        model = m.RevisionFacturaProveedorCompra
        fields = ("id", "decision", "motivo", "usuario", "creado")


class PagoProveedorSerializer(serializers.ModelSerializer):
    registrado_por = serializers.CharField(source="registrado_por.nombre_completo")

    class Meta:
        model = m.PagoFacturaProveedorCompra
        fields = ("id", "fecha", "numero_orden_pago", "registrado_por")


class FacturaProveedorSerializer(serializers.ModelSerializer):
    referencia = serializers.CharField()
    vencimiento = serializers.SerializerMethodField()
    cargada_por = serializers.CharField(source="cargada_por.nombre_completo")
    enviada_por = serializers.CharField(source="enviada_por.nombre_completo", allow_null=True)
    pago = PagoProveedorSerializer(allow_null=True)
    revisiones = RevisionFacturaSerializer(many=True)

    class Meta:
        model = m.FacturaProveedorCompra
        fields = ("id", "referencia", "cuit_proveedor", "fecha", "producto", "cantidad", "importe", "cae", "vencimiento",
                  "identificacion_afiliado", "trazable", "trazabilidad", "cargada_por", "enviada_por", "enviada_en",
                  "rechazada_en", "pago", "revisiones")

    def get_vencimiento(self, obj) -> str:
        return servicio.vence_factura(obj).isoformat()


class PagoProveedorCompraMixin:
    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"], url_path=r"compras/(?P<compra_id>\d+)/factura-pago")
    def ficha_factura_pago(self, request, pk=None, compra_id=None):
        from .compras_api import casos_financiador

        org = self.get_object()
        rol = requerir_financiador(request.user, org.pk)
        caso = get_object_or_404(casos_financiador(org), pk=compra_id)
        orden = entrega_compra.orden_vigente(caso)
        entrega = entrega_compra.entrega_vigente(orden)
        factura = servicio.factura_vigente(orden)
        remito = getattr(orden, "remito", None)
        control = servicio.control_factura(factura, remito) if factura else None
        perfil = perfil_compras(request.user, org)
        jefe = perfil == m.PerfilCompras.JEFE
        compras = jefe or perfil == m.PerfilCompras.OPERADOR
        estados = m.CasoCompra.Estado
        historicas = m.FacturaProveedorCompra.objects.filter(
            orden__caso=caso, rechazada_en__isnull=False,
        ).select_related("orden", "cargada_por", "enviada_por", "pago").prefetch_related("revisiones__usuario")
        return Response({
            "orden": {
                "numero": orden.numero, "total": str(orden.total), "modalidad": orden.modalidad,
                "cuit_proveedor": orden.datos_emitidos["cuit"], "producto": orden.datos_emitidos["producto"],
                "cantidad": caso.cantidad,
            } if orden else None,
            "remito": RemitoSerializer(remito).data if remito else None,
            "factura": FacturaProveedorSerializer(factura).data if factura else None,
            "facturas_rechazadas": FacturaProveedorSerializer(historicas, many=True).data,
            "control": control,
            "puede_cargar_remito": bool(compras and orden and entrega and not remito and caso.estado == estados.PARA_RETIRAR),
            "puede_cargar_factura": bool(
                compras and orden and not factura and (remito or orden.modalidad == m.Proveedor.Modalidad.ANTICIPADO)
                and caso.estado in (estados.ORDEN_EMITIDA, estados.ESPERANDO_PAGO, estados.PARA_RETIRAR,
                                    estados.ENTREGADO, estados.FACTURA_OBSERVADA)
            ),
            "puede_revisar": bool(jefe and factura and caso.estado == estados.FACTURA_OBSERVADA),
            "puede_enviar": bool(
                jefe and factura and factura.cargada_por_id != request.user.pk and not factura.enviada_en
                and caso.estado in (estados.ORDEN_EMITIDA, estados.ESPERANDO_PAGO, estados.PARA_RETIRAR, estados.ENTREGADO)
                and (not servicio.requiere_revision(control) or servicio.aceptada(factura, control))
            ),
            "puede_pagar": bool(factura and caso.estado == estados.ENVIADO_A_PAGO and puede_tesoreria(request.user, org.pk)),
            "puede_descargar": rol in ("admin", "operador"),
        })

    def operar_factura(self, entrada, negocio, salida, compra_id, *, archivos=None):
        from .compras_api import casos_financiador

        org = self.get_object()
        requerir_financiador(self.request.user, org.pk, escritura=True)
        serializer = entrada(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        datos = dict(serializer.validated_data)
        campos_archivo = {
            destino: datos.pop(campo) for campo, destino in (archivos or {}).items() if campo in datos
        }
        with archivos_compra(campos_archivo) as carga:
            if archivos:
                datos["carga"] = carga
            obj = bloquear_operacion(org, casos_financiador(org), compra_id,
                lambda caso: negocio(org, caso, self.request.user, **datos))
        return Response(salida(obj).data)

    @extend_schema(request={"multipart/form-data": RegistrarRemitoSerializer}, responses=RemitoSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/remito")
    def registrar_remito_compra(self, request, pk=None, compra_id=None):
        return self.operar_factura(RegistrarRemitoSerializer, servicio.cargar_remito, RemitoSerializer, compra_id,
                                   archivos={"pdf": "pdf_ruta", "certificado": "certificado_ruta"})

    @extend_schema(request={"multipart/form-data": CargarFacturaProveedorSerializer}, responses=FacturaProveedorSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/factura-proveedor")
    def registrar_factura_compra(self, request, pk=None, compra_id=None):
        return self.operar_factura(CargarFacturaProveedorSerializer, servicio.cargar_factura, FacturaProveedorSerializer,
                                   compra_id, archivos={"pdf": "pdf_ruta"})

    @extend_schema(request=RevisarFacturaProveedorSerializer, responses=RevisionFacturaSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/revisar-factura")
    def revisar_factura_compra(self, request, pk=None, compra_id=None):
        return self.operar_factura(RevisarFacturaProveedorSerializer, servicio.revisar_factura, RevisionFacturaSerializer, compra_id)

    @extend_schema(request=EnviarFacturaProveedorSerializer, responses=FacturaProveedorSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/enviar-a-pago")
    def enviar_factura_compra(self, request, pk=None, compra_id=None):
        return self.operar_factura(EnviarFacturaProveedorSerializer, servicio.enviar_a_pago, FacturaProveedorSerializer, compra_id)

    @extend_schema(request={"multipart/form-data": RegistrarPagoProveedorSerializer}, responses=PagoProveedorSerializer)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/registrar-pago")
    def registrar_pago_compra(self, request, pk=None, compra_id=None):
        return self.operar_factura(RegistrarPagoProveedorSerializer, servicio.registrar_pago, PagoProveedorSerializer,
                                   compra_id, archivos={"comprobante": "comprobante_ruta"})

    @extend_schema(responses={(200, MIME_XLSX): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path="compras/archivo-pagos")
    def archivo_pagos_compras(self, request, pk=None):
        org = self.get_object()
        requerir_financiador(request.user, org.pk)
        if not puede_tesoreria(request.user, org.pk):
            raise PermissionDenied("Solo Tesorería puede descargar el archivo de pagos.")
        facturas = m.FacturaProveedorCompra.objects.filter(
            financiador=org, enviada_en__isnull=False, rechazada_en__isnull=True, pago__isnull=True,
            orden__anulada_en__isnull=True, orden__caso__estado=m.CasoCompra.Estado.ENVIADO_A_PAGO,
        ).select_related("orden", "orden__proveedor").order_by("enviada_en", "pk")
        libro = Workbook(write_only=True)
        hoja = libro.create_sheet("Pagos pendientes")
        hoja.append(("Proveedor", "CUIT", "Factura", "Importe ARS", "Vencimiento", "Orden de compra", "Caso"))
        for factura in facturas.iterator(chunk_size=1000):
            orden = factura.orden
            fila = (orden.datos_emitidos["proveedor"], orden.datos_emitidos["cuit"], factura.referencia(),
                    factura.importe, servicio.vence_factura(factura), orden.numero, f"CC-{orden.caso_id:04d}")
            celdas = []
            for valor in fila:
                celda = WriteOnlyCell(hoja, value=valor)
                if isinstance(valor, str):
                    celda.data_type = "s"
                celdas.append(celda)
            hoja.append(celdas)
        salida = SpooledTemporaryFile(max_size=2 * 1024 * 1024, mode="w+b")
        try:
            libro.save(salida)
            salida.seek(0)
            auditar(request.user, "exportar_pagos_proveedores", org.pk, financiador=org)
        except Exception:
            salida.close()
            raise
        return FileResponse(salida, as_attachment=True, filename="pagos-proveedores.xlsx", content_type=MIME_XLSX)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path=r"compras/(?P<compra_id>\d+)/documentos/(?P<tipo>remito|implante|factura|pago)/(?P<documento_id>\d+)/pdf")
    def documento_factura_compra(self, request, pk=None, compra_id=None, tipo=None, documento_id=None):
        org = self.get_object()
        requerir_financiador(request.user, org.pk, escritura=True)
        modelo, campo, filtro = {
            "remito": (m.RemitoCompra, "pdf_ruta", {"orden__caso_id": compra_id, "orden__financiador": org}),
            "implante": (m.RemitoCompra, "certificado_ruta", {"orden__caso_id": compra_id, "orden__financiador": org}),
            "factura": (m.FacturaProveedorCompra, "pdf_ruta", {"orden__caso_id": compra_id, "financiador": org}),
            "pago": (m.PagoFacturaProveedorCompra, "comprobante_ruta", {"factura__orden__caso_id": compra_id, "financiador": org}),
        }[tipo]
        documento = get_object_or_404(modelo, pk=documento_id, **filtro)
        ruta = getattr(documento, campo)
        if not ruta:
            raise Http404()
        try:
            archivo = almacenamiento().open(ruta, "rb")
        except FileNotFoundError as exc:
            raise Http404() from exc
        try:
            auditar(request.user, "descargar_documento_compra", documento.pk, financiador=org, motivo=tipo)
            return FileResponse(archivo, as_attachment=True, filename=f"{tipo}-{documento.pk}.pdf", content_type="application/pdf")
        except Exception:
            archivo.close()
            raise
