from django.urls import path

from apps.reintegros import portal as reintegros
from apps.surge.portal import AdjuntoSurgeView, DetalleSolicitudSurgeView, FormularioSurgeView, IngresoSurgeView, ObservacionesSurgeView, ReanudarSurgeView, SolicitudesSurgeView
from apps.ticketera import views_portal as tickets

from . import views, views_datos

urlpatterns = [
    path("cuenta/", views.CuentaView.as_view(), name="portal_cuenta"),
    path("cuenta/registro/", views.RegistroView.as_view(), name="portal_registro"),
    path("cuenta/reenviar-verificacion/", views.ReenviarVerificacionView.as_view(), name="portal_reenviar"),
    path("cuenta/verificar-email/", views.VerificarEmailView.as_view(), name="portal_verificar_email"),
    path("cuenta/ingresar/", views.IngresarView.as_view(), name="portal_ingresar"),
    path("cuenta/renovar/", views.RenovarView.as_view(), name="portal_renovar"),
    path("cuenta/salir/", views.SalirView.as_view(), name="portal_salir"),
    path("cuenta/olvide/", views.OlvideView.as_view(), name="portal_olvide"),
    path("cuenta/restablecer/", views.RestablecerView.as_view(), name="portal_restablecer"),
    path("cuenta/cambiar-contrasena/", views.CambiarContrasenaView.as_view(), name="portal_cambiar_contrasena"),
    path("cuenta/validar-identidad/", views.ValidarIdentidadView.as_view(), name="portal_validar_identidad"),
    path("perfil/", views.PerfilView.as_view(), name="portal_perfil"),
    path("turnos/", views_datos.TurnosView.as_view(), name="portal_turnos"),
    path("turnos/<int:pk>/confirmar/", views_datos.ConfirmarTurnoView.as_view(), name="portal_turno_confirmar"),
    path("turnos/<int:pk>/cancelar/", views_datos.CancelarTurnoView.as_view(), name="portal_turno_cancelar"),
    path("llamado/", views_datos.LlamadoView.as_view(), name="portal_llamado"),
    path("resultados/", views_datos.ResultadosView.as_view(), name="portal_resultados"),
    path("resultados/<int:pk>/archivo/", views_datos.ArchivoResultadoView.as_view(), name="portal_resultado_archivo"),
    path("surge/observaciones/", ObservacionesSurgeView.as_view(), name="portal_surge_observaciones"),
    path("surge/solicitudes/", SolicitudesSurgeView.as_view(), name="portal_surge_solicitudes"),
    path("surge/solicitudes/<int:solicitud_id>/", DetalleSolicitudSurgeView.as_view(), name="portal_surge_detalle"),
    path("surge/adjuntos/<int:adjunto_id>/", AdjuntoSurgeView.as_view(), name="portal_surge_adjunto"),
    path("surge/reanudar/", ReanudarSurgeView.as_view(), name="portal_surge_reanudar"),
    path("surge/ingreso/", IngresoSurgeView.as_view(), name="portal_surge_ingreso"),
    path("surge/prestaciones/<int:prestacion_id>/", FormularioSurgeView.as_view(), name="portal_surge_formulario"),
    path("reintegros/", reintegros.ReintegrosView.as_view(), name="portal_reintegros"),
    path("reintegros/opciones/", reintegros.OpcionesReintegroView.as_view(), name="portal_reintegros_opciones"),
    path("reintegros/<int:reintegro_id>/", reintegros.DetalleReintegroView.as_view(), name="portal_reintegro"),
    path("reintegros/adjuntos/<int:adjunto_id>/", reintegros.AdjuntoReintegroView.as_view(), name="portal_reintegro_adjunto"),
    path("cobertura/", views_datos.CoberturaView.as_view(), name="portal_cobertura"),
    # Tickets del afiliado (#358): la ticketera, con la sesión del portal.
    path("tickets/", tickets.TicketsView.as_view(), name="portal_tickets"),
    path("tickets/contexto/", tickets.ContextoTicketsView.as_view(), name="portal_tickets_contexto"),
    path("tickets/<int:pk>/", tickets.TicketView.as_view(), name="portal_ticket"),
    path("tickets/<int:pk>/comentarios/", tickets.ComentarTicketView.as_view(), name="portal_ticket_comentar"),
    path("tickets/adjuntos/<int:pk>/", tickets.AdjuntoTicketView.as_view(), name="portal_ticket_adjunto"),
]
