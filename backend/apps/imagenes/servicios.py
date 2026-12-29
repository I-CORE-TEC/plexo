"""
Asociar estudios del PACS y abrir el visor sin exponerlo (#516).

El recorrido de una apertura:

1. PLEXO valida el permiso, lo registra y emite un ticket de un solo uso que
   vence en un minuto. Es lo único que viaja en la URL.
2. La pasarela lo canjea por una cookie `HttpOnly` propia de ese estudio.
3. En cada pedido de imágenes la pasarela pregunta a `autorizar`, que vuelve a
   mirar vencimiento, sesión, cuenta y permiso para ESE estudio.
"""
import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.accounts.sesiones import activar_corte_membresias, limpiar_corte_membresias
from apps.common import tiene_capacidad
from apps.instituciones.models import Institucion
from apps.registros.identidad import discrepancias
from apps.registros.reglas import RegistroInviolable
from apps.simulacion.contexto import usuario_real

from . import pacs
from .models import AccesoVisor, ReferenciaDicom

Estado = ReferenciaDicom.Estado
TICKET_SEGUNDOS = 60


class ImagenesNoDisponibles(APIException):
    status_code = 503
    default_detail = (
        "El servidor de imágenes no responde. La historia clínica sigue disponible; probá de nuevo en unos minutos."
    )


def institucion_duena():
    """
    La institución dueña del PACS: la indicada o, si no, la primera que se creó.

    No depende de cuántas haya ni de si está activa: cambiar de dueña le
    mostraría a una institución las imágenes de otra.
    """
    return settings.IMAGENES_INSTITUCION_ID or Institucion.objects.order_by("pk").values_list("pk", flat=True).first()


def habilitado(institucion_id):
    """Un PACS sirve a una sola institución; sin PACS, nadie ve esta función."""
    return bool(settings.IMAGENES_PACS_URL and settings.IMAGENES_VISOR_URL
                and institucion_id and institucion_id == institucion_duena())


def exigir_habilitado(institucion_id):
    if not habilitado(institucion_id):
        raise ImagenesNoDisponibles("Esta institución no tiene un servidor de imágenes configurado.")


def diferencias(ciudadano, encontrado):
    return discrepancias(ciudadano, documento=encontrado.documento, apellido=encontrado.apellido,
                         nombre=encontrado.nombre, nacimiento=encontrado.nacimiento)


def candidatos(estudio, uid=""):
    ciudadano = estudio.historia.ciudadano
    exigir_habilitado(ciudadano.institucion_id)
    try:
        if uid:
            hallado = pacs.por_uid(uid)
            encontrados = [hallado] if hallado else []
        else:
            encontrados = pacs.por_documento(ciudadano.documento)
    except pacs.PacsNoDisponible:
        raise ImagenesNoDisponibles() from None
    usados = set(ReferenciaDicom.objects.filter(study_uid__in=[e.uid for e in encontrados])
                 .exclude(estado=Estado.RECHAZADA).values_list("study_uid", flat=True))
    return [(e, diferencias(ciudadano, e), e.uid in usados) for e in encontrados]


def asociar(request, estudio, uid):
    """Asocia si los datos del paciente coinciden; si no, queda para revisión."""
    ciudadano = estudio.historia.ciudadano
    exigir_habilitado(ciudadano.institucion_id)
    try:
        encontrado = pacs.por_uid(uid)
    except pacs.PacsNoDisponible:
        raise ImagenesNoDisponibles() from None
    if encontrado is None:
        return None
    distinto = diferencias(ciudadano, encontrado)
    try:
        with transaction.atomic():
            referencia = ReferenciaDicom.objects.create(
                estudio=estudio, study_uid=encontrado.uid, modalidad=encontrado.modalidad,
                descripcion=encontrado.descripcion, fecha=encontrado.fecha, discrepancias=distinto,
                estado=Estado.REVISION if distinto else Estado.CONFIRMADA, asociada_por=usuario_real(request),
            )
            _marcar_realizado(referencia)
            return referencia
    except IntegrityError:
        raise RegistroInviolable("Ese estudio ya tiene imágenes asociadas, o esas imágenes ya son de otro estudio.") from None


def _marcar_realizado(referencia):
    """Si las imágenes son del paciente, el estudio se hizo: no sigue «pendiente»."""
    estudio = referencia.estudio
    if referencia.estado == Estado.CONFIRMADA and not estudio.realizado:
        estudio.realizado = True
        estudio.save(update_fields=["realizado"])


def comparar(referencia):
    """Los datos que trae el PACS, para quien tiene que decidir de quién son."""
    if referencia.estado != Estado.REVISION:
        raise RegistroInviolable("Esta asociación ya está resuelta.")
    exigir_habilitado(referencia.estudio.historia.ciudadano.institucion_id)
    try:
        encontrado = pacs.por_uid(referencia.study_uid)
    except pacs.PacsNoDisponible:
        raise ImagenesNoDisponibles() from None
    if encontrado is None:
        raise ImagenesNoDisponibles("El estudio ya no está en el servidor de imágenes.")
    return encontrado


