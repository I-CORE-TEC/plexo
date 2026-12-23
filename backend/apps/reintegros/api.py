"""Bandeja y ficha de reintegros para las áreas de un financiador."""
from decimal import Decimal

from django.core.exceptions import ValidationError as ErrorDeModelo
from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.auditoria.models import AccesoClinico
from apps.financiadores.padron import validar_cbu, validar_cuit
from apps.financiadores.vigencias import q_cobertura

from . import archivos, circuito, documento, reglas
from .models import Area, AdjuntoReintegro, Estado, Reintegro
from .permisos import areas_accion, areas_lectura, obtener

ETIQUETAS = ["Reintegros"]


@method_decorator(never_cache, name="dispatch")
class _DelFinanciador(APIView):
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.financiador_id = kwargs["financiador_id"]
        if getattr(request, "simulacion", None) is not None:
            raise PermissionDenied("Reintegros requiere una sesión propia.")
        self.areas = areas_lectura(request.user, self.financiador_id)
        if not self.areas:
            raise PermissionDenied("Se requiere una designación en un área de reintegros de este financiador.")

    def reintegros(self):
        return Reintegro.objects.filter(financiador_id=self.financiador_id)

    def puede_ver_adjunto(self, adjunto):
        """Liquidación no necesita la indicación médica ni otros documentos de salud."""
        return (
            self.areas != [Area.LIQUIDACION.value]
            or adjunto.clave in reglas.DOCUMENTOS_LIQUIDACION
            # Lo que el afiliado mandó porque Liquidación se lo pidió.
            or circuito.area_que_pidio(adjunto.evento) == Area.LIQUIDACION
        )

    def ficha(self, reintegro):
        """Toda respuesta con la ficha queda auditada, también la que devuelve una acción."""
        AccesoClinico.objects.create(
            usuario=self.request.user, tipo=AccesoClinico.Tipo.FINANCIADOR, recurso="reintegros",
            objeto_id=str(reintegro.pk), detalle="Consulta de reintegro")
        reintegro = self.reintegros().prefetch_related(
            "historial__usuario", "autorizaciones", "adjuntos__controlado_por", "adjuntos__evento", "evaluaciones__medico", "avisos__evento").get(pk=reintegro.pk)
        historial = list(reintegro.historial.all())
        adjuntos = list(reintegro.adjuntos.all())
        actuales = {a.pk for a in circuito.vigentes(adjuntos)}
        pedido = next((e for e in reversed(historial) if e.accion == "pedir_documentacion"), None)
        rechazo = next((e for e in historial if e.accion == "rechazar"), None)
        autorizacion = reintegro.autorizacion
        return {
            **_resumen(reintegro),
            "revision": reintegro.revision,
            "areas": self.areas,
            "acciones": circuito.acciones_de(reintegro, areas_accion(self.request.user, self.financiador_id)),
            "puede_controlar": circuito.AREA_DE_ESTADO.get(reintegro.estado) in areas_accion(self.request.user, self.financiador_id),
            "motivo": reintegro.motivo,
            "plan": reintegro.plan_nombre,
            "terminos_version": reintegro.terminos_version,
            "terminos_aceptados_en": reintegro.terminos_aceptados_en,
            "padron": _control_padron(reintegro),
            "fiscal": {
                **{campo: getattr(reintegro, campo) for campo in ("cuit_emisor", "punto_venta", "numero_comprobante", "cae", "cbu")},
                "importe_fiscal": _decimal(reintegro.importe_fiscal),
            },
            "posibles_duplicados": [_resumen(r) for r in _duplicados(reintegro)],
            "adjuntos": [
                {
                    "id": a.pk, "clave": a.clave, "documento": a.documento, "nombre": a.nombre,
                    "content_type": a.content_type, "legible": a.legible, "reemplazado": a.pk not in actuales,
                    "controlado_por": a.controlado_por.nombre_completo if a.controlado_por_id else None,
                    "controlado_en": a.controlado_en, "puede_ver": self.puede_ver_adjunto(a),
                }
                for a in adjuntos
            ],
            "evaluacion": self.evaluacion(reintegro),
            "pedido": _evento(pedido) if pedido and reintegro.estado == Estado.DOCUMENTACION else None,
            "rechazo": _evento(rechazo) if rechazo else None,
            "autorizacion": {
                "numero": autorizacion.numero, "creado": autorizacion.creado, "datos": autorizacion.datos,
            } if autorizacion else None,
            "importe_reconocido": _decimal(reintegro.importe_reconocido),
            "observacion_liquidacion": reintegro.observacion_liquidacion,
            "historial": [_evento(e) for e in historial],
            "avisos": [
                {"id": a.pk, "accion": a.evento.accion, "estado": a.envio, "fecha": a.procesado_en or a.creado}
                for a in reintegro.avisos.all()
            ],
        }

    def evaluacion(self, reintegro):
        ultima = next(reversed(reintegro.evaluaciones.all()), None)
        if ultima is None:
            return None
        datos = {"resultado": "favorable", "creado": ultima.creado, "medico": ultima.medico.nombre_completo}
        if Area.MEDICA.value in self.areas:
            datos |= {"patologia": ultima.patologia, "prestacion": ultima.prestacion, "fundamento": ultima.fundamento}
        return datos


