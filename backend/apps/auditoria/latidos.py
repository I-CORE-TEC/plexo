"""
Latido de los procesos periódicos.

**El problema que resuelve.** El reloj del motor (`correr_tiempos`) es un bucle
en un contenedor. Si muere —se cae, se lo olvidan de levantar después de un
mantenimiento, el contenedor queda en `restarting`— no pasa nada visible: la
aplicación responde, las pantallas cargan, todo se ve bien. Pero un paciente que
entró a «Observación 6 horas» no vuelve nunca, los avisos de demora no salen, y
los recordatorios de turno tampoco.

Ese es el peor tipo de falla: silenciosa y clínica. Nadie la descubre hasta que
alguien pregunta por qué un caso quedó parado tres días.

Cada proceso periódico deja su latido al terminar. `/api/estado/` compara contra
el intervalo esperado y dice cuál se quedó callado, que es lo que un monitor
externo puede vigilar.
"""
import os

from django.conf import settings
from django.db import DatabaseError, connection, models, transaction
from django.utils import timezone


class Latido(models.Model):
    """La última vez que un proceso periódico terminó de correr."""

    # Una fila por servicio, no un histórico: lo que se pregunta es «¿sigue
    # vivo?». Guardar cada pasada llenaría la tabla con millones de filas para
    # contestar algo que se lee de la última.
    servicio = models.CharField(max_length=60, unique=True)
    momento = models.DateTimeField(auto_now=True)
    detalle = models.CharField(max_length=200, blank=True)

    class Meta:
        verbose_name = "latido de servicio"
        verbose_name_plural = "latidos de servicio"
        ordering = ["servicio"]

    def __str__(self):
        return f"{self.servicio} · {self.momento:%d/%m/%Y %H:%M}"


class FalloPeriodico(models.Model):
    """
    Cuántas pasadas seguidas de un proceso periódico fallaron (#30).

    El latido sólo registra éxitos: un comando que sale con error o se cuelga
    dejaba el mismo rastro que uno que nunca corrió, y recién se notaba cuando
    vencía el intervalo (horas, en el respaldo). Acá se anota el fallo apenas
    ocurre. Una fila por servicio, igual que `Latido`.
    """

    servicio = models.CharField(max_length=60, unique=True)
    momento = models.DateTimeField()
    detalle = models.CharField(max_length=200, blank=True)
    consecutivos = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "fallo de proceso periódico"
        verbose_name_plural = "fallos de procesos periódicos"
        ordering = ["servicio"]

    def __str__(self):
        return f"{self.servicio} · {self.consecutivos} fallo(s) seguido(s)"


def registrar_fallo(servicio: str, detalle: str = ""):
    """
    Suma un fallo a `servicio`. Nunca falla hacia afuera, como `latir`: quien
    vigila los procesos no puede morirse por no poder anotar que uno murió.
    """
    try:
        with transaction.atomic():
            fila, _ = FalloPeriodico.objects.get_or_create(
                servicio=servicio, defaults={"momento": timezone.now()})
            fila = FalloPeriodico.objects.select_for_update().get(pk=fila.pk)
            fila.consecutivos += 1
            fila.momento = timezone.now()
            fila.detalle = detalle[:200]
            fila.save()
    except Exception:  # noqa: BLE001
        import logging

        logging.getLogger(__name__).exception("no se pudo registrar el fallo de %s", servicio)


def latir(servicio: str, detalle: str = ""):
    """
    Deja constancia de que `servicio` terminó de correr recién.

    Nunca falla hacia afuera: que no se pueda escribir el latido no puede
    impedir que el reloj reactive las esperas. Sería exactamente al revés de lo
    que este archivo existe para lograr.
    """
    try:
        Latido.objects.update_or_create(servicio=servicio, defaults={"detalle": detalle[:200]})
        # Una pasada buena corta la racha; el último fallo queda como historia.
        FalloPeriodico.objects.filter(servicio=servicio, consecutivos__gt=0).update(consecutivos=0)
    except Exception:  # noqa: BLE001
        import logging

        logging.getLogger(__name__).exception("no se pudo registrar el latido de %s", servicio)


