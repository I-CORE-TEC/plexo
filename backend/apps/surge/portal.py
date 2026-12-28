"""Ingreso de SURGE desde una cuenta con identidad validada en /mi."""

import re

from django.db.models import Prefetch, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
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

from .condiciones import MAX_FILAS, canal
from .configuracion import contenido_seccion, items_prestacion, secciones_formulario
from .estados import historial, opciones_apelacion, responder
from .models import (
    AdjuntoSurge, EventoSolicitudSurge, PrestacionSurge, SolicitudSurge, VersionPrestacionSurge, VersionRequisitosSurge,
)
from .solicitudes import (
    documentos_reutilizables, expediente_para_pedido, formatos_respuesta, presentar, requisitos_certificado, validar_adjuntos_respuesta,
)


LIMITES_LECTURA = limites(ip="portal_surge_lectura_ip", cuenta="portal_surge_lectura_cuenta")
LIMITES_FORMULARIO = limites(ip="portal_surge_formulario_ip", cuenta="portal_surge_formulario_cuenta")


class IngresoSurgeSerializer(serializers.Serializer):
    documento = serializers.RegexField(r"^[0-9. ]+$", max_length=30)
    numero_afiliado = serializers.CharField(max_length=80)

    def validate_documento(self, documento):
        normalizado = documento.replace(".", "").replace(" ", "")
        if not normalizado:
            raise serializers.ValidationError("Ingresá el DNI.")
        return normalizado


class ReanudacionSerializer(serializers.Serializer):
    constancia = serializers.RegexField(r"^[0-9a-f]{64}$")


def constancia(sesion, afiliacion):
    # La sesión conserva su identidad cuando el portal rota los tokens.
    datos = (sesion.pk, sesion.creada.isoformat(), sesion.cuenta_id, sesion.cuenta.documento,
             afiliacion.pk, afiliacion.financiador_id, afiliacion.numero)
    return salted_hmac("surge.afiliacion", repr(datos), algorithm="sha256").hexdigest()


def afiliacion_para_surge(request, datos):
    cuenta = request.user
    patron = patron_documento(cuenta.documento)
    firma = datos.get("constancia")
    if firma or (patron is not None and re.fullmatch(patron, datos["documento"])):
        afiliaciones, _ = afiliaciones_de(cuenta)
        activas = [a for a in afiliaciones if a.financiador.activo]
        numero = datos.get("numero_afiliado")
        if firma:
            numero = next((a.numero for a in activas if constant_time_compare(
                constancia(request.auth, a), firma
            )), None)
        if numero:
            coincidencias = [a for a in activas if a.numero.casefold() == numero.casefold()]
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
        return self.catalogo(request, IngresoSurgeSerializer(data=request.data))

    def catalogo(self, request, serializer):
        serializer.is_valid(raise_exception=True)
        afiliacion = afiliacion_para_surge(request, serializer.validated_data)
        versiones = VersionPrestacionSurge.vigentes().select_related("prestacion").order_by(
            "prestacion__nombre", "prestacion_id",
        )
        return Response({
            "constancia": constancia(request.auth, afiliacion),
            "financiador": afiliacion.financiador.nombre,
            "prestaciones": [
                {"id": version.prestacion_id, "nombre": version.prestacion.nombre,
                 "categoria": version.categoria, "tipo": version.tipo}
                for version in versiones
            ],
        })


class ReanudarSurgeView(IngresoSurgeView):
    throttle_classes = LIMITES_LECTURA

    @extend_schema(
        operation_id="surge_reanudar_afiliacion", tags=["SURGE"],
        request=ReanudacionSerializer, responses=OpenApiTypes.OBJECT,
    )
    def post(self, request):
        return self.catalogo(request, ReanudacionSerializer(data=request.data))


class FormularioSurgeSerializer(IngresoSurgeSerializer):
    constancia = serializers.RegexField(r"^[0-9a-f]{64}$", required=False)
    expediente_anterior_id = serializers.IntegerField(min_value=1, required=False)

    def get_fields(self):
        campos = super().get_fields()
        campos["documento"].required = campos["numero_afiliado"].required = False
        return campos

    def validate(self, attrs):
        # Sin constancia se siguen exigiendo ambos datos del ingreso original.
        if "constancia" not in attrs and not {"documento", "numero_afiliado"} <= attrs.keys():
            raise serializers.ValidationError("Validá tu afiliación para continuar.")
        return attrs


