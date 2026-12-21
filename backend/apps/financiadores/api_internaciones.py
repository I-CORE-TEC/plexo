"""Internaciones y proyecciones explícitas, sin acceso clínico para Liquidaciones."""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiTypes, extend_schema, extend_schema_view
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from . import models as m
from .autorizaciones import solicitudes_visibles_financiador
from .autorizaciones_ticket import CIE10
from .permisos import areas_designadas, requerir_actuar_area, requerir_financiador
from .services import auditar
from .views import CoberturaBaseViewSet


class AmbitoInternacion(serializers.Serializer):
    financiador = serializers.IntegerField(min_value=1)


class FichaIngreso(serializers.Serializer):
    ingreso = serializers.IntegerField(min_value=1)
    fecha_ingreso = serializers.DateField()
    tipo_institucion = serializers.ChoiceField(m.InternacionFinanciador.TIPOS_INSTITUCION)
    medico_solicitante = serializers.CharField(max_length=160)
    diagnostico_cie10 = serializers.RegexField(CIE10, max_length=10)
    capitada = serializers.BooleanField()
    rechazo_conformado = serializers.IntegerField(min_value=1, required=False, allow_null=True)


class NuevaProrroga(serializers.Serializer):
    solicitud = serializers.IntegerField(min_value=1)


class RegistrarAlta(serializers.Serializer):
    fecha_alta = serializers.DateField()


class InformeEntrada(serializers.Serializer):
    fecha_visita = serializers.DateField()
    dias_reconocidos = serializers.IntegerField(min_value=0, max_value=2147483647)
    observaciones = serializers.CharField(max_length=8000)


def informe_administrativo(informe):
    if informe is None:
        return None
    return {
        "fecha_visita": informe.fecha_visita,
        "auditor": informe.auditor.nombre,
        "dias_reconocidos": informe.dias_reconocidos,
    }


def vinculo(prorroga):
    return {"id": prorroga.pk, "internacion": prorroga.internacion_id,
            "ingreso": prorroga.internacion.ingreso_id, "solicitud": prorroga.solicitud_id,
            "dias_pedidos": prorroga.solicitud.cantidad_solicitada}


