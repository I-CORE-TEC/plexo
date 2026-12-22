"""Ingreso de SURGE desde una cuenta con identidad validada en /mi."""

import re

from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from apps.auditoria.models import AccesoClinico
from apps.financiadores.prescripciones_autorizacion import almacenamiento
from apps.portal.autenticacion import IdentidadValidada
from apps.portal.limites import limites
from apps.portal.red import patron_documento
from apps.portal.views import _ConCuenta
from apps.portal.views_datos import afiliaciones_de

from .configuracion import items_prestacion
from .estados import historial, opciones_apelacion, responder
from .models import AdjuntoSurge, PrestacionSurge, SolicitudSurge, VersionPrestacionSurge, VersionRequisitosSurge
from .solicitudes import (
    documentos_reutilizables, expediente_para_pedido, formatos_respuesta, presentar, requisitos_certificado, validar_adjuntos_respuesta,
)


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

    @extend_schema(
        operation_id="surge_validar_afiliacion",
        tags=["SURGE"],
        request=IngresoSurgeSerializer,
        responses=OpenApiTypes.OBJECT,
    )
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


class FormularioSurgeSerializer(IngresoSurgeSerializer):
    expediente_anterior_id = serializers.IntegerField(min_value=1, required=False)


@method_decorator(never_cache, name="dispatch")
class FormularioSurgeView(IngresoSurgeView):
    throttle_classes = limites(ip="portal_surge_formulario_ip", cuenta="portal_surge_formulario_cuenta")

    @extend_schema(
        operation_id="surge_obtener_formulario_afiliado",
        tags=["SURGE"],
        request=FormularioSurgeSerializer,
        responses=OpenApiTypes.OBJECT,
    )
    def post(self, request, prestacion_id):
        serializer = FormularioSurgeSerializer(data=request.data)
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
        anterior = expediente_para_pedido(
            id_anterior=serializer.validated_data.get("expediente_anterior_id"),
            cuenta=request.user, afiliacion=afiliacion, version=version,
        )
        reutilizables = documentos_reutilizables(anterior, version, requisitos)
        previas = {}
        if anterior and anterior.version_id == version.pk and anterior.requisitos_id == (requisitos.pk if requisitos else None):
            previas = {
                clave: valor for clave, valor in anterior.respuestas.items()
                if clave.startswith("campo_") and clave != "campo_pedido" and valor is not None
            }
        return Response({
            "nombre": prestacion.nombre,
            "version": version.numero,
            "version_id": version.pk,
            "requisitos_id": requisitos.pk if requisitos else None,
            "expediente_anterior": {"id": anterior.pk, "numero": f"SUR-{anterior.pk}"} if anterior else None,
            "respuestas_previas": previas,
            "campos": [
                {
                    clave: campo[clave]
                    for clave in ("clave", "tipo", "etiqueta", "ayuda", "obligatorio", "opciones",
                                  "minimo", "maximo", "grupo", "visible_si")
                    if clave in campo
                }
                for campo in config.campos if campo["responsable"] == "afiliado"
            ],
            "items": [
                {
                    "clave": item["clave"], "nombre": item.get("nombre") or item["clave"],
                    "disciplina": item.get("disciplina", ""), "pide_profesional": bool(item.get("pide_profesional")),
                }
                for item in items_prestacion(config)
            ],
            "documentos": [
                {
                    clave: documento[clave]
                    for clave in ("clave", "etiqueta", "formatos", "obligatorio", "limite_mb", "grupo", "visible_si")
                    if clave in documento
                } | {"reutilizable": "documento_" + documento["clave"] in reutilizables}
                for documento in config.documentos
            ],
        })


class PresentacionSerializer(FormularioSurgeSerializer):
    version_id = serializers.IntegerField(min_value=1)
    requisitos_id = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    clave_envio = serializers.UUIDField()


def _adjuntos_internos(solicitud):
    return {adjunto.pk for adjunto in solicitud.adjuntos.all() if adjunto.clave.startswith("auditoria_")}


