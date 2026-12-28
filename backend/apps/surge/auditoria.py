"""Bandeja clínica y acceso a adjuntos de solicitudes de un financiador."""

from django.db import transaction
from django.db.models import Case, Count, F, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Coalesce, Lower
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.auditoria.models import AccesoClinico
from apps.financiadores.models import EmpadronamientoSurge, MembresiaFinanciador
from apps.financiadores.permisos import plataforma
from apps.financiadores.prescripciones_autorizacion import almacenamiento

from .alertas import ETIQUETAS, revision_por_solicitud, precargar_alertas
from .avisos import historial_avisos
from .estados import campos_del_auditor, cantidad_pedida, decidir_en_auditoria, historial, items_para_decidir, items_sesiones_extra, registrar_sesiones_extra
from .models import AdjuntoSurge, CircuitoApelacionSurge, EventoSolicitudSurge, SolicitudSurge
from .renovaciones import vencimiento_empadronamiento
from .permisos import puede_auditar_surge, puede_auditar_surge_segunda_instancia, puede_configurar_apelaciones


@method_decorator(never_cache, name="dispatch")
class AuditoriaSurgeView(APIView):
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.financiador_id = kwargs["financiador_id"]
        if getattr(request, "simulacion", None) is not None:
            raise PermissionDenied("Auditoría SURGE requiere una sesión propia.")
        self.es_medica = puede_auditar_surge(request.user, self.financiador_id)
        self.es_segunda = puede_auditar_surge_segunda_instancia(request.user, self.financiador_id)
        if not (self.es_medica or self.es_segunda):
            raise PermissionDenied("Se requiere una designación de auditoría de este financiador.")

    def solicitudes(self):
        apelacion = Q(estado=SolicitudSurge.Estado.APELACION)
        alcance = Q(pk__in=[])
        if self.es_medica:
            alcance |= ~apelacion | (apelacion & Q(
                apela_en_segunda_instancia=False, auditor_apelacion=self.request.user,
            ))
        if self.es_segunda:
            alcance |= apelacion & (
                (Q(apela_en_segunda_instancia=True) & ~Q(auditor_apelacion=self.request.user))
                | Q(apela_en_segunda_instancia=False, auditor_apelacion=self.request.user)
            )
        return SolicitudSurge.objects.filter(afiliado__financiador_id=self.financiador_id).filter(alcance)


def _resumen(solicitud):
    return {
        "id": solicitud.pk, "numero": f"SUR-{solicitud.pk}",
        "afiliado": solicitud.afiliado.nombre, "numero_afiliado": solicitud.afiliado.numero,
        "prestacion": solicitud.version.prestacion.nombre,
        "estado": solicitud.estado, "estado_etiqueta": solicitud.get_estado_display(),
        "segunda_instancia": solicitud.apela_en_segunda_instancia,
        "autorizada_desde": solicitud.autorizada_desde, "autorizada_hasta": solicitud.autorizada_hasta,
        "creada_en": solicitud.creada_en,
        "plazo_auditoria": solicitud.plazo_auditoria, "plazo_afiliado": solicitud.plazo_afiliado,
    }


def _orden_bandeja(solicitudes, orden, ultimo_evento):
    estado = SolicitudSurge.Estado
    activas = (estado.PENDIENTE, estado.APELACION)
    solicitudes = solicitudes.alias(
        vencimiento=Case(When(estado__in=activas, then=F("plazo_auditoria"))),
    )
    campo = orden.removeprefix("-")
    if campo == "estado":
        solicitudes = solicitudes.alias(nombre_estado=Case(
            When(estado=estado.ACEPTADO, ultima_accion="confirmar", then=Value("Confirmada por el afiliado")),
            *(When(estado=valor, then=Value(nombre)) for valor, nombre in estado.choices),
        ))
    columnas = {
        "numero": F("pk"), "creada_en": F("creada_en"), "afiliado": Lower("afiliado__nombre"),
        "prestacion": Lower("version__prestacion__nombre"), "estado": F("nombre_estado"),
        "plazo_auditoria": F("vencimiento"),
    }
    if campo in columnas:
        columna = columnas[campo]
        criterio = columna.desc(nulls_last=True) if orden.startswith("-") else columna.asc(nulls_last=True)
        return solicitudes.order_by(criterio, "pk")

    return solicitudes.alias(
        prioridad=Case(
            When(estado__in=activas, then=Value(0)),
            When(estado=estado.OBSERVADO, then=Value(1)),
            When(estado=estado.CONFIRMACION, then=Value(2)),
            default=Value(3),
        ),
        cierre=Case(When(estado__in=(estado.ACEPTADO, estado.RECHAZADO),
                         then=Coalesce(Subquery(ultimo_evento.values("creado_en")[:1]), F("creada_en")))),
        espera=Case(When(estado__in=(estado.OBSERVADO, estado.CONFIRMACION), then=F("plazo_afiliado"))),
    ).order_by("prioridad", "vencimiento", F("espera").asc(nulls_last=True), "-cierre", "pk")