@extend_schema_view(
    list=extend_schema(operation_id="api_internaciones_financiador_list", parameters=[AmbitoInternacion], responses=OpenApiTypes.OBJECT),
    retrieve=extend_schema(parameters=[AmbitoInternacion], responses=OpenApiTypes.OBJECT),
    create=extend_schema(parameters=[AmbitoInternacion], request=FichaIngreso, responses={201: OpenApiTypes.OBJECT}),
)
class InternacionesFinanciadorViewSet(CoberturaBaseViewSet):
    queryset = m.InternacionFinanciador.objects.none()
    serializer_class = FichaIngreso

    def finalize_response(self, request, response, *args, **kwargs):
        respuesta = super().finalize_response(request, response, *args, **kwargs)
        respuesta["Cache-Control"] = "private, no-store"
        return respuesta

    def financiador(self):
        f = AmbitoInternacion(data=self.request.query_params)
        f.is_valid(raise_exception=True)
        pk = f.validated_data["financiador"]
        requerir_financiador(self.request.user, pk)
        return pk

    def exigir_area(self, area, *, escritura=False):
        pk = self.financiador()
        if escritura:
            requerir_actuar_area(self.request.user, pk, area)
        elif area not in areas_designadas(self.request.user, pk):
            raise PermissionDenied("Se requiere la designación de esta área.")
        return pk

    def fichas(self):
        return m.InternacionFinanciador.objects.filter(ingreso__financiador_id=self.financiador())

    def expediente(self, pk):
        return get_object_or_404(self.fichas().select_for_update(), pk=pk)

    def leer(self, entrada):
        datos = entrada(data=self.request.data)
        datos.is_valid(raise_exception=True)
        return datos.validated_data

    def resumen(self, ficha):
        return {"id": ficha.pk, "ingreso": ficha.ingreso_id,
                "autorizacion": getattr(getattr(ficha.ingreso, "comprobante", None), "numero", "") or None,
                "fecha_ingreso": ficha.fecha_ingreso, "afiliado": ficha.ingreso.afiliado.nombre,
                "informe": informe_administrativo(getattr(ficha, "informe", None))}

    def ficha(self, obj, *, detalle=False):
        ingreso = obj.ingreso
        afiliado = ingreso.afiliado
        nac = afiliado.fecha_nacimiento
        fecha = obj.fecha_ingreso
        edad = (fecha.year - nac.year - ((fecha.month, fecha.day) < (nac.month, nac.day))
                if nac and nac <= fecha else None)
        fila = {
            "id": obj.pk, "ingreso": obj.ingreso_id, "fecha_ingreso": fecha, "fecha_alta": obj.fecha_alta,
            "nombre_afiliado": afiliado.nombre, "numero_afiliado": afiliado.numero, "sexo": afiliado.sexo,
            "edad": edad, "institucion": ingreso.institucion.nombre, "tipo_institucion": obj.tipo_institucion,
            "medico_solicitante": obj.medico_solicitante, "modalidad": "digital" if ingreso.origen == "ticket" else "manual",
            "capitada": obj.capitada, "rechazo_conformado": obj.rechazo_conformado_id,
            "requiere_terreno": obj.requiere_terreno_desde is not None,
            "informe": informe_administrativo(getattr(obj, "informe", None)),
        }
        if detalle:
            if "medica" in areas_designadas(self.request.user, ingreso.financiador_id):
                self.registrar_clinico(obj)
                fila["diagnostico_cie10"] = obj.diagnostico_cie10
            fila["prorrogas"] = [vinculo(p) for p in obj.prorrogas.select_related("solicitud").order_by("pk")]
        return fila

    def registrar_clinico(self, ficha):
        from apps.auditoria.mixins import registrar_accesos
        from apps.auditoria.models import AccesoClinico

        registrar_accesos(self.request, AccesoClinico.Tipo.FINANCIADOR, "internacionfinanciador", [{
            "ciudadano": ficha.ingreso.ciudadano, "institucion_id": ficha.ingreso.institucion_id,
            "objeto_id": ficha.pk, "detalle": "Consulta clínica de internación",
        }], estricto=True)

    def lista_proyectada(self, qs, proyectar):
        return self.get_paginated_response([proyectar(obj) for obj in self.paginate_queryset(qs.order_by("-pk"))])

    def fichas_detalle(self):
        return self.fichas().select_related("ingreso__afiliado", "ingreso__institucion", "informe__auditor")

    def list(self, request):
        if not {"administrativa", "medica"} & areas_designadas(request.user, self.financiador()):
            raise PermissionDenied("Se requiere Auditoría Administrativa o Médica.")
        return self.lista_proyectada(self.fichas_detalle(), self.ficha)

    def retrieve(self, request, pk=None):
        if not {"administrativa", "medica"} & areas_designadas(request.user, self.financiador()):
            raise PermissionDenied("Se requiere Auditoría Administrativa o Médica.")
        return Response(self.ficha(get_object_or_404(self.fichas_detalle(), pk=pk), detalle=True))

    @transaction.atomic
    def create(self, request):
        financiador = self.exigir_area("administrativa", escritura=True)
        datos = self.leer(FichaIngreso)
        ingreso = get_object_or_404(solicitudes_visibles_financiador(financiador).select_for_update(), pk=datos.pop("ingreso"))
        if not ingreso.institucion_id or (ingreso.pedido_id and ingreso.pedido.tipo != "internacion"):
            raise serializers.ValidationError({"ingreso": "Elegí una solicitud de internación con institución asignada."})
        if m.ProrrogaInternacion.objects.filter(solicitud=ingreso).exists():
            raise serializers.ValidationError({"ingreso": "La solicitud ya es una prórroga."})
        if datos["fecha_ingreso"] > timezone.localdate():
            raise serializers.ValidationError({"fecha_ingreso": "La fecha de ingreso no puede ser futura."})
        adjunto = datos.pop("rechazo_conformado", None)
        if adjunto:
            if not datos["capitada"] or not ingreso.pedido_id or not ingreso.pedido.adjuntos.filter(pk=adjunto, tipo="rechazo_conformado").exists():
                raise serializers.ValidationError({"rechazo_conformado": "Usá el rechazo conformado adjunto al pedido capitado."})
        obj = m.InternacionFinanciador.objects.create(ingreso=ingreso, creado_por=request.user, rechazo_conformado_id=adjunto, **datos)
        self.evento(obj, "registrar_internacion")
        return Response(self.ficha(obj), status=201)

    def evento(self, ficha, accion):
        auditar(self.request.user, accion, ficha.pk, financiador=ficha.ingreso.financiador,
                institucion=ficha.ingreso.institucion)

    @extend_schema(parameters=[AmbitoInternacion], responses=OpenApiTypes.OBJECT)
    @action(detail=False, url_path="pendientes-terreno")
    def pendientes_terreno(self, request):
        self.exigir_area("medica")
        return self.lista_proyectada(self.fichas_detalle().filter(requiere_terreno_desde__isnull=False, informe__isnull=True), self.ficha)

    @extend_schema(parameters=[AmbitoInternacion], responses=OpenApiTypes.OBJECT)
    @action(detail=False, url_path="informes-liquidaciones")
    def informes_liquidaciones(self, request):
        fichas = self.fichas().select_related("ingreso__afiliado", "ingreso__comprobante", "informe__auditor")
        return self.lista_proyectada(fichas.defer("diagnostico_cie10", "informe__observaciones"), self.resumen)

    @extend_schema(parameters=[AmbitoInternacion], request=None, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path="requerir-terreno")
    @transaction.atomic
    def requerir_terreno(self, request, pk=None):
        self.exigir_area("medica", escritura=True)
        ficha = self.expediente(pk)
        if ficha.requiere_terreno_desde is None:
            ficha.requiere_terreno_desde = timezone.now()
            ficha.save(update_fields=["requiere_terreno_desde"])
            self.evento(ficha, "requerir_auditoria_terreno")
        return Response(self.ficha(ficha))

    @extend_schema(parameters=[AmbitoInternacion], request=InformeEntrada, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get", "post"], url_path="informe-terreno")
    @transaction.atomic
    def informe_terreno(self, request, pk=None):
        escritura = request.method == "POST"
        self.exigir_area("medica", escritura=escritura)
        ficha = self.expediente(pk) if escritura else get_object_or_404(self.fichas(), pk=pk)
        if not escritura:
            informe = get_object_or_404(m.InformeTerreno.objects.select_related("auditor"), internacion=ficha)
            self.registrar_clinico(ficha)
        else:
            datos = self.leer(InformeEntrada)
            if not ficha.requiere_terreno_desde:
                raise serializers.ValidationError("Marcá primero que la internación requiere auditoría de terreno.")
            if not ficha.fecha_ingreso <= datos["fecha_visita"] <= min(ficha.fecha_alta or timezone.localdate(), timezone.localdate()):
                raise serializers.ValidationError({"fecha_visita": "La visita debe estar dentro de la internación."})
            informe = m.InformeTerreno.objects.create(internacion=ficha, auditor=request.user, **datos)
            self.evento(ficha, "cargar_informe_terreno")
        return Response({**informe_administrativo(informe), "observaciones": informe.observaciones},
                        status=201 if escritura else 200)

    @extend_schema(parameters=[AmbitoInternacion], request=NuevaProrroga, responses={201: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def prorrogas(self, request, pk=None):
        financiador = self.exigir_area("administrativa", escritura=True)
        obj = self.expediente(pk)
        solicitud = get_object_or_404(solicitudes_visibles_financiador(financiador).select_for_update(),
                                    pk=self.leer(NuevaProrroga)["solicitud"], afiliado_id=obj.ingreso.afiliado_id,
                                    institucion_id=obj.ingreso.institucion_id)
        if (obj.fecha_alta or (solicitud.pedido_id and solicitud.pedido.tipo != "internacion") or
                m.InternacionFinanciador.objects.filter(ingreso=solicitud).exists()):
            raise serializers.ValidationError({"solicitud": "No se puede vincular esa solicitud como prórroga."})
        prorroga = m.ProrrogaInternacion.objects.create(internacion=obj, solicitud=solicitud)
        self.evento(obj, "vincular_prorroga_internacion")
        return Response(vinculo(prorroga), status=201)

    @extend_schema(parameters=[AmbitoInternacion], request=RegistrarAlta, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path="registrar-alta")
    @transaction.atomic
    def registrar_alta(self, request, pk=None):
        self.exigir_area("administrativa", escritura=True)
        ficha = self.expediente(pk)
        fecha = self.leer(RegistrarAlta)["fecha_alta"]
        if ficha.fecha_alta == fecha:
            return Response(self.ficha(ficha))
        informe = getattr(ficha, "informe", None)
        if ficha.fecha_alta or not max(ficha.fecha_ingreso, informe.fecha_visita if informe else ficha.fecha_ingreso) <= fecha <= timezone.localdate():
            raise serializers.ValidationError({"fecha_alta": "El alta debe ser única y posterior al ingreso y a la visita."})
        ficha.fecha_alta = fecha
        ficha.save(update_fields=["fecha_alta"])
        self.evento(ficha, "registrar_alta_internacion")
        return Response(self.ficha(ficha))