# Cada cuánto se espera que corra cada proceso, y a partir de cuándo preocuparse.
#
# El margen es generoso a propósito —varias veces el intervalo—: un monitor que
# grita porque una pasada se atrasó treinta segundos enseña a ignorar la alarma,
# y entonces no sirve el día que el proceso se muere de verdad.
ESPERADOS = {
    "correr_tiempos": 15 * 60,
    # Detecta un worker caído; no promete que todos sus costos estén calculados.
    "procesar_costos": 15 * 60,
    "recordar_turnos": 60 * 60,
    "alertar_saturacion": 60 * 60,
    # Avisos de boxes ocupados sin actividad (#172); corre en el bucle de tiempos.
    "revisar_boxes": 15 * 60,
    "respaldar": 36 * 60 * 60,
    # Listener de repartos (#172, AUD-018): late cada ~2 s mientras vive y su
    # healthcheck exige un latido de los últimos 2 min. Diez minutos dan margen
    # a un reinicio sin dejar callado a un listener caído; la cola atrasada se
    # mira aparte en `cola_repartos`.
    "repartos_eventos": 10 * 60,
    # Worker de envíos POST de integraciones (#172, AUD-006): late en cada pasada
    # (cada ~5 s); diez minutos, igual que repartos.
    "integraciones": 10 * 60,
}


# Fallos seguidos a partir de los cuales el servicio se da por caído. Un fallo
# aislado en un proceso de cadencia de 2 min no debería avisar a nadie; el
# respaldo diario que falla sí, porque no hay otra pasada que lo repare pronto.
FALLOS_PARA_ALERTAR = {"respaldar": 1}
FALLOS_PARA_ALERTAR_DEFECTO = 2


# Un trabajo de reparto disponible no debería esperar más que esto con el
# listener sano (se procesa en segundos).
ESPERA_MAXIMA_REPARTOS = 15 * 60


# Respaldo continuo (#172, AUD-017): archivado de WAL con WAL-G, copia base
# semanal y archivos con restic, en `docker-compose.respaldo.yml`. Es opt-in:
# sin `RESPALDO_CONTINUO=1` no se informa nada de esto, para que dev, demo y CI
# no den 503 por un respaldo que no tienen.
#
# Los dos latidos los escribe `docker/postgres/respaldo-continuo.sh` con SQL
# directo (esa imagen no tiene Django). `respaldo_base` lleva la hora de la
# copia más nueva que hay en el almacenamiento, no la de la pasada: lo que se
# vigila es la antigüedad de la copia.
RESPALDO_CONTINUO_ESPERADOS = {
    # Copia base semanal más un día de margen.
    "respaldo_base": 8 * 24 * 60 * 60,
    # restic corre cada 15 min; dos pasadas perdidas ya rompen el RPO.
    "respaldo_archivos": 30 * 60,
}

# Lo que se tolera por encima de `archive_timeout` antes de avisar. Con 300 s da
# 15 min, que es el RPO acordado. La base siempre tiene escrituras (los latidos
# de `tiempos` cada 2 min), así que `archive_timeout` fuerza un segmento por
# período; una base sin ninguna escritura no archivaría y daría falso atrasado.
MARGEN_ARCHIVADO = 10 * 60


def respaldo_continuo_habilitado() -> bool:
    # Variable de entorno y no setting: el compose de respaldo la deriva de
    # `WALG_S3_PREFIX`, y así las credenciales no tienen que llegar al backend.
    return os.environ.get("RESPALDO_CONTINUO", "").strip() == "1"


def _leer_archivador() -> dict:
    """La fila de `pg_stat_archiver` y la configuración que la interpreta."""
    if connection.vendor != "postgresql":
        return {"error": "El archivado continuo de WAL exige PostgreSQL."}
    try:
        # Savepoint: una consulta fallida no puede envenenar la transacción del
        # pedido (ATOMIC_REQUESTS) ni la de quien llame.
        with transaction.atomic(), connection.cursor() as c:
            c.execute(
                "SELECT current_setting('archive_mode'),"
                " (SELECT setting::int FROM pg_settings WHERE name = 'archive_timeout'),"
                " last_archived_wal, last_archived_time, failed_count, last_failed_time,"
                " pg_postmaster_start_time() FROM pg_stat_archiver"
            )
            fila = c.fetchone()
    except DatabaseError:
        import logging

        logging.getLogger(__name__).exception("no se pudo consultar pg_stat_archiver")
        return {"error": "No se pudo consultar pg_stat_archiver."}
    claves = ("archive_mode", "archive_timeout", "last_archived_wal", "last_archived_time",
              "failed_count", "last_failed_time", "arranque")
    return dict(zip(claves, fila))