def revisar(request, referencia, confirmar, motivo):
    with transaction.atomic():
        actual = ReferenciaDicom.objects.select_for_update().get(pk=referencia.pk)
        if actual.estado == Estado.RECHAZADA or (confirmar and actual.estado == Estado.CONFIRMADA):
            raise RegistroInviolable("Esta asociación ya está resuelta.")
        estaba_confirmada = actual.estado == Estado.CONFIRMADA
        actual.estado = Estado.CONFIRMADA if confirmar else Estado.RECHAZADA
        actual.revisada_por, actual.revisada_at, actual.motivo = usuario_real(request), timezone.now(), motivo
        actual.save(update_fields=["estado", "revisada_por", "revisada_at", "motivo"])
        _marcar_realizado(actual)
        estudio = actual.estudio
        # Eran de otra persona: sin otro resultado, nada muestra que se haya hecho.
        if estaba_confirmada and not (estudio.resultado or estudio.archivo or estudio.resultados.exists()):
            estudio.realizado = False
            estudio.save(update_fields=["realizado"])
    return actual


# --------------------------------------------------------------------------- #
# Visor
# --------------------------------------------------------------------------- #
def _huella(valor):
    return hashlib.sha256(valor.encode("utf-8")).hexdigest()


def nombre_cookie(uid):
    """Una cookie por estudio: se pueden comparar dos en dos pestañas."""
    return f"plexo_visor_{_huella(uid)[:16]}"


def abrir(request, referencia):
    """Devuelve la URL del visor con un ticket de un solo uso."""
    institucion_id = referencia.estudio.historia.ciudadano.institucion_id
    exigir_habilitado(institucion_id)
    if referencia.estado != Estado.CONFIRMADA:
        raise RegistroInviolable("La asociación con estas imágenes todavía no fue confirmada.")
    try:
        if pacs.por_uid(referencia.study_uid) is None:
            raise ImagenesNoDisponibles("El estudio ya no está en el servidor de imágenes.")
    except pacs.PacsNoDisponible:
        raise ImagenesNoDisponibles() from None
    ahora = timezone.now()
    # La evidencia de la apertura está en AccesoClinico; esto es sólo el permiso.
    AccesoVisor.objects.filter(creado__lt=ahora - timedelta(days=1)).delete()
    ticket = secrets.token_urlsafe(32)
    sid = request.auth.get("sid") if hasattr(request.auth, "get") else None
    AccesoVisor.objects.create(
        referencia=referencia, usuario=request.user, sesion_id=sid, ticket_hash=_huella(ticket),
        ticket_vence=ahora + timedelta(seconds=TICKET_SEGUNDOS),
    )
    return f"{settings.IMAGENES_VISOR_URL}/abrir?ticket={ticket}"


def canjear(ticket):
    """`(acceso, cookie)` la primera vez y dentro del minuto; después, None."""
    ahora = timezone.now()
    cookie = secrets.token_urlsafe(32)
    # UPDATE condicionado: de dos canjes simultáneos gana uno solo.
    usados = AccesoVisor.objects.filter(
        ticket_hash=_huella(ticket or ""), cookie_hash__isnull=True, ticket_vence__gt=ahora,
    ).update(cookie_hash=_huella(cookie), vence=ahora + timedelta(minutes=settings.IMAGENES_SESION_MINUTOS))
    if not usados:
        return None
    acceso = _con_datos().get(ticket_hash=_huella(ticket))
    return (acceso, cookie) if _vigente(acceso) else None


def autorizar(uid, cookies):
    """¿Esta cookie permite ver ESTE estudio ahora?"""
    if not pacs.uid_valido(uid):
        return False
    cookie = cookies.get(nombre_cookie(uid))
    if not cookie:
        return False
    acceso = _con_datos().filter(cookie_hash=_huella(cookie), vence__gt=timezone.now(), referencia__study_uid=uid).first()
    return acceso is not None and _vigente(acceso)


def _con_datos():
    return AccesoVisor.objects.select_related("usuario", "sesion", "referencia__estudio__historia__ciudadano")


def _vigente(acceso):
    """El permiso se vuelve a mirar en cada pedido, no sólo al abrir."""
    usuario, sesion, referencia = acceso.usuario, acceso.sesion, acceso.referencia
    institucion_id = referencia.estudio.historia.ciudadano.institucion_id
    if (referencia.estado != Estado.CONFIRMADA or not usuario.is_active or not habilitado(institucion_id)):
        return False
    if sesion is None:
        return tiene_capacidad(usuario, "historia_clinica", institucion_id)
    if sesion.revocada_at is not None or sesion.refresh_vence <= timezone.now():
        return False
    # Una pertenencia dada de baja después del login tampoco vale acá (#172, D-c).
    activar_corte_membresias(usuario.pk, sesion.creada)
    try:
        return tiene_capacidad(usuario, "historia_clinica", institucion_id)
    finally:
        limpiar_corte_membresias()
