"""
Django settings del sistema (nombre visible en NOMBRE_SISTEMA).

Constructor y motor de flujos para procesos de salud / Estado.
Backend: Django + DRF. Base de datos: Supabase (Postgres). Auth: JWT (SimpleJWT).
"""

import re
from datetime import timedelta
from pathlib import Path

import dj_database_url
from corsheaders.defaults import default_headers
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv
import os

BASE_DIR = Path(__file__).resolve().parent.parent

# Carga variables desde backend/.env
load_dotenv(BASE_DIR / ".env")


def env(key: str, default=None):
    return os.environ.get(key, default)


def env_bool(key: str, default=False):
    val = os.environ.get(key)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


# Nombre visible del producto. Cambia seguido mientras se define la marca, por eso
# sale del entorno y no está escrito en el código. Ver docs/NOMBRE-DEL-SISTEMA.md.
NOMBRE_SISTEMA = (env("NOMBRE_SISTEMA") or "").strip() or "PLEXO"


# --- Seguridad -------------------------------------------------------------
CLAVE_DE_DESARROLLO = "django-insecure-dev-key-change-me"

SECRET_KEY = env("DJANGO_SECRET_KEY", CLAVE_DE_DESARROLLO)
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]

# Sin DEBUG y con la clave de desarrollo, el sistema NO arranca.
#
# Esa clave está escrita en el repositorio y en el docker-compose. Con ella,
# cualquiera que haya leído el proyecto puede firmar un JWT válido y entrar como
# quien quiera —incluido un admin de institución— sin tocar la base ni conocer
# ninguna contraseña. No hay señal de que esté pasando: los tokens falsos son
# indistinguibles de los buenos.
#
# Falla al arrancar y no con un aviso en el log a propósito: el día del
# despliegue nadie lee los logs de arranque, y un sistema que anda igual con una
# clave pública queda así durante años.
if not DEBUG and SECRET_KEY == CLAVE_DE_DESARROLLO:
    raise RuntimeError(
        "DJANGO_SECRET_KEY es la clave de desarrollo, que está publicada en el "
        "repositorio: con ella cualquiera puede firmar un token y entrar como "
        "cualquier usuario. Generá una y ponela en el entorno:\n"
        "  python -c \"import secrets; print(secrets.token_urlsafe(64))\""
    )

# --- Entorno ---------------------------------------------------------------- #
#
# Qué es esta instalación, y no cómo corre: `DEBUG` está apagado tanto en la demo
# como en producción, así que no sirve para decidir si se pueden vaciar los datos.
# Los comandos de carga ficticia (`seed_entorno_demo` y los `seed_*` que orquesta)
# se niegan a correr en `produccion`.
#
# Si falta vale `desarrollo`: por eso el compose base y la guía de despliegue la
# fijan en `produccion` de forma explícita. Un valor desconocido no arranca, porque
# un error de tipeo («produccíon») caería en silencio en un entorno que se puede
# borrar.
ENTORNOS = ("produccion", "demo", "desarrollo")
ENTORNO = env("ENTORNO", "desarrollo").strip().lower()
if ENTORNO not in ENTORNOS:
    raise RuntimeError(f"ENTORNO={ENTORNO!r} no es válido: usá {', '.join(ENTORNOS)}.")

SEED_DEMO = env_bool("SEED_DEMO")
SEED_DEMO_OSTEL = env_bool("SEED_DEMO_OSTEL")

# --- Endurecimiento para producción ---------------------------------------- #
#
# Sólo se aplica con DEBUG apagado: en desarrollo se corre sobre http, y forzar
# HTTPS ahí deja a todo el equipo con un redirect infinito.
#
# `manage.py check --deploy` los pide todos y hay un test que lo corre: sin eso,
# la lista se completa el día que alguien se acuerda de mirar el checklist.
if not DEBUG:
    # El proxy termina el TLS y habla http con la aplicación; sin esto Django ve
    # http y redirige para siempre.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SSL_REDIRECT", True)

    # El chequeo de salud queda afuera del redirect.
    #
    # La sonda de la plataforma no entra por el proxy: le pega al contenedor
    # directo, por http y sin X-Forwarded-Proto. Con el redirect puesto recibe un
    # 301, el orquestador lo cuenta como caído y el despliegue no llega a estar
    # sano NUNCA —con la aplicación andando bien—. Después reinicia, vuelve a
    # fallar, y el diagnóstico se va a buscar a la base o a gunicorn, que están
    # perfectos.
    #
    # Se exime sólo `/api/health/`, que a propósito no cuenta nada del sistema:
    # `ok` o `error` a secas. Todo el resto sigue redirigido a https.
    SECURE_REDIRECT_EXEMPT = [r"^api/health/$"]

    # Un año, con subdominios. HSTS es difícil de revertir —el navegador lo
    # recuerda—, así que se puede bajar por entorno para el primer despliegue.
    SECURE_HSTS_SECONDS = int(env("DJANGO_HSTS_SECONDS", 31536000))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

    # La sesión del admin de Django. La API usa JWT, pero el admin existe y por
    # ahí se entra a todo.
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

    # Un hospital con la aplicación embebida en un iframe ajeno es clickjacking
    # sobre acciones clínicas: «llamar paciente», «dar el alta». Hoy coincide con
    # el default de Django; se deja escrito porque es una decisión, no una
    # herencia, y porque hay un test que la nombra.
    X_FRAME_OPTIONS = "DENY"

    # No se repiten acá los ajustes que Django ya trae seguros por defecto
    # (nosniff, referrer-policy, cookies httponly): el test de `check --deploy`
    # se pone en rojo si alguno cambia, así que restatearlos sólo agrega ruido.