class BandejaAuditoriaSurgeView(AuditoriaSurgeView):
    @extend_schema(
        operation_id="surge_bandeja_auditoria",
        tags=["SURGE"],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request, financiador_id):
        solicitudes = self.solicitudes()
        estado = SolicitudSurge.Estado
        hoy = timezone.localdate()
        contadores = solicitudes.aggregate(
            pendientes=Count("pk", filter=Q(estado=estado.PENDIENTE)),
            apelaciones=Count("pk", filter=Q(estado=estado.APELACION)),
            observadas=Count("pk", filter=Q(estado=estado.OBSERVADO)),
            vencen_hoy=Count("pk", filter=Q(
                estado__in=(estado.PENDIENTE, estado.APELACION), plazo_auditoria__date=hoy,
            )),
        )
        orden = request.query_params.get("orden", "")
        estado_filtro = request.query_params.get("estado")
        if estado_filtro == "mis_resoluciones":
            if not self.es_segunda:
                raise PermissionDenied()
            eventos = EventoSolicitudSurge.objects.filter(
                solicitud__afiliado__financiador_id=financiador_id, auditor=request.user,
                estado_anterior=estado.APELACION,
            )
            columnas = {"numero": "solicitud_id", "fecha": "creado_en", "resultado": "estado_resultante"}
            criterio = columnas.get(orden.removeprefix("-"))
            if criterio and orden.startswith("-"):
                criterio = "-" + criterio
            eventos = eventos.order_by(criterio or "-creado_en", "-pk")
            pagina = PageNumberPagination()
            pagina.page_size = 25
            return pagina.get_paginated_response([
                {"id": e.pk, "numero": f"SUR-{e.solicitud_id}", "fecha": e.creado_en,
                 "resultado": e.get_estado_resultante_display()}
                for e in pagina.paginate_queryset(eventos, request, view=self)
            ])
        if estado_filtro == "resueltas":
            solicitudes = solicitudes.filter(estado__in=[estado.ACEPTADO, estado.RECHAZADO])
        elif estado_filtro in estado.values:
            solicitudes = solicitudes.filter(estado=estado_filtro)
        busqueda = request.query_params.get("buscar", "").strip()[:100]
        if busqueda:
            solicitudes = solicitudes.filter(
                Q(afiliado__nombre__icontains=busqueda) | Q(afiliado__numero__icontains=busqueda)
                | Q(version__prestacion__nombre__icontains=busqueda)
                | (Q(pk=int(busqueda[4:])) if busqueda.upper().startswith("SUR-") and busqueda[4:].isascii()
                   and busqueda[4:].isdigit() and len(busqueda) <= 18 else Q())
            )
        # Las sesiones extra no cambian la fecha de cierre ni quién confirmó la autorización.
        ultimo_evento = EventoSolicitudSurge.objects.filter(solicitud_id=OuterRef("pk")).exclude(
            accion="sesiones_extra",
        ).order_by("-creado_en", "-pk")
        solicitudes = precargar_alertas(solicitudes.select_related("afiliado", "version__prestacion").annotate(
            ultima_accion=Subquery(ultimo_evento.values("accion")[:1]),
        ))
        solicitudes = _orden_bandeja(solicitudes, orden, ultimo_evento)
        alerta = request.query_params.get("alerta")
        pagina = PageNumberPagination()
        pagina.page_size = 25
        por_alertas = orden in ("alertas", "-alertas")
        if alerta in {*ETIQUETAS, "todas"} or por_alertas:
            conteos = _contar_alertas(solicitudes, alerta)
            if por_alertas:
                ids = sorted(conteos, key=conteos.get, reverse=orden.startswith("-"))
                ids_pagina = pagina.paginate_queryset(ids, request, view=self)
                filas = {s.pk: s for s in solicitudes.filter(pk__in=ids_pagina)}
                resultados = [filas[pk] for pk in ids_pagina if pk in filas]
            else:
                resultados = pagina.paginate_queryset(solicitudes.filter(pk__in=list(conteos)), request, view=self)
        else:
            resultados = pagina.paginate_queryset(solicitudes, request, view=self)
        revisiones = revision_por_solicitud(resultados)
        respuesta = pagina.get_paginated_response([
            _resumen(solicitud) | {
                "alertas": revisiones[solicitud.pk]["alertas"],
                "confirmada_por_afiliado": solicitud.estado == estado.ACEPTADO and solicitud.ultima_accion == "confirmar",
            }
            for solicitud in resultados
        ])
        respuesta.data["contadores"] = contadores
        respuesta.data["tipos_alerta"] = ETIQUETAS
        return respuesta


