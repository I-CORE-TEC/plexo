"""Bandeja administrativa acotada; nunca serializa la historia clínica del caso."""
from contextlib import ExitStack
import json

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Case, Count, Exists, F, IntegerField, OuterRef, Q, Sum, Value, When
from django.shortcuts import get_object_or_404
from django.http import FileResponse, Http404, HttpResponse
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from drf_spectacular.utils import extend_schema, extend_schema_view, OpenApiTypes

from apps.auditoria.mixins import registrar_accesos
from apps.auditoria.models import AccesoClinico
from apps.finanzas.models import Prestacion
from apps.instituciones.models import Institucion
from . import autorizaciones as a, circuito_autorizaciones as circuito, etapas, models as m, prestador_autorizacion as prestador, validaciones_autorizacion as validaciones
from .cobertura import regla_aplicable
from .compras import archivos_compra, validar_pdf
from .permisos import (
    DESIGNACION_AREA, areas_designadas, circuito_en_uso, puede_cargar_manual, puede_consultar_prescripciones, puede_resolver_autorizaciones,
    puede_ver_bandeja_area, requerir_carga_manual, requerir_financiador,
)
from .services import auditar
from .vigencias import convenios_vigentes, q_cobertura, tiene_cobertura
from .views import CoberturaBaseViewSet


class FiltrosAutorizaciones(serializers.Serializer):
    financiador = serializers.IntegerField(min_value=1, required=False)
    institucion = serializers.IntegerField(min_value=1, required=False)
    hospital = serializers.IntegerField(min_value=1, required=False)
    caso = serializers.IntegerField(min_value=1, required=False)
    estado = serializers.ChoiceField(choices=m.SolicitudAutorizacion.ESTADOS, required=False)
    grupo = serializers.ChoiceField(choices=["resueltas", "todas"], required=False)
    urgente = serializers.BooleanField(required=False)
    desde = serializers.DateField(required=False)
    hasta = serializers.DateField(required=False)
    search = serializers.CharField(max_length=120, required=False, allow_blank=True)
    origen = serializers.ChoiceField(choices=["institucion", "manual", "ticket"], required=False)
    # Bandeja por área (#383, P1).
    area = serializers.ChoiceField(choices=m.EtapaAutorizacion.choices, required=False)
    tipo = serializers.ChoiceField(choices=["practica", *m.TipoProductoCompra.values], required=False)
    mias = serializers.BooleanField(required=False)

    def validate(self, datos):
        if bool(datos.get("financiador")) == bool(datos.get("institucion")):
            raise serializers.ValidationError("Indicá exactamente un ámbito: financiador o institución.")
        if datos.get("area") and not datos.get("financiador"):
            raise serializers.ValidationError("La bandeja por área corresponde al financiador.")
        if datos.get("desde") and datos.get("hasta") and datos["desde"] > datos["hasta"]:
            raise serializers.ValidationError("La fecha inicial no puede ser posterior a la final.")
        if datos.get("estado") and datos.get("grupo"):
            raise serializers.ValidationError("Elegí un estado o un grupo, no ambos.")
        return datos


class SolicitarAutorizacionSerializer(serializers.Serializer):
    caso = serializers.IntegerField(min_value=1)
    prestacion = serializers.IntegerField(min_value=1)
    intento = serializers.UUIDField()
    cantidad = serializers.IntegerField(min_value=1, max_value=100000)
    justificacion = serializers.CharField(max_length=1000)
    clave = serializers.UUIDField()


class SolicitarManualSerializer(serializers.Serializer):
    afiliado = serializers.IntegerField(min_value=1)
    institucion = serializers.IntegerField(min_value=1)
    comun = serializers.IntegerField(min_value=1)
    cantidad = serializers.IntegerField(min_value=1, max_value=100000)
    justificacion = serializers.CharField(max_length=1000)
    urgente = serializers.BooleanField(required=False, default=False)
    amparo_limite = serializers.DateField(required=False)
    oficio = serializers.FileField(required=False, validators=[validar_pdf])
    clave = serializers.UUIDField()


class SolicitarConPrescripcionSerializer(SolicitarAutorizacionSerializer):
    prescripcion = serializers.FileField()

    def to_internal_value(self, data):
        desconocidos = set(data) - set(self.fields)
        if desconocidos:
            raise serializers.ValidationError({campo: "Campo no admitido." for campo in sorted(desconocidos)})
        return super().to_internal_value(data)


class PrestacionPedidoSerializer(serializers.Serializer):
    comun = serializers.IntegerField(min_value=1)
    cantidad = serializers.IntegerField(min_value=1, max_value=100000)


class SolicitarDesdeTicketSerializer(serializers.Serializer):
    ticket = serializers.IntegerField(min_value=1)
    afiliado = serializers.IntegerField(min_value=1)
    tipo_pedido = serializers.ChoiceField(choices=m.PedidoAutorizacion.TIPOS)
    fecha_solicitud = serializers.DateField()
    medico_solicitante = serializers.CharField(max_length=160)
    matricula = serializers.CharField(max_length=40)
    diagnostico_cie10 = serializers.CharField(max_length=10, required=False, allow_blank=True, default="")
    prestador_propuesto = serializers.IntegerField(min_value=1, required=False)
    prestador_propuesto_texto = serializers.CharField(max_length=160, required=False, allow_blank=True, default="")
    alerta = serializers.ChoiceField(choices=m.PedidoAutorizacion.ALERTAS, required=False, default="ninguna")
    amparo_limite = serializers.DateField(required=False)
    fecha_indicacion = serializers.DateField(required=False, allow_null=True)
    justificacion = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")
    # Multipart no anida listas: las prestaciones viajan como JSON.
    prestaciones = serializers.JSONField()
    clave = serializers.UUIDField()

    def validate_prestaciones(self, valor):
        if isinstance(valor, str):
            try:
                valor = json.loads(valor)
            except ValueError as error:
                raise serializers.ValidationError("Las prestaciones deben ser una lista JSON.") from error
        if not isinstance(valor, list):
            raise serializers.ValidationError("Las prestaciones deben ser una lista.")
        items = PrestacionPedidoSerializer(data=valor, many=True)
        items.is_valid(raise_exception=True)
        return items.validated_data


ADJUNTOS_PEDIDO = [tipo for tipo, _ in m.AdjuntoPedidoAutorizacion.TIPOS]


class AdjuntarPedidoSerializer(serializers.Serializer):
    tipo = serializers.ChoiceField(choices=m.AdjuntoPedidoAutorizacion.TIPOS)


class ResolverAutorizacionSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)
    decision = serializers.ChoiceField(choices=["observar", "aprobar", "rechazar"])
    motivo = serializers.CharField(max_length=255)
    motivo_advertencia = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    evidencia = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")
    numero_externo = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    cantidad_aprobada = serializers.IntegerField(min_value=1, max_value=100000, required=False)
    vigencia_desde = serializers.DateField(required=False)
    vigencia_hasta = serializers.DateField(required=False)
    compra = serializers.JSONField(required=False)
    oficio = serializers.FileField(required=False, validators=[validar_pdf])
    receta_papel = serializers.FileField(required=False, validators=[validar_pdf])
    clave = serializers.UUIDField()


class ReenviarAutorizacionSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)
    justificacion = serializers.CharField(max_length=1000)
    clave = serializers.UUIDField()


class DerivarAutorizacionSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)
    area = serializers.ChoiceField(choices=circuito.DESTINOS_DERIVAR)
    motivo = serializers.CharField(max_length=255)
    motivo_advertencia = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    clave = serializers.UUIDField()


class ResolverGerenciaSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)
    decision = serializers.ChoiceField(choices=["autorizar", "rechazar"])
    motivo = serializers.CharField(max_length=255)
    motivo_rechazo = serializers.CharField(max_length=160, required=False, allow_blank=True, default="")
    cantidad_aprobada = serializers.IntegerField(min_value=1, max_value=100000, required=False)
    vigencia_desde = serializers.DateField(required=False)
    vigencia_hasta = serializers.DateField(required=False)
    clave = serializers.UUIDField()


class DictaminarAutorizacionSerializer(ResolverGerenciaSerializer):
    decision = serializers.ChoiceField(choices=circuito.DECISIONES_DICTAMEN)
    # Pedido de compra de Auditoría Médica (#389): JSON o multipart con la receta y el oficio en PDF.
    compra = serializers.JSONField(required=False)
    oficio = serializers.FileField(required=False, validators=[validar_pdf])
    receta_papel = serializers.FileField(required=False, validators=[validar_pdf])


class CerrarAutorizacionSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)
    motivo = serializers.CharField(max_length=255)
    numero_externo = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    clave = serializers.UUIDField()


class ElegirPrestadorSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)
    institucion = serializers.IntegerField(min_value=1)
    motivo = serializers.CharField(max_length=160, required=False, allow_blank=True, default="")
    texto = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    clave = serializers.UUIDField()


class AnularAutorizacionSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)
    motivo = serializers.CharField(max_length=255)
    clave = serializers.UUIDField()


def datos_comprobante(obj):
    """Comprobante o negativa emitidos al cerrar (#387); None mientras no se cerró."""
    try:
        comprobante = obj.comprobante
    except m.ComprobanteAutorizacion.DoesNotExist:
        return None
    return {"id": comprobante.pk, "tipo": comprobante.tipo, "tipo_texto": comprobante.get_tipo_display(),
            "numero": comprobante.numero, "emitido_en": comprobante.emitido_en}


class SolicitudAutorizacionSerializer(serializers.ModelSerializer):
    anterior = serializers.PrimaryKeyRelatedField(read_only=True)
    financiador_nombre = serializers.CharField(source="financiador.nombre")
    institucion_nombre = serializers.CharField(source="institucion.nombre", allow_null=True)
    prestacion_nombre = serializers.SerializerMethodField()
    tipo_pedido = serializers.CharField(source="pedido.tipo", allow_null=True)
    alerta_pedido = serializers.CharField(source="pedido.alerta", allow_null=True)
    ticket = serializers.IntegerField(source="pedido.ticket_id", allow_null=True)
    ticket_codigo = serializers.SerializerMethodField()
    sin_prestador = serializers.SerializerMethodField()
    creado_por_nombre = serializers.CharField(source="creado_por.nombre_completo")
    codigo = serializers.CharField(source="comun.codigo")
    tipo_producto_compra = serializers.CharField(source="comun.tipo_producto_compra")
    afiliado_nombre = serializers.CharField(source="afiliado.nombre")
    afiliado_numero = serializers.CharField(source="afiliado.numero")
    documento = serializers.CharField(source="afiliado.documento")
    cantidades = serializers.SerializerMethodField()
    puede_resolver = serializers.SerializerMethodField()
    puede_reenviar = serializers.SerializerMethodField()
    puede_anular = serializers.SerializerMethodField()
    motivo_sin_acciones = serializers.SerializerMethodField()
    etapa_texto = serializers.CharField(source="get_etapa_display")
    situacion = serializers.SerializerMethodField()
    alerta = serializers.SerializerMethodField()
    plazo_texto = serializers.SerializerMethodField()
    autorizada_parcial = serializers.BooleanField(read_only=True)
    acciones_circuito = serializers.SerializerMethodField()
    vigencia_sugerida = serializers.SerializerMethodField()
    comprobante = serializers.SerializerMethodField()

    class Meta:
        model = m.SolicitudAutorizacion
        fields = ["id", "origen", "creado_por_nombre", "financiador", "financiador_nombre", "institucion", "institucion_nombre",
            "convenio", "caso", "nodo", "intento", "anterior", "prestacion", "prestacion_nombre", "comun", "codigo",
            "afiliado_nombre", "afiliado_numero", "documento", "estado", "revision", "cantidad_solicitada", "tipo_producto_compra",
            "cantidad_aprobada", "cantidades", "plazo_respuesta", "vigencia_desde", "vigencia_hasta",
            "justificacion", "urgente", "amparo_limite", "motivo_resolucion", "evidencia", "numero_externo", "creado",
            "actualizado", "puede_resolver", "puede_reenviar", "puede_anular", "motivo_sin_acciones",
            "etapa", "etapa_texto", "etapa_desde", "plazo_etapa", "etapa_observo", "cierre", "situacion", "alerta",
            "plazo_texto", "autorizada_parcial", "acciones_circuito", "vigencia_sugerida",
            "pedido", "tipo_pedido", "alerta_pedido", "ticket", "ticket_codigo", "sin_prestador", "comprobante"]

    def get_cantidades(self, obj) -> dict:
        comprometida, consumida = obj.cantidad_comprometida, obj.cantidad_consumida
        return {"comprometida": comprometida, "consumida": consumida,
                "disponible": max(0, obj.cantidad_aprobada - comprometida - consumida)}

    def get_vigencia_sugerida(self, obj) -> dict | None:
        """Vigencia que propone el parámetro del financiador (#385, R15) para una solicitud abierta."""
        if obj.estado not in obj.ABIERTAS:
            return None
        from .auditoria_parametros import parametros, vigencia_autorizacion
        cache = self.context.setdefault("_parametros_auditoria", {})
        if obj.financiador_id not in cache:
            cache[obj.financiador_id] = parametros(obj.financiador)
        desde, hasta, dias = vigencia_autorizacion(obj, parametros_actuales=cache[obj.financiador_id])
        return {"desde": desde, "hasta": hasta, "dias": dias}

    def get_comprobante(self, obj) -> dict | None:
        return datos_comprobante(obj)

    def get_prestacion_nombre(self, obj) -> str:
        return obj.prestacion.nombre if obj.prestacion_id else obj.comun.nombre

    def get_ticket_codigo(self, obj) -> str | None:
        return obj.pedido.ticket.codigo if obj.pedido_id else None

    def get_sin_prestador(self, obj) -> bool:
        return not obj.institucion_id or not obj.convenio_id

    def _opera_ticket(self, obj):
        """Memoriza por ticket si el usuario es Mesa de Entradas o área del ticket."""
        from .autorizaciones_ticket import puede_operar_ticket
        cache = self.context.setdefault("_opera_ticket", {})
        ticket = obj.pedido.ticket
        if ticket.pk not in cache:
            cache[ticket.pk] = puede_operar_ticket(self.context["request"].user, ticket)
        return cache[ticket.pk]

    def get_puede_resolver(self, obj) -> bool:
        # Resolución en un paso: sólo mientras la solicitud no entró al circuito (R10).
        return bool(self.context.get("financiador") and obj.estado in obj.ABIERTAS
            and obj.etapa in (m.EtapaAutorizacion.INGRESADA, m.EtapaAutorizacion.ADMINISTRATIVA)
            and (not obj.plazo_respuesta or obj.plazo_respuesta > timezone.now())
            and self._resuelve_en_un_paso(obj))

    def _resuelve_en_un_paso(self, obj):
        # Mismo criterio que `permisos.puede_resolver_en_un_paso`, sin consultas por fila.
        return bool(self.context.get("resuelve_autorizaciones", False) and (
            not self.context.get("circuito_en_uso", False) or "administrativa" in self.context.get("areas", set())))

    def get_situacion(self, obj) -> str:
        return etapas.situacion(obj)

    def get_alerta(self, obj) -> str:
        return etapas.alerta(obj)

    def get_plazo_texto(self, obj) -> str:
        return etapas.plazo_texto(obj)

    def get_acciones_circuito(self, obj) -> list[str]:
        """Acciones del circuito que este usuario puede hacer ahora (#383)."""
        if not self.context.get("financiador") or obj.estado != "pendiente" or not self.context.get("resuelve_autorizaciones"):
            return []
        areas, usuario = self.context.get("areas", set()), self.context["request"].user
        E = m.EtapaAutorizacion
        acciones = []
        if "administrativa" in areas and obj.etapa in circuito.ORIGENES_DERIVAR:
            acciones.append("derivar")
        if "administrativa" in areas and obj.etapa == E.CIERRE:
            acciones.append("cerrar")
        if obj.etapa in etapas.AREAS_PROFESIONALES and obj.etapa in areas:
            acciones.append("dictaminar")
        if obj.etapa == E.GERENCIA and "gerencia" in areas and not circuito.derivo_a_gerencia(obj, usuario):
            acciones.append("resolver_gerencia")
        return acciones

    def get_motivo_sin_acciones(self, obj) -> str | None:
        """Por qué no se puede resolver; no cambia la regla de `puede_resolver`.

        Precedencia: ámbito, estado terminal, permiso y, por último, plazo vencido
        (quien no tiene permiso no debe ver un motivo que no puede corregir).
        """
        if self.get_puede_resolver(obj):
            return None
        if not self.context.get("financiador"):
            return "ambito"
        if obj.estado not in obj.ABIERTAS:
            return "estado_terminal"
        if not self._resuelve_en_un_paso(obj) and obj.etapa in (m.EtapaAutorizacion.INGRESADA, m.EtapaAutorizacion.ADMINISTRATIVA):
            return "sin_permiso"
        if obj.etapa not in (m.EtapaAutorizacion.INGRESADA, m.EtapaAutorizacion.ADMINISTRATIVA):
            return "en_circuito"
        return "plazo_vencido"

    def get_puede_reenviar(self, obj) -> bool:
        vigente = (tiene_cobertura(obj.afiliado)[0] and (obj.convenio_vigente or not obj.convenio_id)
                   and (not obj.plazo_respuesta or obj.plazo_respuesta > timezone.now()))
        if obj.origen == "ticket":
            return bool(self.context.get("financiador") and obj.estado == "observada" and vigente and self._opera_ticket(obj))
        if obj.origen == "manual":
            return bool(self.context.get("puede_cargar_manual") and obj.estado == "observada"
                and vigente)
        return bool(not self.context.get("financiador") and obj.estado == "observada"
            and obj.intento == a.intento_actual(obj.caso) and obj.caso.estado not in obj.caso.ESTADOS_FINALIZADOS
            and vigente)

    def get_puede_anular(self, obj) -> bool:
        if obj.origen == "ticket":
            return bool(self.context.get("financiador") and obj.estado in obj.ABIERTAS and self._opera_ticket(obj))
        if obj.origen == "manual":
            return bool(self.context.get("puede_cargar_manual") and obj.estado in obj.ABIERTAS)
        return bool(not self.context.get("financiador") and obj.estado in obj.ABIERTAS)


