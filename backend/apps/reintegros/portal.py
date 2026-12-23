"""Reintegros del afiliado, con una cuenta de identidad validada en /mi."""
import re
from decimal import Decimal

from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.auditoria.models import AccesoClinico
from apps.portal.autenticacion import IdentidadValidada
from apps.portal.limites import limites
from apps.portal.views import _ConCuenta
from apps.portal.views_datos import afiliaciones_de

from . import archivos, circuito, reglas
from .models import AdjuntoReintegro, Estado, Reintegro
from .permisos import habilitado, obtener

ETIQUETAS = ["Reintegros"]
# El afiliado ve menos estados: no se le informa si intervino Gerencia o un médico.
EN_AUDITORIA = (Estado.ADMINISTRATIVA, Estado.MEDICA, Estado.GERENCIA, Estado.AUTORIZAR)
AUTORIZADOS = (Estado.LIQUIDACION, Estado.TESORERIA)


def estado_publico(estado):
    if estado in EN_AUDITORIA:
        return "auditoria", "En auditoría"
    if estado in AUTORIZADOS:
        return "autorizado", "Autorizado"
    return estado, "En Mesa de Entradas" if estado == Estado.MESA else Estado(estado).label


def afiliaciones_habilitadas(cuenta):
    afiliaciones, _ = afiliaciones_de(cuenta)
    return [a for a in afiliaciones if a.financiador.activo and habilitado(a.financiador_id)]


def _resumen(reintegro):
    codigo, etiqueta = estado_publico(reintegro.estado)
    return {
        "id": reintegro.pk, "numero": reintegro.numero, "estado": codigo, "estado_etiqueta": etiqueta,
        "creado": reintegro.creado, "prestador": reintegro.prestador, "importe": f"{reintegro.importe:.2f}",
    }


def _ficha(reintegro):
    historial = list(reintegro.historial.all())
    rechazo = next((e for e in historial if e.accion == "rechazar"), None)
    pedido = circuito.pedido_abierto(reintegro)
    nombres = {clave: datos[:2] for clave, datos in reglas.DOCUMENTOS.items()} | {
        reglas.OTRO: ("Otro documento", "Leé el motivo para saber cuál es.")}
    cerrado = reintegro.estado == Estado.TESORERIA
    return {
        **_resumen(reintegro),
        "financiador": reintegro.financiador.nombre,
        "afiliado": reintegro.afiliado_nombre, "numero_afiliado": reintegro.afiliado_numero,
        "motivo": reintegro.motivo, "fecha_factura": reintegro.fecha_factura, "numero_factura": reintegro.numero_factura,
        "importe_reconocido": f"{reintegro.importe_reconocido:.2f}" if cerrado else None,
        "cbu_terminacion": reintegro.cbu[-4:] if reintegro.estado in AUTORIZADOS else None,
        "pedido": {
            "motivo": pedido.motivo, "area": pedido.get_area_display() if pedido.area == "mesa" else "Auditoría"
            if pedido.area in ("administrativa", "medica", "gerencia", "autorizacion") else "Liquidación",
            "creado": pedido.creado,
            "documentos": [{"clave": c, "nombre": nombres[c][0], "ayuda": nombres[c][1]} for c in pedido.documentos],
        } if pedido else None,
        "rechazo": {"motivo": rechazo.motivo, "creado": rechazo.creado} if rechazo else None,
        "adjuntos": [
            {"id": a.pk, "documento": a.documento, "nombre": a.nombre} for a in circuito.vigentes(reintegro.adjuntos.all())
        ],
    }


class SolicitudReintegroSerializer(serializers.Serializer):
    motivo = serializers.CharField(max_length=2000)
    prestador = serializers.CharField(max_length=160)
    fecha_factura = serializers.DateField()
    numero_factura = serializers.RegexField(
        r"\A[0-9][0-9-]{0,19}\Z", error_messages={"invalid": "Usá sólo números y guiones."})
    importe = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))

    def validate_fecha_factura(self, valor):
        if valor > timezone.localdate():
            raise serializers.ValidationError("La fecha no puede ser posterior a hoy.")
        return valor


class EnvioReintegroSerializer(SolicitudReintegroSerializer):
    afiliacion = serializers.IntegerField(min_value=1)
    clave_envio = serializers.UUIDField()
    acepta_terminos = serializers.BooleanField()
    terminos_version = serializers.CharField(max_length=40)

    def validate_acepta_terminos(self, valor):
        if not valor:
            raise serializers.ValidationError("Para enviar la solicitud, aceptá los términos.")
        return valor

    def validate_terminos_version(self, valor):
        if valor != reglas.TERMINOS_VERSION:
            raise serializers.ValidationError("Los términos cambiaron. Volvé a leerlos y aceptalos.")
        return valor


