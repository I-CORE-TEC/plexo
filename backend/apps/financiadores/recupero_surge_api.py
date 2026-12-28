"""Checklist, presentación manual y reporte de recuperos."""
from collections import defaultdict
from decimal import Decimal
from tempfile import SpooledTemporaryFile

from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiTypes, extend_schema
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from . import models as m, recupero_surge as surge
from .compras import archivos_compra, validar_pdf
from .ordenes_compra import bloquear_operacion, perfil_compras
from .pdf_surge import componer_pdf, leer_pdf
from .permisos import puede_consultar_prescripciones, requerir_admin_real, requerir_financiador
from .proveedores import MIME_XLSX, puede_tesoreria
from .services import auditar


class ConfiguracionSurgeSerializer(serializers.ModelSerializer):
    plazo_meses = serializers.IntegerField(min_value=1, max_value=60)
    avisos_dias = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=730), min_length=1, max_length=12)
    sin_novedad_dias = serializers.IntegerField(min_value=1, max_value=730)
    renovacion_meses = serializers.IntegerField(min_value=1, max_value=60)

    class Meta:
        model = m.ConfiguracionSurge
        fields = ("plazo_meses", "avisos_dias", "sin_novedad_dias", "renovacion_meses")

    def validate_avisos_dias(self, dias):
        return sorted(set(dias), reverse=True)


class RequisitoSurgeSerializer(serializers.Serializer):
    clave = serializers.RegexField(r"\A[a-z][a-z0-9_]{0,59}\Z")
    titulo = serializers.CharField(max_length=160)
    obligatorio = serializers.BooleanField()


class ChecklistSurgeSerializer(serializers.ModelSerializer):
    diagnostico_sistema = serializers.ChoiceField(choices=["CIE-10", "SNOMED CT"], allow_blank=True, default="")
    diagnostico_codigo = serializers.CharField(max_length=40, allow_blank=True, default="")
    requisitos = RequisitoSurgeSerializer(many=True, max_length=30)

    class Meta:
        model = m.ChecklistSurge
        fields = ("id", "tipo_producto", "diagnostico_sistema", "diagnostico_codigo", "requisitos")

    def validate(self, datos):
        if bool(datos["diagnostico_sistema"]) != bool(datos["diagnostico_codigo"]):
            raise serializers.ValidationError("Indicá sistema y código del diagnóstico, o dejá ambos vacíos.")
        claves = [r["clave"] for r in datos["requisitos"]]
        if len(set(claves)) != len(claves) or set(claves) & surge.CLAVES_RESERVADAS:
            raise serializers.ValidationError("Las claves deben ser únicas y distintas de los requisitos automáticos.")
        return datos


class TopeSurgeSerializer(serializers.ModelSerializer):
    prestacion_nombre = serializers.CharField(source="prestacion.nombre", read_only=True)
    importe = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))

    class Meta:
        model = m.TopeSurge
        fields = ("id", "prestacion", "prestacion_nombre", "vigente_desde", "importe")


class AdjuntoSurgeSerializer(serializers.Serializer):
    clave = serializers.SlugField(max_length=60)
    pdf = serializers.FileField(validators=[validar_pdf])

    def validate_pdf(self, archivo):
        try:
            leer_pdf(archivo, "Documento adjunto")
        finally:
            archivo.seek(0)
        return archivo


class CronicoSurgeSerializer(serializers.Serializer):
    cronico = serializers.BooleanField()
    estado = serializers.ChoiceField(choices=m.EmpadronamientoSurge.Estado.choices, required=False)
    estado_fecha = serializers.DateField(required=False, allow_null=True)
    ultimo_legajo_medico = serializers.DateField(required=False, allow_null=True)
    ultimo_mes_tratamiento = serializers.DateField(required=False, allow_null=True)


class DiagnosticoSurgeSerializer(serializers.Serializer):
    sistema = serializers.ChoiceField(choices=["CIE-10", "SNOMED CT"])
    codigo = serializers.CharField(max_length=40)
    descripcion = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class TransicionSurgeSerializer(serializers.Serializer):
    accion = serializers.ChoiceField(choices=["presentar", "subsanar", "aceptar", "rechazar_parcial", "rechazar_total", "otorgar"])
    motivo = serializers.CharField(max_length=500, allow_blank=True, required=False, default="")
    numero = serializers.CharField(max_length=120, allow_blank=True, required=False, default="")
    fecha = serializers.DateField(required=False, allow_null=True)
    importe = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"), required=False, allow_null=True)