def _decimal(valor):
    return None if valor is None else f"{valor:.2f}"


def _resumen(reintegro):
    return {
        "id": reintegro.pk, "numero": reintegro.numero, "estado": reintegro.estado,
        "estado_etiqueta": reintegro.get_estado_display(), "creado": reintegro.creado,
        "afiliado": reintegro.afiliado_nombre, "numero_afiliado": reintegro.afiliado_numero,
        "documento": reintegro.afiliado_documento, "prestador": reintegro.prestador,
        "fecha_factura": reintegro.fecha_factura, "numero_factura": reintegro.numero_factura,
        "importe": _decimal(reintegro.importe),
    }


def _evento(evento):
    return {
        "id": evento.pk, "accion": evento.accion, "area": evento.area, "area_etiqueta": evento.get_area_display(),
        "autor": evento.usuario.nombre_completo if evento.usuario_id else "Afiliado",
        "estado_resultante": evento.estado_resultante, "motivo": evento.motivo, "documentos": evento.documentos,
        "creado": evento.creado,
    }


def _control_padron(reintegro):
    """Estado actual y a la fecha de la factura: la cobertura pudo cambiar."""
    afiliado = type(reintegro).afiliado.field.related_model.objects.filter(pk=reintegro.afiliado_id)
    return {
        "vigente_hoy": afiliado.filter(q_cobertura()).exists(),
        "vigente_en_factura": afiliado.filter(q_cobertura(reintegro.fecha_factura)).exists(),
    }


def _duplicados(reintegro):
    """Misma factura en otro trámite del financiador. Sólo avisa (D5)."""
    criterio = Q(afiliado_id=reintegro.afiliado_id, numero_factura=reintegro.numero_factura,
                 fecha_factura=reintegro.fecha_factura, prestador__iexact=reintegro.prestador)
    if reintegro.cuit_emisor:
        criterio |= Q(cuit_emisor=reintegro.cuit_emisor, punto_venta=reintegro.punto_venta,
                      numero_comprobante=reintegro.numero_comprobante)
    return Reintegro.objects.filter(criterio, financiador_id=reintegro.financiador_id).exclude(pk=reintegro.pk)[:10]


class FiltrosSerializer(serializers.Serializer):
    estado = serializers.ChoiceField(choices=Estado.choices, required=False)
    desde = serializers.DateField(required=False)
    hasta = serializers.DateField(required=False)
    buscar = serializers.CharField(required=False, allow_blank=True, max_length=100)