@method_decorator(never_cache, name="dispatch")
class FormularioSurgeView(IngresoSurgeView):
    throttle_classes = LIMITES_FORMULARIO

    def get_throttles(self):
        # El cliente anterior todavía puede enviar DNI y número en lugar de la constancia.
        if self.request.method == "POST" and isinstance(self.request.data, dict) and self.request.data.get("constancia"):
            return [limite() for limite in LIMITES_LECTURA]
        return super().get_throttles()

    @extend_schema(
        operation_id="surge_obtener_formulario_afiliado",
        tags=["SURGE"],
        request=FormularioSurgeSerializer,
        responses=OpenApiTypes.OBJECT,
    )
    def post(self, request, prestacion_id):
        serializer = FormularioSurgeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        afiliacion = afiliacion_para_surge(request, serializer.validated_data)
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
        # Proyectar el canal en el servidor, manteniendo el orden intercalado.
        pasos = []
        campos, documentos, items = config.campos, config.documentos, items_prestacion(config)
        for paso in secciones_formulario(version):
            if canal(paso) == "app":
                continue
            orden = [b for b, fila in contenido_seccion(campos, documentos, items, paso) if canal(fila, paso) != "app"]
            pasos.append({**paso, "orden": orden})
        por_id = {paso["id"]: paso for paso in pasos}

        def en_portal(fila):
            return (not fila.get("seccion") or fila["seccion"] in por_id) and canal(fila, por_id.get(fila.get("seccion"))) != "app"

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
            "secciones": [
                {"id": s["id"], "titulo": s["titulo"], "visible_si": s.get("visible_si"),
                 "orden": s.get("orden", []),
                 **{k: s[k] for k in ("subtitulo", "repetible", "texto_boton", "etiqueta_fila", "canal") if k in s}}
                for s in pasos
            ],
            "campos": [
                {
                    clave: campo[clave]
                    for clave in ("clave", "tipo", "etiqueta", "ayuda", "obligatorio", "opciones",
                                  "minimo", "maximo", "grupo", "seccion", "visible_si", "canal", "presentacion")
                    if clave in campo
                }
                for campo in campos if campo["responsable"] == "afiliado" and en_portal(campo)
            ],
            "items": [
                {
                    "clave": item["clave"], "nombre": item.get("nombre") or item["clave"],
                    "seccion": item.get("seccion"),
                    "disciplina": item.get("disciplina", ""), "pide_profesional": bool(item.get("pide_profesional")),
                }
                for item in items_prestacion(config)
            ],
            "documentos": [
                {
                    clave: documento[clave]
                    for clave in ("clave", "etiqueta", "formatos", "obligatorio", "limite_mb", "grupo", "seccion", "visible_si", "canal", "presentacion")
                    if clave in documento
                } | {"reutilizable": "documento_" + documento["clave"] in reutilizables}
                for documento in documentos if en_portal(documento)
            ],
        })


class PresentacionSerializer(FormularioSurgeSerializer):
    version_id = serializers.IntegerField(min_value=1)
    requisitos_id = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    clave_envio = serializers.UUIDField()


def _adjuntos_internos(solicitud):
    return {adjunto.pk for adjunto in solicitud.adjuntos.all() if adjunto.clave.startswith("auditoria_")}


def _autorizacion_aceptada(solicitud):
    if solicitud.estado != SolicitudSurge.Estado.ACEPTADO:
        return None
    eventos = getattr(solicitud, "eventos_autorizacion", None)
    if eventos is None:
        eventos = list(solicitud.historial.all())
    confirmada_en = None
    for evento in reversed(eventos):
        if evento.accion == "confirmar":
            confirmada_en = evento.creado_en
        if evento.accion not in ("autorizar", "autorizar_parcial"):
            continue
        # El listado solo expone las cantidades de la última decisión, sin datos internos de auditoría.
        datos = evento.cantidades
        cantidades = []
        if datos.get("items"):
            sesiones = {i["clave"] for i in items_prestacion(solicitud.version) if i.get("tipo") == "sesion"}
            cantidades = [
                {"nombre": item["nombre"], "pedido": item["pedido"], "autorizado": item["autorizado"],
                 "sesiones": item["clave"] in sesiones}
                for item in datos["items"]
            ]
        elif datos.get("pedido") is not None:
            cantidades.append({
                "pedido": datos["pedido"], "autorizado": datos["autorizado"],
                "sesiones": solicitud.version.categoria == VersionPrestacionSurge.Categoria.TRATAMIENTO,
            })
        return {
            "decision_id": evento.pk, "fecha": evento.creado_en,
            "confirmada_en": confirmada_en, "cantidades": cantidades,
        }
    return None