def _estado_archivado(ahora) -> dict:
    """Si el WAL sale de la VM a tiempo. Es lo que sostiene el RPO."""
    fila = _leer_archivador()

    def atrasado(detalle, hace=None):
        return {"estado": "atrasado", "hace_segundos": hace, "detalle": detalle}

    if "error" in fila:
        return atrasado(fila["error"])
    if fila["archive_mode"] not in ("on", "always"):
        return atrasado("PostgreSQL arrancó sin archive_mode: la base no se está archivando.")
    timeout = fila["archive_timeout"] or 0
    if timeout <= 0:
        return atrasado("archive_timeout está apagado: la pérdida máxima no está acotada.")
    umbral = timeout + MARGEN_ARCHIVADO
    ultimo, fallo = fila["last_archived_time"], fila["last_failed_time"]
    hace = int((ahora - ultimo).total_seconds()) if ultimo else None
    if fallo and (ultimo is None or fallo > ultimo):
        # Cada fallo deja el segmento en pg_wal: si sigue así, se llena el disco.
        return atrasado(
            f"El último intento de archivar falló ({fila['failed_count']} fallo(s) desde el "
            "reinicio de estadísticas); el WAL se acumula en el disco de la base.", hace)
    if ultimo is None:
        if (ahora - fila["arranque"]).total_seconds() <= umbral:
            return {"estado": "nunca", "hace_segundos": None, "detalle": ""}
        return atrasado("No se archivó ningún segmento desde que arrancó la base.")
    if hace > umbral:
        return atrasado(f"El último segmento archivado ({fila['last_archived_wal']}) es viejo.", hace)
    return {"estado": "al día", "hace_segundos": hace, "detalle": fila["last_archived_wal"] or ""}


def _arranque(ultimos):
    """Desde cuándo el sistema está en marcha, para dar por vencido un `nunca`."""
    if ultimos:
        return min(l.momento for l in ultimos.values())
    from django.db.migrations.recorder import MigrationRecorder
    from django.db.models import Max

    return MigrationRecorder.Migration.objects.aggregate(m=Max("applied"))["m"]