class BandejaView(_DelFinanciador):
    @extend_schema(
        operation_id="reintegros_bandeja", tags=ETIQUETAS, responses=OpenApiTypes.OBJECT,
        parameters=[FiltrosSerializer, OpenApiParameter("page", int)],
    )
    def get(self, request, financiador_id):
        filtros = FiltrosSerializer(data=request.query_params)
        filtros.is_valid(raise_exception=True)
        f = filtros.validated_data
        filas = self.reintegros()
        if f.get("desde"):
            filas = filas.filter(creado__date__gte=f["desde"])
        if f.get("hasta"):
            filas = filas.filter(creado__date__lte=f["hasta"])
        texto = f.get("buscar", "").strip()
        if texto:
            criterio = Q(afiliado_nombre__icontains=texto) | Q(afiliado_numero__icontains=texto)
            digitos = texto.replace(".", "")
            if digitos.isascii() and digitos.isdecimal():
                criterio |= Q(afiliado_documento=digitos)
            tramite = texto.upper().removeprefix("REI-")
            if tramite.isascii() and tramite.isdecimal() and len(tramite) <= 12:
                criterio |= Q(pk=int(tramite))
            filas = filas.filter(criterio)
        cuentas = dict(filas.order_by().values_list("estado").annotate(n=Count("pk")))
        if f.get("estado"):
            filas = filas.filter(estado=f["estado"])
        paginador = PageNumberPagination()
        paginador.page_size = 25
        pagina = paginador.paginate_queryset(filas.order_by("-pk"), request, view=self)
        respuesta = paginador.get_paginated_response([_resumen(r) for r in pagina])
        respuesta.data["contadores"] = {estado: cuentas.get(estado, 0) for estado in Estado.values}
        respuesta.data["total"] = sum(cuentas.values())
        respuesta.data["areas"] = self.areas
        return respuesta


class DetalleView(_DelFinanciador):
    @extend_schema(operation_id="reintegros_detalle", tags=ETIQUETAS, responses=OpenApiTypes.OBJECT)
    def get(self, request, financiador_id, reintegro_id):
        return Response(self.ficha(obtener(self.reintegros(), pk=reintegro_id)))


class _Motivo(serializers.Serializer):
    motivo = serializers.CharField(max_length=1000)


class _Pedir(_Motivo):
    documentos = serializers.MultipleChoiceField(
        choices=[*((c, d[0]) for c, d in reglas.DOCUMENTOS.items()), (reglas.OTRO, "Otro documento")], allow_empty=False)

    def validate_documentos(self, valor):
        return sorted(valor)


class _Derivar(_Motivo):
    destino = serializers.ChoiceField(choices=[(Area.MEDICA.value, Area.MEDICA.label), (Area.GERENCIA.value, Area.GERENCIA.label)])


class _Dictamen(serializers.Serializer):
    patologia = serializers.CharField(max_length=255)
    prestacion = serializers.CharField(max_length=255)
    fundamento = serializers.CharField(max_length=4000)


class _Cierre(serializers.Serializer):
    importe_reconocido = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    observacion = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")


class _Fiscal(serializers.Serializer):
    cuit_emisor = serializers.CharField(max_length=16)
    punto_venta = serializers.RegexField(r"\A[0-9]{1,5}\Z", error_messages={"invalid": "Ingresá hasta 5 números."})
    numero_comprobante = serializers.RegexField(r"\A[0-9]{1,8}\Z", error_messages={"invalid": "Ingresá hasta 8 números."})
    cae = serializers.RegexField(r"\A[0-9]{14}\Z", error_messages={"invalid": "El CAE tiene 14 números."})
    importe_fiscal = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    cbu = serializers.CharField(max_length=30)

    def _verificar(self, valor, validador, *args):
        valor = valor.replace("-", "").replace(" ", "")
        try:
            validador(valor, *args)
        except ErrorDeModelo as error:
            raise serializers.ValidationError(next(iter(error.message_dict.values()))) from error
        return valor

    def validate_cuit_emisor(self, valor):
        return self._verificar(valor, validar_cuit, "cuit_emisor")

    def validate_cbu(self, valor):
        return self._verificar(valor, validar_cbu)

    def _relleno(self, valor, largo):
        if not int(valor):
            raise serializers.ValidationError("Ingresá un número mayor a cero.")
        return valor.zfill(largo)

    def validate_punto_venta(self, valor):
        return self._relleno(valor, 5)

    def validate_numero_comprobante(self, valor):
        return self._relleno(valor, 8)


ENTRADAS = {
    "pasar_auditoria": serializers.Serializer, "guardar_fiscal": _Fiscal, "aprobar": serializers.Serializer,
    "derivar": _Derivar, "dictaminar": _Dictamen, "devolver": _Motivo, "autorizar": serializers.Serializer,
    "cerrar_liquidacion": _Cierre, "pedir_documentacion": _Pedir, "rechazar": _Motivo,
}