def _contar_alertas(solicitudes, filtro):
    from itertools import islice

    conteos = {}
    filas = solicitudes.iterator(chunk_size=100)
    while lote := list(islice(filas, 100)):
        revisiones = revision_por_solicitud(lote)
        for solicitud in lote:
            alertas = revisiones[solicitud.pk]["alertas"]
            if filtro not in {*ETIQUETAS, "todas"} or any(filtro in (a["codigo"], "todas") for a in alertas):
                conteos[solicitud.pk] = len(alertas)
    return conteos


class DetalleAuditoriaSurgeView(AuditoriaSurgeView):
    @extend_schema(
        operation_id="surge_detalle_auditoria",
        tags=["SURGE"],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request, financiador_id, solicitud_id):
        solicitud = get_object_or_404(
            precargar_alertas(self.solicitudes().select_related("afiliado", "version__prestacion"))
            .prefetch_related("historial__adjuntos", "avisos"), pk=solicitud_id,
        )
        config = solicitud.requisitos or solicitud.version
        campos = {f"campo_{campo['clave']}": campo for campo in config.campos}
        for clave in solicitud.respuestas:
            if clave.startswith("fila_"):
                _, indice, original = clave.split("_", 2)
                if original in campos:
                    campo = campos[original]
                    campos[clave] = {**campo, "etiqueta": f"{campo.get('etiqueta') or campo['clave']} · Fila {int(indice)+1}"}
        _, _, formulario_auditor = campos_del_auditor(solicitud)
        AccesoClinico.objects.create(
            usuario=request.user, tipo=AccesoClinico.Tipo.FINANCIADOR, recurso="surge-solicitudes",
            objeto_id=str(solicitud.pk), detalle="Consulta de Auditoría Médica",
        )
        vinculados = self.solicitudes().filter(
            Q(pk=solicitud.expediente_anterior_id) | Q(expediente_anterior=solicitud),
            cuenta_id=solicitud.cuenta_id, afiliado_id=solicitud.afiliado_id,
        ).select_related("afiliado", "version__prestacion")[:25]
        return Response({
            **_resumen(solicitud),
            **revision_por_solicitud([solicitud])[solicitud.pk],
            "expedientes_vinculados": [
                _resumen(relacionada) | {"es_anterior": relacionada.pk == solicitud.expediente_anterior_id}
                for relacionada in vinculados
            ],
            "version": solicitud.version.numero,
            "empadronamiento": (
                {"id": solicitud.empadronamiento_id, "vence": vencimiento_empadronamiento(solicitud)}
                if solicitud.empadronamiento_id else None
            ),
            "puede_vincular_empadronamiento": (
                self.es_medica and solicitud.estado == SolicitudSurge.Estado.ACEPTADO
                and solicitud.version.tipo == solicitud.version.Tipo.CRONICA and solicitud.version.requiere_reintegro
            ),
            "cantidad_pedida": cantidad_pedida(solicitud),
            "campos_auditoria": [
                {"nombre": nombre, **campos[nombre]} for nombre in formulario_auditor.fields
            ],
            "items_pedidos": items_para_decidir(solicitud),
            "items_sesiones_extra": items_sesiones_extra(solicitud) if self.es_medica else [],
            "historial": historial(solicitud),
            "avisos": historial_avisos(solicitud),
            "version_requisitos": solicitud.requisitos.numero if solicitud.requisitos else None,
            "respuestas": [
                {"clave": clave, "etiqueta": campos[clave].get("etiqueta") or campos[clave]["clave"], "valor": valor}
                for clave, valor in solicitud.respuestas.items() if clave in campos
            ],
            "adjuntos": [
                {"id": adjunto.pk, "nombre": adjunto.nombre, "vencimiento": adjunto.vencimiento, "reutilizado": reutilizado}
                for grupo, reutilizado in ((solicitud.adjuntos.all(), False), (solicitud.adjuntos_reutilizados.all(), True))
                for adjunto in grupo
            ],
        })


