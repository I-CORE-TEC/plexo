"""
Conexiones a PostgreSQL: persistencia y límites de tiempo por sesión (#172, AUD-020).

Todo sale del entorno para poder ajustar cada servicio sin tocar código. Los
valores por defecto NO cambian el comportamiento de ningún proceso de fondo ni
de `migrate`: los límites de tiempo quedan apagados (0, como en PostgreSQL)
salvo que el servicio los pida. El backend web los pide en `gunicorn.conf.py`,
alineados con el timeout del worker. Ver docs/DESPLIEGUE.md, «Conexiones y
límites de tiempo».

Por qué no hay un límite global por defecto: `manage.py respaldar` deja su
conexión «idle in transaction» sosteniendo el snapshot mientras `pg_dump`
vuelca, y una migración de datos puede tardar más que cualquier pedido web.
Un límite pensado para la web cortaría esas dos cosas.
"""

from django.core.exceptions import ImproperlyConfigured

# Variable de entorno -> parámetro de sesión de PostgreSQL. En milisegundos.
LIMITES_DE_SESION = (
    ("DB_STATEMENT_TIMEOUT_MS", "statement_timeout"),
    ("DB_LOCK_TIMEOUT_MS", "lock_timeout"),
    ("DB_IDLE_IN_TRANSACTION_TIMEOUT_MS", "idle_in_transaction_session_timeout"),
)

CONN_MAX_AGE_POR_DEFECTO = 600


def _entero_no_negativo(environ, nombre, por_defecto):
    crudo = environ.get(nombre)
    if crudo is None or not crudo.strip():
        return por_defecto
    try:
        valor = int(crudo.strip())
    except ValueError:
        raise ImproperlyConfigured(f"{nombre} tiene que ser un entero >= 0; vino {crudo!r}.") from None
    if valor < 0:
        raise ImproperlyConfigured(f"{nombre} tiene que ser un entero >= 0; vino {crudo!r}.")
    return valor


def opciones_de_sesion(environ):
    """`-c parametro=valor` para cada límite pedido. Vacío si no hay ninguno."""
    partes = []
    for variable, parametro in LIMITES_DE_SESION:
        valor = _entero_no_negativo(environ, variable, 0)
        if valor:
            partes.append(f"-c {parametro}={valor}")
    return " ".join(partes)


def aplicar_a_postgres(base, environ):
    """
    Completa la configuración de `DATABASES["default"]` de PostgreSQL.

    - `CONN_MAX_AGE` (`DB_CONN_MAX_AGE`, segundos; 600 por defecto, el valor de
      siempre): cada proceso conserva UNA conexión entre pedidos.
    - `CONN_HEALTH_CHECKS`: una conexión persistente que murió (reinicio de la
      base, corte de red) se descarta al empezar el pedido siguiente en vez de
      fallarle a ese pedido.
    - Límites de sesión: se suman a las `options` que ya traiga la URL, sin
      pisarlas.
    """
    base["CONN_MAX_AGE"] = _entero_no_negativo(environ, "DB_CONN_MAX_AGE", CONN_MAX_AGE_POR_DEFECTO)
    base["CONN_HEALTH_CHECKS"] = True
    limites = opciones_de_sesion(environ)
    # `options` es de libpq: otro motor (una DATABASE_URL sqlite://) no la entiende.
    if limites and base.get("ENGINE") == "django.db.backends.postgresql":
        opciones = base.setdefault("OPTIONS", {})
        previas = (opciones.get("options") or "").strip()
        opciones["options"] = f"{previas} {limites}".strip()
    return base