# --- Registro de la aplicación --------------------------------------------- #
#
# Sale todo por stdout: en un contenedor, escribir a un archivo es escribir
# adentro de algo que se borra al redesplegar. Quien recoge los logs es la
# infraestructura, y esa decisión no la toma la aplicación.
#
# Los `log.exception` de las apps son los avisos que el sistema da cuando decide
# seguir andando pese a un problema —no se pudo escribir el registro de accesos,
# el padrón externo no contestó—. Sin un handler propio caen en el «last resort»
# de Python: sin fecha, sin de dónde salieron, imposibles de encontrar entre
# millones de líneas.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "salud": {
            "format": "{asctime} {levelname:<8} {name} · {message}",
            "style": "{",
        },
    },
    "handlers": {
        "consola": {"class": "logging.StreamHandler", "formatter": "salud"},
        "nada": {"class": "logging.NullHandler"},
    },
    "loggers": {
        "apps": {"handlers": ["consola"], "level": "INFO", "propagate": False},
        "config": {"handlers": ["consola"], "level": "INFO", "propagate": False},
        # La librería de HL7 v2 cita el contenido del mensaje: no se escribe (#517).
        "hl7": {"handlers": ["nada"], "propagate": False},
        # Los 500 con su traza. Django los manda por mail si hay ADMINS y si no,
        # a ningún lado.
        "django.request": {"handlers": ["consola"], "level": "WARNING", "propagate": False},
    },
    "root": {"handlers": ["consola"], "level": "WARNING"},
}


# --- Apps ------------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Terceros
    "rest_framework",
    "drf_spectacular",
    "corsheaders",
    # Apps del proyecto
    "apps.accounts",
    "apps.instituciones",
    "apps.geografia",
    "apps.flujos",
    "apps.formularios",
    "apps.casos",
    "apps.registros",
    "apps.laboratorio",
    "apps.imagenes",
    "apps.agenda",
    "apps.farmacia",
    "apps.finanzas",
    "apps.financiadores",
    "apps.surge",
    "apps.reintegros",
    "apps.red",
    "apps.auditoria",
    "apps.fhir",
    "apps.demo",
    "apps.simulacion",
    "apps.portal",
    "apps.ticketera",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.accounts.middleware.CorteMembresiasMiddleware",
    # Limpia el contexto de simulación de cada pedido y registra sus escrituras.
    "apps.simulacion.middleware.SimulacionMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# --- Base de datos ---------------------------------------------------------
# Supabase es un Postgres administrado: usar la DATABASE_URL del pooler.
# Si no hay DATABASE_URL definida, cae a SQLite para desarrollo local.
DATABASE_URL = env("DATABASE_URL")
if DATABASE_URL:
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL,
            ssl_require=env_bool("DATABASE_SSL", True),
        )
    }
    # Persistencia, chequeo de salud y límites de tiempo por sesión, desde el
    # entorno (#172, AUD-020). Ver config/conexiones.py y docs/DESPLIEGUE.md.
    from config.conexiones import aplicar_a_postgres

    aplicar_a_postgres(DATABASES["default"], os.environ)
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }


# --- Auth ------------------------------------------------------------------
AUTH_USER_MODEL = "accounts.Usuario"

