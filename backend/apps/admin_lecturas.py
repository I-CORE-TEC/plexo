"""Lecturas auditadas y operador excepcional en el Django Admin (#172, AUD-042).

El Admin no pasa por los viewsets, así que no hereda su registro de accesos.
Para datos de pacientes es un canal excepcional: soporte, corrección de una
carga, revisión de un incidente. El contrato (decisión del dueño: «Sí,
registrarlas») es:

1. **Motivo previo.** Antes de mostrar un listado, un detalle, el alta, el
   historial o una confirmación de borrado (también la de una acción masiva)
   de un modelo con datos de pacientes, el Admin pide un motivo (10 a 500 caracteres). Vale `ADMIN_ACCESO_EXCEPCIONAL_MINUTOS`
   (30 por defecto) en la sesión del Admin; después se vuelve a pedir.
2. **Registro.** Cada lectura queda en `AccesoClinico` con `variante="admin"`
   y el motivo declarado, como las lecturas de la API: es lo que responde
   «¿quién vio mi historia?». Un listado deja una fila por institución con la
   cantidad mostrada en la página y el filtro usado.
3. **Sin evidencia no hay datos.** Si el registro falla, la respuesta es 503 y
   la página no se muestra. La regla de oro de `auditoria.mixins` (registrar
   no frena la atención) protege la atención clínica, que no pasa por acá.
4. **Escrituras.** Guardar o borrar conserva las reglas de cada Admin y su
   `LogEntry`. Un POST que vuelve a mostrar el formulario (por un error) es una
   lectura y sigue la misma regla.

El operador excepcional es quien entra al Admin con motivo: un staff con
`config_institucional` dentro de sus instituciones (ver `admin_alcance`) o el
superusuario sin límite institucional. El Admin del portal del paciente no
tiene institución, así que solo lo abre el superusuario.
"""
from collections import Counter
from datetime import datetime, timedelta

from django.conf import settings
from django.http import HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.utils import timezone

from apps.admin_alcance import ruta_institucion, sin_listar_pacientes
from apps.auditoria.mixins import registrar_accesos
from apps.auditoria.models import AccesoClinico

CLAVE_SESION = "admin_acceso_excepcional"
CAMPO_MOTIVO = "motivo_acceso_excepcional"
MOTIVO_MIN, MOTIVO_MAX = 10, 500
VARIANTE = "admin"
# Parámetros del listado que no dicen qué se buscó.
_SIN_SIGNIFICADO = {"p", "o", "_changelist_filters"}


def _vigencia():
    return timedelta(minutes=getattr(settings, "ADMIN_ACCESO_EXCEPCIONAL_MINUTOS", 30))


def declarar_motivo_en_sesion(sesion, motivo):
    """Guarda el motivo con su vencimiento. La vista y las pruebas usan esto."""
    sesion[CLAVE_SESION] = {
        "motivo": motivo,
        "hasta": (timezone.now() + _vigencia()).isoformat(),
    }


def motivo_vigente(request):
    datos = request.session.get(CLAVE_SESION) or {}
    try:
        hasta = datetime.fromisoformat(datos["hasta"])
    except (KeyError, TypeError, ValueError):
        return None
    if timezone.now() >= hasta:
        request.session.pop(CLAVE_SESION, None)
        return None
    return datos.get("motivo") or None


