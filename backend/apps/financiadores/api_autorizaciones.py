"""Bandeja administrativa acotada; nunca serializa la historia clínica del caso."""
from contextlib import ExitStack

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Exists, F, OuterRef, Q, Sum
from django.shortcuts import get_object_or_404
from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser
from drf_spectacular.utils import extend_schema, extend_schema_view, OpenApiTypes

from apps.auditoria.mixins import registrar_accesos
from apps.auditoria.models import AccesoClinico
from apps.finanzas.models import Prestacion
from apps.instituciones.models import Institucion
from . import autorizaciones as a, models as m
from .cobertura import regla_aplicable
from .compras import archivos_compra, validar_pdf
from .permisos import puede_cargar_manual, puede_consultar_prescripciones, puede_resolver_autorizaciones, requerir_carga_manual, requerir_financiador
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
    origen = serializers.ChoiceField(choices=["institucion", "manual"], required=False)

    def validate(self, datos):
        if bool(datos.get("financiador")) == bool(datos.get("institucion")):
            raise serializers.ValidationError("Indicá exactamente un ámbito: financiador o institución.")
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


class ResolverAutorizacionSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)
    decision = serializers.ChoiceField(choices=["observar", "aprobar", "rechazar"])
    motivo = serializers.CharField(max_length=255)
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


class AnularAutorizacionSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)
    motivo = serializers.CharField(max_length=255)
    clave = serializers.UUIDField()


class SolicitudAutorizacionSerializer(serializers.ModelSerializer):
    anterior = serializers.PrimaryKeyRelatedField(read_only=True)
    financiador_nombre = serializers.CharField(source="financiador.nombre")
    institucion_nombre = serializers.CharField(source="institucion.nombre")
    prestacion_nombre = serializers.SerializerMethodField()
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
    vigencia_sugerida = serializers.SerializerMethodField()

    class Meta:
        model = m.SolicitudAutorizacion
        fields = ["id", "origen", "creado_por_nombre", "financiador", "financiador_nombre", "institucion", "institucion_nombre",
            "convenio", "caso", "nodo", "intento", "anterior", "prestacion", "prestacion_nombre", "comun", "codigo",
            "afiliado_nombre", "afiliado_numero", "documento", "estado", "revision", "cantidad_solicitada", "tipo_producto_compra",
            "cantidad_aprobada", "cantidades", "plazo_respuesta", "vigencia_desde", "vigencia_hasta",
            "justificacion", "urgente", "amparo_limite", "motivo_resolucion", "evidencia", "numero_externo", "creado",
            "actualizado", "puede_resolver", "puede_reenviar", "puede_anular", "motivo_sin_acciones", "vigencia_sugerida"]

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

    def get_prestacion_nombre(self, obj) -> str:
        return obj.prestacion.nombre if obj.prestacion_id else obj.comun.nombre

    def get_puede_resolver(self, obj) -> bool:
        return bool(self.context.get("financiador") and obj.estado in obj.ABIERTAS
            and (not obj.plazo_respuesta or obj.plazo_respuesta > timezone.now())
            and self.context.get("resuelve_autorizaciones", False))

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
        if not self.context.get("resuelve_autorizaciones", False):
            return "sin_permiso"
        return "plazo_vencido"

    def get_puede_reenviar(self, obj) -> bool:
        vigente = (tiene_cobertura(obj.afiliado)[0] and obj.convenio_vigente
                   and (not obj.plazo_respuesta or obj.plazo_respuesta > timezone.now()))
        if obj.origen == "manual":
            return bool(self.context.get("puede_cargar_manual") and obj.estado == "observada"
                and vigente)
        return bool(not self.context.get("financiador") and obj.estado == "observada"
            and obj.intento == a.intento_actual(obj.caso) and obj.caso.estado not in obj.caso.ESTADOS_FINALIZADOS
            and vigente)

    def get_puede_anular(self, obj) -> bool:
        if obj.origen == "manual":
            return bool(self.context.get("puede_cargar_manual") and obj.estado in obj.ABIERTAS)
        return bool(not self.context.get("financiador") and obj.estado in obj.ABIERTAS)


def consulta_solicitudes():
    return m.SolicitudAutorizacion.objects.select_related(
        "financiador", "institucion", "prestacion", "comun", "afiliado__financiador", "afiliado__titular", "ciudadano", "caso", "convenio", "creado_por",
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
    reenviar=extend_schema(request=ReenviarAutorizacionSerializer, responses=OpenApiTypes.OBJECT),
    anular=extend_schema(request=AnularAutorizacionSerializer, responses=OpenApiTypes.OBJECT),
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
        if f.get("search"):
            texto = f["search"]
            qs = qs.filter(Q(afiliado__nombre__icontains=texto) | Q(afiliado__numero__icontains=texto) | Q(afiliado__documento__icontains=texto) | Q(numero_externo__icontains=texto))
        return qs

    def serializar(self, obj, *, detalle=False, financiador=None):
        if financiador and not hasattr(self, "_resuelve_autorizaciones"):
            self._resuelve_autorizaciones = puede_resolver_autorizaciones(self.request.user, financiador)
        if financiador and not hasattr(self, "_puede_cargar_manual"):
            self._puede_cargar_manual = puede_cargar_manual(self.request.user, financiador)
        datos = self.serializer_class(obj, context={"request": self.request, "financiador": financiador,
            "puede_cargar_manual": getattr(self, "_puede_cargar_manual", False),
            "resuelve_autorizaciones": getattr(self, "_resuelve_autorizaciones", False)}).data
        if detalle:
            datos["historial"] = [{"id": e.pk, "accion": e.accion, "anterior": e.anterior,
                "estado": e.estado, "revision": e.revision, "motivo": e.motivo,
                "usuario_nombre": e.usuario.nombre_completo if e.usuario_id else "Sistema",
                "creado": e.creado} for e in obj.historial.select_related("usuario").all()]
        if detalle and financiador and self._resuelve_autorizaciones:
            datos["puede_preparar_compra"] = puede_consultar_prescripciones(self.request.user, financiador)
            if datos["puede_preparar_compra"]:
                datos["prescripcion_pdf"] = obj.tiene_prescripcion_pdf
        if obj.tiene_prescripcion:
            datos["prescripcion_estado"] = "presentada"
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
        )
        return Response(datos)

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
        if ambito_financiador != (financiador or obj.origen == "manual"):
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
    def reenviar(self, request, pk=None):
        return self._mutar(ReenviarAutorizacionSerializer, a.reenviar, financiador=False)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def anular(self, request, pk=None):
        return self._mutar(AnularAutorizacionSerializer, a.anular, financiador=False)