def estado() -> dict:
    """
    Qué procesos están al día y cuáles se quedaron callados.

    `nunca` no es lo mismo que `atrasado`: un sistema recién instalado todavía
    no corrió nada, y confundirlo con un proceso muerto haría que la primera
    alarma de la vida del sistema sea falsa. Pero `nunca` tampoco puede durar
    para siempre (#172, AUD-018): un worker que no arrancó nunca deja de ser
    «nuevo» cuando el sistema ya lleva andando más que su intervalo. La
    referencia es el latido más viejo de cualquier proceso o, sin ninguno, la
    última migración aplicada.
    """
    ahora = timezone.now()
    # El monitor deja su latido pero no se vigila a sí mismo ni sirve de
    # referencia de arranque: se renueva en cada pasada y nunca envejece.
    ultimos = {l.servicio: l for l in Latido.objects.exclude(servicio="vigilar_estado")}
    fallos = {f.servicio: f for f in FalloPeriodico.objects.filter(consecutivos__gt=0)}
    arranque = _arranque(ultimos)

    servicios, atrasados = {}, []
    esperados = dict(ESPERADOS)
    if getattr(settings, "INSTITUCIONAL_CORREO_MODO", "") == "outbox":
        politica = getattr(settings, "INSTITUCIONAL_OUTBOX_POLITICA", {})
        lease, espera = politica.get("lease_segundos"), politica.get("espera_segundos")
        # Margen operativo: un lease más tres esperas. Solo vigila ejecución,
        # no SMTP recibido; errores/edad de cola se consultan en estado_outbox.
        esperados["correo_institucional"] = lease + 3 * espera if (
            type(lease) is int and lease > 0 and type(espera) is int and espera > 0
        ) else 0
    continuo = respaldo_continuo_habilitado()
    if continuo:
        esperados.update(RESPALDO_CONTINUO_ESPERADOS)
    for nombre, intervalo in esperados.items():
        l = ultimos.get(nombre)
        if nombre == "correo_institucional" and intervalo == 0:
            servicios[nombre] = {"estado": "atrasado", "hace_segundos": None, "detalle": "Configuración de outbox incompleta."}
            atrasados.append(nombre)
            continue
        if l is None:
            vencida = arranque is not None and (ahora - arranque).total_seconds() > intervalo
            servicios[nombre] = {
                "estado": "atrasado" if vencida else "nunca", "hace_segundos": None,
                "detalle": "Nunca corrió desde que el sistema está en marcha." if vencida else "",
            }
            if vencida or nombre == "correo_institucional":
                atrasados.append(nombre)
            continue
        hace = int((ahora - l.momento).total_seconds())
        al_dia = hace <= intervalo
        servicios[nombre] = {
            "estado": "al día" if al_dia else "atrasado",
            "hace_segundos": hace,
            "detalle": l.detalle,
        }
        if not al_dia:
            atrasados.append(nombre)

    for nombre in esperados:
        f = fallos.get(nombre)
        s = servicios[nombre]
        s["fallos_consecutivos"] = f.consecutivos if f else 0
        if not f:
            continue
        s["ultimo_fallo_hace_segundos"] = int((ahora - f.momento).total_seconds())
        if f.consecutivos >= FALLOS_PARA_ALERTAR.get(nombre, FALLOS_PARA_ALERTAR_DEFECTO):
            s["estado"], s["detalle"] = "falló", f.detalle
            if nombre not in atrasados:
                atrasados.append(nombre)

    if continuo:
        servicios["wal_archivado"] = _estado_archivado(ahora)
        if servicios["wal_archivado"]["estado"] == "atrasado":
            atrasados.append("wal_archivado")

    # Accesos clínicos que no se pudieron registrar (#172): la atención siguió,
    # pero el hueco queda visible hasta que alguien lo marque revisado.
    from .models import FalloAuditoria

    pendientes = FalloAuditoria.objects.filter(revisado_at__isnull=True)
    cantidad = pendientes.count()
    if cantidad:
        ultimo = pendientes.order_by("-momento").values_list("momento", flat=True).first()
        servicios["registro_accesos"] = {
            "estado": "atrasado", "hace_segundos": int((ahora - ultimo).total_seconds()),
            "detalle": f"{cantidad} acceso(s) clínico(s) sin registrar; revisar en Admin.",
        }
        atrasados.append("registro_accesos")
    else:
        servicios["registro_accesos"] = {"estado": "al día", "hace_segundos": None, "detalle": ""}

    # La cola de repartos (#172, AUD-018): NOTIFY despierta, TrabajoReparto es
    # la cola. Un listener vivo que no procesa no deja latido distinto; la edad
    # del trabajo disponible más viejo sí lo muestra.
    from django.db.models import F

    from apps.finanzas.models import TrabajoReparto

    viejo = TrabajoReparto.objects.filter(revision__gt=F("revision_procesada"), reintentar_en__lte=ahora) \
        .order_by("reintentar_en").values_list("reintentar_en", flat=True).first()
    espera = int((ahora - viejo).total_seconds()) if viejo else None
    if espera is not None and espera > ESPERA_MAXIMA_REPARTOS:
        servicios["cola_repartos"] = {"estado": "atrasado", "hace_segundos": espera,
                                      "detalle": "Hay repartos disponibles sin procesar."}
        atrasados.append("cola_repartos")
    else:
        servicios["cola_repartos"] = {"estado": "al día", "hace_segundos": espera, "detalle": ""}

    from apps.geografia.models import Catalogo

    catalogo = Catalogo.objects.filter(pk=1).first()
    edad = int((ahora - catalogo.actualizado).total_seconds()) if catalogo and catalogo.actualizado else None
    fallo = bool(catalogo and catalogo.error)
    vencido = (edad is not None and edad > 8 * 24 * 60 * 60
               or edad is None and arranque is not None and (ahora - arranque).total_seconds() > 8 * 24 * 60 * 60)
    servicios["catalogo_geografia"] = {
        "estado": "atrasado" if fallo or vencido else "al día" if edad is not None else "nunca",
        "hace_segundos": edad,
        "detalle": catalogo.error if fallo else "Catálogo sin cargar; carga manual disponible." if edad is None else "",
    }
    if fallo or vencido:
        atrasados.append("catalogo_geografia")
    return {"servicios": servicios, "atrasados": atrasados}