# Las cuentas de referencia de la simulación de perfiles no inician sesión por
# su cuenta, aunque alguien les ponga contraseña (ver apps/simulacion).
AUTHENTICATION_BACKENDS = ["apps.simulacion.autenticacion.BackendSinCuentasDeReferencia"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# --- DRF + JWT -------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        # Primera a propósito: con `X-PLEXO-Simulacion` resuelve la cuenta simulada
        # y, si la sesión no es válida, rechaza el pedido antes de que otro
        # autenticador lo atienda como superusuario.
        "apps.simulacion.autenticacion.SimulacionAuthentication",
        "apps.accounts.autenticacion.AutenticacionInstitucional",
        # Sin SessionAuthentication (#172, D-b): la cookie del Admin no abre la
        # API. Así «Salir» y la revocación por SID cubren todo acceso a la API.
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_PAGINATION_CLASS": "config.pagination.Paginacion",
    "PAGE_SIZE": 25,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    # Sólo el portal del paciente declara límites hoy (ver apps/portal/limites.py).
    # Las tasas van acá porque DRF las busca acá; no hay límite global.
    "DEFAULT_THROTTLE_RATES": {
        alcance: env(f"PORTAL_TASA_{alcance.upper()}", tasa)
        for alcance, tasa in {
            "portal_ingreso_ip": "30/hour",
            "portal_ingreso_email_ip": "10/hour",
            "portal_ingreso_email": "50/hour",
            "portal_alta_ip": "20/hour",
            "portal_alta_email": "3/hour",
            "portal_recupero_ip": "20/hour",
            "portal_recupero_email": "3/hour",
            "portal_enlace_ip": "30/hour",
            "portal_renovar_ip": "600/hour",
            "portal_identidad_ip": "20/hour",
            "portal_cuenta": "20/hour",
            "portal_surge_ingreso_ip": "30/hour",
            "portal_surge_ingreso_cuenta": "10/hour",
            "portal_surge_lectura_ip": "120/minute",
            "portal_surge_lectura_cuenta": "60/minute",
            "portal_surge_formulario_ip": "90/hour",
            "portal_surge_formulario_cuenta": "40/hour",
            "portal_reintegros_ip": "90/hour",
            "portal_reintegros_cuenta": "40/hour",
        }.items()
    },
    # Cuántos proxies propios hay delante de Django: el nginx del frontend en
    # compose, el balanceador en Railway. Con eso la IP del cliente sale del
    # `X-Forwarded-For` que agregó el último proxy y no del que mandó el
    # cliente, que puede inventarlo. Sin proxy delante va 0.
    "NUM_PROXIES": int(env("SALUD_PROXIES_DE_CONFIANZA", "1")),
}

