"""API de organizaciones pagadoras; los ámbitos nunca se deducen de un id hospitalario."""
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import PermissionDenied, ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, F, OuterRef, Q, Subquery
from django.http import FileResponse, HttpResponse, JsonResponse
from django.conf import settings
from uuid import uuid4
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema, extend_schema_view, OpenApiTypes, OpenApiParameter, OpenApiResponse, PolymorphicProxySerializer
from config.pagination import Paginacion
from apps.auditoria.mixins import registrar_accesos
from apps.auditoria.models import AccesoClinico

from apps.accounts.models import Usuario
from apps.instituciones.models import Institucion
from apps.limites_acciones import exigir_cupo
from apps.registros.models import EntradaHistoria, normalizar_documento
from apps.simulacion.perfiles import DOMINIO, es_cuenta_referencia
from apps.casos.models import Caso
from . import models as m
from . import serializers as s
from .proveedores import ProveedoresMixin
from .compras_api import ComprasMixin
from .ordenes_compra_api import OrdenesCompraMixin
from .entrega_compra_api import EntregaCompraMixin
from .factura_compra_api import PagoProveedorCompraMixin
from .recupero_surge_api import RecuperoSurgeMixin
from .auditoria_parametros_api import ParametrosAuditoriaMixin
from .auditoria_parametros import validar_dictamen_regla
from .permisos import plataforma, rol_financiador, puede_designar_admin_inicial, requerir_consultar_historia_clinica, requerir_financiador
from .services import auditar, registrar_afiliado, registrar_consumo_externo, corregir_consumo, corregir_identidad
from . import fin_cobertura, vigencias
from .acceso import actividad_visible
from .actividad import (FiltrosActividad, LIMITE_EXPORTACION, con_importes,
                        consultar_actividad, exportar_actividad, fila_actividad,
                        filtrar_actividad, resumen_actividad)
from .acceso import auditar_actividad
from .autorizaciones import solicitudes_visibles_financiador
from .facturas import almacenamiento_privado, validar_adjunto
from .padron_api import PadronMixin
from .padron_consulta import consultar_padron
from .padron_exportacion import exportar_padron, parametros_padron
from .padron_filtros import FiltrosPadronSerializer, configuracion_filtros
from .padron_vista import VistaPadronSerializer
from .novedades_api import NovedadesMixin


def datos(request, campos):
    serializer = serializers.Serializer(data=request.data)
    serializer.fields.update(campos)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def entero():
    return serializers.IntegerField(min_value=1)



# Designaciones de áreas del circuito de autorizaciones (#383); la médica es `auditoria_medica`.
DESIGNACIONES_CIRCUITO = ("auditoria_administrativa", "auditoria_odontologica", "auditoria_servicio_social", "auditoria_gerencia",
                          "reintegros_mesa", "reintegros_autorizacion", "reintegros_liquidacion")

class FichaAutorizacionSerializer(serializers.ModelSerializer):
    prestacion_nombre = serializers.SerializerMethodField()
    codigo = serializers.CharField(source="comun.codigo")
    institucion_nombre = serializers.CharField(source="institucion.nombre", allow_null=True)

    def get_prestacion_nombre(self, obj) -> str:
        return obj.prestacion.nombre if obj.prestacion_id else obj.comun.nombre

    class Meta:
        model = m.SolicitudAutorizacion
        fields = ("id", "prestacion_nombre", "codigo", "institucion", "institucion_nombre",
                  "estado", "urgente", "cantidad_solicitada", "cantidad_aprobada",
                  "numero_externo", "creado", "actualizado", "plazo_respuesta")


