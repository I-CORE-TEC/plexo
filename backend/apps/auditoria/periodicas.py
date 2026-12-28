"""
Planificador de procesos periódicos (#30).

Antes, `tiempos` corría cuatro comandos en serie dentro de un `while true`: uno
colgado frenaba a los demás para siempre y uno que fallaba no dejaba señal. Acá
cada tarea corre como proceso hijo propio, en paralelo con las otras, con tope
de tiempo; una pasada que falla o se corta queda anotada con `registrar_fallo`.
El éxito lo anota el propio comando con `latir`.
"""
import os
import signal
import subprocess
import sys
import tempfile
import time

from django.conf import settings
from django.db import connections

from .latidos import registrar_fallo

# nombre -> (argv de manage.py, tiempo máximo por defecto en segundos). El
# nombre es también el del latido del servicio.
TAREAS = {
    "correr_tiempos": (lambda: ["correr_tiempos"], 600),
    "revisar_boxes": (lambda: ["revisar_boxes"], 300),
    "avisar_renovaciones_surge": (lambda: ["avisar_renovaciones_surge"], 600),
    "recordar_turnos": (lambda: ["recordar_turnos"], 600),
    "alertar_tickets_sin_tomar": (lambda: ["alertar_tickets_sin_tomar"], 600),
    "alertar_saturacion": (lambda: ["alertar_saturacion"], 600),
    "procesar_costos": (
        lambda: ["procesar_costos", "--limite", os.environ.get("COSTOS_LOTE", "100")], 900),
    "respaldar": (
        lambda: ["respaldar", "--conservar", os.environ.get("RESPALDOS_CONSERVAR", "14")], 4 * 3600),
}

ESPERA_TERMINATE = 10  # segundos entre terminate y kill


class HijoReal:
    """Proceso hijo con su stderr en un archivo temporal (sin riesgo de pipe lleno)."""

    def __init__(self, argv):
        self._err = tempfile.TemporaryFile()
        try:
            # Sesión propia: al cortar se mata el grupo entero, no sólo el hijo
            # (`respaldar` lanza `pg_dump`, que si no quedaría huérfano).
            self._p = subprocess.Popen(argv, cwd=settings.BASE_DIR, stderr=self._err,
                                       start_new_session=True)
        except Exception:
            self._err.close()
            raise

    def poll(self):
        return self._p.poll()

    def _senal(self, senal):
        try:
            os.killpg(self._p.pid, senal)
        except ProcessLookupError:
            pass

    def terminate(self):
        self._senal(signal.SIGTERM)

    def kill(self):
        self._senal(signal.SIGKILL)

    def wait(self, timeout=None):
        return self._p.wait(timeout)

    def cola_stderr(self):
        try:
            self._err.seek(0)
            return self._err.read()[-4000:].decode("utf-8", "replace")
        finally:
            self._err.close()


def lanzar_subproceso(nombre, argv):
    return HijoReal([sys.executable, "manage.py", *argv])


def reciclar_conexiones():
    """
    Cierra las conexiones abiertas para que la próxima consulta reconecte.

    Sólo las que no están dentro de un `atomic`: cerrar una en medio de una
    transacción (un `TestCase`, o quien nos llame dentro de una) la mataría y
    rompería todo lo que sigue. Fuera de una transacción es inocuo.
    """
    for conexion in connections.all(initialized_only=True):
        if not conexion.in_atomic_block:
            conexion.close()


class _Estado:
    def __init__(self, nombre, timeout):
        self.nombre, self.timeout = nombre, timeout
        self.proximo = 0.0
        self.hijo = None
        self.inicio = 0.0
        self.cortado_en = None  # momento del terminate, si se pasó de tiempo


class Planificador:
    def __init__(self, tareas, intervalo, timeout=None, lanzar=lanzar_subproceso,
                 reloj=time.monotonic, dormir=time.sleep, salida=None):
        self.intervalo, self.lanzar, self.reloj, self.dormir = intervalo, lanzar, reloj, dormir
        self.salida = salida or sys.stdout
        self.estados = [_Estado(n, timeout or TAREAS[n][1]) for n in tareas]
        self.fallidas = set()
        self.detenido = False

    def _log(self, texto):
        self.salida.write(texto + "\n")
        self.salida.flush()

    def _fallo(self, e, detalle):
        self.fallidas.add(e.nombre)
        self._log(f"[{e.nombre}] FALLÓ: {detalle}")
        registrar_fallo(e.nombre, detalle)
        # El runner vive días y sólo toca la base acá: si Postgres se reinició,
        # una conexión vieja haría fallar todos los registros siguientes.
        reciclar_conexiones()

    def _arrancar(self, e):
        ahora = self.reloj()
        e.inicio, e.cortado_en = ahora, None
        # Si la pasada se pasa del intervalo, `proximo` ya venció y arranca al terminar.
        e.proximo = ahora + self.intervalo
        try:
            e.hijo = self.lanzar(e.nombre, TAREAS[e.nombre][0]())
        except OSError as exc:
            self._fallo(e, f"No se pudo lanzar: {exc}")
            e.hijo = None
        else:
            self._log(f"[{e.nombre}] inicio")

    def _revisar(self, e):
        ahora = self.reloj()
        rc = e.hijo.poll()
        if rc is None:
            if e.cortado_en is None and ahora - e.inicio > e.timeout:
                e.hijo.terminate()
                e.cortado_en = ahora
            elif e.cortado_en is not None and ahora - e.cortado_en >= ESPERA_TERMINATE:
                e.hijo.kill()
            return
        cola = e.hijo.cola_stderr().strip().splitlines()
        e.hijo = None
        if e.cortado_en is not None:
            self._fallo(e, f"Superó {e.timeout} s; se cortó.")
        elif rc != 0:
            self._fallo(e, f"Salió con código {rc}: {(cola[-1] if cola else '')[:120]}")
        else:
            self._log(f"[{e.nombre}] fin ok en {ahora - e.inicio:.0f} s")

    def tick(self):
        for e in self.estados:
            if e.hijo is not None:
                self._revisar(e)
            if e.hijo is None and not self.detenido and self.reloj() >= e.proximo:
                self._arrancar(e)

    def ocupado(self):
        return any(e.hijo is not None for e in self.estados)

    def detener(self):
        """Corta a todos los hijos a la vez y espera, en total, ESPERA_TERMINATE."""
        self.detenido = True
        vivos = [e.hijo for e in self.estados if e.hijo is not None and e.hijo.poll() is None]
        for hijo in vivos:
            hijo.terminate()
        limite = self.reloj() + ESPERA_TERMINATE
        for hijo in vivos:
            try:
                hijo.wait(max(0.0, limite - self.reloj()))
            except Exception:  # noqa: BLE001
                hijo.kill()

    def ejecutar(self):
        while not self.detenido:
            self.tick()
            self.dormir(1)

    def una_vez(self):
        """Corre cada tarea una vez, en paralelo; devuelve las que fallaron."""
        self.tick()
        self.detenido = True  # no se vuelve a lanzar
        while self.ocupado():
            self.dormir(1)
            self.tick()
        return sorted(self.fallidas)