# --------------------------------------------------------------------------- #
# Documentación de la API (OpenAPI 3)
# --------------------------------------------------------------------------- #
# Un hospital no compra un sistema que no se pueda integrar con lo que ya tiene.
# El esquema es lo primero que pide el área de sistemas del otro lado, y además
# es la referencia que evita tener que leer el código para saber qué devuelve
# cada endpoint.
SPECTACULAR_SETTINGS = {
    "TITLE": f"{NOMBRE_SISTEMA} · API",
    "DESCRIPTION": f"""
API de {NOMBRE_SISTEMA}: flujos de trabajo para instituciones de salud.

**Autenticación.** Todo requiere un token JWT (`Authorization: Bearer <token>`)
que se obtiene en `POST /api/auth/token/`. Las dos excepciones son ese mismo
endpoint y la pantalla pública de llamados de sala (`/api/pantalla/<token>/`),
que se sirve sin sesión porque corre en un televisor.

**Alcance.** Los listados devuelven sólo lo de las instituciones donde quien
consulta tiene una membresía activa; el filtro es del servidor, no de la
pantalla.

**Listados.** Vienen paginados (`?page`, `?page_size`) y aceptan `?formato=csv`
cuando el recurso declara columnas exportables.

**Interoperabilidad (FHIR R4).** Además de esta API hay una fachada FHIR de sólo
lectura en `/fhir/`, con `Patient`, `Encounter` y `Organization`. No se documenta
acá porque FHIR trae su propio documento de contrato: `GET /fhir/metadata`
devuelve el CapabilityStatement y se sirve sin credenciales.
""",
    "VERSION": "1.0.0",
    # En producción el esquema pide sesión.
    #
    # No expone datos, pero sí el mapa completo de la API: qué endpoints existen,
    # con qué campos y qué acciones acepta cada uno —incluidos los de historia
    # clínica—. Publicarle eso a cualquiera que llegue al servidor le ahorra la
    # mitad del trabajo a quien esté buscando por dónde entrar, y no le sirve a
    # nadie más: quien tiene que integrar tiene credenciales.
    #
    # En desarrollo queda abierto, que es cuando se lo consulta a cada rato.
    "SERVE_PERMISSIONS": ["apps.common.PuedeVerElEsquema"],
    # El esquema no incluye la pantalla de Swagger a sí misma.
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SORT_OPERATIONS": False,
    # Agrupa por app en vez de por el primer segmento de la URL: así «casos» y
    # «items-fila» quedan juntos, que es como se los usa.
    # Tres modelos tienen un campo «estado» con opciones distintas. Sin esto
    # el esquema los nombra «Estado719Enum», que es lo que termina leyendo quien
    # tiene que integrar.
    "ENUM_NAME_OVERRIDES": {
        "SexoPadronEnum": ["F", "M", "X"],
        "SexoEnum": [("F", "femenino"), ("M", "masculino"), ("X", "X")],
        "EstadoCasoEnum": "apps.casos.models.ESTADOS_CASO",
        "EstadoVersionEnum": "apps.flujos.models.ESTADOS_VERSION",
        "EstadoInstitucionEnum": "apps.instituciones.models.ESTADOS_INSTITUCION",
        "EstadoAprobacionFinancieraEnum": "apps.finanzas.models.EstadoAprobacion",
        "ViaTurnoEnum": "apps.agenda.models.Turno.Via",
        # Con dos conjuntos de `prioridad` (casos y tickets) hay que nombrar los dos.
        "PrioridadEnum": "apps.casos.models.Caso.Prioridad",
        "EstadoTicketEnum": "apps.ticketera.models.Ticket.Estado",
        "EstadoCasoCompraEnum": "apps.financiadores.models.CasoCompra.Estado",
        "ModalidadPagoCompraEnum": "apps.financiadores.models.Proveedor.Modalidad",
        "DecisionFacturaProveedorEnum": "apps.financiadores.models.RevisionFacturaProveedorCompra.Decision",
        "TipoProductoCompraEnum": "apps.financiadores.models.TipoProductoCompra",
        "SistemaDiagnosticoSurgeEnum": ["CIE-10", "SNOMED CT"],
        "PrioridadTicketEnum": "apps.ticketera.models.Ticket.Prioridad",
        "CanalTicketEnum": "apps.ticketera.models.Ticket.Canal",
        "TipoEventoTicketEnum": "apps.ticketera.models.EventoTicket.Tipo",
    },
    "TAGS": [
        {"name": "casos", "description": "Casos, su operación y la cola de espera."},
        {"name": "flujos", "description": "Diseño de flujos: versiones, nodos y conexiones."},
        {"name": "formularios", "description": "Formularios y campos de los pasos."},
        {"name": "instituciones", "description": "Estructura organizativa: áreas, boxes, grupos."},
        {"name": "registros", "description": "Pacientes e historia clínica."},
        {"name": "usuarios", "description": "Cuentas, membresías y legajos."},
    ],
}

# --------------------------------------------------------------------------- #
# Integraciones con sistemas externos (nodo «Integración» del diseñador)
# --------------------------------------------------------------------------- #
# Lista blanca de hosts a los que un flujo puede llamar.
#
# El nodo de integración deja que alguien con permiso de DISEÑO configure una URL
# que llama el SERVIDOR. Sin restricción eso es un SSRF con formulario: quien
# diseñe un flujo podría hacer que el backend consulte `http://localhost:5432`,
# el endpoint de metadatos de la nube (169.254.169.254) o cualquier servicio
# interno que no está expuesto a internet — y guardar la respuesta en un campo
# del caso, que después se lee desde la pantalla.
#
# Se resuelve con lista blanca: bloquear rangos privados por sí solo no alcanza
# porque el DNS puede cambiar de respuesta entre la validación y la petición
# (rebinding). El transporte suma la validación de IP fijada (ver EGRESO_*).
#
# VACÍA POR DEFECTO: la función viene apagada y hay que habilitar cada host a
# conciencia, del lado de la infraestructura y no del diseñador del flujo.
INTEGRACIONES_PERMITIDAS = [
    h.strip() for h in env("SALUD_INTEGRACIONES_PERMITIDAS", "").split(",") if h.strip()
]
# Tope de espera de una llamada externa. El motor la hace en línea, así que un
# servicio lento colgaría el avance del caso.
INTEGRACIONES_TIMEOUT = int(env("SALUD_INTEGRACIONES_TIMEOUT", "6"))