class FiltroSurgeSerializer(serializers.Serializer):
    search = serializers.CharField(max_length=160, allow_blank=True, required=False)
    estado = serializers.ChoiceField(choices=m.LegajoSurge.Estado.choices, required=False)


def como_texto(valor):
    return None if valor is None else str(valor)


def fila_legajo(estado):
    legajo = estado.legajo
    motivo = legajo.motivo
    if not motivo and estado.estado == surge.E.VENCIDO:
        motivo = "Venció el plazo de presentación."
    elif not motivo and estado.no_recuperado and estado.estado != surge.E.OTORGADO:
        motivo = "Ingreso pendiente."
    return {
        "caso": estado.caso.pk, "afiliado": estado.solicitud.afiliado.nombre, "numero_afiliado": estado.solicitud.afiliado.numero,
        "numero_surge": legajo.numero_surge, "estado": estado.estado, "vence": estado.vence, "presentado_en": legajo.presentado_en,
        "fecha_otorgado": legajo.fecha_otorgado, "pagado": como_texto(estado.pagado), "esperado": como_texto(estado.monto_esperado),
        "otorgado": como_texto(legajo.importe_otorgado), "no_recuperado": como_texto(estado.no_recuperado),
        "motivo": motivo, "avisos": estado.avisos,
    }


def ficha_legajo(estado, usuario):
    legajo = estado.legajo
    org = estado.org
    jefe = perfil_compras(usuario, org) == m.PerfilCompras.JEFE
    armado = surge.puede_armar(usuario, org)
    empadronamiento = estado.empadronamiento
    datos = {
        **fila_legajo(estado),
        "cronico": legajo.cronico,
        "ultimo_mes_tratamiento": legajo.ultimo_mes_tratamiento,
        "renovar_medico": estado.renovar_medico,
        "requiere_subsanar": legajo.requiere_subsanar,
        "puede_armar": armado and estado.estado in surge.ESTADOS_EDICION,
        "puede_descargar": armado,
        "puede_completar_diagnostico": (
            estado.estado in surge.ESTADOS_EDICION and not estado.pedido.diagnostico_codigo
            and puede_consultar_prescripciones(usuario, org.pk)
        ),
        "puede_presentar": jefe and estado.estado == surge.E.LISTO,
        "puede_subsanar": jefe and estado.estado == surge.E.INCOMPLETO and legajo.requiere_subsanar,
        "puede_registrar_respuesta": jefe and estado.estado == surge.E.PRESENTADO,
        "puede_otorgar": puede_tesoreria(usuario, org.pk) and estado.estado == surge.E.ACEPTADO,
        "historial": [
            {"accion": e.accion, "creado": e.creado, "usuario": e.usuario.nombre_completo,
             "datos": e.datos if armado or e.accion not in ("adjuntar", "empadronamiento") else {}}
            for e in legajo.eventos.select_related("usuario")
        ],
    }
    if armado:
        datos.update(
            checklist=[r.mostrar() for r in estado.checklist],
            cuir=estado.pedido.cuir, matricula=estado.pedido.matricula_numero,
            matricula_tipo=estado.pedido.matricula_tipo, matricula_provincia=estado.pedido.matricula_provincia,
            diagnostico_sistema=estado.pedido.diagnostico_sistema, diagnostico_codigo=estado.pedido.diagnostico_codigo,
            diagnostico_descripcion=estado.pedido.diagnostico_descripcion,
            empadronamiento={
                "estado": empadronamiento.estado, "estado_fecha": empadronamiento.estado_fecha,
                "ultimo_legajo_medico": empadronamiento.ultimo_legajo_medico,
            } if empadronamiento else None,
        )
    return datos