class AdjuntoAuditoriaSurgeView(AuditoriaSurgeView):
    @extend_schema(
        operation_id="surge_descargar_adjunto_auditoria",
        tags=["SURGE"],
        responses=OpenApiTypes.BINARY,
    )
    def get(self, request, financiador_id, adjunto_id):
        adjunto = get_object_or_404(
            AdjuntoSurge.objects.filter(
                Q(solicitud__in=self.solicitudes())
                | Q(pk__in=self.solicitudes().filter(adjuntos_reutilizados__isnull=False).values("adjuntos_reutilizados"))
            ), pk=adjunto_id, solicitud__afiliado__financiador_id=self.financiador_id,
        )
        try:
            archivo = almacenamiento().open(adjunto.ruta, "rb")
        except FileNotFoundError as error:
            raise NotFound("El adjunto ya no está disponible.") from error
        try:
            AccesoClinico.objects.create(
                usuario=request.user, tipo=AccesoClinico.Tipo.FINANCIADOR, recurso="surge-adjuntos",
                objeto_id=str(adjunto.pk), detalle="Descarga de Auditoría Médica",
            )
        except Exception:
            archivo.close()
            raise
        respuesta = FileResponse(archivo, as_attachment=True, filename=adjunto.nombre, content_type=adjunto.content_type)
        respuesta["X-Content-Type-Options"] = "nosniff"
        return respuesta


class DecisionItemSerializer(serializers.Serializer):
    cantidad = serializers.DecimalField(max_digits=14, decimal_places=4, min_value=0)
    motivo = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class DecisionAuditoriaSerializer(serializers.Serializer):
    accion = serializers.ChoiceField(choices=["observar", "autorizar", "rechazar", "reabrir"])
    motivo = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    cantidad = serializers.DecimalField(max_digits=14, decimal_places=4, required=False)
    decisiones = serializers.JSONField(required=False)
    respuestas = serializers.JSONField(required=False)

    def validate_decisiones(self, decisiones):
        return serializers.DictField(child=DecisionItemSerializer()).run_validation(decisiones)

    def validate_respuestas(self, respuestas):
        return serializers.DictField(child=serializers.CharField(allow_blank=True, max_length=2000)).run_validation(respuestas)


class DecisionAuditoriaSurgeView(AuditoriaSurgeView):
    @extend_schema(
        operation_id="surge_registrar_decision",
        tags=["SURGE"],
        request=DecisionAuditoriaSerializer,
        responses=OpenApiTypes.OBJECT,
    )
    def post(self, request, financiador_id, solicitud_id):
        datos = DecisionAuditoriaSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        if any(len(request.FILES.getlist(nombre)) != 1 for nombre in request.FILES):
            raise serializers.ValidationError({"campos": "Enviá un archivo por campo."})
        solicitud = decidir_en_auditoria(
            alcance=self.solicitudes(), solicitud_id=solicitud_id,
            auditor=request.user, archivos=request.FILES, **datos.validated_data,
        )
        return Response(_resumen(solicitud) | {"volver_a_bandeja": not self.es_medica})


class CircuitoApelacionSerializer(serializers.Serializer):
    segunda_instancia_activa = serializers.BooleanField()
    integrantes = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=100)