# Envíos POST de integraciones (#172 AUD-006): se guardan con el caso y salen
# después del commit, con `Idempotency-Key` y reintentos acotados. Ver
# apps/casos/entregas.py y docs/INTEGRACION-API.md.
INTEGRACIONES_ENTREGA_INMEDIATA = env("SALUD_INTEGRACIONES_ENTREGA_INMEDIATA", "true").lower() in ("1", "true", "yes")
INTEGRACIONES_ENTREGA_MAX_INTENTOS = int(env("SALUD_INTEGRACIONES_ENTREGA_MAX_INTENTOS", "8"))
INTEGRACIONES_ENTREGA_LEASE_SEGUNDOS = int(env("SALUD_INTEGRACIONES_ENTREGA_LEASE_SEGUNDOS", "120"))
INTEGRACIONES_ENTREGA_BACKOFF_INICIAL_SEGUNDOS = int(env("SALUD_INTEGRACIONES_ENTREGA_BACKOFF_INICIAL_SEGUNDOS", "30"))
INTEGRACIONES_ENTREGA_BACKOFF_MAXIMO_SEGUNDOS = int(env("SALUD_INTEGRACIONES_ENTREGA_BACKOFF_MAXIMO_SEGUNDOS", "3600"))
INTEGRACIONES_ENTREGA_ESPERA_SEGUNDOS = int(env("SALUD_INTEGRACIONES_ENTREGA_ESPERA_SEGUNDOS", "5"))
INTEGRACIONES_ENTREGA_VIGENCIA_SEGUNDOS = int(env("SALUD_INTEGRACIONES_ENTREGA_VIGENCIA_SEGUNDOS", "86400"))

# --- Egreso de integraciones (AUD-005) -----------------------------------------
# Además de la lista blanca de hosts, el transporte (`apps.http_seguro`) resuelve
# el nombre UNA vez, exige que todas las IP sean públicas y conecta a esa IP ya
# validada (sin segunda consulta DNS que aprovechar con rebinding). Red privada,
# loopback, link-local (metadatos 169.254.169.254), CGNAT y reservadas quedan
# bloqueadas salvo que infraestructura habilite el rango acá, en CIDR:
#   SALUD_EGRESO_REDES_PERMITIDAS=10.20.0.0/16,fd12::/16
EGRESO_REDES_PERMITIDAS = [
    r.strip() for r in env("SALUD_EGRESO_REDES_PERMITIDAS", "").split(",") if r.strip()
]
# Puertos de destino habilitados. "*" habilita cualquiera (no recomendado).
_egreso_puertos = env("SALUD_EGRESO_PUERTOS", "80,443").strip()
EGRESO_PUERTOS_PERMITIDOS = None if _egreso_puertos == "*" else tuple(
    int(p) for p in _egreso_puertos.split(",") if p.strip()
)

# --- Cache ------------------------------------------------------------------
# `portal` guarda los contadores de intentos del portal del paciente. Va en la
# base y no en memoria porque gunicorn corre varios workers: en memoria cada uno
# contaría por su lado y el límite real sería varias veces el configurado. La
# tabla la crea una migración de `apps.portal`.
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "portal": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "portal_cache",
        # Con el tope por defecto (300) Django borra contadores vigentes cuando
        # hay tráfico, y con ellos el límite. Django recién purga los vencidos
        # al pasar el tope, así que la tabla crece hasta ahí.
        "OPTIONS": {"MAX_ENTRIES": int(env("PORTAL_CACHE_MAX", "200000"))},
    },
}

# --- Correo ----------------------------------------------------------------- #
# Lo usa el portal del paciente (verificación y recupero). El proveedor se
# configura por SMTP, que sirve para cualquiera sin sumar dependencias.
# El proveedor elegido en el #123 es Postmark (ver abajo). Fuera de
# producción el correo sale por la consola del backend.
#
# La consola se elige sólo con DEBUG y fuera de producción, no por ENTORNO solo:
# ENTORNO vale `desarrollo` si falta, y un despliegue real que se olvidó de
# fijarlo imprimiría en el log los enlaces para cambiar contraseñas de
# cualquiera. La demo, que corre sin DEBUG, la pide explícitamente.
EMAIL_BACKEND = env("EMAIL_BACKEND") or (
    "django.core.mail.backends.console.EmailBackend"
    if DEBUG and ENTORNO != "produccion"
    else "django.core.mail.backends.smtp.EmailBackend"
)
# `or` y no el valor por defecto de env(): el compose pasa las variables vacías
# cuando no se definen, y un remitente vacío hace que Django no mande nada.
EMAIL_HOST = env("EMAIL_HOST") or "localhost"
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", False)
EMAIL_TIMEOUT = int(env("EMAIL_TIMEOUT", "10"))
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL") or f"{NOMBRE_SISTEMA} <no-responder@localhost>"
# Proveedor Postmark (#123), por su SMTP: con EMAIL_PROVEEDOR=postmark y
# POSTMARK_SERVER_TOKEN pisa host, puerto, TLS y credenciales de arriba. Sin
# EMAIL_PROVEEDOR no cambia nada. Ver docs/DESPLIEGUE.md. DEFAULT_FROM_EMAIL debe
# ser un remitente del subdominio verificado en Postmark.
POSTMARK_MESSAGE_STREAM = "outbound"
from config.correo import derivar_postmark as _derivar_postmark  # noqa: E402