def buscar_legajos(org, filtros):
    from django.db.models import DateField, Max, OuterRef, Prefetch, Q, Subquery

    periodos = m.CasoCompra.objects.filter(pedido_id=OuterRef("caso__pedido_id")).exclude(
        estado=m.CasoCompra.Estado.ANULADO,
    ).order_by().values("pedido_id")
    remitos = m.RemitoCompra.objects.filter(
        orden__caso__pedido_id=OuterRef("caso__pedido_id"), orden__anulada_en__isnull=True,
    ).order_by().values("orden__caso__pedido_id")
    facturas = m.FacturaProveedorCompra.objects.filter(rechazada_en__isnull=True).select_related(
        "pago", "orden__caso__pedido__solicitud__afiliado",
    )
    ordenes = m.OrdenCompra.objects.filter(anulada_en__isnull=True).select_related("remito").prefetch_related(
        Prefetch("facturas_proveedor", queryset=facturas, to_attr="_surge_facturas"),
    )
    qs = m.LegajoSurge.objects.filter(caso__pedido__solicitud__financiador=org).select_related(
        "caso__pedido__solicitud__afiliado", "caso__pedido__solicitud__comun", "caso__pedido__solicitud__prescripcion",
    ).annotate(
        _ultimo_periodo=Subquery(periodos.annotate(fecha=Max("fecha_retiro")).values("fecha")[:1], output_field=DateField()),
        _ultimo_remito=Subquery(remitos.annotate(fecha=Max("fecha")).values("fecha")[:1], output_field=DateField()),
    ).prefetch_related(
        "documentos", Prefetch("caso__ordenes", queryset=ordenes, to_attr="_surge_ordenes"),
        Prefetch("caso__pedido__solicitud__afiliado__empadronamientosurge_set", to_attr="_surge_empadronamientos"),
    ).order_by("-creado", "-pk")
    if texto := filtros.get("search"):
        condicion = (
            Q(caso__pedido__solicitud__afiliado__nombre__icontains=texto)
            | Q(caso__pedido__solicitud__afiliado__numero__icontains=texto) | Q(numero_surge__icontains=texto)
        )
        numero = texto.upper().removeprefix("CC-")
        if numero.isascii() and numero.isdecimal() and len(numero) <= 18:
            condicion |= Q(caso_id=int(numero))
        qs = qs.filter(condicion)
    if filtros.get("estado") not in (None, surge.E.INCOMPLETO, surge.E.LISTO, surge.E.VENCIDO):
        qs = qs.filter(estado=filtros["estado"])
    config = surge.configuracion(org)
    reglas = {}
    topes = defaultdict(list)
    for prestacion, vigente, importe in m.TopeSurge.objects.filter(financiador=org).values_list(
        "prestacion_id", "vigente_desde", "importe",
    ):
        topes[prestacion].append((vigente, importe))
    return [
        fila_legajo(dato)
        for legajo in qs.iterator(chunk_size=150)
        if (dato := surge.EstadoLegajo(legajo, org, config=config, reglas=reglas, topes=topes))
        and (not filtros.get("estado") or dato.estado == filtros["estado"])
    ]


def resumen_legajos(filas):
    resumen = defaultdict(lambda: {"cantidad": 0, "pagado": Decimal("0.00"), "esperado": Decimal("0.00"),
                                   "otorgado": Decimal("0.00"), "no_recuperado": Decimal("0.00")})
    for fila in filas:
        grupo = resumen[fila["estado"]]
        grupo["cantidad"] += 1
        for campo in ("pagado", "esperado", "otorgado", "no_recuperado"):
            grupo[campo] += Decimal(fila[campo] or "0")
    return {
        estado: {campo: str(valor) if isinstance(valor, Decimal) else valor for campo, valor in grupo.items()}
        for estado, grupo in resumen.items()
    }


