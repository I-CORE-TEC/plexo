"""
Exclusión entre pasadas de un proceso periódico (#30).

`recordar_turnos` y `alertar_saturacion` revisan y después avisan: dos pasadas
simultáneas (una colgada que se reinicia, o dos contenedores) mandarían el aviso
dos veces. En PostgreSQL se serializa con un advisory lock de sesión.
"""
import logging
from contextlib import contextmanager

from django.db import connection


@contextmanager
def candado_exclusivo(nombre: str):
    """Entrega True si esta pasada tiene el candado, False si otra lo tiene."""
    if connection.vendor != "postgresql":
        # Sin PostgreSQL (SQLite de desarrollo) no hay candado posible.
        yield True
        return
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 30))", [nombre])
        obtenido = cursor.fetchone()[0]
        try:
            yield obtenido
        finally:
            if obtenido:
                try:
                    cursor.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 30))", [nombre])
                except Exception:  # noqa: BLE001
                    # No tapar el error original; el candado se libera al cerrar la sesión.
                    logging.getLogger(__name__).exception("no se pudo liberar el candado %s", nombre)