class CoberturaBaseViewSet(viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    pagination_class = Paginacion

    def handle_exception(self, exc):
        if isinstance(exc, DjangoValidationError):
            exc = ValidationError(getattr(exc, "message_dict", None) or exc.messages)
        elif isinstance(exc, IntegrityError):
            exc = ValidationError("Ya existe un registro con esos identificadores. Actualizá la consulta antes de reintentar.")
        return super().handle_exception(exc)

    def lista(self, queryset, serializer):
        pagina = self.paginate_queryset(queryset.order_by("pk"))
        return self.get_paginated_response(serializer(pagina, many=True, context={"request": self.request}).data)


@extend_schema_view(
    activar=extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT),
    aceptar_convenio=extend_schema(request=OpenApiTypes.OBJECT, responses=s.ConvenioSerializer),
    corregir_consumo=extend_schema(request=OpenApiTypes.OBJECT, responses=s.ConsumoSerializer),
    corregir_identidad=extend_schema(request=OpenApiTypes.OBJECT, responses=s.AfiliadoSerializer),
    editar_plan=extend_schema(request=OpenApiTypes.OBJECT, responses=s.PlanSerializer),
    finalizar_afiliacion=extend_schema(request=OpenApiTypes.OBJECT, responses=s.AfiliadoSerializer),
    reactivar_afiliacion=extend_schema(request=OpenApiTypes.OBJECT, responses=s.AfiliadoSerializer),
    cerrar_convenio=extend_schema(request=OpenApiTypes.OBJECT, responses=s.ConvenioSerializer),
    rechazar_convenio=extend_schema(request=OpenApiTypes.OBJECT, responses=s.ConvenioSerializer),
    actividad=extend_schema(parameters=[FiltrosActividad], responses={200: OpenApiTypes.OBJECT, (200, "text/csv"): OpenApiTypes.BINARY}),
    ficha_afiliado=extend_schema(parameters=[FiltrosActividad, OpenApiParameter("afiliado", int, required=True), OpenApiParameter("pagos", bool, description="Solo JSON: incluir saldos registrados del financiador por cuenta, sin modificar cargos. pagos=true con formato=csv devuelve 400.")], responses={200: OpenApiTypes.OBJECT, (200, "text/csv"): OpenApiTypes.BINARY}),
    ficha_afiliado_autorizaciones=extend_schema(parameters=[OpenApiParameter("afiliado", int, required=True), OpenApiParameter("pendientes", bool)], responses=OpenApiTypes.OBJECT),
    ficha_historia_casos=extend_schema(parameters=[OpenApiParameter("afiliado", int, required=True)], responses=OpenApiTypes.OBJECT),
    ficha_historia_evoluciones=extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT),
    aranceles=extend_schema(responses=OpenApiTypes.OBJECT),
    instituciones=extend_schema(responses=OpenApiTypes.OBJECT),
    usuarios=extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT),
    confirmar_importacion=extend_schema(request=s.ConfirmarImportacionSerializer,
        responses=PolymorphicProxySerializer(component_name="ConfirmacionImportacionRespuesta",
            serializers=[s.ImportacionRespuestaCompletaSerializer, s.ImportacionCambiosSerializer],
            resource_type_field_name=None)),
    plantilla=extend_schema(responses={(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"): OpenApiTypes.BINARY}),
    rechazos=extend_schema(responses={(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"): OpenApiTypes.BINARY}),
    anotar_importacion=extend_schema(
        request={"multipart/form-data": {"type": "object", "required": ["archivo"], "properties": {
            "archivo": {"type": "string", "format": "binary"}, "importacion": {"type": "integer"}}}},
        responses={(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"): OpenApiTypes.BINARY}),
    resumen=extend_schema(responses=OpenApiTypes.OBJECT),
    plazo_autorizacion=extend_schema(request=OpenApiTypes.OBJECT, responses=s.ConvenioSerializer),
)
class FinanciadorViewSet(ParametrosAuditoriaMixin, RecuperoSurgeMixin, PagoProveedorCompraMixin, EntregaCompraMixin, OrdenesCompraMixin, ComprasMixin, ProveedoresMixin, NovedadesMixin, PadronMixin, CoberturaBaseViewSet):
    serializer_class = s.FinanciadorSerializer

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        pk = kwargs.get("pk")
        if pk is None:
            return
        if not str(pk).isdecimal() or len(str(pk)) > 18:
            from rest_framework.exceptions import NotFound
            raise NotFound()
        if not plataforma(request.user) and m.MembresiaFinanciador.objects.filter(
            usuario=request.user, financiador_id=pk, activo=True,
        ).exclude(perfil_surge="").exists():
            raise PermissionDenied("Este perfil sólo tiene acceso a Auditoría SURGE.")

    @extend_schema(methods=["GET"], responses=s.CatalogoSerializer(many=True))
    @extend_schema(methods=["POST"], request=s.CatalogoSerializer, responses=s.CatalogoSerializer)
    @action(detail=False, methods=["get", "post"], url_path="catalogo-comun")
    def catalogo_comun(self, request):
        """Catálogo de plataforma, también cuando todavía no existe financiador."""
        if not plataforma(request.user):
            raise PermissionDenied("El catálogo común es administrado por plataforma.")
        if request.method == "POST":
            d = datos(request, {k: serializers.CharField(max_length=n) for k, n in [
                ("codigo", 60), ("nombre", 160), ("categoria", 80),
            ]})
            tipo = serializers.ChoiceField(choices=m.TipoProductoCompra.choices, allow_blank=True)
            d["tipo_producto_compra"] = tipo.run_validation(request.data.get("tipo_producto_compra", ""))
            item = m.PrestacionComun.objects.create(**d)
            return Response(s.CatalogoSerializer(item).data, status=201)
        qs = m.PrestacionComun.objects.filter(activo=True)
        if request.query_params.get("search"):
            texto = request.query_params["search"].strip()
            qs = qs.filter(Q(codigo__icontains=texto) | Q(nombre__icontains=texto) | Q(categoria__icontains=texto))
        return self.lista(qs, s.CatalogoSerializer)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=s.CatalogoSerializer)
    @action(detail=False, methods=["patch"], url_path=r"catalogo-comun/(?P<prestacion_id>\d+)/tipo-compra")
    def tipo_compra_catalogo(self, request, prestacion_id=None):
        if not plataforma(request.user):
            raise PermissionDenied("El catálogo común es administrado por plataforma.")
        datos_tipo = datos(request, {"tipo_producto_compra": serializers.ChoiceField(
            choices=m.TipoProductoCompra.choices, allow_blank=True,
        )})
        item = get_object_or_404(m.PrestacionComun, pk=prestacion_id)
        item.tipo_producto_compra = datos_tipo["tipo_producto_compra"]
        item.save(update_fields=["tipo_producto_compra"])
        return Response(s.CatalogoSerializer(item).data)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return m.Financiador.objects.none()
        qs = m.Financiador.objects.all()
        if not plataforma(self.request.user):
            # Por el manager y no por join: así aplica el corte de bajas (#172).
            propias = m.MembresiaFinanciador.objects.filter(usuario=self.request.user, activo=True)
            qs = qs.filter(pk__in=propias.values("financiador_id"), activo=True)
        if self.action not in ("list", "retrieve"):
            return qs.distinct()
        corte = timezone.now()
        return qs.distinct().annotate(
            planes_activos=Count("plan", filter=Q(plan__activo=True), distinct=True),
            convenios_vigentes=Count(
                "convenio",
                filter=Q(convenio__estado__in=["activo", "finalizado"])
                & (Q(convenio__aceptado_en__isnull=True) | Q(convenio__aceptado_en__lte=corte))
                & (Q(convenio__cerrado_en__isnull=True) | Q(convenio__cerrado_en__gt=corte)),
                distinct=True,
            ),
        )

    def organizacion(self, escritura=False, admin=False):
        obj = self.get_object()
        requerir_financiador(self.request.user, obj.pk, escritura=escritura, admin=admin)
        return obj

    def _factura(self, org, factura_id, *, bloquear=False):
        qs = m.RegistroFactura.objects.filter(financiador=org)
        if bloquear:
            qs = qs.select_for_update()
        return get_object_or_404(qs, pk=factura_id)

    @extend_schema(methods=["GET"], responses=s.RegistroFacturaSerializer(many=True))
    @extend_schema(methods=["POST"], request=s.RegistroFacturaSerializer, responses=s.RegistroFacturaSerializer)
    @action(detail=True, methods=["get", "post"])
    def facturas(self, request, pk=None):
        org = self.organizacion(escritura=request.method == "POST")
        if request.method == "GET":
            qs = m.RegistroFactura.objects.filter(financiador=org)
            if request.query_params.get("direccion"):
                direccion = serializers.ChoiceField(choices=["recibida", "emitida"]).run_validation(request.query_params["direccion"])
                qs = qs.filter(direccion=direccion)
            if request.query_params.get("search"):
                texto = request.query_params["search"].strip()
                qs = qs.filter(Q(numero__icontains=texto) | Q(contraparte_nombre__icontains=texto))
            pagina = self.paginate_queryset(qs)
            return self.get_paginated_response(s.RegistroFacturaSerializer(pagina, many=True).data)
        if "archivo" in request.data:
            if not settings.SALUD_FACTURAS_ADJUNTOS:
                raise ValidationError("Los adjuntos de facturas no están disponibles en este entorno.")
            raise ValidationError("Registrá la factura y agregá el archivo desde su detalle.")
        serializer = s.RegistroFacturaSerializer(data=request.data, context={"financiador": org})
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            obj = serializer.save(financiador=org, creado_por=request.user)
            auditar(request.user, "crear_factura", obj.pk, financiador=org)
        return Response(s.RegistroFacturaSerializer(obj).data, status=201)

    @extend_schema(methods=["GET"], responses=s.RegistroFacturaSerializer)
    @extend_schema(methods=["PATCH"], request=s.RegistroFacturaSerializer, responses=s.RegistroFacturaSerializer)
    @action(detail=True, methods=["get", "patch"], url_path=r"facturas/(?P<factura_id>\d+)")
    def factura_detalle(self, request, pk=None, factura_id=None):
        org = self.organizacion(escritura=request.method == "PATCH")
        if request.method == "GET":
            return Response(s.RegistroFacturaSerializer(self._factura(org, factura_id)).data)
        with transaction.atomic():
            obj = self._factura(org, factura_id, bloquear=True)
            serializer = s.RegistroFacturaSerializer(obj, data=request.data, partial=True, context={"financiador": org})
            serializer.is_valid(raise_exception=True)
            campos = [campo for campo, valor in serializer.validated_data.items() if campo != "clave_duplicado" and getattr(obj, campo) != valor]
            if campos:
                serializer.save()
                auditar(request.user, "editar_factura", obj.pk, financiador=org, motivo="Campos: " + ", ".join(campos))
        return Response(s.RegistroFacturaSerializer(obj).data)

    @extend_schema(methods=["POST"], request={"multipart/form-data": {"type": "object", "required": ["archivo"], "properties": {"archivo": {"type": "string", "format": "binary"}}}}, responses=s.RegistroFacturaSerializer)
    @action(detail=True, methods=["get", "post"], url_path=r"facturas/(?P<factura_id>\d+)/adjunto")
    def factura_adjunto(self, request, pk=None, factura_id=None):
        org = self.organizacion(escritura=request.method == "POST")
        if request.method == "GET":
            obj = self._factura(org, factura_id)
            if not settings.SALUD_FACTURAS_ADJUNTOS:
                return Response({"detail": "El adjunto no está disponible."}, status=404)
            if not obj.adjunto_ruta:
                return Response({"detail": "No hay adjunto."}, status=404)
            storage = almacenamiento_privado()
            if not storage.exists(obj.adjunto_ruta):
                return Response({"detail": "El adjunto no está disponible."}, status=404)
            try:
                archivo = storage.open(obj.adjunto_ruta, "rb")
            except OSError:
                return Response({"detail": "El adjunto no está disponible."}, status=404)
            try:
                auditar(request.user, "descargar_factura", obj.pk, financiador=org)
            except Exception:
                archivo.close()
                return Response({"detail": "No se pudo registrar la descarga."}, status=503)
            respuesta = FileResponse(archivo, as_attachment=True, filename=obj.adjunto_nombre, content_type=obj.adjunto_content_type)
            respuesta["Cache-Control"] = "private, no-store"
            return respuesta
        if not settings.SALUD_FACTURAS_ADJUNTOS:
            raise ValidationError("Los adjuntos de facturas no están disponibles en este entorno.")
        archivo = datos(request, {"archivo": serializers.FileField()})["archivo"]
        storage, nombre, content_type, ext, tamano, sha256 = validar_adjunto(archivo)
        guardado = None
        try:
            with transaction.atomic():
                obj = self._factura(org, factura_id, bloquear=True)
                if obj.adjunto_ruta:
                    raise ValidationError("Esta factura ya tiene un adjunto; no se reemplaza.")
                guardado = storage.save(f"{uuid4().hex}{ext}", archivo)
                obj.adjunto_ruta, obj.adjunto_nombre = guardado, nombre
                obj.adjunto_content_type, obj.adjunto_tamano, obj.adjunto_sha256 = content_type, tamano, sha256
                obj.adjunto_subido_por, obj.adjunto_fecha = request.user, timezone.now()
                obj.save(update_fields=["adjunto_ruta", "adjunto_nombre", "adjunto_content_type", "adjunto_tamano", "adjunto_sha256", "adjunto_subido_por", "adjunto_fecha", "actualizado"])
                auditar(request.user, "adjuntar_factura", obj.pk, financiador=org)
        except Exception:
            if guardado:
                storage.delete(guardado)
            raise
        return Response(s.RegistroFacturaSerializer(obj).data, status=201)

    def list(self, request):
        return self.lista(self.get_queryset(), self.serializer_class)

    def retrieve(self, request, pk=None):
        org = self.get_object()
        if not plataforma(request.user):
            requerir_financiador(request.user, org.pk)
        return Response(self.get_serializer(org).data)

    @transaction.atomic
    def create(self, request):
        if not plataforma(request.user):
            raise PermissionDenied("Sólo plataforma puede crear financiadores.")
        d = datos(request, {"nombre": serializers.CharField(max_length=160), "tipo": serializers.ChoiceField(choices=["obra_social", "mutual", "otro"])})
        obj = m.Financiador.objects.create(**d)
        auditar(request.user, "crear_financiador", obj.pk, financiador=obj)
        return Response(self.get_serializer(obj).data, status=201)

    @extend_schema(methods=["GET"], responses=s.PlanSerializer(many=True))
    @extend_schema(methods=["POST"], request=s.PlanSerializer, responses=s.PlanSerializer)
    @action(detail=True, methods=["get", "post"])
    def planes(self, request, pk=None):
        org = self.organizacion(admin=request.method == "POST")
        if request.method == "GET":
            return self.lista(m.Plan.objects.filter(financiador=org), s.PlanSerializer)
        d = datos(request, {"codigo": serializers.CharField(max_length=60), "nombre": serializers.CharField(max_length=160), "tipo": serializers.ChoiceField(choices=m.Plan._meta.get_field("tipo").choices, allow_blank=True, required=False)})
        with transaction.atomic():
            plan = m.Plan.objects.create(financiador=org, **d)
            auditar(request.user, "crear_plan", plan.pk, financiador=org)
        return Response(s.PlanSerializer(plan).data, status=201)

    @action(detail=True, methods=["post"], url_path="editar-plan")
    def editar_plan(self, request, pk=None):
        org = self.organizacion(admin=True)
        d = datos(request, {"plan": serializers.PrimaryKeyRelatedField(queryset=m.Plan.objects.filter(financiador=org)), "nombre": serializers.CharField(max_length=160), "activo": serializers.BooleanField(), "motivo": serializers.CharField(max_length=255), "tipo": serializers.ChoiceField(choices=m.Plan._meta.get_field("tipo").choices, allow_blank=True, required=False)})
        return Response(s.PlanSerializer(vigencias.editar_plan(usuario=request.user, **d)).data)

    @action(detail=True, methods=["post"], url_path="finalizar-afiliacion")
    def finalizar_afiliacion(self, request, pk=None):
        org = self.organizacion(escritura=True)
        d = datos(request, {"afiliado": serializers.PrimaryKeyRelatedField(queryset=m.Afiliado.objects.filter(financiador=org)), "motivo": serializers.CharField(max_length=255),
                            "fecha": serializers.DateField(required=False), "motivo_baja_codigo": serializers.CharField(max_length=40, required=False, allow_blank=True),
                            "motivo_notificado": serializers.CharField(max_length=40, required=False, allow_blank=True)})
        if "motivo_baja_codigo" in d:
            d["motivo_codigo"] = d.pop("motivo_baja_codigo")
        return Response(s.AfiliadoSerializer(vigencias.finalizar_afiliacion(usuario=request.user, **d)).data)

    def _reglas_fin(self, org):
        descripciones = dict(m.CodigoFinanciador.objects.filter(financiador=org, tabla=fin_cobertura.TABLA_MOTIVOS, activo=True).values_list("codigo", "descripcion"))
        reglas = m.ReglaFinCobertura.objects.filter(financiador=org).select_related("creado_por", "cerrado_por")
        return s.ReglaFinCoberturaSerializer(reglas, many=True, context={"descripciones": descripciones}).data, descripciones

    @extend_schema(methods=["GET"], responses=OpenApiTypes.OBJECT)
    @extend_schema(methods=["POST"], request=OpenApiTypes.OBJECT, responses=s.ReglaFinCoberturaSerializer)
    @action(detail=True, methods=["get", "post"], url_path="reglas-fin-cobertura")
    def reglas_fin_cobertura(self, request, pk=None):
        org = self.organizacion(admin=request.method == "POST")
        if request.method == "POST":
            d = datos(request, {"regla": serializers.PrimaryKeyRelatedField(queryset=m.ReglaFinCobertura.objects.filter(financiador=org), required=False, allow_null=True),
                                "motivo": serializers.CharField(max_length=40, required=False, allow_blank=True, default=""),
                                "regimen": serializers.ChoiceField(choices=m.Afiliado._meta.get_field("regimen").choices, required=False, allow_blank=True, default=""),
                                "calculo": serializers.ChoiceField(choices=m.ReglaFinCobertura.CALCULOS),
                                "meses": serializers.IntegerField(min_value=0, max_value=120, required=False, default=0),
                                "vigente_desde": serializers.DateField(required=False), "motivo_cambio": serializers.CharField(max_length=255)})
            nueva = fin_cobertura.guardar_regla(usuario=request.user, financiador=org, **d)
            return Response(s.ReglaFinCoberturaSerializer(nueva, context={"descripciones": self._reglas_fin(org)[1]}).data, status=201)
        reglas, descripciones = self._reglas_fin(org)
        return Response({
            "reglas": reglas,
            "motivos": [{"codigo": c, "descripcion": t} for c, t in sorted(descripciones.items())],
            "regimenes": [{"valor": v, "etiqueta": e} for v, e in m.Afiliado._meta.get_field("regimen").choices],
            "calculos": [{"valor": v, "etiqueta": e} for v, e in m.ReglaFinCobertura.CALCULOS],
            "puede_editar": rol_financiador(request.user, org.pk) == "admin",
        })

    @extend_schema(request=OpenApiTypes.OBJECT, responses=s.ReglaFinCoberturaSerializer)
    @action(detail=True, methods=["post"], url_path="cerrar-regla-fin-cobertura")
    def cerrar_regla_fin_cobertura(self, request, pk=None):
        org = self.organizacion(admin=True)
        d = datos(request, {"regla": serializers.PrimaryKeyRelatedField(queryset=m.ReglaFinCobertura.objects.filter(financiador=org)),
                            "vigente_hasta": serializers.DateField(required=False), "motivo_cambio": serializers.CharField(max_length=255)})
        regla = fin_cobertura.cerrar_regla(usuario=request.user, **d)
        return Response(s.ReglaFinCoberturaSerializer(regla, context={"descripciones": self._reglas_fin(org)[1]}).data)

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path="precargar-reglas-fin-cobertura")
    def precargar_reglas_fin_cobertura(self, request, pk=None):
        org = self.organizacion(admin=True)
        d = datos(request, {"vigente_desde": serializers.DateField(required=False)})
        creadas = fin_cobertura.precargar_reglas_ostel(financiador=org, usuario=request.user, **d)
        return Response({"creadas": len(creadas), "reglas": self._reglas_fin(org)[0]})

    @action(detail=True, methods=["post"], url_path="reactivar-afiliacion")
    def reactivar_afiliacion(self, request, pk=None):
        org = self.organizacion(escritura=True)
        d = datos(request, {"afiliado": serializers.PrimaryKeyRelatedField(queryset=m.Afiliado.objects.filter(financiador=org)), "plan": serializers.PrimaryKeyRelatedField(queryset=m.Plan.objects.filter(financiador=org, activo=True), allow_null=True), "motivo": serializers.CharField(max_length=255)})
        return Response(s.AfiliadoSerializer(vigencias.reactivar_afiliacion(usuario=request.user, **d)).data)

    @extend_schema(methods=["GET"], responses=s.CatalogoSerializer(many=True))
    @extend_schema(methods=["POST"], request=s.CatalogoSerializer, responses=s.CatalogoSerializer)
    @action(detail=True, methods=["get", "post"])
    def catalogo(self, request, pk=None):
        self.organizacion()
        if request.method == "POST":
            if not plataforma(request.user):
                raise PermissionDenied("El catálogo común es administrado por plataforma.")
            d = datos(request, {k: serializers.CharField(max_length=n) for k, n in [("codigo", 60), ("nombre", 160), ("categoria", 80)]})
            item = m.PrestacionComun.objects.create(**d)
            return Response(s.CatalogoSerializer(item).data, status=201)
        qs = m.PrestacionComun.objects.filter(activo=True)
        if request.query_params.get("search"):
            texto = request.query_params["search"].strip()
            qs = qs.filter(Q(codigo__icontains=texto) | Q(nombre__icontains=texto) | Q(categoria__icontains=texto))
        return self.lista(qs, s.CatalogoSerializer)

    @extend_schema(methods=["GET"], responses=s.ReglaSerializer(many=True))
    @extend_schema(methods=["POST"], request=s.ReglaSerializer, responses=s.ReglaSerializer)
    @action(detail=True, methods=["get", "post"])
    def reglas(self, request, pk=None):
        org = self.organizacion(admin=request.method == "POST")
        if request.method == "GET":
            qs = m.ReglaCobertura.objects.filter(financiador=org)
            if request.query_params.get("plan"):
                plan_id = serializers.IntegerField(min_value=1).run_validation(request.query_params["plan"])
                qs = qs.filter(plan_id=plan_id)
            return self.lista(qs, s.ReglaSerializer)
        d = datos(request, {"plan": serializers.PrimaryKeyRelatedField(queryset=m.Plan.objects.filter(financiador=org), required=False, allow_null=True), "prestacion": serializers.PrimaryKeyRelatedField(queryset=m.PrestacionComun.objects.filter(activo=True), required=False, allow_null=True), "categoria": serializers.CharField(max_length=80, required=False, allow_blank=True, default=""), "porcentaje": serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100), "cupo": serializers.IntegerField(min_value=0, required=False, allow_null=True), "periodo": serializers.ChoiceField(choices=["mes", "anio"]), "vigente_desde": serializers.DateField(), "requiere_autorizacion": serializers.BooleanField(default=False), "sin_dictamen": serializers.BooleanField(default=False), "area_dictamen": serializers.ChoiceField(choices=[c for c, _ in m.AREAS_DICTAMEN], required=False, allow_blank=True, default="")})
        try:
            validar_dictamen_regla(d)
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages)
        if bool(d.get("prestacion")) == bool(d.get("categoria")):
            raise ValidationError("Elegí una prestación o una categoría del catálogo.")
        if d.get("categoria") and not m.PrestacionComun.objects.filter(categoria=d["categoria"], activo=True).exists():
            raise ValidationError("La categoría no pertenece al catálogo común.")
        if d["vigente_desde"] < timezone.localdate():
            raise ValidationError("Las reglas nuevas se aplican desde hoy o una fecha futura.")
        with transaction.atomic():
            regla = m.ReglaCobertura.objects.create(financiador=org, creado_por=request.user, **d)
            auditar(request.user, "version_regla", regla.pk, financiador=org)
        return Response(s.ReglaSerializer(regla).data, status=201)

    @extend_schema(methods=["GET"], responses=s.AfiliadoSerializer(many=True), parameters=parametros_padron())
    @extend_schema(methods=["POST"], request=s.AfiliadoSerializer, responses=s.AfiliadoSerializer)
    @action(detail=True, methods=["get", "post"])
    def padron(self, request, pk=None):
        org = self.organizacion(escritura=request.method == "POST")
        if request.method == "GET":
            qs = consultar_padron(financiador=org, parametros=request.query_params)
            auditar(request.user, "consultar_padron", org.pk, financiador=org)
            pagina = self.paginate_queryset(qs)
            return self.get_paginated_response(s.AfiliadoSerializer(pagina, many=True, context={"request": request}).data)
        d = datos(request, {"numero": serializers.CharField(max_length=80), "documento": serializers.CharField(max_length=80), "nombre": serializers.CharField(max_length=160), "plan": serializers.PrimaryKeyRelatedField(queryset=m.Plan.objects.filter(financiador=org), allow_null=True, required=False, default=None), "desde": serializers.DateField()})
        from . import padron
        if set(request.data) - set(padron.CAMPOS_EDITABLES) - {"desde", "revision", "motivo", "solo_crear"}:
            raise ValidationError("La petición contiene campos no admitidos para este recurso.")
        campos_nuevos = (*padron.CAMPOS_GENERALES, *padron.CAMPOS_GEOGRAFIA)
        nuevos = padron.campos_entrada(m.Afiliado, campos_nuevos, {k: v for k, v in request.data.items() if k in campos_nuevos}, controles=(), requerido=False)
        revision = serializers.IntegerField(min_value=1).run_validation(request.data["revision"]) if "revision" in request.data else None
        motivo = serializers.CharField(max_length=255).run_validation(request.data.get("motivo", "Alta de padrón"))
        solo_crear = serializers.BooleanField().run_validation(request.data.get("solo_crear", False))
        obj = padron.registrar_ficha(financiador=org, usuario=request.user, basicos=d, nuevos=nuevos, revision=revision, motivo=motivo, solo_crear=solo_crear)
        return Response(s.AfiliadoSerializer(obj).data, status=201)

    @extend_schema(responses={(200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"): OpenApiTypes.BINARY}, parameters=[*parametros_padron(), OpenApiParameter("formato", OpenApiTypes.STR, enum=["xlsx"])])
    @action(detail=True, methods=["get"], url_path="padron/exportar")
    def padron_exportar(self, request, pk=None):
        return exportar_padron(request, self.organizacion())

    @extend_schema(responses=FiltrosPadronSerializer)
    @action(detail=True, methods=["get"], url_path="padron/filtros")
    def padron_filtros(self, request, pk=None):
        return Response(configuracion_filtros(self.organizacion()))

    @extend_schema(methods=["GET"], responses={200: OpenApiResponse(
        response={"oneOf": [
            {"$ref": "#/components/schemas/VistaPadron"},
            {"type": "object", "nullable": True, "enum": [None]},
        ]},
        description="Vista personal o null cuando no hay una guardada o se está simulando.",
    )})
    @extend_schema(methods=["PUT"], request=VistaPadronSerializer, responses=VistaPadronSerializer)
    @action(detail=True, methods=["get", "put"], url_path="padron/vista", parser_classes=[JSONParser])
    def padron_vista(self, request, pk=None):
        # Guardar una preferencia no es editar el padrón: también aplica al auditor.
        org = self.organizacion()
        if getattr(request, "simulacion", None) is not None:
            if request.method == "PUT":
                raise PermissionDenied("No se puede guardar una vista personal durante una simulación.")
            return JsonResponse(None, safe=False)
        propias = m.VistaPadron.objects.filter(usuario=request.user, financiador=org)
        if request.method == "GET":
            vista = propias.first()
            return Response(VistaPadronSerializer(vista).data) if vista else JsonResponse(None, safe=False)
        entrada = VistaPadronSerializer(data=request.data, context={"financiador": org})
        entrada.is_valid(raise_exception=True)
        vista, _ = m.VistaPadron.objects.update_or_create(
            usuario=request.user, financiador=org, defaults=entrada.validated_data,
        )
        return Response(VistaPadronSerializer(vista).data)

    @extend_schema(methods=["GET"], responses=s.ConsumoSerializer(many=True))
    @extend_schema(methods=["POST"], request=s.ConsumoSerializer, responses=s.ConsumoSerializer)
    @action(detail=True, methods=["get", "post"])
    def consumos(self, request, pk=None):
        org = self.organizacion(escritura=request.method == "POST")
        if request.method == "GET":
            qs = m.ConsumoExterno.objects.filter(financiador=org)
            if request.query_params.get("search"):
                busqueda = request.query_params["search"].strip()
                qs = qs.filter(Q(referencia__icontains=busqueda) | Q(afiliado__nombre__icontains=busqueda) | Q(afiliado__numero__icontains=busqueda) | Q(prestacion__codigo__icontains=busqueda))
            auditar(request.user, "consultar_consumos_externos", org.pk, financiador=org)
            return self.lista(qs, s.ConsumoSerializer)
        d = datos(request, {"afiliado": serializers.PrimaryKeyRelatedField(queryset=m.Afiliado.objects.filter(financiador=org)), "prestacion": serializers.PrimaryKeyRelatedField(queryset=m.PrestacionComun.objects.all()), "fecha": serializers.DateField(), "cantidad": entero(), "referencia": serializers.CharField(max_length=120, required=False, allow_blank=True, default=""), "motivo_duplicado": serializers.CharField(max_length=255, required=False, allow_blank=True, default="")})
        obj = registrar_consumo_externo(financiador=org, usuario=request.user, **d)
        return Response(s.ConsumoSerializer(obj).data, status=201)

    @action(detail=True, methods=["post"], url_path="corregir-identidad")
    def corregir_identidad(self, request, pk=None):
        org = self.organizacion(escritura=True)
        d = datos(request, {"afiliado": serializers.PrimaryKeyRelatedField(queryset=m.Afiliado.objects.filter(financiador=org)), "numero": serializers.CharField(max_length=80), "documento": serializers.CharField(max_length=80), "motivo": serializers.CharField(max_length=255)})
        return Response(s.AfiliadoSerializer(corregir_identidad(usuario=request.user, **d)).data)

    @action(detail=True, methods=["get"])
    def actividad(self, request, pk=None):
        org = self.organizacion()
        return consultar_actividad(self, request, org)

    @staticmethod
    def _derecho_ficha(afiliado):
        """`derecho` follows the padrón rule; `estado` keeps its older vocabulary."""
        derecho = vigencias.derecho_padron(afiliado)
        # `estado` keeps its date-only meaning; only an inactive financier adds a value.
        if derecho == "financiador_inactivo":
            estado = derecho
        else:
            estado = ("finalizada" if afiliado.finalizado_en else
                      "futura" if afiliado.desde > timezone.localdate() else "vigente")
        return {"derecho": derecho, "estado": estado}

    def _afiliado_ficha(self, request, org):
        afiliado_id = entero().run_validation(request.query_params.get("afiliado"))
        return get_object_or_404(m.Afiliado.objects.select_related("plan", "financiador", "titular"), pk=afiliado_id, financiador=org)

    def _casos_historia(self, org, afiliado):
        # La selección actual es la más reciente sin hecho_revision, igual que clinica.afiliaciones().first().
        actual = m.AfiliacionCaso.objects.filter(caso_id=OuterRef("caso_id"), hecho_revision=None).order_by("-pk")
        convenios = vigencias.convenios_vigentes().filter(financiador=org).values("institucion_id")
        pendientes = actividad_visible(org).filter(afiliado=afiliado, acceso="pendiente_historico").values("caso_id")
        vigente = vigencias.tiene_cobertura(afiliado)[0]
        # Resolver la afiliación actual dentro del conjunto del afiliado evita
        # ejecutar subconsultas correlacionadas para todo el padrón de casos.
        candidatos = m.AfiliacionCaso.objects.filter(afiliado=afiliado, hecho_revision=None,
            estado__in=["verificada", "pendiente"]).annotate(
                ultima=Subquery(actual.values("pk")[:1]),
            ).filter(pk=F("ultima")).values("caso_id")
        alcanzados = Caso.objects.filter(pk__in=candidatos, ciudadano__isnull=False)
        if vigente:
            alcanzados = alcanzados.filter(Q(institucion_id__in=convenios) | Q(pk__in=pendientes))
        else:
            alcanzados = alcanzados.filter(pk__in=pendientes)
        return alcanzados.annotate(
            evoluciones_firmadas=Count("entradas_historia", filter=Q(
                entradas_historia__firmada=True,
                entradas_historia__historia__ciudadano_id=F("ciudadano_id")), distinct=True),
        ).select_related("institucion", "ciudadano").order_by("-creado", "-pk")

    def _cupos_ficha(self, afiliado):
        if not afiliado.cobertura_habilitada or not afiliado.plan_id or not afiliado.plan.activo:
            return []
        from types import SimpleNamespace
        from .cobertura import cantidades_periodo, periodo, regla_aplicable

        hoy, corte = timezone.localdate(), timezone.now()
        seleccion = SimpleNamespace(afiliado=afiliado, plan_id=afiliado.plan_id)
        reglas = m.ReglaCobertura.objects.filter(financiador=afiliado.financiador, plan_id__in=[afiliado.plan_id, None],
            cupo__isnull=False, vigente_desde__lte=hoy, creado__lte=corte)
        codigos = reglas.exclude(prestacion=None).values("prestacion_id")
        categorias = reglas.filter(prestacion=None).exclude(categoria="").values("categoria")
        prestaciones = m.PrestacionComun.objects.filter(activo=True).filter(Q(pk__in=codigos) | Q(categoria__in=categorias))
        resultado = []
        for prestacion in prestaciones:
            regla = regla_aplicable(seleccion, prestacion, hoy, corte)
            if not regla or regla.cupo is None:
                continue
            inicio, fin = periodo(hoy, regla.periodo)
            usado = cantidades_periodo(afiliado, prestacion, inicio, fin)
            resultado.append({"prestacion": {"codigo": prestacion.codigo, "nombre": prestacion.nombre},
                "tope": regla.cupo, "periodo": regla.periodo, "desde": inicio, "hasta_exclusivo": fin,
                "usado": usado, "disponible": max(0, regla.cupo - usado)})
        return resultado

    @action(detail=True, methods=["get"], url_path="ficha-historia-casos")
    def ficha_historia_casos(self, request, pk=None):
        org = self.organizacion()
        requerir_consultar_historia_clinica(request.user, org.pk)
        afiliado = self._afiliado_ficha(request, org)
        casos = list(self.paginate_queryset(self._casos_historia(org, afiliado)))
        convenios = set(vigencias.convenios_vigentes().filter(financiador=org).values_list("institucion_id", flat=True))
        vigente = vigencias.tiene_cobertura(afiliado)[0]
        with transaction.atomic():
            registrar_accesos(request, AccesoClinico.Tipo.FINANCIADOR, "financiadores-historia-casos",
                ({"ciudadano": caso.ciudadano, "institucion_id": caso.institucion_id,
                  "objeto_id": caso.pk, "resultados": 1} for caso in casos), estricto=True)
            auditar(request.user, "consultar_historia_clinica_casos", org.pk, financiador=org)
        return self.get_paginated_response([{
            "id": caso.pk, "institucion": {"id": caso.institucion_id, "nombre": caso.institucion.nombre},
            "creado": caso.creado, "estado": caso.estado,
            "acceso": "vigente" if vigente and caso.institucion_id in convenios else "pendiente_historico",
            "evoluciones_firmadas": caso.evoluciones_firmadas,
        } for caso in casos])

    @action(detail=True, methods=["post"], url_path="ficha-historia-evoluciones")
    def ficha_historia_evoluciones(self, request, pk=None):
        org = self.organizacion()
        requerir_consultar_historia_clinica(request.user, org.pk)
        d = datos(request, {"afiliado": entero(),
                            "caso": entero(), "motivo": serializers.CharField(min_length=10, max_length=200, trim_whitespace=True)})
        afiliado = get_object_or_404(m.Afiliado, pk=d["afiliado"], financiador=org)
        caso = get_object_or_404(self._casos_historia(org, afiliado), pk=d["caso"])
        entradas = list(EntradaHistoria.objects.filter(caso=caso, firmada=True,
            historia__ciudadano_id=caso.ciudadano_id).select_related("autor").order_by("fecha", "pk"))
        motivo = d["motivo"]
        prefijo = "entradas="
        bloques, bloque = [], []
        for entrada in entradas:
            candidato = ",".join([*bloque, str(entrada.pk)])
            if bloque and len(prefijo) + len(candidato) > 300:
                bloques.append(bloque)
                bloque = [str(entrada.pk)]
            else:
                bloque.append(str(entrada.pk))
        bloques.append(bloque)
        with transaction.atomic():
            registrar_accesos(request, AccesoClinico.Tipo.FINANCIADOR, "financiadores-evoluciones-caso",
                ({"ciudadano": caso.ciudadano, "institucion_id": caso.institucion_id,
                  "objeto_id": caso.pk, "resultados": len(ids), "motivo": motivo, "detalle": prefijo + ",".join(ids)}
                 for ids in bloques), estricto=True)
            auditar(request.user, "consultar_historia_clinica", org.pk, financiador=org, motivo=motivo)
        return Response([{"id": entrada.pk, "titulo": entrada.titulo, "contenido": entrada.contenido,
                          "fecha": entrada.fecha, "firmada_at": entrada.firmada_at,
                          "autor": entrada.autor.nombre_completo if entrada.autor_id else "",
                          "matricula": entrada.matricula} for entrada in entradas])

    @action(detail=True, methods=["get"], url_path="ficha-afiliado")
    def ficha_afiliado(self, request, pk=None):
        org = self.organizacion()
        afiliado = self._afiliado_ficha(request, org)
        filtros = FiltrosActividad(data=request.query_params.dict())
        filtros.is_valid(raise_exception=True)
        incluir_pagos = serializers.BooleanField().run_validation(request.query_params.get("pagos", False))
        if incluir_pagos and filtros.validated_data["formato"] == "csv":
            raise serializers.ValidationError({"pagos": "La consulta de pagos solo está disponible en JSON."})
        qs = con_importes(filtrar_actividad(
            actividad_visible(org).filter(afiliado=afiliado), filtros.validated_data,
        )).order_by("-fecha", "-pk")
        if filtros.validated_data["formato"] == "csv":
            return exportar_actividad(request, org, qs, recurso="financiadores-ficha-afiliado-csv",
                                     evento="exportar_ficha_afiliado", nombre=f"ficha-afiliado-{afiliado.pk}")
        pagina = list(self.paginate_queryset(qs))
        filas = [fila_actividad(reserva) for reserva in pagina]
        if incluir_pagos:
            from .consulta_derechos import pagos_por_reserva
            pagos = pagos_por_reserva(pagina)
            for fila in filas:
                fila["pago_financiador"] = pagos[fila["id"]]
        response = self.get_paginated_response(filas)
        response.data.update(
            afiliado={"id": afiliado.pk, "nombre": afiliado.nombre, "documento": afiliado.documento,
                      "numero": afiliado.numero, "plan": afiliado.plan_id,
                      "plan_nombre": afiliado.plan.nombre if afiliado.plan_id else None,
                      "desde": afiliado.desde, "finalizado_en": afiliado.finalizado_en,
                      "cobertura_habilitada": afiliado.cobertura_habilitada, "numero_interno": afiliado.numero_interno,
                      "fin_cobertura": vigencias.fin_cobertura_visible(afiliado, descripciones=vigencias.descripciones_motivos(org.pk)),
                      **self._derecho_ficha(afiliado)},
            resumen=resumen_actividad(qs), limite_exportacion=LIMITE_EXPORTACION,
            cupos=self._cupos_ficha(afiliado),
            historial=[{"tipo": h.tipo, "plan_nombre": h.plan.nombre if h.plan_id else None,
                        "numero": h.numero, "desde": h.desde, "motivo": h.motivo,
                        "registrado": h.registrado, "usuario_nombre": h.registrado_por.nombre_completo,
                        "motivo_baja_codigo": h.cambios.get("motivo_baja_codigo", {}).get("nuevo", ""),
                        "motivo_notificado": h.cambios.get("motivo_notificado", {}).get("nuevo", ""),
                        "fin_prestacional": h.cambios.get("fin_prestacional", {}).get("nuevo")}
                       for h in afiliado.historial.filter(Q(cambios={}) | Q(tipo="finalizacion") | Q(cambios__has_key="plan_id") | Q(cambios__has_key="desde")).select_related("plan", "registrado_por").order_by("-registrado", "-pk")[:20]],
        )
        with transaction.atomic():
            auditar_actividad(request, org, pagina, recurso="financiadores-ficha-afiliado")
            auditar(request.user, "consultar_afiliado", org.pk, financiador=org)
        return response

    @extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT,
                   description="Simulación sin efectos de negocio con afiliación actual. No autoriza atención ni pagos.")
    @action(detail=True, methods=["post"], url_path="simular-prestacion")
    def simular_prestacion(self, request, pk=None):
        from apps.finanzas.models import Prestacion
        from .consulta_derechos import simular_afiliado

        org = self.organizacion()
        hospitales = vigencias.convenios_vigentes().filter(financiador=org).values("institucion_id")
        vinculos = m.VinculoPrestacion.objects.filter(prestacion__institucion_id__in=hospitales,
                                                     prestacion__activo=True, comun__activo=True)
        d = datos(request, {
            "afiliado": serializers.PrimaryKeyRelatedField(queryset=m.Afiliado.objects.filter(financiador=org).select_related("plan", "financiador")),
            "prestacion": serializers.PrimaryKeyRelatedField(queryset=Prestacion.objects.filter(pk__in=vinculos.values("prestacion_id"))),
            "fecha": serializers.DateField(), "cantidad": serializers.IntegerField(min_value=1, max_value=100000),
        })
        prestacion = d.pop("prestacion")
        vinculo = vinculos.select_related("prestacion__institucion", "comun").get(prestacion=prestacion)
        resultado = simular_afiliado(vinculo=vinculo, **d)
        auditar(request.user, "simular_prestacion", d["afiliado"].pk, financiador=org)
        return Response(resultado)

    @action(detail=True, methods=["get"], url_path="ficha-afiliado-autorizaciones")
    def ficha_afiliado_autorizaciones(self, request, pk=None):
        from .api_autorizaciones import consulta_solicitudes

        org = self.organizacion()
        afiliado = self._afiliado_ficha(request, org)
        qs = consulta_solicitudes().filter(
            pk__in=solicitudes_visibles_financiador(org.pk).filter(afiliado=afiliado).values("pk"),
        ).order_by("-creado", "-pk")
        pendientes = serializers.BooleanField().run_validation(request.query_params.get("pendientes", False))
        if pendientes:
            qs = qs.filter(estado__in=m.SolicitudAutorizacion.ABIERTAS).order_by(F("plazo_respuesta").asc(nulls_last=True), "creado", "pk")
        pagina = list(self.paginate_queryset(qs))
        response = self.get_paginated_response(FichaAutorizacionSerializer(pagina, many=True).data)
        with transaction.atomic():
            from .autorizaciones import accesos_solicitudes
            registrar_accesos(request, AccesoClinico.Tipo.FINANCIADOR, "financiadores-ficha-afiliado",
                accesos_solicitudes(pagina), estricto=True)
            auditar(request.user, "consultar_afiliado", org.pk, financiador=org)
        return response

    @action(detail=True, methods=["get"])
    def aranceles(self, request, pk=None):
        from .cobertura import arancel_aplicable

        org = self.organizacion()
        convenios = {x.institucion_id: x for x in vigencias.convenios_vigentes().filter(financiador=org)}
        qs = m.VinculoPrestacion.objects.filter(prestacion__institucion_id__in=convenios, prestacion__activo=True, comun__activo=True).select_related("prestacion__institucion", "comun").order_by("prestacion__institucion__nombre", "prestacion__nombre", "pk")
        if request.query_params.get("search"):
            texto = request.query_params["search"].strip()
            qs = qs.filter(Q(prestacion__institucion__nombre__icontains=texto) | Q(prestacion__nombre__icontains=texto) | Q(comun__codigo__icontains=texto))
        corte = timezone.now()
        fecha = timezone.localtime(corte).date()
        items = []
        for vinculo in self.paginate_queryset(qs):
            prestacion = vinculo.prestacion
            convenio = convenios[prestacion.institucion_id]
            politica, excepcion, arancel = arancel_aplicable(prestacion=prestacion, convenio=convenio, fecha=fecha, corte=corte)
            estado = "politica_pendiente" if not politica else "sin_cobro" if not politica.cobrar else "arancel_pendiente" if arancel is None else "vigente"
            vigente_desde = excepcion.vigente_desde if excepcion else timezone.localtime(politica.vigente_desde).date() if politica else None
            items.append({
                "id": prestacion.pk, "convenio": convenio.pk, "hospital": prestacion.institucion.nombre,
                "prestacion": prestacion.nombre, "codigo": vinculo.comun.codigo,
                "arancel_general": str(politica.importe) if politica and politica.importe is not None else None,
                "arancel": "0.00" if estado == "sin_cobro" else str(arancel) if arancel is not None else None,
                "origen_arancel": "acordado_financiador" if excepcion and excepcion.importe is not None else "general_hospital",
                "retorno_arancel_general": bool(excepcion and excepcion.importe is None),
                "cobrar": bool(politica and politica.cobrar), "estado": estado,
                "vigente_desde": vigente_desde, "fecha_consulta": fecha,
            })
        auditar(request.user, "consultar_aranceles", org.pk, financiador=org)
        return self.get_paginated_response(items)

    @action(detail=True, methods=["post"], url_path="corregir-consumo")
    def corregir_consumo(self, request, pk=None):
        org = self.organizacion(escritura=True)
        d = datos(request, {"consumo": serializers.PrimaryKeyRelatedField(queryset=m.ConsumoExterno.objects.filter(financiador=org)), "cantidad": serializers.IntegerField(min_value=0, max_value=100000), "motivo": serializers.CharField(max_length=255)})
        return Response(s.ConsumoSerializer(corregir_consumo(usuario=request.user, **d)).data)

    @action(detail=True, methods=["get"])
    def instituciones(self, request, pk=None):
        self.organizacion()
        return Response(list(Institucion.objects.filter(activa=True, estado="activa").values("id", "nombre")))

    @extend_schema(methods=["GET"], responses=s.ConvenioSerializer(many=True))
    @extend_schema(methods=["POST"], request=OpenApiTypes.OBJECT, responses=s.ConvenioSerializer)
    @action(detail=True, methods=["get", "post"])
    def convenios(self, request, pk=None):
        org = self.organizacion(admin=request.method == "POST")
        if request.method == "GET":
            qs = m.Convenio.objects.filter(financiador=org).select_related("institucion")
            if request.query_params.get("estado"):
                estado = serializers.ChoiceField(choices=["activo", "propuesto", "cerrado", "todos"]).run_validation(request.query_params["estado"])
                if estado == "cerrado":
                    qs = qs.filter(estado__in=["finalizado", "rechazado"])
                elif estado != "todos":
                    qs = qs.filter(estado=estado)
            return self.lista(qs, s.ConvenioSerializer)
        d = datos(request, {"institucion": serializers.PrimaryKeyRelatedField(queryset=Institucion.objects.filter(activa=True))})
        obj = vigencias.proponer_convenio(usuario=request.user, financiador=org, origen="financiador", **d)
        return Response(s.ConvenioSerializer(obj).data, status=201)

    @action(detail=True, methods=["post"], url_path="aceptar-convenio")
    def aceptar_convenio(self, request, pk=None):
        org = self.organizacion(admin=True)
        d = datos(request, {"convenio": entero()})
        convenio = get_object_or_404(m.Convenio, pk=d["convenio"], financiador=org)
        convenio = vigencias.aceptar_convenio(usuario=request.user, convenio=convenio, origen="financiador")
        return Response(s.ConvenioSerializer(convenio).data)

    def _cerrar_convenio(self, request, rechazar=False):
        org = self.organizacion(admin=True)
        d = datos(request, {"convenio": serializers.PrimaryKeyRelatedField(queryset=m.Convenio.objects.filter(financiador=org)), "motivo": serializers.CharField(max_length=255)})
        obj = vigencias.cerrar_convenio(usuario=request.user, origen="financiador", rechazar=rechazar, **d)
        return Response(s.ConvenioSerializer(obj).data)

    @action(detail=True, methods=["post"], url_path="cerrar-convenio")
    def cerrar_convenio(self, request, pk=None):
        return self._cerrar_convenio(request)

    @action(detail=True, methods=["post"], url_path="rechazar-convenio")
    def rechazar_convenio(self, request, pk=None):
        return self._cerrar_convenio(request, rechazar=True)

    @action(detail=True, methods=["post"], url_path="plazo-autorizacion")
    def plazo_autorizacion(self, request, pk=None):
        org = self.organizacion(admin=True)
        d = datos(request, {"convenio": entero(), "plazo_autorizacion_horas": serializers.IntegerField(min_value=1, max_value=8760, allow_null=True), "motivo": serializers.CharField(max_length=255)})
        with transaction.atomic():
            convenio = get_object_or_404(m.Convenio.objects.select_for_update(), pk=d["convenio"], financiador=org)
            if convenio.estado not in ["propuesto", "activo"]:
                raise ValidationError("Un convenio cerrado conserva sus condiciones históricas.")
            convenio.plazo_autorizacion_horas = d["plazo_autorizacion_horas"]
            convenio.save(update_fields=["plazo_autorizacion_horas"])
            auditar(request.user, "plazo_autorizacion", convenio.pk, financiador=org, institucion=convenio.institucion, motivo=d["motivo"])
        return Response(s.ConvenioSerializer(convenio).data)

    @action(detail=True, methods=["get", "post"])
    def usuarios(self, request, pk=None):
        org = self.get_object()
        inicial = False
        try:
            requerir_financiador(request.user, org.pk, admin=True)
        except PermissionDenied:
            if request.method != "POST" or not puede_designar_admin_inicial(request.user, org.pk):
                raise
            inicial = True
        referencias = Q(usuario__email__iendswith=f"@{DOMINIO}") | Q(usuario__cuenta_referencia__isnull=False)
        if request.method == "GET":
            return Response([{"id": x.pk, "rol": x.rol, "perfil_surge": x.perfil_surge, "activo": x.activo, "email": x.usuario.email, "nombre": x.usuario.nombre, "resuelve_autorizaciones": x.resuelve_autorizaciones, "auditoria_medica": x.auditoria_medica, "acceso_padron_salud": x.acceso_padron_salud, "acceso_padron_cobranza": x.acceso_padron_cobranza, "tesoreria_proveedores": x.tesoreria_proveedores, "perfil_compras": x.perfil_compras, **{campo: getattr(x, campo) for campo in DESIGNACIONES_CIRCUITO}} for x in m.MembresiaFinanciador.objects.filter(financiador=org).exclude(referencias).select_related("usuario")])
        d = datos(request, {"email": serializers.EmailField(), "nombre": serializers.CharField(max_length=120), "rol": serializers.ChoiceField(choices=["admin", "operador", "auditor"]), "activo": serializers.BooleanField(default=True), "resuelve_autorizaciones": serializers.BooleanField(required=False), "perfil_surge": serializers.ChoiceField(choices=["medico", "externo"], allow_blank=True, required=False), "auditoria_medica": serializers.BooleanField(required=False), "acceso_padron_salud": serializers.BooleanField(required=False), "acceso_padron_cobranza": serializers.BooleanField(required=False), "tesoreria_proveedores": serializers.BooleanField(required=False), "perfil_compras": serializers.ChoiceField(choices=m.PerfilCompras.choices, allow_blank=True, required=False), **{campo: serializers.BooleanField(required=False) for campo in DESIGNACIONES_CIRCUITO}})
        if d["rol"] == "auditor" and d.get("resuelve_autorizaciones"):
            raise ValidationError("El rol auditor conserva lectura. Para resolver, designá un operador o administrador explícitamente.")
        existente = Usuario.objects.filter(email__iexact=d["email"]).first()
        if d["email"].lower().endswith(f"@{DOMINIO}") or es_cuenta_referencia(existente):
            raise ValidationError("Las cuentas de referencia se gestionan desde la preparación de simulación.")
        with transaction.atomic():
            # Serializa designaciones sin impedir que una escritura protegida
            # confirme su auditoría antes de liberar la membresía.
            m.Financiador.objects.select_for_update(no_key=True).get(pk=org.pk)
            if inicial:
                # El bloqueo también serializa dos intentos de alta inicial.
                if not puede_designar_admin_inicial(request.user, org.pk):
                    raise PermissionDenied("La organización ya tiene un administrador activo.")
                designaciones = ("perfil_surge", "auditoria_medica", "resuelve_autorizaciones", "acceso_padron_salud", "acceso_padron_cobranza", "tesoreria_proveedores", "perfil_compras", *DESIGNACIONES_CIRCUITO)
                if d["rol"] != "admin" or not d["activo"] or any(campo in d for campo in designaciones):
                    raise PermissionDenied("Plataforma sólo puede designar el administrador inicial sin designaciones adicionales.")
                if existente and (not existente.is_active or plataforma(existente)):
                    raise PermissionDenied("El administrador inicial debe ser una cuenta activa propia del financiador.")
                if existente and m.MembresiaFinanciador.objects.filter(
                    financiador=org, usuario=existente,
                ).filter(~Q(perfil_surge="") | Q(auditoria_medica=True) | Q(resuelve_autorizaciones=True) | Q(acceso_padron_salud=True) | Q(acceso_padron_cobranza=True) | Q(tesoreria_proveedores=True) | ~Q(perfil_compras="") | Q(auditoria_administrativa=True) | Q(auditoria_odontologica=True) | Q(auditoria_servicio_social=True) | Q(auditoria_gerencia=True) | Q(reintegros_mesa=True) | Q(reintegros_autorizacion=True) | Q(reintegros_liquidacion=True)).exists():
                    raise PermissionDenied("La designación inicial no modifica membresías con permisos especiales.")
            if any(campo in d for campo in ("perfil_surge", "auditoria_medica", "acceso_padron_salud", "acceso_padron_cobranza", "tesoreria_proveedores", "perfil_compras", *DESIGNACIONES_CIRCUITO)):
                from .permisos import requerir_admin_real
                requerir_admin_real(request.user, org.pk)
            if d.get("perfil_compras") and (d["rol"] == "auditor" or (existente and plataforma(existente))):
                raise ValidationError("Compras y Gerencia requieren un operador o administrador del financiador.")
            if d.get("tesoreria_proveedores") and (d["rol"] == "auditor" or (existente and plataforma(existente))):
                raise ValidationError("Tesorería requiere un operador o administrador del financiador.")
            if d.get("auditoria_medica") and existente and (existente.is_superuser or plataforma(existente)):
                raise ValidationError("Las cuentas de plataforma no reciben designación de Auditoría Médica.")
            if any(d.get(campo) for campo in DESIGNACIONES_CIRCUITO) and existente and (existente.is_superuser or plataforma(existente)):
                raise ValidationError("Las cuentas de plataforma no reciben designaciones de áreas.")
            user, nuevo = Usuario.objects.get_or_create(email=d["email"], defaults={"nombre": d["nombre"]})
            if nuevo:
                user.set_unusable_password()
                user.save(update_fields=["password"])
            anterior = m.MembresiaFinanciador.objects.filter(financiador=org, usuario=user, activo=True, rol="admin").first()
            if anterior and (d["rol"] != "admin" or not d["activo"]) and not m.MembresiaFinanciador.objects.filter(financiador=org, activo=True, rol="admin").exclude(referencias).exclude(pk=anterior.pk).exists():
                raise ValidationError("Designá otro administrador antes de retirar este acceso.")
            membresia, _ = m.MembresiaFinanciador.objects.get_or_create(financiador=org, usuario=user, defaults={"rol": d["rol"], "activo": d["activo"], "creo_cuenta": nuevo})
            membresia.rol, membresia.activo = d["rol"], d["activo"]
            membresia.resuelve_autorizaciones = d.get("resuelve_autorizaciones", membresia.resuelve_autorizaciones) if d["rol"] != "auditor" else False
            for campo in ("auditoria_medica", "acceso_padron_salud", "acceso_padron_cobranza", "tesoreria_proveedores", "perfil_compras", *DESIGNACIONES_CIRCUITO):
                if campo in d:
                    setattr(membresia, campo, d[campo])
            if d["rol"] == "auditor":
                membresia.tesoreria_proveedores = False
                membresia.perfil_compras = ""
            membresia.perfil_surge = d.get("perfil_surge", membresia.perfil_surge)
            if membresia.perfil_surge and (
                membresia.rol != "auditor" or plataforma(user) or any(getattr(membresia, campo) for campo in (
                    "auditoria_medica", "acceso_padron_salud", "acceso_padron_cobranza", *DESIGNACIONES_CIRCUITO,
                ))
            ):
                raise ValidationError("El perfil exclusivo de SURGE requiere el rol Auditoría sin otras designaciones.")
            membresia.save(update_fields=["perfil_surge", "rol", "activo", "resuelve_autorizaciones", "auditoria_medica", "acceso_padron_salud", "acceso_padron_cobranza", "tesoreria_proveedores", "perfil_compras", *DESIGNACIONES_CIRCUITO])
            motivo_membresia = f"rol={membresia.rol}; activo={membresia.activo}; resuelve_autorizaciones={membresia.resuelve_autorizaciones}; acceso_padron_salud={membresia.acceso_padron_salud}; acceso_padron_cobranza={membresia.acceso_padron_cobranza}"
            if "perfil_surge" in d:
                motivo_membresia += f"; perfil_surge={membresia.perfil_surge or 'general'}"
            if "auditoria_medica" in d:
                motivo_membresia += f"; auditoria_medica={membresia.auditoria_medica}"
            if "tesoreria_proveedores" in d:
                motivo_membresia += f"; tesoreria_proveedores={membresia.tesoreria_proveedores}"
            areas = "; ".join(
                f"{campo}={getattr(membresia, campo)}" for campo in DESIGNACIONES_CIRCUITO if campo in d
            )
            if areas:
                # El formulario completo puede superar los 255 caracteres del registro.
                limite = m.EventoCobertura._meta.get_field("motivo").max_length
                if len(motivo_membresia) + len(areas) + 2 <= limite:
                    motivo_membresia += "; " + areas
                else:
                    auditar(request.user, "designaciones_financiador", membresia.pk, financiador=org, motivo=areas)
            if "perfil_compras" in d:
                auditar(request.user, "designar_perfil_compras", membresia.pk, financiador=org,
                         motivo=f"Perfil de Compras: {membresia.perfil_compras or 'sin designación'}")
            auditar(request.user, "membresia_financiador", membresia.pk, financiador=org, motivo=motivo_membresia)
        respuesta = {"id": membresia.pk, "email": user.email, "nombre": user.nombre, "rol": membresia.rol, "perfil_surge": membresia.perfil_surge, "resuelve_autorizaciones": membresia.resuelve_autorizaciones, "auditoria_medica": membresia.auditoria_medica, "acceso_padron_salud": membresia.acceso_padron_salud, "acceso_padron_cobranza": membresia.acceso_padron_cobranza, "tesoreria_proveedores": membresia.tesoreria_proveedores, "perfil_compras": membresia.perfil_compras, **{campo: getattr(membresia, campo) for campo in DESIGNACIONES_CIRCUITO}}
        if membresia.creo_cuenta and membresia.activo and not user.has_usable_password():
            uid = urlsafe_base64_encode(str(user.pk).encode())
            respuesta["activacion"] = f"/financiadores/activar?uid={uid}&token={default_token_generator.make_token(user)}"
        return Response(respuesta, status=201)

    @action(detail=False, methods=["post"], permission_classes=[AllowAny])
    def activar(self, request):
        d = datos(request, {"uid": serializers.CharField(max_length=100), "token": serializers.CharField(max_length=200), "password": serializers.CharField(max_length=128)})
        try:
            user = Usuario.objects.get(pk=force_str(urlsafe_base64_decode(d["uid"])))
        except (ValueError, TypeError, OverflowError, Usuario.DoesNotExist):
            raise ValidationError("El enlace de activación no es válido.")
        with transaction.atomic():
            user = Usuario.objects.select_for_update().get(pk=user.pk)
            if user.has_usable_password() or not user.is_active or not default_token_generator.check_token(user, d["token"]):
                raise ValidationError("El enlace de activación no es válido o ya fue utilizado.")
            validate_password(d["password"], user)
            user.set_password(d["password"])
            user.save(update_fields=["password"])
        return Response({"detail": "La cuenta está activa. Ya podés iniciar sesión."})

    @extend_schema(methods=["GET"], responses=s.ImportacionSerializer(many=True))
    @extend_schema(methods=["POST"], request={"multipart/form-data": {"type": "object", "required": ["archivo", "tipo", "clave"], "properties": {"archivo": {"type": "string", "format": "binary"}, "tipo": {"type": "string", "enum": ["padron", "consumos"]}, "clave": {"type": "string", "format": "uuid"}}}}, responses=s.ImportacionSerializer)
    @action(detail=True, methods=["get", "post"])
    def importaciones(self, request, pk=None):
        org = self.organizacion(escritura=request.method == "POST")
        if request.method == "GET":
            qs = m.Importacion.objects.filter(financiador=org).exclude(tipo="novedades").order_by("-pk")
            if request.query_params.get("tipo"):
                qs = qs.filter(tipo=request.query_params["tipo"])
            pagina = self.paginate_queryset(qs)
            auditar(request.user, "consultar_importaciones", org.pk, financiador=org)
            return self.get_paginated_response(s.ImportacionSerializer(pagina, many=True).data)
        exigir_cupo(request, "importacion")
        from .importaciones import previsualizar_importacion
        d = datos(request, {"archivo": serializers.FileField(), "tipo": serializers.ChoiceField(choices=["padron", "consumos"]), "clave": serializers.UUIDField(),
            "cobertura_habilitada": serializers.BooleanField(required=False, default=None, allow_null=True)})
        obj = previsualizar_importacion(financiador=org, usuario=request.user, **d)
        return Response(s.ImportacionSerializer(obj).data, status=201)

    @extend_schema(
        request={"multipart/form-data": {"type": "object", "required": ["archivo"],
                 "properties": {"archivo": {"type": "string", "format": "binary"}}}},
        responses=OpenApiTypes.OBJECT,
    )
    @action(detail=True, methods=["post"], url_path="prevalidar-ostel")
    def prevalidar_ostel(self, request, pk=None):
        """Revisión técnica efímera, sin crear lote ni devolver datos nominales."""
        from collections import Counter
        from dataclasses import asdict
        from .ostel_prevalidacion import ArchivoOstelInvalido, COLUMNAS, MAX_BYTES, OPCIONALES, prevalidar_ostel

        org = self.organizacion(escritura=True)
        archivo = datos(request, {"archivo": serializers.FileField()})["archivo"]
        if not archivo.name.lower().endswith(".xlsx"):
            raise ValidationError({"archivo": "Sólo se admiten archivos .xlsx."})
        if archivo.size > MAX_BYTES:
            raise ValidationError({"archivo": "El archivo supera el máximo de 5 MiB."})
        try:
            resultado = prevalidar_ostel(archivo.read(MAX_BYTES + 1))
        except ArchivoOstelInvalido as exc:
            raise ValidationError({"archivo": str(exc)}) from None
        # Auditar únicamente la operación y su ámbito; nunca nombre, celdas ni archivo.
        auditar(request.user, "prevalidar_ostel", org.pk, financiador=org)
        limite_detalle = 500
        response = Response({
            "resumen": resultado.resumen,
            # Formato completo (40 columnas); CUILTIT y MOROSO son opcionales.
            "columnas": COLUMNAS,
            "columnas_opcionales": OPCIONALES,
            "anomalias_por_codigo": dict(Counter(a.codigo for a in resultado.anomalias)),
            "anomalias": [asdict(a) for a in resultado.anomalias[:limite_detalle]],
            "detalle_truncado": len(resultado.anomalias) > limite_detalle,
            "limite_detalle": limite_detalle,
        })
        response["Cache-Control"] = "private, no-store"
        return response

    @action(detail=True, methods=["post"], url_path="previsualizar-ostel")
    def previsualizar_ostel(self, request, pk=None):
        from .ostel_importacion import previsualizar
        org = self.organizacion(escritura=True)
        d = datos(request, {"archivo": serializers.FileField(), "clave": serializers.UUIDField(),
            "fuente": serializers.ChoiceField(choices=["base", "bajas"], default="base"),
            "cobertura_habilitada": serializers.BooleanField(required=False, default=None, allow_null=True)})
        lote = previsualizar(financiador=org, usuario=request.user, **d)
        response = Response(s.ImportacionSerializer(lote).data)
        response["Cache-Control"] = "private, no-store"
        return response

    @extend_schema(
        request={"application/json": {"type": "object", "required": ["importacion", "grupos", "motivo"], "properties": {
            "importacion": {"type": "integer", "minimum": 1},
            "grupos": {"type": "array", "minItems": 1, "items": {"type": "string", "enum": ["alta", "modificacion", "baja", "reingreso"]}},
            "motivo": {"type": "string", "maxLength": 255},
            "confirmar_bajas": {"type": "boolean", "default": False}}}},
        responses=s.ImportacionSerializer,
    )
    @action(detail=True, methods=["post"], url_path="aplicar-ostel")
    def aplicar_ostel(self, request, pk=None):
        """Aplica el padrón mensual por grupos (#219): hasta 100 filas por llamada."""
        from .ostel_importacion import aplicar
        org = self.organizacion(escritura=True)
        d = datos(request, {
            "importacion": serializers.PrimaryKeyRelatedField(queryset=m.Importacion.objects.filter(financiador=org, tipo="padron")),
            "grupos": serializers.ListField(child=serializers.ChoiceField(choices=["alta", "modificacion", "baja", "reingreso"]),
                                            allow_empty=False, max_length=4),
            "motivo": serializers.CharField(max_length=255),
            "confirmar_bajas": serializers.BooleanField(default=False),
        })
        lote = aplicar(usuario=request.user, **d)
        response = Response(s.ImportacionSerializer(lote).data)
        response["Cache-Control"] = "private, no-store"
        return response

    @action(detail=True, methods=["post"], url_path="subsanar-ostel")
    def subsanar_ostel(self, request, pk=None):
        from .ostel_importacion import subsanar
        org = self.organizacion(escritura=True)
        d = datos(request, {
            "importacion": serializers.PrimaryKeyRelatedField(queryset=m.Importacion.objects.filter(financiador=org)),
            "fila": serializers.IntegerField(min_value=1), "revision": serializers.IntegerField(min_value=1),
            "datos": serializers.DictField(child=serializers.CharField(max_length=160, allow_blank=True)),
            "motivo": serializers.CharField(max_length=255),
            "accion": serializers.ChoiceField(choices=["corregir", "omitir"], default="corregir"),
            "ficha": serializers.DictField(child=serializers.CharField(max_length=254, allow_blank=True), required=False),
        })
        lote = subsanar(usuario=request.user, **d)
        response = Response(s.ImportacionSerializer(lote).data)
        response["Cache-Control"] = "private, no-store"
        return response

    @action(detail=True, methods=["post"], url_path="subsanar-importacion")
    def subsanar_importacion(self, request, pk=None):
        from .importaciones import subsanar_importacion
        org = self.organizacion(escritura=True)
        exigir_cupo(request, "importacion")
        d = datos(request, {
            "importacion": serializers.PrimaryKeyRelatedField(queryset=m.Importacion.objects.filter(financiador=org)),
            "fila": serializers.IntegerField(min_value=1), "revision": serializers.IntegerField(min_value=1),
            "valores": serializers.ListField(child=serializers.CharField(max_length=300, allow_blank=True), required=False),
            "motivo": serializers.CharField(max_length=255),
            "accion": serializers.ChoiceField(choices=["corregir", "omitir"], default="corregir"),
        })
        lote = subsanar_importacion(usuario=request.user, **d)
        response = Response(s.ImportacionSerializer(lote).data)
        response["Cache-Control"] = "private, no-store"
        return response

    @action(detail=True, methods=["post"], url_path="confirmar-importacion")
    def confirmar_importacion(self, request, pk=None):
        org = self.organizacion(escritura=True)
        from .importaciones import aplicar_importacion
        entrada = s.ConfirmarImportacionSerializer(data=request.data)
        entrada.fields["importacion"] = serializers.PrimaryKeyRelatedField(queryset=m.Importacion.objects.filter(financiador=org))
        entrada.is_valid(raise_exception=True)
        d = entrada.validated_data
        modo = d.pop("modo_respuesta")
        huella = d.pop("huella_lote", None)
        motivo = d.pop("motivo", None)
        if modo == "completa":
            obj = aplicar_importacion(usuario=request.user, motivo=motivo, **d)
            return Response(s.ImportacionSerializer(obj).data)
        if d["importacion"].version != 3:
            raise ValidationError("La respuesta acotada corresponde sólo al formato OSTEL.")
        from .importacion_respuesta import confirmar_con_cambios
        obj = confirmar_con_cambios(importacion=d["importacion"], usuario=request.user, huella_cliente=huella, motivo=motivo)
        serializer = s.ImportacionCambiosSerializer if obj.modo_respuesta == "cambios" else s.ImportacionRespuestaCompletaSerializer
        response = Response(serializer(obj).data)
        response["Cache-Control"] = "private, no-store"
        return response

    def archivo(self, contenido, nombre, org, accion, objeto):
        auditar(self.request.user, accion, objeto, financiador=org)
        response = HttpResponse(contenido, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = f'attachment; filename="{nombre}.xlsx"'
        response["Cache-Control"] = "private, no-store"
        return response

    @action(detail=True, methods=["get"])
    def plantilla(self, request, pk=None):
        org = self.organizacion(escritura=True)
        from .formatos_importacion import generar_plantilla_formato
        tipo = request.query_params.get("tipo", "consumos")
        version = serializers.IntegerField(min_value=1, max_value=2).run_validation(request.query_params.get("version", 1))
        contenido, nombre = generar_plantilla_formato(
            request.query_params.get("formato", "sistema"),
            financiador=org, usuario=request.user, tipo=tipo, version=version,
        )
        return self.archivo(contenido, nombre, org, "descargar_plantilla", tipo)

    @action(detail=True, methods=["get"])
    def rechazos(self, request, pk=None):
        org = self.organizacion()
        from .importaciones import descargar_rechazadas
        obj = get_object_or_404(m.Importacion, pk=request.query_params.get("importacion"), financiador=org)
        return self.archivo(descargar_rechazadas(importacion=obj, usuario=request.user), "filas-para-corregir", org, "descargar_rechazos", obj.pk)

    @action(detail=True, methods=["post"], url_path="anotar-importacion")
    def anotar_importacion(self, request, pk=None):
        """Devuelve el archivo recibido con comentarios en las celdas con error; no lo guarda.

        Sin `importacion` marca las anomalías que rechazaron un archivo OSTEL;
        con un lote, sus filas con errores (OSTEL o plantilla del sistema)."""
        from .anotaciones import anotar_ostel, anotar_sistema
        from .ostel_prevalidacion import MAX_BYTES
        org = self.organizacion(escritura=True)
        d = datos(request, {
            "archivo": serializers.FileField(),
            "importacion": serializers.PrimaryKeyRelatedField(queryset=m.Importacion.objects.filter(financiador=org), required=False),
        })
        archivo, lote = d["archivo"], d.get("importacion")
        if not archivo.name.lower().endswith(".xlsx") or archivo.size > MAX_BYTES:
            raise ValidationError({"archivo": "Sólo se admiten archivos .xlsx de hasta 5 MiB."})
        contenido = archivo.read(MAX_BYTES + 1)
        if lote is not None and lote.version != 3:
            resultado = anotar_sistema(financiador=org, usuario=request.user, contenido=contenido, lote=lote)
        else:
            resultado = anotar_ostel(financiador=org, usuario=request.user, contenido=contenido, lote=lote)
        # Auditar sólo la operación y el lote; nunca el nombre ni las celdas.
        return self.archivo(resultado, "archivo-con-comentarios", org, "anotar_importacion", lote.pk if lote else org.pk)

    @action(detail=True, methods=["get"])
    def resumen(self, request, pk=None):
        org = self.organizacion()
        return Response({"planes": m.Plan.objects.filter(financiador=org).count(), "afiliados": m.Afiliado.objects.filter(financiador=org).count(), "consumos": m.ConsumoExterno.objects.filter(financiador=org).count(), "discrepancias": actividad_visible(org).filter(discrepancia=True).count()})
