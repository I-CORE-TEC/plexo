from django.urls import path

from . import api

urlpatterns = [
    path("solicitudes/", api.BandejaView.as_view()),
    path("solicitudes/<int:reintegro_id>/", api.DetalleView.as_view()),
    path("solicitudes/<int:reintegro_id>/acciones/", api.AccionesView.as_view()),
    path("solicitudes/<int:reintegro_id>/autorizacion/", api.AutorizacionView.as_view()),
    path("solicitudes/<int:reintegro_id>/adjuntos/<int:adjunto_id>/", api.AdjuntoView.as_view()),
    path("solicitudes/<int:reintegro_id>/adjuntos/<int:adjunto_id>/control/", api.ControlAdjuntoView.as_view()),
]