def _resumen(solicitud):
    return {
        "id": solicitud.pk,
        "numero": f"SUR-{solicitud.pk}",
        "prestacion": solicitud.version.prestacion.nombre,
        "prestacion_id": solicitud.version.prestacion_id,
        "admite_pedido_adicional": (
            solicitud.estado == SolicitudSurge.Estado.ACEPTADO
            and solicitud.version.categoria != VersionPrestacionSurge.Categoria.MEDICAMENTO
        ),
        "expediente_anterior": f"SUR-{solicitud.expediente_anterior_id}" if solicitud.expediente_anterior_id else None,
        "estado": solicitud.get_estado_display(),
        "estado_codigo": solicitud.estado,
        "plazo_afiliado": solicitud.plazo_afiliado,
        "autorizada_desde": solicitud.autorizada_desde, "autorizada_hasta": solicitud.autorizada_hasta,
        "plazo_auditoria": solicitud.plazo_auditoria,
        "adjuntos": [{"id": adjunto.pk, "nombre": adjunto.nombre} for adjunto in solicitud.adjuntos.all() if not adjunto.clave.startswith("auditoria_")],
    }


@method_decorator(never_cache, name="dispatch")
class SolicitudesSurgeView(_ConCuenta):
    permission_classes = [IdentidadValidada]
    throttle_classes = limites(ip="portal_surge_formulario_ip", cuenta="portal_surge_formulario_cuenta")

    @extend_schema(
        operation_id="surge_listar_solicitudes_afiliado",
        tags=["SURGE"],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request):
        solicitudes = (
            SolicitudSurge.objects.filter(cuenta=request.user)
            .select_related("version__prestacion").prefetch_related("adjuntos")[:100]
        )
        return Response([_resumen(solicitud) for solicitud in solicitudes])

    @extend_schema(
        operation_id="surge_presentar_solicitud",
        tags=["SURGE"],
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT, 201: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        datos = request.POST if request.FILES else request.data
        entrada = PresentacionSerializer(data=datos)
        entrada.is_valid(raise_exception=True)
        valores = entrada.validated_data
        afiliacion = afiliacion_para_surge(request.user, valores["documento"], valores["numero_afiliado"])
        version = get_object_or_404(VersionPrestacionSurge, pk=valores["version_id"], publicada_en__isnull=False)
        requisitos_id = valores.get("requisitos_id")
        requisitos = None
        if requisitos_id is not None:
            requisitos = get_object_or_404(
                VersionRequisitosSurge, pk=requisitos_id, base=version, financiador=afiliacion.financiador,
                publicada_en__isnull=False,
            )
        vencimientos = {}
        for clave in request.FILES:
            if len(request.FILES.getlist(clave)) != 1:
                raise serializers.ValidationError({clave: "Solo se admite un archivo por requisito."})
            if datos.get("vence_" + clave):
                vencimientos[clave] = serializers.DateField().run_validation(datos["vence_" + clave])
        solicitud, creada = presentar(
            cuenta=request.user, afiliacion=afiliacion, version=version, requisitos=requisitos,
            clave_envio=valores["clave_envio"], datos=datos, archivos=request.FILES, vencimientos=vencimientos,
            id_anterior=valores.get("expediente_anterior_id"),
        )
        return Response(_resumen(solicitud), status=201 if creada else 200)


@method_decorator(never_cache, name="dispatch")
class AdjuntoSurgeView(_ConCuenta):
    permission_classes = [IdentidadValidada]

    @extend_schema(
        operation_id="surge_descargar_adjunto_afiliado",
        tags=["SURGE"],
        responses=OpenApiTypes.BINARY,
    )
    def get(self, request, adjunto_id):
        adjunto = get_object_or_404(
            AdjuntoSurge.objects.exclude(clave__startswith="auditoria_"),
            pk=adjunto_id, solicitud__cuenta=request.user,
        )
        try:
            archivo = almacenamiento().open(adjunto.ruta, "rb")
        except FileNotFoundError as error:
            raise NotFound("El adjunto ya no está disponible.") from error
        try:
            AccesoClinico.objects.create(
                cuenta_paciente=request.user, tipo=AccesoClinico.Tipo.PACIENTE,
                recurso="surge-adjuntos", objeto_id=str(adjunto.pk), detalle="Descarga desde SURGE",
            )
        except Exception:
            archivo.close()
            raise
        respuesta = FileResponse(archivo, as_attachment=True, filename=adjunto.nombre, content_type=adjunto.content_type)
        respuesta["X-Content-Type-Options"] = "nosniff"
        return respuesta


class CertificadoRespuestaSerializer(serializers.Serializer):
    indice = serializers.IntegerField(min_value=0)
    clave = serializers.CharField(max_length=160)
    vencimiento = serializers.DateField()


class RespuestaAfiliadoSerializer(serializers.Serializer):
    certificados = serializers.JSONField(required=False)
    item_apelado = serializers.CharField(required=False, max_length=120)
    accion = serializers.ChoiceField(choices=["reenviar", "confirmar", "apelar"])
    motivo = serializers.CharField(required=False, allow_blank=True, max_length=2000)


@method_decorator(never_cache, name="dispatch")
class DetalleSolicitudSurgeView(_ConCuenta):
    permission_classes = [IdentidadValidada]
    throttle_classes = limites(ip="portal_surge_formulario_ip", cuenta="portal_surge_formulario_cuenta")

    @extend_schema(
        operation_id="surge_detalle_solicitud_afiliado",
        tags=["SURGE"],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request, solicitud_id):
        solicitud = get_object_or_404(
            SolicitudSurge.objects.filter(cuenta=request.user).select_related("version__prestacion", "requisitos")
            .prefetch_related("adjuntos", "historial__adjuntos"), pk=solicitud_id,
        )
        internos = _adjuntos_internos(solicitud)
        return Response({
            **_resumen(solicitud),
            "historial": [
                evento | {
                    "cantidades": {k: v for k, v in evento["cantidades"].items() if k != "campos_auditoria"},
                    "adjuntos": [adjunto for adjunto in evento["adjuntos"] if adjunto["id"] not in internos],
                }
                for evento in historial(solicitud) if evento["accion"] != "reabrir"
            ],
            "formatos_respuesta": sorted(formatos_respuesta(solicitud)),
            "certificados_renovables": [
                {"clave": clave, "etiqueta": etiqueta} for clave, (_, etiqueta) in requisitos_certificado(solicitud).items()
            ],
            "apelaciones_disponibles": opciones_apelacion(solicitud),
        })

    @extend_schema(
        operation_id="surge_responder_solicitud_afiliado",
        tags=["SURGE"],
        request=RespuestaAfiliadoSerializer,
        responses=OpenApiTypes.OBJECT,
    )
    def post(self, request, solicitud_id):
        datos = RespuestaAfiliadoSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        origen = get_object_or_404(
            SolicitudSurge.objects.filter(cuenta=request.user).select_related("version", "requisitos"), pk=solicitud_id,
        )
        if set(request.FILES) - {"adjuntos"}:
            raise serializers.ValidationError({"adjuntos": "Los archivos deben enviarse como adjuntos de la respuesta."})
        adjuntos = validar_adjuntos_respuesta(request.FILES.getlist("adjuntos"), formatos_respuesta(origen))
        metadatos = CertificadoRespuestaSerializer(data=datos.validated_data.pop("certificados", []), many=True)
        metadatos.is_valid(raise_exception=True)
        certificados = {fila["indice"]: fila for fila in metadatos.validated_data}
        claves = [certificado["clave"] for certificado in certificados.values()]
        if len(claves) != len(set(claves)) or set(claves) - requisitos_certificado(origen).keys():
            raise serializers.ValidationError({"certificados": "Elegí un requisito vigente distinto para cada renovación."})
        if len(certificados) != len(metadatos.validated_data) or any(indice >= len(adjuntos) for indice in certificados):
            raise serializers.ValidationError({"certificados": "Identificá un adjunto distinto para cada certificado."})
        solicitud = responder(
            cuenta=request.user, solicitud_id=solicitud_id, adjuntos=adjuntos,
            certificados=certificados, **datos.validated_data,
        )
        return Response(_resumen(solicitud))
