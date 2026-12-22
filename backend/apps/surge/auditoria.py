"""Bandeja clínica y acceso a adjuntos de solicitudes de un financiador."""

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
from apps.financiadores.prescripciones_autorizacion import almacenamiento

from .avisos import historial_avisos
from .estados import aplicar, cantidad_pedida, historial, items_para_decidir
from .models import AdjuntoSurge, SolicitudSurge
from .permisos import puede_auditar_surge


@method_decorator(never_cache, name="dispatch")
class AuditoriaSurgeView(APIView):
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.financiador_id = kwargs["financiador_id"]
        if getattr(request, "simulacion", None) is not None or not puede_auditar_surge(
            request.user, self.financiador_id
        ):
            raise PermissionDenied("Se requiere la designación de Auditoría Médica de este financiador.")

    def solicitudes(self):
        return SolicitudSurge.objects.filter(afiliado__financiador_id=self.financiador_id).filter(
            ~Q(estado=SolicitudSurge.Estado.APELACION) | Q(auditor_apelacion=self.request.user)
        )


def _resumen(solicitud):
    return {
        "id": solicitud.pk, "numero": f"SUR-{solicitud.pk}",
        "afiliado": solicitud.afiliado.nombre, "numero_afiliado": solicitud.afiliado.numero,
        "prestacion": solicitud.version.prestacion.nombre,
        "estado": solicitud.estado, "estado_etiqueta": solicitud.get_estado_display(),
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
        solicitudes = solicitudes.select_related("afiliado", "version__prestacion").order_by("plazo_auditoria", "pk")
        pagina = PageNumberPagination()
        pagina.page_size = 25
        resultados = pagina.paginate_queryset(solicitudes, request, view=self)
        respuesta = pagina.get_paginated_response([_resumen(solicitud) for solicitud in resultados])
        respuesta.data["contadores"] = contadores
        return respuesta


class DetalleAuditoriaSurgeView(AuditoriaSurgeView):
    def get(self, request, financiador_id, solicitud_id):
        solicitud = get_object_or_404(
            self.solicitudes().select_related("afiliado", "version__prestacion", "requisitos")
            .prefetch_related("adjuntos", "historial__adjuntos", "avisos"), pk=solicitud_id,
        )
        config = solicitud.requisitos or solicitud.version
        campos = {f"campo_{campo['clave']}": campo for campo in config.campos}
        AccesoClinico.objects.create(
            usuario=request.user, tipo=AccesoClinico.Tipo.FINANCIADOR, recurso="surge-solicitudes",
            objeto_id=str(solicitud.pk), detalle="Consulta de Auditoría Médica",
        )
        return Response({
            **_resumen(solicitud),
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
                {"id": adjunto.pk, "nombre": adjunto.nombre, "vencimiento": adjunto.vencimiento}
                for adjunto in solicitud.adjuntos.all()
            ],
        })


class AdjuntoAuditoriaSurgeView(AuditoriaSurgeView):
    def get(self, request, financiador_id, adjunto_id):
        adjunto = get_object_or_404(
            AdjuntoSurge, pk=adjunto_id, solicitud__in=self.solicitudes(),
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