globals().update(_derivar_postmark(os.environ, ENTORNO, DEBUG) or {})
# Los correos del portal salen después de responder, en un hilo aparte: si
# salieran dentro del pedido, la demora del SMTP diría qué emails tienen cuenta
# (sólo a esas se les manda). Las pruebas lo apagan para leer el buzón.
PORTAL_CORREO_EN_SEGUNDO_PLANO = env_bool("PORTAL_CORREO_EN_SEGUNDO_PLANO", True)

# Correo institucional opt-in: sin modo/plazos/cupos/política no se habilita.
# La outbox requiere PostgreSQL y un worker supervisado aparte del servidor web.
INSTITUCIONAL_CORREO_MODO = env("INSTITUCIONAL_CORREO_MODO", "")
INSTITUCIONAL_URL_BASE = env("INSTITUCIONAL_URL_BASE", "")
INSTITUCIONAL_PROVEEDOR_CONFIRMADO = env_bool("INSTITUCIONAL_PROVEEDOR_CONFIRMADO", False)
INSTITUCIONAL_INVITACION_TIMEOUT = int(env("INSTITUCIONAL_INVITACION_TIMEOUT") or "0")
INSTITUCIONAL_RECUPERACION_TIMEOUT = int(env("INSTITUCIONAL_RECUPERACION_TIMEOUT") or "0")
INSTITUCIONAL_EMAIL_TIMEOUT = int(env("INSTITUCIONAL_EMAIL_TIMEOUT") or "0")
INSTITUCIONAL_THROTTLE_RATES = {
    "ip": env("INSTITUCIONAL_TASA_IP", ""),
    "email": env("INSTITUCIONAL_TASA_EMAIL", ""),
    "usuario": env("INSTITUCIONAL_TASA_USUARIO", ""),
}
# Límite de login institucional (#172, AUD-010): fallos por email y por IP en
# una ventana fija. La IP por NAT de un hospital tolera más que una cuenta.
INSTITUCIONAL_LOGIN_FALLOS_EMAIL = int(env("INSTITUCIONAL_LOGIN_FALLOS_EMAIL") or "10")
INSTITUCIONAL_LOGIN_FALLOS_IP = int(env("INSTITUCIONAL_LOGIN_FALLOS_IP") or "100")
INSTITUCIONAL_LOGIN_VENTANA_SEGUNDOS = int(env("INSTITUCIONAL_LOGIN_VENTANA_SEGUNDOS") or "900")
# Cupos de acciones caras por persona (#172, AUD-010; ver apps/limites_acciones.py).
# Por cuenta y no por IP, para no bloquear a un hospital entero detrás de NAT.
# Formato DRF «cantidad/periodo» (s, m, h, d); un valor mal escrito frena el arranque.
ACCIONES_THROTTLE_RATES = {
    alcance: env(f"SALUD_TASA_{alcance.upper()}", tasa)
    for alcance, tasa in {
        "exportacion": "60/hour",
        "importacion": "30/hour",
        "fhir_busqueda": "120/minute",
    }.items()
}
for _alcance, _tasa in ACCIONES_THROTTLE_RATES.items():
    if not re.fullmatch(r"[1-9][0-9]*/(s|m|h|d)[a-z]*", _tasa or ""):
        raise ImproperlyConfigured(f"SALUD_TASA_{_alcance.upper()} debe ser «cantidad/periodo», por ejemplo 60/hour.")
INSTITUCIONAL_OUTBOX_POLITICA = {
    clave: int(env(f"INSTITUCIONAL_OUTBOX_{clave.upper()}") or "0")
    for clave in ("max_intentos", "lease_segundos", "backoff_inicial_segundos", "backoff_maximo_segundos", "espera_segundos")
}
# Retención técnica (#172) que aplica `purgar_datos`: sesiones revocadas o
# vencidas y contenido de correos terminales. Ver apps/auditoria/retencion.py.
RETENCION_SESIONES_DIAS = int(env("RETENCION_SESIONES_DIAS") or "90")
RETENCION_CORREOS_DIAS = int(env("RETENCION_CORREOS_DIAS") or "30")

