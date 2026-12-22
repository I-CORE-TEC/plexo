"""Bandeja clínica y acceso a adjuntos de solicitudes de un financiador."""

from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.auditoria.models import AccesoClinico
from apps.financiadores.models import MembresiaFinanciador
from apps.financiadores.permisos import plataforma
from apps.financiadores.prescripciones_autorizacion import almacenamiento

from .alertas import ETIQUETAS, alertas_por_solicitud, precargar_alertas
from .avisos import historial_avisos
from .estados import aplicar, cantidad_pedida, historial, items_para_decidir
from .models import AdjuntoSurge, CircuitoApelacionSurge, SolicitudSurge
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
        "plazo_auditoria": solicitud.plazo_auditoria, "plazo_afiliado": solicitud.plazo_afiliado,
    }


class BandejaAuditoriaSurgeView(AuditoriaSurgeView):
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
        estado_filtro = request.query_params.get("estado")
        if estado_filtro in estado.values:
            solicitudes = solicitudes.filter(estado=estado_filtro)
        busqueda = request.query_params.get("buscar", "").strip()[:100]
        if busqueda:
            solicitudes = solicitudes.filter(
                Q(afiliado__nombre__icontains=busqueda) | Q(afiliado__numero__icontains=busqueda)
                | Q(version__prestacion__nombre__icontains=busqueda)
                | (Q(pk=int(busqueda[4:])) if busqueda.upper().startswith("SUR-") and busqueda[4:].isascii()
                   and busqueda[4:].isdigit() and len(busqueda) <= 18 else Q())
            )
        solicitudes = precargar_alertas(
            solicitudes.select_related("afiliado", "version__prestacion").order_by("plazo_auditoria", "pk")
        )
        alerta = request.query_params.get("alerta")
        if alerta in {*ETIQUETAS, "todas"}:
            coincidencias = []
            lote = []
            for solicitud in solicitudes.iterator(chunk_size=100):
                lote.append(solicitud)
                if len(lote) == 100:
                    coincidencias.extend(_ids_con_alerta(lote, alerta))
                    lote.clear()
            coincidencias.extend(_ids_con_alerta(lote, alerta))
            solicitudes = solicitudes.filter(pk__in=coincidencias)
        pagina = PageNumberPagination()
        pagina.page_size = 25
        resultados = pagina.paginate_queryset(solicitudes, request, view=self)
        alertas = alertas_por_solicitud(resultados)
        respuesta = pagina.get_paginated_response([
            _resumen(solicitud) | {"alertas": alertas[solicitud.pk]}
            for solicitud in resultados
        ])
        respuesta.data["contadores"] = contadores
        respuesta.data["tipos_alerta"] = ETIQUETAS
        return respuesta


def _ids_con_alerta(solicitudes, codigo):
    return [
        pk for pk, alertas in alertas_por_solicitud(solicitudes).items()
        if any(codigo in (alerta["codigo"], "todas") for alerta in alertas)
    ]


class DetalleAuditoriaSurgeView(AuditoriaSurgeView):
    def get(self, request, financiador_id, solicitud_id):
        solicitud = get_object_or_404(
            precargar_alertas(self.solicitudes().select_related("afiliado", "version__prestacion"))
            .prefetch_related("historial__adjuntos", "avisos"), pk=solicitud_id,
        )
        config = solicitud.requisitos or solicitud.version
        campos = {f"campo_{campo['clave']}": campo for campo in config.campos}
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
            "alertas": alertas_por_solicitud([solicitud])[solicitud.pk],
            "expedientes_vinculados": [
                _resumen(relacionada) | {"es_anterior": relacionada.pk == solicitud.expediente_anterior_id}
                for relacionada in vinculados
            ],
            "version": solicitud.version.numero,
            "cantidad_pedida": cantidad_pedida(solicitud),
            "items_pedidos": items_para_decidir(solicitud),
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
    decisiones = serializers.DictField(child=DecisionItemSerializer(), required=False)


class DecisionAuditoriaSurgeView(AuditoriaSurgeView):
    def post(self, request, financiador_id, solicitud_id):
        datos = DecisionAuditoriaSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        solicitud = aplicar(
            alcance=self.solicitudes(), id_solicitud=solicitud_id,
            auditor=request.user, **datos.validated_data,
        )
        return Response(_resumen(solicitud))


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
        ).select_related("usuario").order_by("usuario__apellido", "usuario__nombre", "usuario_id")

    def datos(self, configuracion):
        return {
            "segunda_instancia_activa": bool(configuracion and configuracion.segunda_instancia_activa),
            "integrantes": list(configuracion.integrantes.values_list("pk", flat=True)) if configuracion else [],
            "elegibles": [
                {"id": miembro.usuario_id, "nombre": miembro.usuario.nombre_completo}
                for miembro in self.integrantes_elegibles() if not plataforma(miembro.usuario)
            ],
        }

    def get(self, request, financiador_id):
        return Response(self.datos(CircuitoApelacionSurge.objects.filter(financiador_id=financiador_id).first()))

    @transaction.atomic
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