class LecturaAuditadaAdmin:
    """Mixin de ModelAdmin para modelos con datos de pacientes; va primero en las bases.

    `ciudadano_path` dice cómo llegar del objeto a la persona («self» si el
    objeto es la persona, None si el modelo no tiene un ciudadano).
    """

    ciudadano_path = None

    # --- vistas que muestran datos ------------------------------------------

    def changelist_view(self, request, extra_context=None):
        return self._leer(request, lambda: super(LecturaAuditadaAdmin, self).changelist_view(request, extra_context))

    def change_view(self, request, object_id, form_url="", extra_context=None):
        return self._leer(request, lambda: super(LecturaAuditadaAdmin, self).change_view(
            request, object_id, form_url, extra_context))

    def add_view(self, request, form_url="", extra_context=None):
        return self._leer(request, lambda: super(LecturaAuditadaAdmin, self).add_view(
            request, form_url, extra_context))

    def history_view(self, request, object_id, extra_context=None):
        return self._leer(request, lambda: super(LecturaAuditadaAdmin, self).history_view(
            request, object_id, extra_context))

    def delete_view(self, request, object_id, extra_context=None):
        return self._leer(request, lambda: super(LecturaAuditadaAdmin, self).delete_view(
            request, object_id, extra_context))

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        sin_listar_pacientes(self, db_field, kwargs)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    # --- flujo común --------------------------------------------------------

    def _leer(self, request, vista):
        if request.method == "POST" and CAMPO_MOTIVO in request.POST:
            # El formulario de motivo vuelve a la misma URL; no se pasa a la vista.
            return self._declarar(request)
        motivo = motivo_vigente(request)
        respuesta = vista()
        if not isinstance(respuesta, TemplateResponse) or respuesta.status_code != 200:
            # Redirección después de guardar, 403, 404: no se mostró nada.
            return respuesta
        if motivo is None:
            # La respuesta no se renderiza: sus datos no salen.
            return self._pedir_motivo(request)
        try:
            self._registrar(request, respuesta, motivo)
        except Exception:
            # `registrar_accesos` ya dejó el FalloAuditoria y el log.
            return HttpResponse(
                "No se pudo registrar la consulta en el registro de accesos. Intentá nuevamente.",
                status=503, content_type="text/plain; charset=utf-8",
            )
        return respuesta

    def _declarar(self, request):
        motivo = " ".join((request.POST.get(CAMPO_MOTIVO) or "").split())
        if not MOTIVO_MIN <= len(motivo) <= MOTIVO_MAX:
            return self._pedir_motivo(
                request, error=f"Explicá el motivo (entre {MOTIVO_MIN} y {MOTIVO_MAX} caracteres).",
                motivo=motivo,
            )
        declarar_motivo_en_sesion(request.session, motivo)
        return HttpResponseRedirect(request.get_full_path())

    def _pedir_motivo(self, request, error="", motivo=""):
        contexto = {
            **self.admin_site.each_context(request),
            "title": "Acceso excepcional a datos de pacientes",
            "opts": self.model._meta,
            "campo": CAMPO_MOTIVO,
            "error": error,
            "motivo": motivo,
            "minimo": MOTIVO_MIN,
            "maximo": MOTIVO_MAX,
            "minutos": int(_vigencia().total_seconds() // 60),
        }
        return TemplateResponse(request, "admin/acceso_excepcional.html", contexto)

    # --- registro -----------------------------------------------------------

    def _ciudadano_de(self, obj):
        if self.ciudadano_path is None or obj is None:
            return None
        if self.ciudadano_path == "self":
            return obj
        actual = obj
        for parte in self.ciudadano_path.split("__"):
            actual = getattr(actual, parte, None)
            if actual is None:
                return None
        return actual

    def _institucion_de(self, pks):
        """{pk: institución} para objetos del modelo, por la ruta de `admin_alcance`."""
        ruta = ruta_institucion(self.model)
        if ruta is None or not pks:
            return {}
        campo = "pk" if ruta == "id" else ruta
        filas = self.model._base_manager.filter(pk__in=pks)
        if "membresias__" in ruta:
            filas = filas.filter(**{ruta.replace("__institucion", "__activo"): True})
        return dict(filas.values_list("pk", campo))

    def _registrar(self, request, respuesta, motivo):
        recurso = self.model._meta.model_name
        contexto = respuesta.context_data or {}
        lista = contexto.get("cl")
        if lista is not None:
            pks = [obj.pk for obj in lista.result_list]
            por_institucion = Counter(self._institucion_de(pks).get(pk) for pk in pks)
            detalle = "&".join(
                f"{clave}={valor}" for clave, valor in request.GET.items() if clave not in _SIN_SIGNIFICADO
            )
            accesos = [
                {"institucion_id": inst, "resultados": cantidad, "detalle": detalle,
                 "motivo": motivo, "variante": VARIANTE}
                for inst, cantidad in sorted(por_institucion.items(), key=lambda par: (par[0] is None, par[0]))
            ] or [{"institucion_id": None, "resultados": 0, "detalle": detalle,
                   "motivo": motivo, "variante": VARIANTE}]
            registrar_accesos(request, AccesoClinico.Tipo.LISTADO, recurso, accesos, estricto=True)
            return
        seleccion = contexto.get("queryset")
        if seleccion is not None and contexto.get("action_checkbox_name"):
            # Confirmación de una acción masiva (p. ej. borrar seleccionados): muestra
            # cada objeto elegido, así que cada uno queda como lectura propia.
            objetos = list(seleccion)
            instituciones = self._institucion_de([o.pk for o in objetos])
            registrar_accesos(request, AccesoClinico.Tipo.DETALLE, recurso, [
                {"ciudadano": self._ciudadano_de(o), "objeto_id": o.pk,
                 "institucion_id": getattr(self._ciudadano_de(o), "institucion_id", None) or instituciones.get(o.pk),
                 "motivo": motivo, "variante": VARIANTE}
                for o in objetos
            ], estricto=True)
            return
        obj = contexto.get("original") or contexto.get("object")
        if obj is None:
            # Formulario de alta: las FK a pacientes son raw id (`admin_alcance`), así
            # que solo muestra a alguien si viene precargado por la URL.
            precarga = "&".join(f"{k}={v}" for k, v in request.GET.items() if k not in _SIN_SIGNIFICADO)
            if precarga:
                registrar_accesos(request, AccesoClinico.Tipo.DETALLE, recurso, [{
                    "detalle": f"alta precargada: {precarga}", "motivo": motivo, "variante": VARIANTE,
                    "institucion_id": None,
                }], estricto=True)
            return
        ciudadano = self._ciudadano_de(obj)
        institucion_id = getattr(ciudadano, "institucion_id", None)
        if institucion_id is None and obj is not None:
            institucion_id = self._institucion_de([obj.pk]).get(obj.pk)
        registrar_accesos(request, AccesoClinico.Tipo.DETALLE, recurso, [{
            "ciudadano": ciudadano, "objeto_id": getattr(obj, "pk", ""),
            "institucion_id": institucion_id, "motivo": motivo, "variante": VARIANTE,
        }], estricto=True)


class SoloOperadorExcepcionalAdmin:
    """Admin sin institución (portal del paciente): solo el superusuario lo abre."""

    def has_module_permission(self, request):
        return request.user.is_superuser and super().has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser and super().has_view_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser and super().has_delete_permission(request, obj)

    def has_add_permission(self, request):
        return request.user.is_superuser and super().has_add_permission(request)