# --- Portal del paciente (#120) --------------------------------------------- #
# Dirección pública de la SPA: los enlaces del correo apuntan acá.
PORTAL_URL_BASE = env("PORTAL_URL_BASE") or "http://localhost:5173"
PORTAL_ACCESO_MINUTOS = int(env("PORTAL_ACCESO_MINUTOS", "15"))
PORTAL_RENOVACION_MINUTOS = int(env("PORTAL_RENOVACION_MINUTOS", "120"))
PORTAL_SESION_MAXIMA_HORAS = int(env("PORTAL_SESION_MAXIMA_HORAS", "12"))
PORTAL_VERIFICACION_HORAS = int(env("PORTAL_VERIFICACION_HORAS", "24"))
PORTAL_RECUPERO_MINUTOS = int(env("PORTAL_RECUPERO_MINUTOS", "60"))
# R5: «no coincide» seguidos antes de bloquear la validación, y por cuánto.
PORTAL_VALIDACION_INTENTOS = int(env("PORTAL_VALIDACION_INTENTOS", "5"))
PORTAL_VALIDACION_BLOQUEO_HORAS = int(env("PORTAL_VALIDACION_BLOQUEO_HORAS", "24"))

# RENAPER: `real` salvo que se pida el simulado. El simulado además exige
# ENTORNO demo o desarrollo (ver apps/portal/renaper.py). En producción ni
# siquiera arranca: un despliegue que valida identidades con el simulado deja
# entrar a cualquiera con cualquier DNI.
RENAPER_MODO = env("RENAPER_MODO", "real").strip().lower()
if RENAPER_MODO not in ("real", "simulado"):
    raise RuntimeError(f"RENAPER_MODO={RENAPER_MODO!r} no es válido: usá real o simulado.")
if RENAPER_MODO == "simulado" and ENTORNO == "produccion":
    raise RuntimeError("RENAPER_MODO=simulado no se puede usar con ENTORNO=produccion.")
# Consulta por DNI y sexo (ver apps/portal/renaper.py). RENAPER_URL es la base
# de la API, sin barra final (`…/api`). Usuario y clave son secretos: sólo por
# entorno, nunca en el repositorio ni en los logs. Sin alguno de los tres,
# validar identidad responde «no disponible».
RENAPER_URL = (env("RENAPER_URL") or "").strip().rstrip("/")
RENAPER_USUARIO = env("RENAPER_USUARIO") or ""
RENAPER_CLAVE = env("RENAPER_CLAVE") or ""
RENAPER_TIMEOUT = int(env("RENAPER_TIMEOUT") or "8")

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=60),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "CHECK_REVOKE_TOKEN": True,
    # Réplicas con relojes desfasados daban 401 por `iat` futuro: PyJWT
    # (>= 2.10) valida iat con este margen, que también extiende `exp` hasta
    # 30 s. La revocación por sesión y por contraseña no depende de él (#172).
    "LEEWAY": 30,
    "TOKEN_OBTAIN_SERIALIZER": "apps.accounts.jwt.TokenObtainPairInstitucionalSerializer",
    "TOKEN_REFRESH_SERIALIZER": "apps.accounts.jwt.TokenRefreshInstitucionalSerializer",
    "USER_AUTHENTICATION_RULE": "apps.simulacion.autenticacion.regla_de_autenticacion",
}