class AccionReintegroSerializer(serializers.Serializer):
    accion = serializers.ChoiceField(choices=sorted(ENTRADAS))
    revision = serializers.IntegerField(min_value=1)
    clave = serializers.UUIDField()


class AccionesView(_DelFinanciador):
    @extend_schema(
        operation_id="reintegros_accion", tags=ETIQUETAS, request=AccionReintegroSerializer, responses=OpenApiTypes.OBJECT,
        description="Además de estos campos, cada acción recibe los suyos: motivo, documentos, destino, datos fiscales, "
                    "dictamen o importe reconocido.",
    )
    def post(self, request, financiador_id, reintegro_id):
        base = AccionReintegroSerializer(data=request.data)
        base.is_valid(raise_exception=True)
        valores = base.validated_data
        # El permiso se resuelve antes de validar: quien no puede actuar no recibe pistas del formulario.
        reintegro = obtener(self.reintegros(), pk=reintegro_id)
        actuables = areas_accion(request.user, financiador_id)
        if not actuables or (
            reintegro.revision == valores["revision"] and circuito.AREA_DE_ESTADO.get(reintegro.estado)
            and valores["accion"] not in circuito.acciones_de(reintegro, actuables)
        ):
            raise PermissionDenied("No podés hacer esta acción en el paso actual del trámite.")
        entrada = ENTRADAS[valores["accion"]](data=request.data)
        entrada.is_valid(raise_exception=True)
        reintegro = circuito.ejecutar(
            usuario=request.user, financiador_id=financiador_id, reintegro_id=reintegro_id,
            datos=dict(entrada.validated_data), **valores)
        # Autorizar o derivar puede dejar el trámite fuera del área, pero la lectura es por financiador.
        return Response(self.ficha(reintegro))


class ControlAdjuntoSerializer(serializers.Serializer):
    legible = serializers.BooleanField()


class ControlAdjuntoView(_DelFinanciador):
    @extend_schema(operation_id="reintegros_controlar_adjunto", tags=ETIQUETAS, request=ControlAdjuntoSerializer,
                   responses=OpenApiTypes.OBJECT)
    def post(self, request, financiador_id, reintegro_id, adjunto_id):
        entrada = ControlAdjuntoSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        reintegro = circuito.controlar(
            usuario=request.user, financiador_id=financiador_id, reintegro_id=reintegro_id, adjunto_id=adjunto_id,
            puede_ver=self.puede_ver_adjunto, **entrada.validated_data)
        return Response(self.ficha(reintegro))


class AdjuntoView(_DelFinanciador):
    @extend_schema(operation_id="reintegros_descargar_adjunto", tags=ETIQUETAS, responses=OpenApiTypes.BINARY)
    def get(self, request, financiador_id, reintegro_id, adjunto_id):
        adjunto = obtener(
            AdjuntoReintegro.objects.filter(reintegro__in=self.reintegros()), "No encontramos este archivo.",
            pk=adjunto_id, reintegro_id=reintegro_id)
        if not self.puede_ver_adjunto(adjunto):
            raise PermissionDenied("Este documento puede tener información de salud. Tu área no la necesita.")
        return archivos.descargar(adjunto, usuario=request.user, tipo=AccesoClinico.Tipo.FINANCIADOR)


class AutorizacionView(_DelFinanciador):
    @extend_schema(operation_id="reintegros_documento_autorizacion", tags=ETIQUETAS, responses=OpenApiTypes.BINARY)
    def get(self, request, financiador_id, reintegro_id):
        reintegro = obtener(self.reintegros(), pk=reintegro_id)
        autorizacion = reintegro.autorizacion
        if autorizacion is None:
            raise NotFound("Este trámite no tiene una autorización vigente.")
        AccesoClinico.objects.create(
            usuario=request.user, tipo=AccesoClinico.Tipo.FINANCIADOR, recurso="reintegros-autorizacion",
            objeto_id=str(reintegro.pk), detalle="Descarga de autorización de reintegro")
        respuesta = HttpResponse(documento.pdf(autorizacion), content_type="application/pdf")
        respuesta["Content-Disposition"] = f'attachment; filename="{autorizacion.numero}.pdf"'
        respuesta["X-Content-Type-Options"] = "nosniff"
        return respuesta