def _resumen(solicitud):
    return {
        "id": solicitud.pk,
        "numero": f"SUR-{solicitud.pk}",
        "presentada_en": solicitud.creada_en,
        "autorizacion": _autorizacion_aceptada(solicitud),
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
class ObservacionesSurgeView(_ConCuenta):
    """Avisos del inicio, sin traer respuestas, mensajes ni archivos del expediente."""
    permission_classes = [IdentidadValidada]

    @extend_schema(operation_id="surge_observaciones_pendientes", tags=["SURGE"], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        estados = [SolicitudSurge.Estado.OBSERVADO]
        incluir_confirmaciones = request.query_params.get("incluir_confirmaciones") == "1"
        if incluir_confirmaciones:
            estados.append(SolicitudSurge.Estado.CONFIRMACION)
        pendientes = SolicitudSurge.objects.filter(
            cuenta=request.user, estado__in=estados,
        ).filter(
            Q(plazo_afiliado__isnull=True) | Q(plazo_afiliado__gt=timezone.now())
        ).order_by("plazo_afiliado", "pk").values_list("pk", "version__prestacion__nombre", "plazo_afiliado", "estado")
        return Response([
            {"id": pk, "prestacion": nombre, "plazo_afiliado": plazo,
             **({"estado_codigo": estado} if incluir_confirmaciones else {})}
            for pk, nombre, plazo, estado in pendientes
        ])


class _SolicitudesPortal(_ConCuenta):
    permission_classes = [IdentidadValidada]
    throttle_classes = LIMITES_FORMULARIO

    def get_throttles(self):
        if self.request.method in ("GET", "HEAD"):
            return [limite() for limite in LIMITES_LECTURA]
        return super().get_throttles()


@method_decorator(never_cache, name="dispatch")
class SolicitudesSurgeView(_SolicitudesPortal):

    @extend_schema(
        operation_id="surge_listar_solicitudes_afiliado",
        tags=["SURGE"],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request):
        solicitudes = (
            SolicitudSurge.objects.filter(cuenta=request.user)
            .select_related("version__prestacion").prefetch_related(
                "adjuntos",
                Prefetch("historial", queryset=EventoSolicitudSurge.objects.filter(
                    accion__in=("autorizar", "autorizar_parcial", "confirmar"),
                    solicitud__estado=SolicitudSurge.Estado.ACEPTADO,
                ).only("solicitud_id", "accion", "creado_en", "cantidades"), to_attr="eventos_autorizacion"),
            )[:100]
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
        afiliacion = afiliacion_para_surge(request, valores)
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


def _presentacion_afiliado(solicitud):
    """Lee solo valores presentados, con las etiquetas de la versión del expediente."""
    config = solicitud.requisitos or solicitud.version
    respuestas = solicitud.respuestas
    secciones, etiquetas = [], {}
    campos_base, documentos, items = config.campos, config.documentos, items_prestacion(config)
    for paso in [*secciones_formulario(config), {"titulo": "Datos de la solicitud"}]:
        if canal(paso) == "app":
            continue
        filas = list(contenido_seccion(campos_base, documentos, items, paso))
        repetible = paso.get("repetible")
        cantidad = int(respuestas.get("filas_" + paso["id"]) or 0) if repetible else 1
        for i in range(min(cantidad, MAX_FILAS)):
            prefijo = f"fila_{i}_" if repetible else ""
            titulo = paso["titulo"]
            if repetible:
                titulo += f" · {paso.get('etiqueta_fila') or 'Fila'} {i + 1}"
            campos = []
            for bloque, fila in filas:
                if canal(fila, paso) == "app" or fila.get("tipo") == "informacion":
                    continue
                clave = fila["clave"]
                etiqueta = fila.get("etiqueta") or fila.get("nombre") or clave.replace("_", " ").capitalize()
                if bloque == "documentos":
                    etiquetas["documento_" + clave] = etiqueta
                    continue
                nombre = "item_" + clave if bloque == "items" else prefijo + "campo_" + clave
                if fila.get("tipo") == "archivo":
                    etiquetas[nombre] = f"{titulo} · {etiqueta}" if repetible else etiqueta
                    continue
                valor = respuestas.get(nombre)
                if valor in (None, "", []):
                    continue
                campos.append({"etiqueta": etiqueta, "valor": valor, "tipo": fila.get("tipo", "numero")})
                if bloque == "items" and fila.get("pide_profesional"):
                    profesional = respuestas.get("profesional_" + clave)
                    if profesional:
                        campos.append({"etiqueta": "Profesional o matrícula", "valor": profesional, "tipo": "texto"})
            if campos:
                secciones.append({"titulo": titulo, "campos": campos})

    archivos = [
        {"id": a.pk, "etiqueta": etiquetas.get(a.clave, "Documento adjunto")}
        for a in [*solicitud.adjuntos.all(), *solicitud.adjuntos_reutilizados.all()]
        if a.evento_id is None and not a.clave.startswith("auditoria_")
    ]
    return {"secciones": secciones, "archivos": archivos}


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
class DetalleSolicitudSurgeView(_SolicitudesPortal):

    @extend_schema(
        operation_id="surge_detalle_solicitud_afiliado",
        tags=["SURGE"],
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, request, solicitud_id):
        solicitud = get_object_or_404(
            SolicitudSurge.objects.filter(cuenta=request.user).select_related("version__prestacion", "requisitos")
            .prefetch_related("adjuntos", "adjuntos_reutilizados", "historial__adjuntos"), pk=solicitud_id,
        )
        internos = _adjuntos_internos(solicitud)
        return Response({
            **_resumen(solicitud),
            "presentacion": _presentacion_afiliado(solicitud),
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
