"""
URL configuration for the Salud project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
import logging
import posixpath
from pathlib import Path

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import Http404, JsonResponse
from django.urls import include, path
from django.utils._os import safe_join
from django.views.static import serve
from drf_spectacular.utils import extend_schema
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenRefreshView

from apps.imagenes.views import autorizar as visor_autorizar, canje as visor_canje
from apps.laboratorio.views import RecepcionHL7View
from apps.accounts.auth_views import (
    LoginInstitucionalView,
    LogoutInstitucionalView,
    CambiarPasswordInstitucionalView,
    CambioEmailInstitucionalView,
    ConfirmarEmailInstitucionalView,
    RecuperacionInstitucionalView,
    RestablecerPasswordInstitucionalView,
)

from apps.casos.views import MisTareasView, PantallaLlamadosView, PuestoDetalleView
from apps.common import DescargarArchivoView, SubirArchivoView
from config.api import router
from config.atlas import AtlasView
from apps.surge.api import AvisoSurgeView, AvisosSurgeView, GruposView, GrupoView, PreguntasView, PreguntaView, ParametrosSurgeView, PrestacionesView, RequisitosFinanciadorView, VersionesView, VersionView
from apps.surge.auditoria import AdjuntoAuditoriaSurgeView, BandejaAuditoriaSurgeView, CircuitoApelacionSurgeView, DecisionAuditoriaSurgeView, DetalleAuditoriaSurgeView, EmpadronamientoSolicitudView, SesionesExtraSurgeView
from apps.geografia.api import LugaresView, EstadoCatalogoView


def media_clinica_no_publica(_request, ruta):
    """Los uploads clinicos se sirven solo por /api/archivos/descargar/."""
    raise Http404


def media_desarrollo(request, path, document_root=None, **kwargs):
    """Aplicar la barrera clínica al destino que serviría Django, no al URL crudo."""
    raiz = Path(document_root).resolve()
    destino = Path(safe_join(raiz, posixpath.normpath(path).lstrip("/"))).resolve()
    if destino.is_relative_to((raiz / "uploads").resolve()):
        raise Http404
    return serve(request, path, document_root=document_root, **kwargs)


def health(_request):
    """
    ¿Esta instancia puede atender?

    **Toca la base.** Antes devolvía `ok` sin comprobar nada, que es el chequeo
    de salud clásico e inútil: el balanceador ve verde mientras la aplicación no
    llega a Postgres, le sigue mandando gente, y nadie recibe una alarma porque
    la sonda está conforme. Un proceso que responde HTTP pero no puede leer un
    paciente no está sano.

    Va sin autenticación —una sonda no tramita credenciales— y por eso no cuenta
    nada del sistema: `error` a secas. El detalle está en `/api/estado/`, que sí
    pide sesión.
    """
    from django.db import connection

    try:
        with connection.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("health: la base no responde")
        return JsonResponse({"status": "error", "service": "salud"}, status=503)

    return JsonResponse({"status": "ok", "service": "salud"})


class PuedeVerEstado(BasePermission):
    message = "El estado de los procesos lo ven los administradores y el equipo de operación."

    def has_permission(self, request, view):
        from apps.common import tiene_alguna_capacidad

        user = request.user
        return bool(user and user.is_authenticated and (
            user.is_superuser
            or tiene_alguna_capacidad(user, ("config_institucional", "gobierno_plataforma"))
        ))


class EstadoView(APIView):
    """
    Qué está funcionando y qué se quedó callado.

    Lo que se vigila acá no es la aplicación —para eso está `/api/health/`—
    sino los procesos que corren SOLOS y cuya muerte no se nota: el reloj del
    motor, los recordatorios de turno, la alerta de saturación y el respaldo.

    Si el reloj muere, la aplicación sigue respondiendo y las pantallas cargan,
    pero un paciente que entró a «Observación 6 horas» no vuelve nunca y los
    avisos de demora no salen. Es una falla silenciosa y clínica, y hasta acá no
    había forma de enterarse.

    Devuelve 503 cuando hay algo atrasado para que un monitor externo lo pueda
    mirar sin interpretar el cuerpo.
    """

    # Decisión del dueño (tramo 4b, AUD-039 P4): "Limitarlo a administradores y
    # operación". Administradores: `config_institucional` en alguna institución
    # (rol admin). Operación: superusuario o gobierno de plataforma. El monitor
    # `vigilar_estado` no pasa por acá: lee `latidos.estado()` directo.
    permission_classes = [IsAuthenticated, PuedeVerEstado]

    # Se documenta a mano porque la respuesta se arma sin serializer. Va al
    # esquema y no excluida como la fachada FHIR: quien configura el monitoreo
    # de la institución tiene que poder encontrar este endpoint en la
    # documentación, que es donde lo va a buscar.
    @extend_schema(
        summary="Estado de los procesos periódicos",
        description=(
            "Latido del reloj del motor, los recordatorios de turno, la alerta de "
            "saturación y el respaldo. Devuelve 503 si alguno se quedó callado o "
            "acumuló fallos seguidos (estado «falló»), "
            "para que un monitor externo lo mire sin interpretar el cuerpo."
        ),
        responses={
            200: {
                "type": "object",
                "properties": {
                    "servicios": {
                        "type": "object",
                        "additionalProperties": {
                            "type": "object",
                            "properties": {
                                "estado": {"type": "string", "enum": ["al día", "atrasado", "nunca", "falló"]},
                                "hace_segundos": {"type": "integer", "nullable": True},
                                "detalle": {"type": "string"},
                                "fallos_consecutivos": {"type": "integer"},
                                "ultimo_fallo_hace_segundos": {"type": "integer"},
                            },
                        },
                    },
                    "atrasados": {"type": "array", "items": {"type": "string"}},
                },
            },
            503: {"description": "Hay al menos un proceso atrasado."},
        },
    )
    def get(self, request):
        from apps.auditoria import latidos

        datos = latidos.estado()
        return Response(datos, status=503 if datos["atrasados"] else 200)


urlpatterns = [
    path("api/reintegros/financiadores/<int:financiador_id>/", include("apps.reintegros.urls")),
    path("api/surge/auditoria/<int:financiador_id>/circuito-apelaciones/", CircuitoApelacionSurgeView.as_view()),
    path("api/surge/auditoria/<int:financiador_id>/solicitudes/", BandejaAuditoriaSurgeView.as_view()),
    path("api/surge/auditoria/<int:financiador_id>/solicitudes/<int:solicitud_id>/", DetalleAuditoriaSurgeView.as_view()),
    path("api/surge/auditoria/<int:financiador_id>/solicitudes/<int:solicitud_id>/decision/", DecisionAuditoriaSurgeView.as_view()),
    path("api/surge/auditoria/<int:financiador_id>/solicitudes/<int:solicitud_id>/sesiones-extra/", SesionesExtraSurgeView.as_view()),
    path("api/surge/auditoria/<int:financiador_id>/solicitudes/<int:solicitud_id>/empadronamiento/", EmpadronamientoSolicitudView.as_view()),
    path("api/surge/auditoria/<int:financiador_id>/adjuntos/<int:adjunto_id>/", AdjuntoAuditoriaSurgeView.as_view()),
    path("api/surge/financiadores/<int:financiador_id>/requisitos/", RequisitosFinanciadorView.as_view()),
    path("api/surge/configuracion/parametros/", ParametrosSurgeView.as_view()),
    path("api/surge/configuracion/avisos/", AvisosSurgeView.as_view()),
    path("api/surge/configuracion/avisos/<str:evento>/", AvisoSurgeView.as_view()),
    path("api/surge/configuracion/preguntas/", PreguntasView.as_view()),
    path("api/surge/configuracion/preguntas/<int:pregunta_id>/", PreguntaView.as_view()),
    path("api/surge/configuracion/grupos/", GruposView.as_view()),
    path("api/surge/configuracion/grupos/<int:grupo_id>/", GrupoView.as_view()),
    path("api/surge/configuracion/prestaciones/", PrestacionesView.as_view()),
    path("api/surge/configuracion/prestaciones/<int:prestacion_id>/versiones/", VersionesView.as_view()),
    path("api/surge/configuracion/versiones/<int:version_id>/", VersionView.as_view()),
    path("api/atlas/", AtlasView.as_view(), name="atlas"),
    path("api/geografia/lugares/", LugaresView.as_view(), name="geografia-lugares"),
    path("api/geografia/estado/", EstadoCatalogoView.as_view(), name="geografia-estado"),
    path("admin/", admin.site.urls),
    path("api/health/", health, name="health"),
    # Estado de los procesos periódicos. Separado de `health` porque muestra
    # cómo anda el sistema por dentro y eso pide sesión.
    path("api/estado/", EstadoView.as_view(), name="estado"),
    # Esquema OpenAPI y su visor. Es lo primero que pide el área de sistemas
    # de la institución cuando hay que integrar con lo que ya tienen.
    path("api/esquema/", SpectacularAPIView.as_view(), name="esquema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="esquema"), name="docs"),
    path("api/auth/token/", LoginInstitucionalView.as_view(), name="token_obtain_pair"),
    path("api/auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("api/auth/logout/", LogoutInstitucionalView.as_view(), name="logout_institucional"),
    path("api/auth/recuperacion/", RecuperacionInstitucionalView.as_view(), name="recuperacion_institucional"),
    path("api/auth/restablecer/", RestablecerPasswordInstitucionalView.as_view(), name="restablecer_institucional"),
    path("api/auth/cambiar-password/", CambiarPasswordInstitucionalView.as_view(), name="cambiar_password_institucional"),
    path("api/auth/cambio-email/", CambioEmailInstitucionalView.as_view(), name="cambio_email_institucional"),
    path("api/auth/confirmar-email/", ConfirmarEmailInstitucionalView.as_view(), name="confirmar_email_institucional"),
    path("api/archivos/", SubirArchivoView.as_view(), name="subir_archivo"),
    path("api/archivos/descargar/<path:ruta>", DescargarArchivoView.as_view(), name="descargar_archivo"),
    path("media/uploads/<path:ruta>", media_clinica_no_publica, name="media_clinica_no_publica"),
    path("api/mis-tareas/", MisTareasView.as_view(), name="mis_tareas"),
    path("api/puestos/<int:nodo_id>/", PuestoDetalleView.as_view(), name="puesto_detalle"),
    path("api/pantalla/<str:token>/", PantallaLlamadosView.as_view(), name="pantalla_llamados"),
    # Portal del paciente: autenticación propia, aislada de la del sistema
    # (ver apps/portal/autenticacion.py).
    path("api/mi/", include("apps.portal.urls")),
    # Recepción HL7 v2 (#517): credencial propia de cada laboratorio, sin sesión.
    path("api/hl7v2/mensajes/", RecepcionHL7View.as_view(), name="recepcion_hl7"),
    # Las consulta la pasarela del visor de imágenes (#516), con ticket o cookie propios.
    path("api/visor/canje/", visor_canje, name="visor_canje"),
    path("api/visor/autorizar/", visor_autorizar, name="visor_autorizar"),
    path("api/", include(router.urls)),
    # Fachada FHIR R4. Fuera de /api/ a propósito: las rutas son las del
    # estándar y un cliente FHIR las arma solo a partir de la URL base, así que
    # tiene que poder apuntar a una raíz limpia.
    path("fhir/", include("apps.fhir.urls")),
]

# Servir archivos subidos en desarrollo.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, view=media_desarrollo, document_root=settings.MEDIA_ROOT)