# --- CORS ------------------------------------------------------------------
CORS_ALLOWED_ORIGINS = [
    o.strip()
    for o in env("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if o.strip()
]
# El frontend identifica la simulación de perfiles con un encabezado propio.
CORS_ALLOW_HEADERS = (*default_headers, "x-plexo-simulacion")


# --- Internacionalización --------------------------------------------------
LANGUAGE_CODE = "es-ar"
TIME_ZONE = "America/Argentina/Buenos_Aires"
USE_I18N = True
USE_TZ = True


# --- Estáticos -------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# --- Media (archivos subidos) ----------------------------------------------
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
SALUD_FACTURAS_ADJUNTOS = env_bool("SALUD_FACTURAS_ADJUNTOS", False)
_facturas_dir = Path(env("SALUD_FACTURAS_ADJUNTOS_DIR", BASE_DIR / "privado" / "facturas"))
SALUD_FACTURAS_ADJUNTOS_DIR = (_facturas_dir if _facturas_dir.is_absolute() else BASE_DIR / _facturas_dir).resolve()
if SALUD_FACTURAS_ADJUNTOS_DIR == MEDIA_ROOT.resolve() or MEDIA_ROOT.resolve() in SALUD_FACTURAS_ADJUNTOS_DIR.parents:
    raise ValueError("SALUD_FACTURAS_ADJUNTOS_DIR debe estar fuera de MEDIA_ROOT.")

_prescripciones_dir = Path(env("SALUD_PRESCRIPCIONES_ADJUNTOS_DIR", BASE_DIR / "privado" / "prescripciones"))
SALUD_PRESCRIPCIONES_ADJUNTOS_DIR = (_prescripciones_dir if _prescripciones_dir.is_absolute() else BASE_DIR / _prescripciones_dir).resolve()
if SALUD_PRESCRIPCIONES_ADJUNTOS_DIR.is_relative_to(MEDIA_ROOT.resolve()):
    raise ValueError("SALUD_PRESCRIPCIONES_ADJUNTOS_DIR debe estar fuera de MEDIA_ROOT.")

# Ticketera (#354): adjuntos de tickets, configurables sin deploy de código.
TICKETERA_ADJUNTO_MAX_BYTES = int(env("TICKETERA_ADJUNTO_MAX_BYTES", 10 * 1024 * 1024))
TICKETERA_ADJUNTO_TIPOS = tuple(
    ext.strip().lower().lstrip(".") for ext in env("TICKETERA_ADJUNTO_TIPOS", "pdf,jpg,jpeg,png,webp").split(",")
    if ext.strip()
)
TICKETERA_ADJUNTOS_POR_ENVIO = int(env("TICKETERA_ADJUNTOS_POR_ENVIO", 5))

# Disco local, o un bucket S3 privado si están BUCKET, ACCESS_KEY_ID,
# SECRET_ACCESS_KEY y ENDPOINT (#171, ver config/almacenamiento.py).
from config import almacenamiento as _almacenamiento  # noqa: E402

_archivos, ALMACENAMIENTO_EN_BUCKET = _almacenamiento.storages(os.environ, SALUD_FACTURAS_ADJUNTOS_DIR,
    carpeta_prescripciones=SALUD_PRESCRIPCIONES_ADJUNTOS_DIR)
STORAGES = {
    **_archivos,
    # WhiteNoise: sirve los estáticos (incluido el admin) con gunicorn sin nginx.
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
# Tope de subida en memoria / tamaño máximo razonable: 10 MB.
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
# Imágenes médicas (#516). docker-compose.yml las trae encendidas; sin PACS la
# función no aparece. Un PACS sirve a UNA institución: compartirlo mostraría
# estudios de otra. Sin indicarla, es la primera que se creó.
IMAGENES_INSTITUCION_ID = int(env("IMAGENES_INSTITUCION_ID") or 0)
# Raíz DICOMweb, sólo alcanzable desde el backend y la pasarela del visor.
IMAGENES_PACS_URL = (env("IMAGENES_PACS_URL") or "").rstrip("/")
IMAGENES_PACS_USUARIO = env("IMAGENES_PACS_USUARIO") or ""
IMAGENES_PACS_CLAVE = env("IMAGENES_PACS_CLAVE") or ""
IMAGENES_PACS_TIMEOUT = float(env("IMAGENES_PACS_TIMEOUT") or 4)
# Dirección pública de la pasarela del visor (no la del PACS).
IMAGENES_VISOR_URL = (env("IMAGENES_VISOR_URL") or "").rstrip("/")
IMAGENES_SESION_MINUTOS = int(env("IMAGENES_SESION_MINUTOS") or 30)
# Tope de un mensaje HL7 v2 (#517). Tiene que ser menor que el de arriba.
HL7_MENSAJE_MAX_BYTES = min(int(env("HL7_MENSAJE_MAX_BYTES") or 2 * 1024 * 1024), DATA_UPLOAD_MAX_MEMORY_SIZE)

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Silenciar un aviso de `check --deploy` es una decisión registrada del dueño
# (#188), no un arreglo: ids separados por coma, p. ej. `plexo.W001`.
SILENCED_SYSTEM_CHECKS = [c.strip() for c in env("DJANGO_CHECKS_SILENCIADOS", "").split(",") if c.strip()]

# --- Producción incompleta no arranca (#172, AUD-026) ---------------------- #
#
# Al final del módulo para que los errores específicos de arriba (clave de
# desarrollo, RENAPER simulado) se informen primero. Con ENTORNO=produccion no
# se arranca con DEBUG prendido —que además es el valor por defecto si falta la
# variable—, sobre SQLite ni sembrando datos ficticios en cada arranque.
if ENTORNO == "produccion":
    _incompleta = []
    if DEBUG:
        _incompleta.append("DJANGO_DEBUG=false (prendido muestra trazas y configuración)")
    if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
        _incompleta.append("DATABASE_URL de PostgreSQL (sin ella cae a SQLite local)")
    for _semilla, _habilitada in (("SEED_DEMO", SEED_DEMO), ("SEED_DEMO_OSTEL", SEED_DEMO_OSTEL),
                                  ("SEED_GUARDIA", env_bool("SEED_GUARDIA"))):
        if _habilitada:
            _incompleta.append(f"{_semilla}=0 (los datos ficticios no se habilitan en producción)")
    if _incompleta:
        raise RuntimeError("ENTORNO=produccion con configuración incompleta. Falta: " + "; ".join(_incompleta))