@method_decorator(never_cache, name="dispatch")
class CircuitoApelacionSurgeView(APIView):
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.financiador_id = kwargs["financiador_id"]
        if getattr(request, "simulacion", None) is not None or not puede_configurar_apelaciones(
            request.user, self.financiador_id
        ):
            raise PermissionDenied("Solo la administración de este financiador puede configurar Auditoría 2.")

    def integrantes_elegibles(self):
        return MembresiaFinanciador.objects.filter(
            financiador_id=self.financiador_id, activo=True, usuario__is_active=True, usuario__is_superuser=False,
        ).exclude(perfil_surge="medico").select_related("usuario").order_by("usuario__apellido", "usuario__nombre", "usuario_id")

    def datos(self, configuracion):
        return {
            "segunda_instancia_activa": bool(configuracion and configuracion.segunda_instancia_activa),
            "integrantes": list(configuracion.integrantes.values_list("pk", flat=True)) if configuracion else [],
            "elegibles": [
                {"id": miembro.usuario_id, "nombre": miembro.usuario.nombre_completo}
                for miembro in self.integrantes_elegibles() if not plataforma(miembro.usuario)
            ],
        }

    @extend_schema(
        operation_id="surge_obtener_circuito_apelacion",
        tags=["SURGE"],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request, financiador_id):
        return Response(self.datos(CircuitoApelacionSurge.objects.filter(financiador_id=financiador_id).first()))

    @transaction.atomic
    @extend_schema(
        operation_id="surge_configurar_circuito_apelacion",
        tags=["SURGE"],
        request=CircuitoApelacionSerializer,
        responses=OpenApiTypes.OBJECT,
    )
    def put(self, request, financiador_id):
        serializer = CircuitoApelacionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        activa = serializer.validated_data["segunda_instancia_activa"]
        integrantes = set(serializer.validated_data["integrantes"])
        configuracion, _ = CircuitoApelacionSurge.objects.select_for_update().get_or_create(financiador_id=financiador_id)
        elegibles = {
            miembro.usuario_id for miembro in self.integrantes_elegibles() if not plataforma(miembro.usuario)
        }
        if integrantes - elegibles:
            raise serializers.ValidationError({"integrantes": "Seleccioná cuentas activas del financiador."})
        if activa and not integrantes:
            raise serializers.ValidationError({"integrantes": "Elegí al menos un integrante para Auditoría 2."})
        pendientes = SolicitudSurge.objects.filter(
            afiliado__financiador_id=financiador_id, estado=SolicitudSurge.Estado.APELACION,
            apela_en_segunda_instancia=True,
        ).values_list("auditor_apelacion_id", flat=True).distinct()
        if any(not integrantes - {auditor_id} for auditor_id in pendientes):
            raise serializers.ValidationError({"integrantes": "Dejá un integrante habilitado para cada apelación en curso."})
        configuracion.segunda_instancia_activa = activa
        configuracion.save(update_fields=["segunda_instancia_activa"])
        configuracion.integrantes.set(integrantes)
        return Response(self.datos(configuracion))


class SesionesExtraSerializer(serializers.Serializer):
    item = serializers.CharField(max_length=120)
    cantidad = serializers.IntegerField(min_value=1, max_value=2147483647)
    motivo = serializers.CharField(max_length=2000)
    clave = serializers.UUIDField()


class SesionesExtraSurgeView(AuditoriaSurgeView):
    @extend_schema(
        operation_id="surge_registrar_sesiones_extra",
        tags=["SURGE"],
        request=SesionesExtraSerializer,
        responses=OpenApiTypes.OBJECT,
    )
    def post(self, request, financiador_id, solicitud_id):
        if not self.es_medica:
            raise PermissionDenied("Solo Auditoría Médica puede registrar sesiones extra.")
        serializer = SesionesExtraSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        solicitud = registrar_sesiones_extra(
            alcance=self.solicitudes(), id_solicitud=solicitud_id, auditor=request.user,
            **serializer.validated_data,
        )
        return Response(_resumen(solicitud))

class EmpadronamientoSolicitudView(AuditoriaSurgeView):
    def _solicitud(self, solicitud_id, bloquear=False):
        if not self.es_medica:
            raise PermissionDenied("Solo Auditoría Médica puede vincular el empadronamiento.")
        alcance = self.solicitudes().filter(
            estado=SolicitudSurge.Estado.ACEPTADO, version__tipo="cronica", version__requiere_reintegro=True,
        )
        return get_object_or_404(alcance.select_for_update() if bloquear else alcance, pk=solicitud_id)

    @extend_schema(
        operation_id="surge_listar_empadronamientos",
        tags=["SURGE"],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request, financiador_id, solicitud_id):
        solicitud = self._solicitud(solicitud_id)
        registros = EmpadronamientoSurge.objects.filter(afiliado=solicitud.afiliado, estado=EmpadronamientoSurge.Estado.ACEPTADO)
        return Response([
            {"id": registro.pk, "codigo": f"{registro.diagnostico_sistema} · {registro.diagnostico_codigo}",
             "aprobado_en": registro.estado_fecha}
            for registro in registros
        ])

    @transaction.atomic
    @extend_schema(
        operation_id="surge_vincular_empadronamiento",
        tags=["SURGE"],
        request=OpenApiTypes.OBJECT,
        responses=OpenApiTypes.OBJECT,
    )
    def put(self, request, financiador_id, solicitud_id):
        solicitud = self._solicitud(solicitud_id, bloquear=True)
        empadronamiento_id = serializers.IntegerField(min_value=1).run_validation(request.data.get("empadronamiento_id"))
        solicitud.empadronamiento = get_object_or_404(
            EmpadronamientoSurge, pk=empadronamiento_id, afiliado=solicitud.afiliado,
            estado=EmpadronamientoSurge.Estado.ACEPTADO,
        )
        solicitud.save(update_fields=["empadronamiento"])
        return Response({"id": solicitud.empadronamiento_id, "vence": vencimiento_empadronamiento(solicitud)})