def consulta_solicitudes():
    return m.SolicitudAutorizacion.objects.select_related(
        "financiador", "institucion", "prestacion", "comun", "afiliado__financiador", "afiliado__titular", "ciudadano", "caso", "convenio", "creado_por",
        "pedido__ticket", "pedido__prestador_propuesto",
    ).annotate(
        tiene_prescripcion=Exists(m.PrescripcionAutorizacion.objects.filter(solicitud_id=OuterRef("pk"))),
        tiene_prescripcion_pdf=Exists(m.PrescripcionAutorizacion.objects.filter(
            solicitud_id=OuterRef("pk"), content_type="application/pdf",
        )),
        convenio_vigente=Exists(convenios_vigentes().filter(pk=OuterRef("convenio_id"))),
        cantidad_comprometida=Sum("usos__cantidad", filter=Q(usos__estado="comprometido"), default=0),
        cantidad_consumida=Sum("usos__cantidad", filter=Q(usos__estado="consumido"), default=0),
    )


@extend_schema_view(
    list=extend_schema(operation_id="api_autorizaciones_cobertura_list", parameters=[FiltrosAutorizaciones], responses=OpenApiTypes.OBJECT),
    retrieve=extend_schema(responses=OpenApiTypes.OBJECT),
    create=extend_schema(request=SolicitarAutorizacionSerializer, responses=OpenApiTypes.OBJECT),
    manual=extend_schema(request=SolicitarManualSerializer, responses=OpenApiTypes.OBJECT),
    opciones_manual=extend_schema(responses=OpenApiTypes.OBJECT),
    contexto=extend_schema(responses=OpenApiTypes.OBJECT),
    conteos=extend_schema(parameters=[FiltrosAutorizaciones], responses=OpenApiTypes.OBJECT),
    resolver=extend_schema(request=ResolverAutorizacionSerializer, responses=OpenApiTypes.OBJECT),
    derivar=extend_schema(request=DerivarAutorizacionSerializer, responses=OpenApiTypes.OBJECT),
    dictaminar=extend_schema(request=DictaminarAutorizacionSerializer, responses=OpenApiTypes.OBJECT),
    resolver_gerencia=extend_schema(request=ResolverGerenciaSerializer, responses=OpenApiTypes.OBJECT),
    cerrar=extend_schema(request=CerrarAutorizacionSerializer, responses=OpenApiTypes.OBJECT),
    circuito=extend_schema(responses=OpenApiTypes.OBJECT),
    reenviar=extend_schema(request=ReenviarAutorizacionSerializer, responses=OpenApiTypes.OBJECT),
    anular=extend_schema(request=AnularAutorizacionSerializer, responses=OpenApiTypes.OBJECT),
    prestadores_sugeridos=extend_schema(responses=OpenApiTypes.OBJECT),
    elegir_prestador=extend_schema(request=ElegirPrestadorSerializer, responses=OpenApiTypes.OBJECT),
    emitidas=extend_schema(responses=OpenApiTypes.OBJECT),
)
class AutorizacionCoberturaViewSet(CoberturaBaseViewSet):
    serializer_class = SolicitudAutorizacionSerializer

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def ambito(self):
        if not hasattr(self, "_filtros"):
            filtro = FiltrosAutorizaciones(data=self.request.query_params.dict())
            filtro.is_valid(raise_exception=True)
            self._filtros = filtro.validated_data
        return self._filtros

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return m.SolicitudAutorizacion.objects.none()
        f = self.ambito()
        qs = self.filtrar(f, con_estado=True)
        if f.get("area"):
            # P1: alerta (amparo, urgencia) primero; después el plazo del área.
            return qs.annotate(sin_alerta=Case(When(Q(urgente=True) | Q(amparo_limite__isnull=False), then=Value(0)),
                default=Value(1), output_field=IntegerField())).order_by(
                "sin_alerta", F("amparo_limite").asc(nulls_last=True), F("plazo_etapa").asc(nulls_last=True), "creado", "pk")
        if f.get("estado") in m.SolicitudAutorizacion.ABIERTAS:
            # Lo más urgente primero; sin plazo al final.
            return qs.order_by(F("plazo_respuesta").asc(nulls_last=True), "creado", "pk")
        return qs.order_by("creado", "pk")

    def filtrar(self, f, *, con_estado):
        if f.get("financiador"):
            requerir_financiador(self.request.user, f["financiador"])
            qs = consulta_solicitudes().filter(pk__in=a.solicitudes_visibles_financiador(f["financiador"]).values("pk"))
        else:
            casos = a.casos_permitidos(self.request.user).filter(institucion_id=f["institucion"])
            qs = consulta_solicitudes().filter(institucion_id=f["institucion"], caso_id__in=casos.values("pk"))
        for campo, lookup in (("hospital", "institucion_id"), ("caso", "caso_id"), *((("estado", "estado"),) if con_estado else ()), ("origen", "origen"), ("urgente", "urgente"), ("desde", "creado__date__gte"), ("hasta", "creado__date__lte")):
            if campo in f:
                qs = qs.filter(**{lookup: f[campo]})
        if con_estado and f.get("grupo") == "resueltas":
            qs = qs.exclude(estado__in=m.SolicitudAutorizacion.ABIERTAS)
        if f.get("area"):
            if not puede_ver_bandeja_area(self.request.user, f["financiador"], f["area"]):
                raise PermissionDenied("Esta bandeja corresponde a otra área. Pedí la designación al administrador.")
            qs = qs.filter(etapa=f["area"], estado__in=m.SolicitudAutorizacion.ABIERTAS)
        if f.get("tipo"):
            qs = qs.filter(comun__tipo_producto_compra="" if f["tipo"] == "practica" else f["tipo"])
        if f.get("mias"):
            qs = qs.filter(Exists(m.EventoAutorizacion.objects.filter(solicitud_id=OuterRef("pk"), usuario=self.request.user)))
        if f.get("search"):
            texto = f["search"]
            qs = qs.filter(Q(afiliado__nombre__icontains=texto) | Q(afiliado__numero__icontains=texto) | Q(afiliado__documento__icontains=texto) | Q(numero_externo__icontains=texto))
        return qs

    def datos_compra_circuito(self, obj):
        """Medicamentos, prótesis y órtesis en el circuito (#389), sin datos clínicos del pedido."""
        if not obj.comun.tipo_producto_compra:
            return {"compra_por_circuito": False, "compra_dictaminada": None}
        dictamen = circuito.dictamen_con_compra(obj)
        resumen = None
        if dictamen:
            pedido = dictamen.compra["pedido"]
            resumen = {"cantidad": dictamen.cantidad, "vigencia_desde": dictamen.vigencia_desde,
                       "vigencia_hasta": dictamen.vigencia_hasta, "tiene_recupero": pedido["tiene_recupero"],
                       "requiere_gerencia": bool(pedido.get("requiere_gerencia")), "periodos": len(dictamen.compra["periodos"])}
        return {"compra_por_circuito": bool(getattr(self, "_circuito_en_uso", False)), "compra_dictaminada": resumen}

    def serializar(self, obj, *, detalle=False, financiador=None):
        if financiador and not hasattr(self, "_resuelve_autorizaciones"):
            self._resuelve_autorizaciones = puede_resolver_autorizaciones(self.request.user, financiador)
        if financiador and not hasattr(self, "_puede_cargar_manual"):
            self._puede_cargar_manual = puede_cargar_manual(self.request.user, financiador)
        if financiador and not hasattr(self, "_areas"):
            self._areas = areas_designadas(self.request.user, financiador)
            self._circuito_en_uso = circuito_en_uso(financiador)
        datos = self.serializer_class(obj, context={"request": self.request, "financiador": financiador,
            "puede_cargar_manual": getattr(self, "_puede_cargar_manual", False),
            "resuelve_autorizaciones": getattr(self, "_resuelve_autorizaciones", False),
            "areas": getattr(self, "_areas", set()), "circuito_en_uso": getattr(self, "_circuito_en_uso", False)}).data
        if detalle:
            etiquetas = dict(m.EtapaAutorizacion.choices)
            datos["historial"] = [{"id": e.pk, "accion": e.accion, "anterior": e.anterior,
                "estado": e.estado, "revision": e.revision, "motivo": e.motivo,
                "etapa_anterior": e.etapa_anterior, "etapa": e.etapa,
                "etapa_anterior_texto": etiquetas.get(e.etapa_anterior, ""), "etapa_texto": etiquetas.get(e.etapa, ""),
                "decision": e.peticion.get("decision", "") if e.accion in ("dictaminar", "resolver_gerencia") else "",
                "motivo_advertencia": e.peticion.get("motivo_advertencia", ""),
                "usuario_nombre": e.usuario.nombre_completo if e.usuario_id else "Sistema",
                "creado": e.creado} for e in obj.historial.select_related("usuario").all()]
        if detalle and financiador:
            datos["dictamenes"] = [{"id": d.pk, "area": d.area, "area_texto": d.get_area_display(), "decision": d.decision,
                "decision_texto": d.get_decision_display(), "cantidad": d.cantidad, "vigencia_desde": d.vigencia_desde,
                "vigencia_hasta": d.vigencia_hasta, "motivo_rechazo": d.motivo_rechazo,
                "motivo_rechazo_texto": d.motivo_rechazo, "motivo": d.motivo,
                "usuario_nombre": d.usuario.nombre_completo, "creado": d.creado}
                for d in obj.dictamenes.select_related("usuario").all()]
        if detalle and financiador:
            datos["validaciones"] = validaciones.evaluar(obj)
            datos.update(self.datos_compra_circuito(obj))
        if detalle and financiador and self._resuelve_autorizaciones:
            datos["puede_preparar_compra"] = puede_consultar_prescripciones(self.request.user, financiador)
            if datos["puede_preparar_compra"]:
                datos["prescripcion_pdf"] = obj.tiene_prescripcion_pdf
        if obj.tiene_prescripcion:
            datos["prescripcion_estado"] = "presentada"
        if detalle and obj.pedido_id:
            datos["pedido"] = self.datos_pedido(obj.pedido, financiador)
        if detalle and financiador:
            datos["puede_elegir_prestador"] = bool(obj.origen == "ticket" and obj.estado == "pendiente"
                                                   and prestador.puede_elegir(self.request.user, obj))
        return datos

    def datos_pedido(self, pedido, financiador):
        """Datos comunes del pedido; el diagnóstico sólo con designación clínica."""
        from .autorizaciones_ticket import puede_descargar_adjunto
        datos = {"id": pedido.pk, "ticket": pedido.ticket_id, "ticket_codigo": pedido.ticket.codigo,
            "tipo": pedido.tipo, "tipo_nombre": pedido.get_tipo_display(), "fecha_solicitud": pedido.fecha_solicitud,
            "medico_solicitante": pedido.medico_solicitante, "matricula": pedido.matricula,
            "prestador_propuesto": pedido.prestador_propuesto_id,
            "prestador_propuesto_nombre": pedido.prestador_propuesto.nombre if pedido.prestador_propuesto_id else "",
            "prestador_propuesto_texto": pedido.prestador_propuesto_texto, "alerta": pedido.alerta,
            "amparo_limite": pedido.amparo_limite, "fecha_indicacion": pedido.fecha_indicacion,
            "adjuntos": [{"id": adj.pk, "tipo": adj.tipo, "tipo_nombre": adj.get_tipo_display(), "nombre": adj.nombre,
                          "tamano": adj.tamano, "creado": adj.creado,
                          "puede_descargar": bool(financiador and puede_descargar_adjunto(self.request.user, adj, financiador))}
                         for adj in pedido.adjuntos.select_related("pedido__ticket")]}
        if financiador and puede_consultar_prescripciones(self.request.user, financiador):
            datos["diagnostico_cie10"] = pedido.diagnostico_cie10
        return datos

    def auditar_lectura(self, objetos, financiador=None):
        # Usuario/hospital/ciudadano original; acceso administrativo obligatorio.
        with transaction.atomic():
            registrar_accesos(self.request, AccesoClinico.Tipo.FINANCIADOR if financiador else AccesoClinico.Tipo.DETALLE,
                "solicitudautorizacion", a.accesos_solicitudes(objetos), estricto=True)
            if financiador:
                auditar(self.request.user, "consultar_autorizaciones", financiador,
                    financiador=m.Financiador.objects.get(pk=financiador))

    def list(self, request):
        qs = self.get_queryset()
        pagina = list(self.paginate_queryset(qs))
        f = self.ambito()
        response = self.get_paginated_response([self.serializar(obj, financiador=f.get("financiador")) for obj in pagina])
        response.data["opciones"] = {"instituciones": list(Institucion.objects.filter(pk__in=qs.values("institucion_id")).order_by("nombre", "pk").values("id", "nombre"))}
        self.auditar_lectura(pagina, f.get("financiador"))
        return response

    @action(detail=False, methods=["get"])
    def conteos(self, request):
        """Totales de la bandeja con los mismos filtros que la lista, salvo estado y grupo.

        Una sola fuente para las pestañas y para la tarjeta de Inicio.
        """
        f = {k: v for k, v in self.ambito().items() if k not in ("estado", "grupo")}
        ahora = timezone.now()
        abiertas = m.SolicitudAutorizacion.ABIERTAS
        en_plazo = Q(plazo_respuesta__isnull=True) | Q(plazo_respuesta__gt=ahora)
        datos = self.filtrar(f, con_estado=False).aggregate(
            pendiente=Count("pk", filter=Q(estado="pendiente")),
            observada=Count("pk", filter=Q(estado="observada")),
            resueltas=Count("pk", filter=~Q(estado__in=abiertas)),
            todas=Count("pk"),
            vencidas_abiertas=Count("pk", filter=Q(estado__in=abiertas) & ~en_plazo),
            pendiente_en_plazo=Count("pk", filter=Q(estado="pendiente") & en_plazo),
            observada_en_plazo=Count("pk", filter=Q(estado="observada") & en_plazo),
            **({"con_alerta": Count("pk", filter=Q(estado__in=abiertas) & (Q(urgente=True) | Q(amparo_limite__isnull=False))),
                "plazo_area_vencido": Count("pk", filter=Q(estado="pendiente", plazo_etapa__lte=ahora))} if f.get("area") else {}),
        )
        return Response(datos)

    @action(detail=False, methods=["get"])
    def circuito(self, request):
        """Áreas, bandejas visibles, motivos y plazos del circuito para el usuario (#383)."""
        financiador = self.ambito().get("financiador")
        if not financiador:
            raise PermissionDenied("El circuito entre áreas corresponde al financiador.")
        requerir_financiador(request.user, financiador)
        propias = areas_designadas(request.user, financiador)
        plazos = {area: etapas.dias_area(financiador, area) for area in etapas.AREAS_CON_PLAZO}
        return Response({
            "areas": [{"id": valor, "nombre": nombre, "dias_habiles": plazos[valor],
                       "bandeja_visible": puede_ver_bandeja_area(request.user, financiador, valor)}
                      for valor, nombre in m.EtapaAutorizacion.choices],
            "areas_designadas": sorted(propias, key=list(DESIGNACION_AREA).index),
            "resuelve_autorizaciones": puede_resolver_autorizaciones(request.user, financiador),
            "destinos_derivar": list(circuito.DESTINOS_DERIVAR),
            "motivos_rechazo": [{"id": texto, "nombre": texto} for texto in etapas.motivos_rechazo(financiador)],
        })

    def retrieve(self, request, pk=None):
        obj = self.get_object()
        f = self.ambito()
        respuesta = self.serializar(obj, detalle=True, financiador=f.get("financiador"))
        self.auditar_lectura([obj], f.get("financiador"))
        return Response(respuesta)

    def create(self, request):
        d = SolicitarAutorizacionSerializer(data=request.data)
        d.is_valid(raise_exception=True)
        valores = dict(d.validated_data)
        caso = get_object_or_404(a.casos_permitidos(request.user), pk=valores.pop("caso"))
        prestacion = get_object_or_404(Prestacion, pk=valores.pop("prestacion"), institucion_id=caso.institucion_id)
        obj = a.solicitar(caso=caso, prestacion=prestacion, usuario=request.user, **valores)
        return Response(self.serializar(consulta_solicitudes().get(pk=obj.pk), detalle=True), status=201)

    @extend_schema(request=SolicitarConPrescripcionSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["post"], url_path="con-prescripcion", parser_classes=[MultiPartParser])
    def con_prescripcion(self, request):
        from .prescripciones_autorizacion import presentar
        if len(request.FILES.getlist("prescripcion")) != 1 or set(request.FILES) != {"prescripcion"}:
            raise serializers.ValidationError("Adjuntá exactamente una prescripción.")
        entrada = SolicitarConPrescripcionSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        datos = dict(entrada.validated_data)
        caso = get_object_or_404(a.casos_permitidos(request.user), pk=datos.pop("caso"))
        prestacion = get_object_or_404(Prestacion, pk=datos.pop("prestacion"), institucion_id=caso.institucion_id)
        obj = presentar(caso=caso, prestacion=prestacion, usuario=request.user, **datos)
        return Response(self.serializar(consulta_solicitudes().get(pk=obj.pk), detalle=True), status=201)

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def prescripcion(self, request, pk=None):
        from .permisos import requerir_consultar_prescripciones
        from .prescripciones_autorizacion import almacenamiento
        financiador = self.ambito().get("financiador")
        if not financiador:
            raise PermissionDenied("La consulta de prescripciones corresponde a Auditoría Médica del financiador.")
        requerir_consultar_prescripciones(request.user, financiador)
        obj = self.get_object()
        documento = get_object_or_404(m.PrescripcionAutorizacion, solicitud=obj)
        try:
            archivo = almacenamiento().open(documento.ruta, "rb")
        except FileNotFoundError as error:
            raise Http404 from error
        try:
            registrar_accesos(request, AccesoClinico.Tipo.FINANCIADOR, "prescripcionautorizacion", [{
                "ciudadano": obj.ciudadano, "institucion_id": obj.institucion_id,
                "objeto_id": documento.pk, "detalle": "Descarga iniciada de prescripción",
            }], estricto=True)
            respuesta = FileResponse(archivo, as_attachment=True, filename=f"prescripcion{documento.extension}",
                content_type=documento.content_type)
            respuesta["X-Content-Type-Options"] = "nosniff"
            return respuesta
        except Exception:
            archivo.close()
            raise

    @action(detail=False, methods=["post"])
    def manual(self, request):
        financiador = self.ambito().get("financiador")
        if not financiador:
            raise PermissionDenied("La solicitud manual se carga en el ámbito financiador.")
        requerir_carga_manual(request.user, financiador)
        entrada = SolicitarManualSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        datos = dict(entrada.validated_data)
        afiliado = get_object_or_404(m.Afiliado, pk=datos.pop("afiliado"), financiador_id=financiador)
        institucion = get_object_or_404(Institucion, pk=datos.pop("institucion"))
        comun = get_object_or_404(m.PrestacionComun, pk=datos.pop("comun"))
        oficio = datos.pop("oficio", None)
        with archivos_compra({"amparo_oficio_ruta": oficio} if oficio else {}) as carga, transaction.atomic():
            obj = a.solicitar_manual(financiador_id=financiador, afiliado=afiliado, institucion=institucion,
                comun=comun, usuario=request.user, carga_compra=carga, **datos)
            obj = consulta_solicitudes().get(pk=obj.pk)
            respuesta = self.serializar(obj, detalle=True, financiador=financiador)
            self.auditar_lectura([obj], financiador)
        return Response(respuesta, status=201)

    @action(detail=False, methods=["get"], url_path="opciones-manual")
    def opciones_manual(self, request):
        financiador = self.ambito().get("financiador")
        if not financiador:
            raise PermissionDenied("Las opciones manuales corresponden al financiador.")
        requerir_carga_manual(request.user, financiador)
        hoy, ahora = timezone.localdate(), timezone.now()
        afiliados = m.Afiliado.objects.filter(q_cobertura(hoy), financiador_id=financiador)
        busqueda = request.query_params.get("search", "").strip()
        if busqueda:
            afiliados = afiliados.filter(Q(nombre__icontains=busqueda) | Q(numero__icontains=busqueda)
                | Q(documento__icontains=busqueda))
        convenios = convenios_vigentes().filter(financiador_id=financiador)
        instituciones = list(Institucion.objects.filter(pk__in=convenios.values("institucion_id"))
            .order_by("nombre", "pk").values("id", "nombre"))
        prestaciones = []
        afiliado_id = request.query_params.get("afiliado", "")
        institucion_id = request.query_params.get("hospital", "")
        if afiliado_id.isdigit() and institucion_id.isdigit() and convenios.filter(institucion_id=institucion_id).exists():
            afiliado = afiliados.filter(pk=afiliado_id).first() if not busqueda else m.Afiliado.objects.filter(
                q_cobertura(hoy), financiador_id=financiador, pk=afiliado_id).first()
            if afiliado:
                from types import SimpleNamespace
                for comun in m.PrestacionComun.objects.filter(activo=True).order_by("nombre", "pk"):
                    regla = regla_aplicable(SimpleNamespace(afiliado=afiliado, plan_id=afiliado.plan_id), comun, hoy, ahora)
                    if regla and regla.requiere_autorizacion:
                        prestaciones.append({"id": comun.pk, "nombre": comun.nombre, "codigo": comun.codigo})
        return Response({"afiliados": list(afiliados.order_by("nombre", "pk").values("id", "nombre", "numero", "documento")[:30]),
            "instituciones": instituciones, "prestaciones": prestaciones})

    @action(detail=False, methods=["get"])
    def contexto(self, request):
        raw = request.query_params.get("caso", "")
        if not raw.isdigit():
            raise serializers.ValidationError("Indicá el caso.")
        caso = get_object_or_404(a.casos_permitidos(request.user), pk=int(raw))
        activo = m.ConfiguracionHospital.objects.filter(institucion_id=caso.institucion_id, activo=True).exists()
        afiliacion = m.AfiliacionCaso.objects.filter(caso=caso, hecho_revision=None).select_related("afiliado__financiador").first()
        puede = bool(activo and afiliacion and afiliacion.afiliado_id and afiliacion.estado == "verificada"
            and tiene_cobertura(afiliacion.afiliado)[0]
            and convenios_vigentes().filter(institucion_id=caso.institucion_id,
                financiador_id=afiliacion.afiliado.financiador_id).exists()
            and caso.nodo_actual_id and caso.estado not in caso.ESTADOS_FINALIZADOS)
        prestaciones = []
        if puede:
            for prestacion in Prestacion.objects.filter(institucion_id=caso.institucion_id, nodo_id=caso.nodo_actual_id, activo=True).select_related("vinculoprestacion__comun"):
                vinculo = getattr(prestacion, "vinculoprestacion", None)
                regla = regla_aplicable(afiliacion, vinculo.comun, timezone.localdate(), timezone.now()) if vinculo else None
                if regla and regla.requiere_autorizacion:
                    prestaciones.append({"id": prestacion.pk, "nombre": prestacion.nombre, "codigo": prestacion.codigo})
        from .esperas import puede_continuar_autorizacion
        return Response({"caso": caso.pk, "intento": str(a.intento_actual(caso)), "prestaciones": prestaciones,
            "espera_autorizacion": caso.espera_autorizacion,
            "puede_continuar_autorizacion": puede_continuar_autorizacion(request.user, caso),
            "puede_solicitar": puede and bool(prestaciones), "motivo": "" if puede and prestaciones else "Verificá afiliación, paso actual y una regla que requiera autorización."})

    def _mutar(self, serializer, servicio, *, financiador):
        obj = self.get_object()
        ambito_financiador = bool(self.ambito().get("financiador"))
        if ambito_financiador != (financiador or obj.origen in ("manual", "ticket")):
            raise PermissionDenied("Esta operación corresponde al otro ámbito de la solicitud.")
        entrada = serializer(data=self.request.data)
        entrada.is_valid(raise_exception=True)
        obj = servicio(solicitud=obj, usuario=self.request.user, **entrada.validated_data)
        obj = consulta_solicitudes().get(pk=obj.pk)
        respuesta = self.serializar(obj, detalle=True, financiador=self.ambito().get("financiador"))
        self.auditar_lectura([obj], self.ambito().get("financiador"))
        return Response(respuesta)

    @action(detail=True, methods=["post"])
    def resolver(self, request, pk=None):
        with ExitStack() as cargas, transaction.atomic():
            def resolver_con_adjuntos(*, oficio=None, receta_papel=None, **datos):
                archivos = {campo: archivo for campo, archivo in {
                    "oficio_ruta": oficio, "receta_papel_ruta": receta_papel,
                }.items() if archivo is not None}
                carga = cargas.enter_context(archivos_compra(archivos))
                return a.resolver(**datos, carga_compra=carga)

            return self._mutar(ResolverAutorizacionSerializer, resolver_con_adjuntos, financiador=True)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def derivar(self, request, pk=None):
        return self._mutar(DerivarAutorizacionSerializer, circuito.derivar, financiador=True)

    @action(detail=True, methods=["post"])
    def dictaminar(self, request, pk=None):
        with ExitStack() as cargas, transaction.atomic():
            def dictaminar_con_adjuntos(*, oficio=None, receta_papel=None, **datos):
                archivos = {campo: archivo for campo, archivo in {
                    "oficio_ruta": oficio, "receta_papel_ruta": receta_papel,
                }.items() if archivo is not None}
                carga = cargas.enter_context(archivos_compra(archivos))
                return circuito.dictaminar(**datos, carga_compra=carga)

            return self._mutar(DictaminarAutorizacionSerializer, dictaminar_con_adjuntos, financiador=True)

    @action(detail=True, methods=["post"], url_path="resolver-gerencia")
    @transaction.atomic
    def resolver_gerencia(self, request, pk=None):
        return self._mutar(ResolverGerenciaSerializer, circuito.resolver_gerencia, financiador=True)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def cerrar(self, request, pk=None):
        return self._mutar(CerrarAutorizacionSerializer, circuito.cerrar, financiador=True)

    # --- Prestador sugerido y elección (#387) ---

    @action(detail=True, methods=["get"], url_path="prestadores-sugeridos")
    def prestadores_sugeridos(self, request, pk=None):
        obj = self.get_object()
        if not self.ambito().get("financiador"):
            raise PermissionDenied("El prestador se elige en el ámbito financiador.")
        prestador.requerir_elegir(request.user, obj)
        return Response(prestador.prestadores_sugeridos(obj))

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def comprobante(self, request, pk=None):
        from .comprobante_autorizacion import nombre_archivo, pdf
        financiador = self.ambito().get("financiador")
        if not financiador:
            raise PermissionDenied("El comprobante se descarga en el ámbito financiador.")
        requerir_financiador(request.user, financiador)
        # Por el comprobante y no por la solicitud visible: Liquidaciones lo necesita aunque el convenio
        # o la cobertura ya hayan cerrado (mismo alcance que `emitidas`).
        comprobante = get_object_or_404(m.ComprobanteAutorizacion.objects.select_related("financiador"),
                                        solicitud_id=pk, financiador_id=financiador)
        auditar(request.user, "descargar_comprobante_autorizacion", comprobante.solicitud_id, financiador=comprobante.financiador)
        respuesta = HttpResponse(pdf(comprobante), content_type="application/pdf")
        respuesta["Content-Disposition"] = f'attachment; filename="{nombre_archivo(comprobante)}"'
        return respuesta

    @action(detail=False, methods=["get"])
    def emitidas(self, request):
        """Autorizaciones emitidas para el control de Liquidaciones (S6): número, prestador, prestaciones, cantidad y vigencia."""
        f = self.ambito()
        if not f.get("financiador"):
            raise PermissionDenied("Las autorizaciones emitidas se consultan en el ámbito financiador.")
        requerir_financiador(request.user, f["financiador"])
        qs = m.ComprobanteAutorizacion.objects.filter(financiador_id=f["financiador"], tipo="autorizacion").select_related(
            "solicitud__institucion", "solicitud__afiliado").order_by("-emitido_en", "-pk")
        if f.get("search"):
            texto = f["search"]
            qs = qs.filter(Q(numero__icontains=texto) | Q(solicitud__afiliado__nombre__icontains=texto)
                           | Q(solicitud__afiliado__numero__icontains=texto) | Q(solicitud__institucion__nombre__icontains=texto))
        if f.get("hospital"):
            qs = qs.filter(solicitud__institucion_id=f["hospital"])
        if f.get("desde"):
            qs = qs.filter(emitido_en__date__gte=f["desde"])
        if f.get("hasta"):
            qs = qs.filter(emitido_en__date__lte=f["hasta"])
        pagina = self.paginate_queryset(qs)
        filas = [{"id": c.pk, "numero": c.numero, "solicitud": c.solicitud_id, "emitido_en": c.emitido_en,
                  "afiliado_nombre": c.datos["afiliado"]["nombre"], "afiliado_numero": c.datos["afiliado"]["numero"],
                  "prestador": c.datos["prestador"]["nombre"], "institucion": c.solicitud.institucion_id,
                  "prestaciones": c.datos["prestaciones"], "cantidad": sum(p["cantidad"] for p in c.datos["prestaciones"]),
                  "vigencia_desde": c.datos["vigencia_desde"], "vigencia_hasta": c.datos["vigencia_hasta"],
                  "estado_solicitud": c.solicitud.estado} for c in pagina]
        return self.get_paginated_response(filas)

    @action(detail=True, methods=["post"], url_path="elegir-prestador")
    @transaction.atomic
    def elegir_prestador(self, request, pk=None):
        return self._mutar(ElegirPrestadorSerializer, prestador.elegir_prestador, financiador=True)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def reenviar(self, request, pk=None):
        return self._mutar(ReenviarAutorizacionSerializer, a.reenviar, financiador=False)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def anular(self, request, pk=None):
        return self._mutar(AnularAutorizacionSerializer, a.anular, financiador=False)

    # --- Pedidos desde un ticket de la Ticketera (#384) ---

    def _financiador_ticket(self):
        financiador = self.ambito().get("financiador")
        if not financiador:
            raise PermissionDenied("Los pedidos desde un ticket corresponden al ámbito financiador.")
        requerir_financiador(self.request.user, financiador)
        return financiador

    def _ticket_visible(self, financiador, ticket_id):
        """Un ticket que el usuario no ve se responde como inexistente, como en la Ticketera."""
        from apps.ticketera.models import Ticket
        from apps.ticketera.permisos import alcance_de_ticket
        ticket = get_object_or_404(Ticket.objects.select_related("area"), pk=ticket_id, financiador_id=financiador)
        alcance = alcance_de_ticket(self.request.user, ticket)
        if alcance is None:
            raise Http404
        return ticket, alcance

    def _archivos_pedido(self):
        permitidos = set(ADJUNTOS_PEDIDO)
        desconocidos = set(self.request.FILES) - permitidos
        if desconocidos:
            raise serializers.ValidationError({campo: "Adjunto no admitido." for campo in sorted(desconocidos)})
        return [(tipo, archivo) for tipo in ADJUNTOS_PEDIDO for archivo in self.request.FILES.getlist(tipo)]

    @extend_schema(request=SolicitarDesdeTicketSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["post"], url_path="desde-ticket", parser_classes=[MultiPartParser, FormParser, JSONParser])
    def desde_ticket(self, request):
        from .autorizaciones_ticket import solicitar_desde_ticket
        financiador = self._financiador_ticket()
        requerir_carga_manual(request.user, financiador)
        campos = {k: v for k, v in request.data.items() if k not in ADJUNTOS_PEDIDO}
        entrada = SolicitarDesdeTicketSerializer(data=campos)
        entrada.is_valid(raise_exception=True)
        datos = dict(entrada.validated_data)
        ticket, _ = self._ticket_visible(financiador, datos.pop("ticket"))
        afiliado = get_object_or_404(m.Afiliado, pk=datos.pop("afiliado"), financiador_id=financiador)
        comunes = m.PrestacionComun.objects.in_bulk([p["comun"] for p in datos["prestaciones"]])
        if len(comunes) != len({p["comun"] for p in datos["prestaciones"]}):
            raise serializers.ValidationError({"prestaciones": "Alguna prestación no existe."})
        datos["prestaciones"] = [{"comun": comunes[p["comun"]], "cantidad": p["cantidad"]} for p in datos["prestaciones"]]
        if datos.get("prestador_propuesto"):
            datos["prestador_propuesto"] = get_object_or_404(Institucion, pk=datos["prestador_propuesto"])
        with transaction.atomic():
            pedido = solicitar_desde_ticket(ticket=ticket, afiliado=afiliado, usuario=request.user,
                                            adjuntos=self._archivos_pedido(), **datos)
            solicitudes = list(consulta_solicitudes().filter(pedido=pedido).order_by("pk"))
            respuesta = {"pedido": self.datos_pedido(pedido, financiador),
                         "solicitudes": [self.serializar(obj, financiador=financiador) for obj in solicitudes]}
            self.auditar_lectura(solicitudes, financiador)
        return Response(respuesta, status=201)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"], url_path="ticket")
    def por_ticket(self, request):
        """Panel del ticket: estado de cada solicitud y qué falta cuando está observada."""
        from .autorizaciones_ticket import puede_operar_ticket
        from apps.ticketera.permisos import ve_internos
        financiador = self._financiador_ticket()
        raw = request.query_params.get("ticket", "")
        if not raw.isdigit():
            raise serializers.ValidationError("Indicá el ticket.")
        ticket, alcance = self._ticket_visible(financiador, int(raw))
        internos = ve_internos(alcance, ticket)
        opera = puede_operar_ticket(request.user, ticket)
        pedidos = m.PedidoAutorizacion.objects.filter(ticket=ticket).prefetch_related("adjuntos").order_by("creado", "pk")
        solicitudes = list(consulta_solicitudes().filter(pedido__ticket=ticket).order_by("pk"))
        por_pedido = {}
        for obj in solicitudes:
            vigente = tiene_cobertura(obj.afiliado)[0] and (not obj.plazo_respuesta or obj.plazo_respuesta > timezone.now())
            por_pedido.setdefault(obj.pedido_id, []).append({
                "id": obj.pk, "codigo": obj.comun.codigo, "prestacion_nombre": obj.comun.nombre,
                "cantidad_solicitada": obj.cantidad_solicitada, "cantidad_aprobada": obj.cantidad_aprobada,
                "estado": obj.estado, "estado_nombre": obj.get_estado_display(), "revision": obj.revision,
                # Observaciones para el afiliado: el motivo administrativo, nunca la justificación clínica.
                "observacion": obj.motivo_resolucion if obj.estado in ("observada", "rechazada", "anulada") else "",
                "puede_reenviar": bool(opera and obj.estado == "observada" and vigente),
                "puede_anular": bool(opera and obj.estado in obj.ABIERTAS),
                "comprobante": datos_comprobante(obj),
                "actualizado": obj.actualizado,
            })
        datos = []
        for pedido in pedidos:
            fila = {"id": pedido.pk, "tipo": pedido.tipo, "tipo_nombre": pedido.get_tipo_display(),
                    "fecha_solicitud": pedido.fecha_solicitud, "alerta": pedido.alerta, "amparo_limite": pedido.amparo_limite,
                    "creado": pedido.creado, "solicitudes": por_pedido.get(pedido.pk, [])}
            if internos:
                fila["adjuntos"] = [{"id": adj.pk, "tipo": adj.tipo, "tipo_nombre": adj.get_tipo_display(), "nombre": adj.nombre}
                                    for adj in pedido.adjuntos.all()]
            datos.append(fila)
        if solicitudes:
            self.auditar_lectura(solicitudes, financiador)
        return Response({"ticket": ticket.pk, "codigo": ticket.codigo, "puede_crear": opera, "pedidos": datos})

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=["get"], url_path="opciones-ticket")
    def opciones_ticket(self, request):
        """Afiliados, prestaciones que requieren autorización y catálogos del formulario."""
        from .autorizaciones_ticket import requerir_operar_ticket
        financiador = self._financiador_ticket()
        raw = request.query_params.get("ticket", "")
        if not raw.isdigit():
            raise serializers.ValidationError("Indicá el ticket.")
        ticket, _ = self._ticket_visible(financiador, int(raw))
        requerir_operar_ticket(request.user, ticket)
        hoy, ahora = timezone.localdate(), timezone.now()
        afiliados = m.Afiliado.objects.filter(q_cobertura(hoy), financiador_id=financiador)
        busqueda = request.query_params.get("search", "").strip() or ticket.solicitante_identificacion.strip()
        sugeridos = afiliados.filter(Q(nombre__icontains=busqueda) | Q(numero__icontains=busqueda)
                                     | Q(documento__icontains=busqueda)) if busqueda else afiliados.none()
        prestaciones, sin_autorizacion = [], []
        afiliado_id = request.query_params.get("afiliado", "")
        afiliado = afiliados.filter(pk=afiliado_id).first() if afiliado_id.isdigit() else None
        if afiliado:
            from types import SimpleNamespace
            for comun in m.PrestacionComun.objects.filter(activo=True).order_by("nombre", "pk"):
                regla = regla_aplicable(SimpleNamespace(afiliado=afiliado, plan_id=afiliado.plan_id), comun, hoy, ahora)
                if regla and regla.requiere_autorizacion:
                    prestaciones.append({"id": comun.pk, "nombre": comun.nombre, "codigo": comun.codigo})
                elif regla:
                    # #386 (S3): se informa al cargar el pedido; no se abre solicitud.
                    sin_autorizacion.append({"id": comun.pk, "nombre": comun.nombre, "codigo": comun.codigo})
        convenios = convenios_vigentes().filter(financiador_id=financiador)
        return Response({
            "afiliados": list(sugeridos.order_by("nombre", "pk").values("id", "nombre", "numero", "documento")[:30]),
            "prestaciones": prestaciones, "sin_autorizacion": sin_autorizacion,
            "instituciones": list(Institucion.objects.filter(pk__in=convenios.values("institucion_id"))
                                  .order_by("nombre", "pk").values("id", "nombre")),
            "tipos": [{"id": k, "nombre": v} for k, v in m.PedidoAutorizacion.TIPOS],
            "alertas": [{"id": k, "nombre": v} for k, v in m.PedidoAutorizacion.ALERTAS],
            "tipos_adjunto": [{"id": k, "nombre": v} for k, v in m.AdjuntoPedidoAutorizacion.TIPOS],
        })

    @extend_schema(request=AdjuntarPedidoSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], parser_classes=[MultiPartParser])
    def adjuntos(self, request, pk=None):
        from .autorizaciones_ticket import agregar_adjuntos
        financiador = self._financiador_ticket()
        obj = self.get_object()
        archivos = request.FILES.getlist("archivo")
        if set(request.FILES) - {"archivo"} or not archivos:
            raise serializers.ValidationError("Adjuntá uno o más archivos en el campo «archivo».")
        entrada = AdjuntarPedidoSerializer(data={"tipo": request.data.get("tipo")})
        entrada.is_valid(raise_exception=True)
        with transaction.atomic():
            pedido = agregar_adjuntos(solicitud=obj, usuario=request.user,
                                      adjuntos=[(entrada.validated_data["tipo"], archivo) for archivo in archivos])
            respuesta = self.datos_pedido(pedido, financiador)
        return Response(respuesta, status=201)

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def adjunto(self, request, pk=None):
        from .autorizaciones_ticket import puede_descargar_adjunto
        from .prescripciones_autorizacion import almacenamiento
        financiador = self._financiador_ticket()
        obj = self.get_object()
        raw = request.query_params.get("id", "")
        if not raw.isdigit() or not obj.pedido_id:
            raise Http404
        documento = get_object_or_404(m.AdjuntoPedidoAutorizacion.objects.select_related("pedido__ticket"),
                                      pk=int(raw), pedido_id=obj.pedido_id)
        if not puede_descargar_adjunto(request.user, documento, financiador):
            raise PermissionDenied("Este documento requiere designación de Auditoría Médica del financiador.")
        try:
            archivo = almacenamiento().open(documento.ruta, "rb")
        except FileNotFoundError as error:
            raise Http404 from error
        try:
            registrar_accesos(request, AccesoClinico.Tipo.FINANCIADOR, "adjuntopedidoautorizacion", [{
                "ciudadano": obj.ciudadano, "institucion_id": obj.institucion_id, "objeto_id": documento.pk,
                "detalle": f"Descarga iniciada de {documento.get_tipo_display().lower()} (solicitud={obj.pk})",
            }], estricto=True)
            respuesta = FileResponse(archivo, as_attachment=True, filename=f"{documento.tipo}{documento.extension}",
                                     content_type=documento.content_type)
            respuesta["X-Content-Type-Options"] = "nosniff"
            return respuesta
        except Exception:
            archivo.close()
            raise