def _adjuntos(request, obligatorios, admitidos):
    """Lee los archivos por nombre de documento. `otro_N` lleva `nombre_otro_N`."""
    errores, adjuntos, otros = {}, [], 0
    for campo in request.FILES:
        es_otro = re.fullmatch(r"otro_[1-9]", campo)
        clave = reglas.OTRO if es_otro else campo
        if clave not in admitidos or len(request.FILES.getlist(campo)) != 1:
            errores[campo] = ["No esperábamos este archivo."]
            continue
        nombre = reglas.DOCUMENTOS[clave][0] if not es_otro else str(request.data.get(f"nombre_{campo}", "")).strip()
        if es_otro:
            otros += 1
            if not nombre or len(nombre) > 80 or "\x00" in nombre:
                errores[f"nombre_{campo}"] = ["Escribí qué documento es, en hasta 80 letras."]
                continue
        try:
            adjuntos.append((clave, nombre, request.FILES[campo], archivos.validar(campo, request.FILES[campo])))
        except ValidationError as error:
            errores |= error.detail
    if otros > reglas.MAX_OTROS:
        errores["adjuntos"] = [f"Podés sumar hasta {reglas.MAX_OTROS} documentos más."]
    for clave in obligatorios:
        if clave not in request.FILES:
            errores[clave] = ["Adjuntá este documento."]
    if errores:
        raise ValidationError(errores)
    return adjuntos


class _Reintegros(_ConCuenta):
    permission_classes = [IdentidadValidada]

    def get_throttles(self):
        # Sólo se limitan los envíos: consultar el estado no consume el cupo.
        if self.request.method == "POST":
            return [limite() for limite in limites(ip="portal_reintegros_ip", cuenta="portal_reintegros_cuenta")]
        return super().get_throttles()

    def propios(self):
        return Reintegro.objects.filter(cuenta=self.request.user).select_related("financiador").prefetch_related(
            "historial", "adjuntos__evento")


@method_decorator(never_cache, name="dispatch")
class OpcionesReintegroView(_Reintegros):
    @extend_schema(operation_id="reintegros_opciones_afiliado", tags=ETIQUETAS, responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response({
            "afiliaciones": [
                {"id": a.pk, "financiador": a.financiador.nombre, "nombre": a.nombre, "numero": a.numero}
                for a in afiliaciones_habilitadas(request.user)
            ],
            "documentos": [
                {"clave": clave, "nombre": nombre, "ayuda": ayuda, "obligatorio": obligatorio}
                for clave, (nombre, ayuda, obligatorio) in reglas.DOCUMENTOS.items()
            ],
            "max_otros": reglas.MAX_OTROS, "limite_mb": reglas.LIMITE_MB, "formatos": sorted(reglas.FORMATOS),
            "terminos": {
                "version": reglas.TERMINOS_VERSION, "texto": reglas.TERMINOS_TEXTO, "provisorio": reglas.TERMINOS_PROVISORIOS,
            },
        })


@method_decorator(never_cache, name="dispatch")
class ReintegrosView(_Reintegros):
    @extend_schema(operation_id="reintegros_listar_afiliado", tags=ETIQUETAS, responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response([_resumen(r) for r in self.propios()[:100]])

    @extend_schema(
        operation_id="reintegros_presentar", tags=ETIQUETAS, request={"multipart/form-data": EnvioReintegroSerializer},
        responses={200: OpenApiTypes.OBJECT, 201: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        entrada = EnvioReintegroSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        valores = entrada.validated_data
        afiliacion = next((a for a in afiliaciones_habilitadas(request.user) if a.pk == valores["afiliacion"]), None)
        if afiliacion is None:
            raise PermissionDenied("No encontramos una afiliación vigente a tu nombre para pedir este reintegro.")
        obligatorios = [clave for clave, (_, _, obligatorio) in reglas.DOCUMENTOS.items() if obligatorio]
        adjuntos = _adjuntos(request, obligatorios, {*reglas.DOCUMENTOS, reglas.OTRO})
        reintegro, creado = circuito.presentar(
            cuenta=request.user, afiliacion=afiliacion, clave_envio=valores["clave_envio"], adjuntos=adjuntos,
            datos={campo: valores[campo] for campo in SolicitudReintegroSerializer().fields},
        )
        return Response(_ficha(self.propios().get(pk=reintegro.pk)), status=201 if creado else 200)


class RespuestaReintegroSerializer(serializers.Serializer):
    clave = serializers.UUIDField()
    comentario = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")


@method_decorator(never_cache, name="dispatch")
class DetalleReintegroView(_Reintegros):
    @extend_schema(operation_id="reintegros_detalle_afiliado", tags=ETIQUETAS, responses=OpenApiTypes.OBJECT)
    def get(self, request, reintegro_id):
        return Response(_ficha(obtener(self.propios(), pk=reintegro_id)))

    @extend_schema(
        operation_id="reintegros_responder_pedido", tags=ETIQUETAS,
        request={"multipart/form-data": RespuestaReintegroSerializer}, responses=OpenApiTypes.OBJECT,
    )
    def post(self, request, reintegro_id):
        obtener(self.propios(), pk=reintegro_id)
        entrada = RespuestaReintegroSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        circuito.responder(
            cuenta=request.user, reintegro_id=reintegro_id,
            adjuntos=_adjuntos(request, [], {*reglas.DOCUMENTOS, reglas.OTRO}), **entrada.validated_data)
        return Response(_ficha(self.propios().get(pk=reintegro_id)))


@method_decorator(never_cache, name="dispatch")
class AdjuntoReintegroView(_Reintegros):
    @extend_schema(operation_id="reintegros_descargar_adjunto_afiliado", tags=ETIQUETAS, responses=OpenApiTypes.BINARY)
    def get(self, request, adjunto_id):
        adjunto = obtener(
            AdjuntoReintegro, "No encontramos este archivo.", pk=adjunto_id, reintegro__cuenta=request.user)
        return archivos.descargar(adjunto, cuenta_paciente=request.user, tipo=AccesoClinico.Tipo.PACIENTE)
