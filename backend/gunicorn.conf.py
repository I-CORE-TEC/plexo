"""
Configuración de gunicorn para el backend web (#172, AUD-020).

gunicorn la lee sola porque corre desde /app (`./gunicorn.conf.py`). Los
argumentos de la línea de comandos le ganan, por eso el CMD del Dockerfile ya
no fija `--workers`.

Conexiones: cada worker sync atiende un pedido por vez y conserva UNA conexión
a PostgreSQL (CONN_MAX_AGE). El backend web ocupa `GUNICORN_WORKERS`
conexiones por réplica. Ver docs/DESPLIEGUE.md, «Conexiones y límites de
tiempo».
"""

import os


def _entero(nombre, por_defecto, minimo):
    crudo = (os.environ.get(nombre) or "").strip()
    if not crudo:
        return por_defecto
    try:
        valor = int(crudo)
    except ValueError:
        raise SystemExit(f"{nombre} tiene que ser un entero; vino {crudo!r}.") from None
    if valor < minimo:
        raise SystemExit(f"{nombre} tiene que ser >= {minimo}; vino {crudo!r}.")
    return valor


# Sync a propósito: el timeout de abajo mata al worker que pasa ese tiempo en
# un mismo pedido. Con threads (gthread) eso deja de ser cierto y los límites
# de la base derivados de él dejarían de estar alineados.
worker_class = "sync"
workers = _entero("GUNICORN_WORKERS", 3, 1)
timeout = _entero("GUNICORN_TIMEOUT", 30, 1)

# Límites de PostgreSQL para los workers web, alineados con `timeout`.
#
# Un worker que supera `timeout` muere, pero su consulta sigue corriendo en la
# base (y puede seguir sosteniendo locks) hasta terminar. Con
# `statement_timeout` igual al timeout, la base corta en el mismo momento en que
# el pedido ya se perdió. Lo mismo para una transacción abierta y quieta.
#
# Se fijan acá y no en el servicio para que NO alcancen a `migrate`, que el
# entrypoint corre antes de arrancar gunicorn, ni a `docker compose exec`.
# Precedencia: WEB_DB_* (sólo web) > DB_* del servicio > derivado de `timeout`.
# 0 apaga el límite.
for _limite in ("STATEMENT_TIMEOUT_MS", "IDLE_IN_TRANSACTION_TIMEOUT_MS"):
    _web = (os.environ.get(f"WEB_DB_{_limite}") or "").strip()
    if _web:
        os.environ[f"DB_{_limite}"] = _web
    elif not (os.environ.get(f"DB_{_limite}") or "").strip():
        os.environ[f"DB_{_limite}"] = str(timeout * 1000)