class RecuperoSurgeMixin:
    @extend_schema(parameters=[FiltroSurgeSerializer], responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"], url_path="recuperos-surge")
    def seguimiento_surge(self, request, pk=None):
        org = self.get_object()
        requerir_financiador(request.user, org.pk)
        entrada = FiltroSurgeSerializer(data=request.query_params.dict())
        entrada.is_valid(raise_exception=True)
        filas = buscar_legajos(org, entrada.validated_data)
        pagina = self.paginate_queryset(filas)
        respuesta = self.get_paginated_response(pagina)
        respuesta.data["resumen"] = resumen_legajos(filas)
        respuesta.data["proximos_vencimientos"] = sorted(
            (f for f in filas if any(a["tipo"] == "vencimiento" for a in f["avisos"])),
            key=lambda f: f["vence"],
        )[:10]
        return respuesta

    @extend_schema(parameters=[FiltroSurgeSerializer], responses={(200, MIME_XLSX): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path="recuperos-surge/exportar")
    def excel_surge(self, request, pk=None):
        org = self.get_object()
        requerir_financiador(request.user, org.pk)
        entrada = FiltroSurgeSerializer(data=request.query_params.dict())
        entrada.is_valid(raise_exception=True)
        filas = buscar_legajos(org, entrada.validated_data)
        libro = Workbook(write_only=True)
        hoja = libro.create_sheet("Recuperos SURGE")
        hoja.append(("Caso", "Afiliado", "Solicitud SURGE", "Estado", "Vencimiento", "Pagado ARS", "Esperado ARS",
                     "Otorgado ARS", "No recuperado ARS", "Motivo"))
        for f in filas:
            valores = (f"CC-{f['caso']:04d}", f["afiliado"], f["numero_surge"], m.LegajoSurge.Estado(f["estado"]).label,
                        f["vence"], *(Decimal(f[k]) if f[k] is not None else None
                                      for k in ("pagado", "esperado", "otorgado", "no_recuperado")), f["motivo"])
            celdas = []
            for valor in valores:
                celda = WriteOnlyCell(hoja, value=valor)
                if isinstance(valor, str):
                    celda.data_type = "s"
                celdas.append(celda)
            hoja.append(celdas)
        archivo = SpooledTemporaryFile(max_size=2 * 1024 * 1024, mode="w+b")
        try:
            libro.save(archivo)
            archivo.seek(0)
            auditar(request.user, "exportar_recuperos_surge", org.pk, financiador=org)
        except Exception:
            archivo.close()
            raise
        return FileResponse(archivo, as_attachment=True, filename="seguimiento-surge.xlsx", content_type=MIME_XLSX)

    def obtener_legajo(self, org, compra_id):
        return get_object_or_404(m.LegajoSurge, caso_id=compra_id, caso__pedido__solicitud__financiador=org)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"], url_path=r"compras/(?P<compra_id>\d+)/surge")
    def ficha_surge(self, request, pk=None, compra_id=None):
        org = self.get_object()
        requerir_financiador(request.user, org.pk)
        legajo = self.obtener_legajo(org, compra_id)
        estado = surge.EstadoLegajo(legajo, org)
        if surge.puede_armar(request.user, org):
            auditar(request.user, "consultar_legajo_surge", legajo.pk, financiador=org)
        return Response(ficha_legajo(estado, request.user))

    def mutar_surge(self, entrada, operacion, compra_id, archivo=False):
        from .compras_api import casos_financiador

        org = self.get_object()
        requerir_financiador(self.request.user, org.pk)
        serializador = entrada(data=self.request.data)
        serializador.is_valid(raise_exception=True)
        datos = dict(serializador.validated_data)
        archivos = {"ruta": datos.pop("pdf")} if archivo else {}
        with archivos_compra(archivos) as carga:
            if archivo:
                datos["carga"] = carga
            legajo = bloquear_operacion(org, casos_financiador(org), compra_id,
                lambda caso: operacion(org, caso, self.request.user, **datos))
        return Response(ficha_legajo(surge.EstadoLegajo(legajo, org), self.request.user))

    @extend_schema(request={"multipart/form-data": AdjuntoSurgeSerializer}, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/surge/documento")
    def adjuntar_surge(self, request, pk=None, compra_id=None):
        return self.mutar_surge(AdjuntoSurgeSerializer, surge.adjuntar, compra_id, archivo=True)

    @extend_schema(request=CronicoSurgeSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/surge/cronico")
    def empadronamiento_surge(self, request, pk=None, compra_id=None):
        return self.mutar_surge(CronicoSurgeSerializer, surge.actualizar_cronico, compra_id)

    @extend_schema(request=DiagnosticoSurgeSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/surge/diagnostico")
    def completar_diagnostico_surge(self, request, pk=None, compra_id=None):
        return self.mutar_surge(DiagnosticoSurgeSerializer, surge.completar_diagnostico, compra_id)

    @extend_schema(request=TransicionSurgeSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path=r"compras/(?P<compra_id>\d+)/surge/estado")
    def transicion_surge(self, request, pk=None, compra_id=None):
        return self.mutar_surge(TransicionSurgeSerializer, surge.transicionar, compra_id)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path=r"compras/(?P<compra_id>\d+)/surge/pdf")
    def pdf_legajo_surge(self, request, pk=None, compra_id=None):
        org = self.get_object()
        surge.requiere_armado(request.user, org)
        legajo = self.obtener_legajo(org, compra_id)
        archivo = componer_pdf(surge.EstadoLegajo(legajo, org))
        try:
            auditar(request.user, "descargar_legajo_surge", legajo.pk, financiador=org)
            return FileResponse(archivo, as_attachment=True, filename=f"legajo-surge-CC-{compra_id}.pdf", content_type="application/pdf")
        except Exception:
            archivo.close()
            raise

    @extend_schema(methods=["GET"], responses=ConfiguracionSurgeSerializer)
    @extend_schema(methods=["PUT"], request=ConfiguracionSurgeSerializer, responses=ConfiguracionSurgeSerializer)
    @action(detail=True, methods=["get", "put"], url_path="recuperos-surge/configuracion")
    def configurar_surge(self, request, pk=None):
        org = self.get_object()
        requerir_admin_real(request.user, org.pk)
        if request.method == "GET":
            return Response(ConfiguracionSurgeSerializer(surge.configuracion(org)).data)
        entrada = ConfiguracionSurgeSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        with transaction.atomic():
            m.Financiador.objects.select_for_update().get(pk=org.pk)
            requerir_admin_real(request.user, org.pk)
            objeto, _ = m.ConfiguracionSurge.objects.update_or_create(financiador=org, defaults=entrada.validated_data)
            auditar(request.user, "configurar_surge", objeto.pk, financiador=org)
        return Response(ConfiguracionSurgeSerializer(objeto).data)

    @extend_schema(methods=["GET"], responses=ChecklistSurgeSerializer(many=True))
    @extend_schema(methods=["PUT"], request=ChecklistSurgeSerializer, responses=ChecklistSurgeSerializer)
    @action(detail=True, methods=["get", "put"], url_path="recuperos-surge/checklists")
    def checklists_surge(self, request, pk=None):
        org = self.get_object()
        requerir_admin_real(request.user, org.pk)
        if request.method == "GET":
            return Response(ChecklistSurgeSerializer(m.ChecklistSurge.objects.filter(financiador=org).order_by("pk"), many=True).data)
        entrada = ChecklistSurgeSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        datos = dict(entrada.validated_data)
        requisitos = datos.pop("requisitos")
        with transaction.atomic():
            m.Financiador.objects.select_for_update().get(pk=org.pk)
            requerir_admin_real(request.user, org.pk)
            objeto, _ = m.ChecklistSurge.objects.update_or_create(financiador=org, **datos, defaults={"requisitos": requisitos})
            auditar(request.user, "configurar_checklist_surge", objeto.pk, financiador=org)
        return Response(ChecklistSurgeSerializer(objeto).data)

    @extend_schema(methods=["GET"], responses=TopeSurgeSerializer(many=True))
    @extend_schema(methods=["PUT"], request=TopeSurgeSerializer, responses=TopeSurgeSerializer)
    @action(detail=True, methods=["get", "put"], url_path="recuperos-surge/topes")
    def topes_surge(self, request, pk=None):
        org = self.get_object()
        requerir_admin_real(request.user, org.pk)
        if request.method == "GET":
            return Response(TopeSurgeSerializer(m.TopeSurge.objects.filter(financiador=org).select_related("prestacion"), many=True).data)
        entrada = TopeSurgeSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        datos = dict(entrada.validated_data)
        importe = datos.pop("importe")
        with transaction.atomic():
            m.Financiador.objects.select_for_update().get(pk=org.pk)
            requerir_admin_real(request.user, org.pk)
            objeto, _ = m.TopeSurge.objects.update_or_create(financiador=org, **datos, defaults={"importe": importe})
            auditar(request.user, "configurar_tope_surge", objeto.pk, financiador=org)
        return Response(TopeSurgeSerializer(objeto).data)
