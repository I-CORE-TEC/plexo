# Desplegar y operar PLEXO

> Qué necesita una instalación real, cómo se actualiza y **qué hacer cuando se
> pierde la base**. Escrito el 22/09/2026 contra el compose y los comandos del
> repositorio.

Esto **no** describe un despliegue existente: todavía no hay ninguno, y falta
decidir dónde se hospeda. Describe qué hay que tener resuelto antes de exponer el
sistema a un hospital, y es la lista contra la que conviene evaluar cualquier
proveedor.

Para levantar el sistema en tu máquina no es este el documento:
[`docs/entornos/`](entornos/README.md).

Para el catálogo geográfico en Railway (QA) y en otra infraestructura, ver la
[tarea programada de geografía](entornos/geografia-railway.md): comprueba a diario,
actualiza cuando corresponde y termina; no usa el worker permanente de Compose.

---

## 1. Qué se despliega

Siete servicios. Tres son la aplicación y **cuatro son procesos de fondo cuya muerte
no se nota desde afuera**:

| Servicio | Qué hace | Si se detiene |
|---|---|---|
| `db` | PostgreSQL 16 | Todo se cae, y se nota |
| `backend` | Django + gunicorn | Todo se cae, y se nota |
| `frontend` | nginx que sirve la app y proxea `/api/`, `/admin/` y `/static/` (`/fhir/` da 404 hasta decidir D10) | Todo se cae, y se nota |
| `tiempos` | Reactiva las esperas vencidas y avisa demoras, cada 2 min | **El sistema responde normalmente**, pero un paciente que entró a «observación 6 horas» no vuelve nunca y los avisos de demora no salen |
| `repartos` | Procesa la distribución de gastos entre atenciones | Las solicitudes se acumulan en base y se recuperan al volver. No se pierde nada, pero los informes quedan desactualizados sin decirlo |
| `costos` | Recupera hechos de atención pendientes de costear | Igual: se acumulan |
| `respaldos` | Respaldo diario **con restauración verificada** | Deja de haber respaldos nuevos, en silencio |
| `monitor` | Evalúa lo mismo que `/api/estado/`, consulta `/api/health/` y avisa (ver «Monitor de alertas») | Nadie avisa si otro proceso se cae: por eso hay que vigilarlo desde afuera (`/api/health/`) |

**Esa es la razón de `/api/estado/`**: devuelve el latido y los fallos de cada
tarea periódica y un 503 si alguna se quedó callada o falló repetidamente. Es el endpoint que hay que monitorear. `/api/health/` es
otra cosa: responde si la instancia puede atender y si llega a la base, va sin
autenticación y por eso no cuenta nada del sistema.

### Tareas periódicas: aislamiento, fallos y umbrales (#30)

`tiempos`, `costos` y `respaldos` corren `python manage.py correr_periodicas
TAREA... --intervalo S`. Cada tarea es **su propio proceso hijo**, con su
cadencia y su tiempo máximo: una pasada colgada de `correr_tiempos` ya no
posterga `recordar_turnos` ni `alertar_saturacion` (antes iban en serie en un
`while true` con `|| true`, y un cuelgue frenaba todo sin señal). Nunca hay dos
pasadas de la misma tarea a la vez dentro de un runner.

| Tarea | Servicio | Cadencia | Corte | Atrasada si no termina bien en | Fallos seguidos para alertar |
|---|---|---|---|---|---|
| `correr_tiempos` | `tiempos` | `INTERVALO_TIEMPOS` (120 s) | 10 min | 15 min | 2 |
| `revisar_boxes` | `tiempos` | `INTERVALO_TIEMPOS` | 5 min | 15 min | 2 |
| `recordar_turnos` | `tiempos` | `INTERVALO_TIEMPOS` | 10 min | 60 min | 2 |
| `alertar_saturacion` | `tiempos` | `INTERVALO_TIEMPOS` | 10 min | 60 min | 2 |
| `procesar_costos` | `costos` | `INTERVALO_COSTOS` (120 s) | 15 min | 15 min | 2 |
| `respaldar` | `respaldos` | `INTERVALO_RESPALDO` (24 h) | 4 h | 36 h | 1 |
| `repartos_eventos` (listener `escuchar_repartos`) | `repartos` | continuo: late cada ~2 s | no aplica (no es una pasada) | 10 min | no aplica |

El listener de `repartos` no pasa por `correr_periodicas`: su latido
`repartos_eventos` se vigila igual que los demás, con 10 minutos de margen (su
healthcheck de Docker pide uno de los últimos 2 min; el margen absorbe un
reinicio sin dejar callado a un listener caído). La cola de repartos atrasada se
informa aparte como `cola_repartos` (AUD-018).

- **Éxito**: el comando deja su latido al terminar (como antes) y pone en cero
  sus fallos seguidos.
- **Fallo**: salida distinta de cero, corte por tiempo o un proceso que no pudo
  arrancar quedan en `FalloPeriodico` con hora, detalle y contador. En
  `/api/estado/` cada tarea informa `fallos_consecutivos` y
  `ultimo_fallo_hace_segundos`; al llegar al umbral pasa a `"falló"`, entra en
  `atrasados` y el endpoint da **503**. Un único fallo de una tarea de 2 min no
  alerta (lo absorbe la pasada siguiente); un respaldo fallido sí, en el acto.
- **Concurrencia**: `recordar_turnos` y `alertar_saturacion` toman un candado
  consultivo de PostgreSQL; si otra pasada (otro runner o una corrida a mano)
  lo tiene, salen sin avisar ni latir. `correr_tiempos` y `revisar_boxes` ya
  toman cada fila con `skip_locked`.
- **Prueba a mano**: `python manage.py correr_periodicas correr_tiempos
  --intervalo 60 --una-vez` corre una pasada con las mismas reglas y sale con
  error si falló.
- **Railway (QA)**: hoy no despliega `tiempos`, `costos` ni `respaldos`
  (`.railway/` solo declara la API, la web y el cron de geografía). Si se
  agregan, el comando de arranque es el mismo `correr_periodicas`.

### Monitor de alertas (`monitor`, #30)

`python manage.py vigilar_estado` (servicio `monitor` del compose, misma imagen
que `backend`, `restart: unless-stopped`) corre cada `INTERVALO_MONITOR` (60 s)
y evalúa **la misma condición que `/api/estado/`** (`latidos.estado()`; si la
base o la evaluación fallan, eso ya es alerta) más un `GET` a
`MONITOR_HEALTH_URL` (por defecto `http://backend:8000/api/health/`, 10 s; todo
distinto de 200 o un timeout es alerta). No cambia la autenticación de
`/api/estado/`: lee la condición desde adentro, sin usuario de servicio.

| Evento | Qué hace |
|---|---|
| Pasa de bien a mal (o aparece un problema nuevo) | Un aviso con los servicios afectados |
| Sigue mal | Repite cada `ALERTA_ESTADO_REPETIR_MIN` (60 min) |
| Vuelve todo a la normalidad | Un aviso de «recuperado» |

Canales, todos opcionales, por variable de entorno:

- `ALERTA_ESTADO_CORREOS`: direcciones separadas por coma; usa los `EMAIL_*` y
  `DEFAULT_FROM_EMAIL` del sistema.
- `ALERTA_ESTADO_WEBHOOK`: URL http(s) que recibe un `POST` JSON
  `{"estado": "alerta|alerta (sigue sin resolverse)|recuperado", "atrasados": [...], "detalle": "...", "momento": "ISO-8601"}`
  (10 s de timeout).
- Siempre: una línea `ERROR` por alerta en el log del contenedor
  (`docker compose logs monitor`). Un canal que falla se anota en el log y no
  tumba al monitor ni al otro canal.

`python manage.py vigilar_estado --una-vez` hace una sola pasada y sale con
código 1 si hay algo mal (sirve para probar a mano o desde un cron externo).

**Límite conocido**: el monitor no se vigila a sí mismo (su latido
`vigilar_estado` no integra los esperados, para que no se alerte a sí mismo).
Si el contenedor muere, nadie avisa; eso lo cubre un chequeo externo de
disponibilidad sobre `/api/health/` (decisión del dueño, abajo).

**Pendiente de decisión del dueño**: quién recibe las alertas y por qué canal
(correos, webhook, ambos), cada cuánto repetir, y quién opera el chequeo externo
de `/api/health/`. Por defecto no hay canales configurados: sólo log.

**Ver una alerta en local** (de punta a punta, con Mailpit como buzón):

```bash
# 1. Buzón de prueba (SMTP en 1025, web en http://localhost:8025)
docker run -d --name mailpit -p 1025:1025 -p 8025:8025 axllent/mailpit

# 2. Levantar con el monitor apuntando al buzón (en .env o exportando)
export EMAIL_HOST=host.docker.internal EMAIL_PORT=1025 EMAIL_USE_TLS=false
export ALERTA_ESTADO_CORREOS=ops@example.org INTERVALO_MONITOR=10
docker compose -f docker-compose.yml up -d backend monitor

# 3. Forzar un fallo de una tarea (dos seguidos ponen `correr_tiempos` en «falló»)
docker compose -f docker-compose.yml exec backend python manage.py shell -c   "from apps.auditoria.latidos import registrar_fallo as r; r('correr_tiempos','prueba'); r('correr_tiempos','prueba')"
# `/api/estado/` (con sesión) da 503 con estado «falló»; en ≤ 10 s llega el correo
# «ALERTA» a http://localhost:8025 y `docker compose logs monitor` muestra la línea ERROR.

# 4. Recuperar: una pasada buena corta la racha
docker compose -f docker-compose.yml exec backend python manage.py correr_periodicas correr_tiempos --intervalo 60 --una-vez
# En ≤ 10 s llega el correo «RECUPERADO».
```

> **Sólo `backend` aplica migraciones.** Los demás arrancan con
> `EJECUTAR_MIGRACIONES=0` y esperan a que esté sano. Cuatro contenedores de la
> misma imagen corriendo `migrate` a la vez toman locks de DDL en distinto orden y
> la migración puede quedar a mitad de camino, con `django_migrations` diciendo que
> terminó.

## 2. Antes de exponerlo

Lista de verificación. Cada punto tiene una forma concreta de fallar.

### Variables de entorno

Los adjuntos de registros de facturas del financiador están apagados por defecto
(`SALUD_FACTURAS_ADJUNTOS=false`). Para habilitarlos, configurá
`SALUD_FACTURAS_ADJUNTOS=true` y, sin bucket, `SALUD_FACTURAS_ADJUNTOS_DIR` en un
**volumen persistente privado**, accesible al backend y fuera de `MEDIA_ROOT`. No
montes ese directorio en nginx ni lo sirvas por `/media/`: la descarga requiere
autenticación y se audita en Django. El arranque rechaza una ruta dentro de
`MEDIA_ROOT`. Respaldá ese volumen junto con la base; sin persistencia, un
redespliegue pierde los archivos aunque conserve sus metadatos. Con un bucket
configurado, las facturas van al bucket bajo `facturas/`: ver
[Archivos en un bucket S3](#archivos-en-un-bucket-s3).

Están todas documentadas en [`.env.example`](../.env.example). Las que no pueden
quedar en su valor de ejemplo:

- [ ] **`DATABASE_URL`**. Sin ella el sistema **cae a SQLite en silencio**: arranca,
      responde y parece andar hasta que alguien busca los datos.
- [ ] **`DJANGO_SECRET_KEY`** nueva. Con la de ejemplo, cualquiera que lea el
      repositorio puede firmar sesiones.
- [ ] **`DJANGO_DEBUG=false`**. Con `true`, Django muestra trazas completas ante un
      error y sirve `/media` directo (salvo `/media/uploads/`, que bloquea
      siempre). En producción nginx no sirve `/media/`: ver
      [Los adjuntos van aparte](#los-adjuntos-van-aparte).
- [ ] **`DJANGO_ALLOWED_HOSTS`** con el dominio real, o Django rechaza todo con 400.
- [ ] **`CORS_ALLOWED_ORIGINS`** con el origen real del navegador.
- [ ] **`ENTORNO=produccion`.** Si falta, la aplicación asume `desarrollo`, y ahí
      `seed_entorno_demo` puede **vaciar la base entera**. El `docker-compose.yml`
      la fija; en un despliegue sin compose (Railway y similares) hay que
      definirla a mano en el servicio.
- [ ] **`SEED_DEMO=0` y `SEED_GUARDIA=0`.** Sembrar datos ficticios sobre una
      instalación real es difícil de deshacer.
- [ ] **`SALUD_INTEGRACIONES_PERMITIDAS`** sólo con los hosts efectivamente
      autorizados. Viene vacía a propósito: la función está apagada hasta que
      infraestructura habilite cada host.
- [ ] **Envíos POST de integraciones (#172 AUD-006).** Los POST salen después del
      commit del caso con un `Idempotency-Key` y los reintenta un worker: dejar
      corriendo `python manage.py procesar_integraciones` como proceso aparte
      (`--una-pasada` para un cron, `--max-trabajos N`, por defecto 100). Para
      conciliar: `--estado` (conteos JSON por estado, sin payloads) y `--reintentar <id>`
      (devuelve una entrega `fallido` a `pendiente` con la misma clave). Variables
      (por defecto): `SALUD_INTEGRACIONES_ENTREGA_INMEDIATA` (`true`),
      `SALUD_INTEGRACIONES_ENTREGA_MAX_INTENTOS` (8),
      `SALUD_INTEGRACIONES_ENTREGA_LEASE_SEGUNDOS` (120),
      `SALUD_INTEGRACIONES_ENTREGA_BACKOFF_INICIAL_SEGUNDOS` (30),
      `SALUD_INTEGRACIONES_ENTREGA_BACKOFF_MAXIMO_SEGUNDOS` (3600),
      `SALUD_INTEGRACIONES_ENTREGA_ESPERA_SEGUNDOS` (5),
      `SALUD_INTEGRACIONES_ENTREGA_VIGENCIA_SEGUNDOS` (86400). El destino debe
      deduplicar por `Idempotency-Key`.
      El servicio `integraciones` de `docker-compose.yml` ya lo corre (latido `integraciones`,
      visible en el healthcheck). Una entrega es visible para el operador en el Admin
      («Entregas de integración», sólo lectura, sin URL ni cuerpo; un staff que no es superusuario ve sólo las de las instituciones que administra) y en la línea de tiempo del caso.
- [ ] **Egreso (AUD-005).** Todo pedido saliente (nodo de integración, padrón
      FHIR, RENAPER, catálogo geográfico) pasa por `apps.http_seguro`: sólo
      `https` en producción, sólo los puertos de `SALUD_EGRESO_PUERTOS`
      (por defecto `80,443`; `*` habilita cualquiera), una sola resolución DNS y
      conexión a esa IP, sin proxies del entorno y sin redirects. Si el host
      resuelve a loopback, red privada, link-local (169.254.169.254), CGNAT,
      multicast o reservadas, el pedido se corta antes de abrir un socket. Un
      destino interno legítimo se habilita en `SALUD_EGRESO_REDES_PERMITIDAS`
      (CIDR separados por coma, p. ej. `10.20.0.0/16`); un valor mal escrito
      bloquea todo el egreso hasta corregirlo.
- [ ] **Portal del paciente.** `EMAIL_HOST` y sus credenciales, `DEFAULT_FROM_EMAIL`
      y `PORTAL_URL_BASE` con el dominio real; sin correo nadie puede confirmar su
      cuenta ni recuperar la contraseña. `RENAPER_MODO` en `real` (con `simulado`
      y `ENTORNO=produccion` el backend no arranca), con `RENAPER_URL` (https),
      `RENAPER_USUARIO` y `RENAPER_CLAVE`; sin ellas, validar identidad responde
      «no disponible».
      El proveedor elegido (#123) es Postmark en un subdominio dedicado: ver
      [Correo con Postmark](#correo-con-postmark-subdominio-dedicado). Hasta que el
      dueño cree la cuenta y el DNS, se usa SMTP genérico.
- [ ] **Ticketera (adjuntos).** Opcionales: sin ellas rigen los valores por defecto.
      `TICKETERA_ADJUNTO_MAX_BYTES` (10485760, es decir 10 MB por archivo),
      `TICKETERA_ADJUNTO_TIPOS` (`pdf,jpg,jpeg,png,webp`; sólo se aceptan extensiones
      que el sistema valida por contenido: esas más `txt`) y
      `TICKETERA_ADJUNTOS_POR_ENVIO` (5 archivos por envío). Los archivos van al
      almacenamiento privado (el mismo de los demás adjuntos) bajo
      `uploads/ticketera/<financiador>/` y se descargan sólo por la API; el respaldo
      de la base no los incluye (ver
      [Los adjuntos van aparte](#los-adjuntos-van-aparte)). Un valor no numérico en
      las dos variables numéricas hace fallar el arranque. Ver
      [`funcionalidades/ticketera/README.md`](funcionalidades/ticketera/README.md).
- [ ] **Imágenes médicas (opcional, #516).** Sin `IMAGENES_INSTITUCION_ID`,
      `IMAGENES_PACS_URL` e `IMAGENES_VISOR_URL` la función no aparece. Las demás
      variables, el compose aparte y lo que hay que aprobar antes están en
      [`funcionalidades/imagenes-medicas/README.md`](funcionalidades/imagenes-medicas/README.md).
      El volumen `imagenes` **no entra en el respaldo de la base**.
- [ ] **Recepción de laboratorio por HL7 v2 (opcional, #517).** No necesita variables:
      sin un prestador activo en el Admin, todo envío recibe 401. La procesa el
      servicio `integraciones`, así que tiene que estar corriendo.
      `HL7_MENSAJE_MAX_BYTES` (2 MB) limita cada mensaje. Ver
      [`funcionalidades/laboratorio/README.md`](funcionalidades/laboratorio/README.md).
- [ ] **Catálogo LOINC (#515).** `python manage.py importar_loinc` una vez por
      instalación; se puede repetir.
- [ ] **Nombre del sistema.** `NOMBRE_SISTEMA` en el backend y `VITE_NOMBRE_SISTEMA`
      como variable de *build* del frontend (por defecto, PLEXO). Ver
      [`NOMBRE-DEL-SISTEMA.md`](NOMBRE-DEL-SISTEMA.md).
- [ ] **Cliente (tema).** `VITE_CLIENTE` como variable de *build* del frontend
      (vacía = Plexo; `ostel` = tema OSTEL). Un valor desconocido hace fallar el
      build. Ver [`TEMAS-POR-CLIENTE.md`](TEMAS-POR-CLIENTE.md).
- [ ] **`SALUD_PROXIES_DE_CONFIANZA`** con la cantidad de proxies propios delante
      del backend, contándolos todos: 1 si el nginx del compose recibe directo,
      2 si además hay un proxy TLS delante. Con menos, el cliente puede inventar
      su IP y saltear los límites de intentos del portal; con más, todos los
      pacientes comparten la IP del proxy y el mismo cupo.

### TLS

- [ ] Certificado válido y renovación automática.
- [ ] `DJANGO_SSL_REDIRECT` en su valor por defecto (`true`).
- [ ] `DJANGO_HSTS_SECONDS` en su valor por defecto (un año, con subdominios y
      preload). **Es difícil de revertir**: conviene confirmar el dominio definitivo
      antes de que el primer navegador lo reciba.
- [ ] El proxy delante debe mandar `X-Forwarded-Proto`; Django lo lee para saber que
      la conexión original era HTTPS.

Con `DEBUG=false` las cookies de sesión van marcadas `Secure`: **sin TLS, el admin
de Django no funciona**. La aplicación no lo necesita porque usa JWT.

### Base de datos

- [ ] PostgreSQL **16**. Otra versión no es intercambiable, ver §5.
- [ ] `DATABASE_SSL=true` salvo que la base esté en la misma red privada.
- [ ] Respaldos con destino **fuera del host de la base**. El volumen `respaldos`
      del compose vive al lado: sirve para verificar, no como copia de resguardo.

- [ ] El presupuesto de conexiones de abajo entra en `max_connections` de la base.

### Conexiones y límites de tiempo

Cada proceso Django conserva **una** conexión abierta entre pedidos
(`CONN_MAX_AGE`) y la descarta sola si murió (`CONN_HEALTH_CHECKS`). Los workers
de gunicorn son *sync*: un pedido por vez, una conexión cada uno. Por eso la
cantidad de conexiones la fija la cantidad de procesos, **no la de usuarios**.

| Variable | Dónde | Por defecto | Qué hace |
|---|---|---|---|
| `GUNICORN_WORKERS` | `backend` | 3 | Workers web por réplica = conexiones web por réplica |
| `GUNICORN_TIMEOUT` | `backend` | 30 s | gunicorn mata al worker que pasa ese tiempo en un pedido |
| `DB_CONN_MAX_AGE` | todos | 600 s | Vida de la conexión persistente; 0 abre y cierra una por pedido |
| `DB_STATEMENT_TIMEOUT_MS` | todos | apagado | PostgreSQL corta una sentencia más larga |
| `DB_LOCK_TIMEOUT_MS` | todos | apagado | PostgreSQL corta la espera de un lock |
| `DB_IDLE_IN_TRANSACTION_TIMEOUT_MS` | todos | apagado | PostgreSQL cierra una sesión con una transacción abierta y quieta |
| `WEB_DB_STATEMENT_TIMEOUT_MS` | `backend` | = `GUNICORN_TIMEOUT` | Lo mismo, sólo para los workers web |
| `WEB_DB_IDLE_IN_TRANSACTION_TIMEOUT_MS` | `backend` | = `GUNICORN_TIMEOUT` | Lo mismo, sólo para los workers web |

Los límites de tiempo van en milisegundos y 0 los apaga. Los define
[`backend/config/conexiones.py`](../backend/config/conexiones.py) y los ajusta
para la web [`backend/gunicorn.conf.py`](../backend/gunicorn.conf.py).

**Por qué la web sí tiene límite y lo demás no.** Un worker que pasa
`GUNICORN_TIMEOUT` muere y el usuario ya perdió la respuesta, pero su consulta
sigue corriendo en la base, con sus locks, hasta terminar. Con el límite igual al
timeout, la base corta en el mismo momento. No es un valor nuevo: es el que el
sistema ya tenía. Los procesos de fondo y `migrate` quedan sin límite a propósito:

- `respaldar` deja su conexión **quieta dentro de una transacción** mientras
  `pg_dump` vuelca con ese snapshot. Un `DB_IDLE_IN_TRANSACTION_TIMEOUT_MS` en el
  servicio `respaldos` menor que lo que tarda el volcado **rompe el respaldo**.
- Una migración de datos puede tardar más que cualquier pedido web. Ojo: un
  `DB_*` puesto en el servicio `backend` también alcanza al `migrate` que el
  entrypoint corre al arrancar. Para cambiar sólo la web, usar `WEB_DB_*`.

`DB_LOCK_TIMEOUT_MS` no tiene valor por defecto en ningún lado: cortar una espera
de lock aborta la acción del usuario, y cuánto se tolera depende del objetivo de
servicio, que todavía no está definido.

**Qué cambia al actualizar (Railway, QA y compose).** Sin tocar variables, el
comportamiento de procesos es el de antes: 3 workers, timeout de 30 s, conexión
persistente de 600 s. Lo nuevo es que los workers web de gunicorn arrancan con
`statement_timeout` e `idle_in_transaction_session_timeout` de 30 s (el timeout
del worker), y que una conexión persistente muerta se descarta sola. Un servicio
Railway con *start command* propio que invoque `gunicorn` con `--workers` o
`--timeout` sigue mandando sobre `gunicorn.conf.py`. Para volver al
comportamiento anterior en la web: `WEB_DB_STATEMENT_TIMEOUT_MS=0` y
`WEB_DB_IDLE_IN_TRANSACTION_TIMEOUT_MS=0`. Pruebas:
`python manage.py test config.test_conexiones`.

#### Presupuesto

Lo que tiene que entrar en `max_connections` de PostgreSQL (100 por defecto):

```
conexiones = réplicas_backend × GUNICORN_WORKERS
           + réplicas_repartos × 2      # ORM + la sesión LISTEN, que no se comparte
           + tiempos + costos + geografia   # 1 cada uno: un comando por vez
           + 3                          # respaldos: Django + pg_dump + psql de la verificación
           + réplicas que arrancan a la vez × 1   # migrate del entrypoint, transitorio
           + reserva de administración  # psql, shell, monitoreo: al menos 3
           ≤ max_connections − superuser_reserved_connections (3 por defecto)
```

**QA en Railway:** el comando de arranque de `.railway/app.ts` ya no pasa
`--workers` (decisión del dueño, #172 AUD-020): la cantidad de workers la fija
`GUNICORN_WORKERS` a través de `backend/gunicorn.conf.py`, igual que en compose.
Sin la variable siguen siendo 3, así que el comportamiento no cambia hasta que
alguien la defina. Rige desde el próximo despliegue de `qa`.

Con el `docker-compose.yml` actual (una réplica de cada cosa, 3 workers): 3 + 2 +
3 + 3 + 1 + 3 = **15**. Sobra margen; el límite aparece al escalar réplicas o
workers, o con un Postgres administrado chico (algunos planes dan 20–25
conexiones). Contar los servicios de fondo del compose vigente: el #266
reorganiza los procesos periódicos y cambia ese sumando.

**Pooler (PgBouncer y similares):** sólo si el presupuesto no entra. En modo
*transaction* rompe `repartos`, que necesita su propia sesión para `LISTEN`; esa
conexión tiene que ir directa a la base.

Pendiente, y no se decide acá: el tamaño real (workers, réplicas, valores de los
límites, autovacuum) necesita volumen y objetivos de servicio acordados con el
responsable (#188). Medirlo es `pg_stat_activity` y `pg_locks` en el entorno
autorizado, no una prueba de carga contra datos reales.

### Comprobación

```bash
python manage.py check --deploy
```

Tiene que salir limpio. Hay un test que lo corre, así que si algo se afloja se nota
en CI.

Con `ENTORNO=produccion`, `check --deploy` suma tres avisos propios (#188,
`backend/apps/auditoria/checks.py`):

| Aviso | Cuándo aparece | Cómo se resuelve |
|---|---|---|
| `plexo.W001` | El respaldo continuo no está prendido (`RESPALDO_CONTINUO` distinto de `1`): `/api/estado/` no vigila `wal_archivado`, `respaldo_base` ni `respaldo_archivos`. | Levantar con `docker-compose.respaldo.yml` (runbook §1.3). |
| `plexo.W002` | `DJANGO_ALLOWED_HOSTS` sólo tiene hosts locales (`localhost`, `127.0.0.1`, `::1`, `backend`). | Poner el dominio real. |
| `plexo.W003` | `CORS_ALLOWED_ORIGINS` está vacío o sólo tiene orígenes locales. | Poner el origen real del navegador. |

Sólo corren con `--deploy`, nunca al arrancar: el entorno local
`docker-compose.vacio.yml` usa `ENTORNO=produccion` sobre http a propósito y
sigue arrancando. Por eso `check --deploy` tiene que correrse a mano en cada
instalación real.

Si el dueño elige otro mecanismo de respaldo fuera del dominio de falla (por
ejemplo, el PITR de un proveedor administrado), el aviso se silencia con
`DJANGO_CHECKS_SILENCIADOS=plexo.W001` (ids separados por coma). **Silenciar no
arregla nada.** Hacelo sólo con la decisión registrada en el #188: quién decidió,
qué mecanismo se usa y cómo se vigila.

### Lo que falta resolver antes de un despliegue real

Hoy no existe un entorno de producción. La demo de Railway (`ENTORNO=demo`)
tiene datos ficticios. Esta sección junta lo verificado en el código y lo que
espera una decisión del dueño. Seguimiento en el #188 y en el #172.

#### Estado verificado en el código (30/11/2026)

Se verificó leyendo `main`. No se verificó ninguna infraestructura en vivo.

- **Producción incompleta no arranca (AUD-026): hecho.** Con
  `ENTORNO=produccion`, el backend se niega a arrancar si `DJANGO_DEBUG` está
  prendido, si no hay PostgreSQL o si hay algún `SEED_*` prendido
  (`backend/config/settings.py:582`). También se niega con la clave de
  desarrollo (`settings.py:56`) y con RENAPER simulado (`settings.py:495`).
  Desde el tramo 4b (04/12/2026) los procesos de fondo del `docker-compose.yml`
  base (`tiempos`, `monitor`, `repartos`, `integraciones`, `costos`, `respaldos`,
  `geografia`) reciben `DJANGO_DEBUG=${DJANGO_DEBUG:-false}` como `backend`:
  antes no la recibían, Django asumía `DEBUG=true` y con `ENTORNO=produccion`
  todos se reiniciaban en bucle. En el override de desarrollo esos procesos
  usan `DJANGO_DEBUG=true` y `ENTORNO=desarrollo`, igual que `backend`.
- **Respaldo continuo (AUD-017): hecho, apagado.**
  - `docker-compose.respaldo.yml` agrega WAL-G y restic, cifrados en el cliente.
  - La base no arranca si la configuración está a medias
    (`docker/postgres/iniciar-db.sh:14-25`). Ese contrato tiene test desde este
    cambio: `apps/auditoria/test_iniciar_db_188.py`.
  - `/api/estado/` vigila `wal_archivado`, `respaldo_base` y
    `respaldo_archivos` sólo con `RESPALDO_CONTINUO=1`
    (`backend/apps/auditoria/latidos.py:91-108,232`).
  - Falta todo lo que depende del destino: bucket, claves y ensayo en una VM
    nueva.
- **TLS y ruta FHIR (AUD-024): hecho en `frontend/nginx.conf`; la decisión D10 sigue abierta.**
  - `X-Forwarded-Proto` ya no se pisa con `$scheme`: si nginx termina el TLS se
    reenvía `$scheme` (https); si está detrás de un balanceador que le habla http,
    se reenvía el header entrante cuando vale exactamente `https`. Django ve https
    y deja de redirigir sin fin. Verificado: sin header, o con `http`,
    `/api/estado/` responde 301; con `X-Forwarded-Proto: https` llega a la vista.
  - `/fhir/` y `/fhir` responden **404 explícito** desde nginx, no el `index.html`
    de la SPA. FHIR no se expone hasta que el dueño decida D10. Para exponerlo,
    reemplazar el bloque `location ~ ^/fhir(/|$)` por un `proxy_pass
    http://backend:8000` con los mismos `proxy_set_header` que `/api/`.
  - Riesgo: si nginx queda expuesto por http sin proxy TLS delante, un cliente
    puede mandar `X-Forwarded-Proto: https` y saltarse el redirect. El proxy debe
    estar siempre delante.
  - Prueba sin levantar el stack: `sh frontend/scripts/verificar-nginx.sh`
    (`nginx -t` en Docker más las reglas anteriores).
- **Retención (AUD-032): mecanismo hecho, plazos sin validar.**
  - `purgar_datos` funciona en seco por defecto y protege la historia clínica
    y los accesos (`backend/apps/auditoria/retencion.py:88-115`).
  - Ningún compose lo programa.
  - La retención de las copias (`WALG_CONSERVAR_BASES=3`, `RESTIC_CONSERVAR=14d`)
    es la sugerida por el diseño, sin validación legal.
- **Despliegue operable (AUD-036): no hecho.** Hay un solo stack Compose
  (`docker-compose.yml`). Sólo `repartos` y `geografia` tienen
  `restart: unless-stopped` (`docker-compose.yml:103,184`). No hay SLO ni
  guardia definidos. Las tareas periódicas y sus latidos los trabaja el #30.

#### Decisiones pendientes del dueño

Las recomendaciones son del agente y **no son decisiones humanas**. Ninguna
autoriza gastos, contrataciones ni despliegues.

| # | Decisión | Opciones | Recomendación del agente | Qué destraba |
|---|---|---|---|---|
| D1 | Hospedaje | VM + Docker Compose (diseño del agente) o Kubernetes (#127), y en qué proveedor y región | VM + Compose: es lo que ya está construido y ensayado, y lo puede operar un equipo de 1 a 4 personas. | Todo lo demás: TLS, respaldo, alertas, ensayo de restauración. |
| D2 | Residencia de los datos (Ley 25.326, art. 12) | Base, archivos y copias en el país, o afuera con el marco que corresponda | Ninguna: requiere un responsable jurídico competente. El agente no da asesoramiento legal. | D1, D3 y el bucket de adjuntos (#171: hoy está en Tigris, fuera de Argentina). |
| D3 | Destino de las copias (AUD-017) | Otro proveedor u otra región con el respaldo de este repo, o el PITR nativo del proveedor (no sale del dominio de falla) | Otro proveedor con `docker-compose.respaldo.yml`. El PITR nativo sólo como complemento; si se elige solo, registrar la decisión y silenciar `plexo.W001`. | Activar el respaldo continuo y hacer el ensayo de restauración. |
| D4 | Custodia de claves | Quién guarda `.env`, `WALG_LIBSODIUM_KEY`, `RESTIC_PASSWORD` y las credenciales de los buckets, dónde, y quién es la segunda custodia | Dos personas, gestor de secretos fuera de la VM y copia offline sellada. **Sin las claves, las copias no sirven.** | D3. |
| D5 | RPO/RTO | 15 min / 1 h (aceptado) o revisarlos | Confirmar 15 min / 1 h y medirlos en el ensayo, contando VM, build, DNS y TLS. | Criterio de aceptación del ensayo. |
| D6 | Retención (AUD-032) | Plazos de las copias y de `purgar_datos`, validados contra las obligaciones legales | Mantener los sugeridos (3 completas semanales, ≥14 días de PITR, `14d` de archivos) hasta la validación legal. Correr la retención con una credencial que no viva en la VM. | Programar `purgar_datos` y la poda de copias. |
| D7 | Canal de alertas y guardias | Herramienta que consulte `/api/estado/`, a quién avisa y cómo escala | Un monitor externo con un usuario de solo lectura, que avise ante cualquier `atrasado`, con una guardia nombrada. | Alerta de archivado atrasado y de disco; verificar las tareas del #30. |
| D8 | Indicadores de disponibilidad | Los que exija el contrato o la jurisdicción | Ninguna sin el contrato. | AUD-036. |
| D9 | Dominio, DNS y HSTS | Dominio definitivo, TTL, fecha para el HSTS de un año | Primer despliegue con `DJANGO_HSTS_SECONDS` bajo; subirlo cuando el dominio esté confirmado. | `plexo.W002`, `plexo.W003` y TLS. |
| D10 | Terminación TLS y FHIR (AUD-024) | TLS en el nginx propio o en un balanceador externo; FHIR expuesto o no | TLS en el nginx propio con `SALUD_PROXIES_DE_CONFIANZA=1` (diseño §6.4). FHIR sólo si hay una contraparte acordada (#188, §6). | El cambio de `frontend/nginx.conf` (hecho: reenvía `X-Forwarded-Proto` y `/fhir/` da 404 explícito; falta proxear `/fhir/` si el dueño decide exponerlo). |
| D11 | Detalles del respaldo continuo (runbook §8) | `gcompat` o WAL-G compilado; base que no arranca con configuración a medias o que arranca sin archivar; con el disco lleno, detener la base o descartar WAL | Lo implementado: `gcompat`, no arrancar y detener la base. | Activar D3 sin sorpresas. |
| D12 | Acceso operativo | SSH y restricción de `/admin/` por IP | Sólo SSH con clave y `/admin/` limitado a IPs de operación. | Exponer el sistema. |
- **Monitor (#30):** a quién alerta el servicio `monitor` y por qué canal (hoy sólo
  log), y el chequeo externo de `/api/health/` que vigila al propio monitor. Es D7.

## 3. Primer arranque

```bash
# 1. Preparar el entorno
cp .env.example .env     # y completar según §2

# 2. Levantar sin el override de desarrollo: gunicorn y nginx, no runserver
docker compose -f docker-compose.yml up -d

# 3. Esperar a que backend quede sano (aplica migraciones al arrancar)
docker compose -f docker-compose.yml ps

# 4. Crear el superusuario
docker compose -f docker-compose.yml exec backend python manage.py createsuperuser
```

### Preparar las cuentas de referencia

«Ver como» simula perfiles con cuentas técnicas, una por perfil y ámbito. La
primera vez que un superusuario elige un perfil, la aplicación prepara solo esa
cuenta automáticamente. Abrir el catálogo no escribe. Los perfiles estatales
tienen una membresía global, sin institución de anclaje.

El comando permite verificar o preparar cuentas por adelantado en **todos los
entornos, producción incluida**:

- No usa claves de demo ni imprime ni escribe contraseñas.
- Solo toca las cuentas de referencia y sus membresías.
- Si se corre de nuevo, no cambia nada o restablece lo que alguien haya modificado.

No reemplaza a `seed_roles` ni a `seed_guardia`, que son de demo y no corren en
producción.

```bash
# Primero, ver qué falta. No escribe nada.
docker compose -f docker-compose.yml exec backend python manage.py preparar_cuentas_referencia \
  --todas-las-instituciones --todos-los-financiadores --estatales --verificar

# Opcional: prepararlas antes del primer uso.
docker compose -f docker-compose.yml exec backend python manage.py preparar_cuentas_referencia \
  --todas-las-instituciones --todos-los-financiadores --estatales
```

Cada cuenta queda así:

- Contraseña inutilizable y correo en `referencia.plexo.invalid`. Ni el login ni el
  refresco de tokens la aceptan.
- Solo la membresía de su perfil. Las áreas y los grupos son los del personal real
  con ese rol, y el comando solo agrega, nunca quita.

Si se agregan ámbitos, áreas o grupos, el siguiente intento de simular ese perfil
lo prepara o actualiza. Una sesión ya abierta que pierde su alcance se invalida
y debe iniciarse de nuevo. Tanto el primer uso como el comando escriben cuentas
técnicas en la base del entorno; en producción, además, las acciones simuladas
modifican datos reales.

Desde ahí, la configuración inicial del hospital —institución, áreas, usuarios,
formularios, flujos, finanzas— se hace **por pantalla**, y hay un recorrido paso a
paso en
[`entornos/guia-configuracion-desde-cero.md`](entornos/guia-configuracion-desde-cero.md).

## 4. Actualizar una instalación

```bash
# 1. Respaldo AHORA, y verificado. No el de anoche.
docker compose -f docker-compose.yml exec backend python manage.py respaldar

# 2. Traer la versión nueva
git pull
docker compose -f docker-compose.yml build

# 3. Reiniciar. `backend` migra; los demás esperan a que esté sano.
docker compose -f docker-compose.yml up -d

# 4. Comprobar
curl -fsS https://TU-DOMINIO/api/health/          # {"status": "ok"}
# y con sesión de superusuario, GET /api/estado/  → los cuatro procesos al día
```

**Antes de migrar una base usada por personas hace falta respaldo y aprobación
explícita.** Una migración no se revierte sola.

## 5. Respaldos

El servicio `respaldos` corre una vez por día:

```
python manage.py respaldar --conservar 14
```

Lo que hace, y por qué importa cada parte:

- Vuelca la base a `/respaldos/salud-AAAAMMDD-HHMMSS.sql.gz`.
- **Falla si el archivo sale de menos de 1 KB.** Eso es lo que deja `pg_dump` cuando
  falla y nadie mira el código de salida: el respaldo inútil por excelencia.
- **Restaura el volcado en una base aparte y compara los conteos de tabla.** Un
  respaldo que nunca se restauró no es un respaldo. La falla clásica es que el cron
  corrió dos años, los archivos estaban ahí, y el día que hizo falta ninguno servía.
- Rota: conserva los últimos 14.
- **Sólo late si verificó.** Con `--sin-verificar` no registra latido, para que el
  monitor no diga «al día» sobre una carpeta que quizás no tenga un archivo
  restaurable.

### La trampa de la versión

El cliente de Postgres de la imagen está fijado a la mayor del servidor (`PG_MAJOR`).
Con `pg_dump` 17 contra un servidor 16 **el volcado sale bien** —tamaño razonable,
código de salida cero— y no se puede restaurar: incluye parámetros que el 16 no
conoce. Un archivo con nombre de respaldo, que es la peor forma de no tener respaldo.

El comando comprueba las versiones antes de volcar. Si cambiás la versión del
servidor, hay que reconstruir la imagen con el `PG_MAJOR` que corresponda.

### Dónde viven

En el volumen `respaldos`. **Eso no es una copia de resguardo**: está en el mismo
host. Un despliegue real tiene que copiarlos fuera —otro proveedor, otra región— y
eso todavía no está resuelto.

## 6. Recuperación: se perdió la base

Esto es lo que se hace cuando pasó de verdad.

> **Antes de tocar nada:** si la base todavía responde aunque sea parcialmente, sacá
> un volcado del estado actual. Restaurar encima destruye lo que quede, y a veces lo
> que quedó vale más que el respaldo de anoche.

```bash
DC="docker compose -f docker-compose.yml"

# 1. Parar todo lo que escribe. La aplicación Y los cuatro procesos de fondo:
#    si `repartos` o `costos` siguen vivos, escriben sobre la base a medio restaurar.
$DC stop backend frontend tiempos repartos costos respaldos

# 2. Elegir el respaldo. El más nuevo verificado.
$DC run --rm --entrypoint sh respaldos -c "ls -lh /respaldos"

# 3. Restaurar sobre una base VACÍA. Restaurar encima de una con datos deja
#    una mezcla de los dos estados, que es peor que cualquiera de los dos.
$DC exec db psql -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE IF EXISTS salud;"
$DC exec db psql -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE salud OWNER $POSTGRES_USER;"
$DC run --rm --entrypoint sh respaldos -c \
  "gunzip -c /respaldos/salud-AAAAMMDD-HHMMSS.sql.gz | psql '$DATABASE_URL'"

# 4. Aplicar migraciones pendientes: el respaldo puede ser de una versión anterior.
$DC up -d backend
$DC exec backend python manage.py migrate

# 5. Levantar el resto
$DC up -d

# 6. Comprobar
curl -fsS https://TU-DOMINIO/api/health/
# y con sesión, GET /api/estado/
```

### Qué se perdió

**Todo lo ocurrido entre el respaldo y la caída.** Con el respaldo diario, eso es de
hasta 24 horas de atención: casos, atenciones firmadas, movimientos de stock,
registros financieros.

Si eso es inaceptable para el cliente —y en un hospital suele serlo— hace falta
resolver replicación o *point-in-time recovery* del lado de la base, que **no está
implementado** y es una decisión de infraestructura, no de la aplicación.

### Los adjuntos van aparte

Las subidas clínicas viven en el volumen `media`, **no** en la base. El respaldo de
la base no las incluye. Un plan de recuperación completo tiene que cubrir los dos.

Ese volumen lo monta **sólo el backend**. nginx responde 404 a todo `/media/` y
no tiene el volumen montado: antes lo servía con `alias` directo desde el disco,
sin pasar por Django, y cualquiera que conociera o adivinara una ruta
`/media/uploads/<institución>/<uuid>.<ext>` bajaba el archivo clínico sin sesión
y sin dejar rastro en la auditoría. Hoy no hay media pública: todo lo que se
guarda en `MEDIA_ROOT` es clínico y sale por Django (`/api/archivos/descargar/…`,
la evidencia de consentimientos y las vistas del portal del paciente), que valida
permisos y audita. Si algún día hace falta media pública (logos, por ejemplo),
va en otra ruta y otro directorio, nunca reabriendo `/media/` en nginx. Un
proxy delante que no sea el nginx del repositorio tiene que aplicar la misma
regla.

### Archivos en un bucket S3

Un servicio sin disco persistente (Railway sin volumen) pierde los archivos en
cada redespliegue. Para eso el backend puede guardar los adjuntos clínicos y los
de facturas en un **bucket S3 compatible y privado** (#171). Se activa solo con
variables; sin ellas todo sigue en disco.

El [manifiesto de adjuntos](../infra/attachments.json) lista las variables
obligatorias y opcionales. Las obligatorias van juntas: con algunas sí y
otras no, el backend **no arranca**, para no caer a disco en silencio.

Cómo queda guardado:

- Los adjuntos clínicos (estudios, adjuntos de casos, evidencia de
  consentimientos) con la clave de siempre, `uploads/<institución>/<uuid>.<ext>`.
  Las facturas bajo `facturas/<uuid>.<ext>`.
- **La base guarda claves de objeto, nunca URLs del proveedor.** Por eso migrar es
  copiar objetos y cambiar variables.
- El bucket es privado: sin ACL pública ni URLs prefirmadas. **La descarga pasa
  siempre por Django**, que verifica el permiso, registra el acceso con el
  paciente y transmite el archivo (`FileResponse`), igual que con el disco. No
  hay redirecciones: el cliente las rechaza a propósito (AUD-002). Costo: cada
  descarga ocupa un worker de gunicorn mientras dura (los archivos tienen un
  máximo de 10 MB).

**Crear o replicar el bucket:** usa la [guía operativa de adjuntos S3](entornos/adjuntos-s3.md).
Incluye la configuración versionada de Railway QA, un ejemplo local compatible,
verificación sin cambios de datos y rotación de claves.

Los archivos que ya estaban en el disco del contenedor **no se copian solos** al
bucket: si hay que conservarlos, se suben con la misma clave (`uploads/…`) antes
de activar las variables. En la demo no hace falta, porque la recarga los
reemplaza.

**Recarga de la demo.** Con `ENTORNO=demo` y el bucket configurado,
`seed_entorno_demo` también borra los archivos de la app (`uploads/` y
`facturas/`) que había antes de la carga. Los lista antes de empezar y los borra
recién cuando la carga confirmó: si la carga falla, la base y los archivos
quedan como estaban. Lo que no esté bajo esos prefijos no se toca. Con
`ENTORNO=produccion` el comando se niega antes de tocar nada, y con disco local
no borra archivos.
Los pasos para resembrar la demo de Railway, completa o por partes, están en
[Resembrar la demo compartida](entornos/resembrar-demo-railway.md).

**Migrar a otro proveedor o a la infraestructura propia.** Copiar los objetos y
cambiar las variables, sin tocar la base. Por ejemplo con
[rclone](https://rclone.org/s3/), con dos remotos S3 configurados (`origen` y
`destino`):

```bash
# 1. Copia inicial con el sistema andando.
rclone sync origen:<bucket> destino:<bucket-nuevo> --checksum
# 2. Ventana corta: frenar las subidas (o el servicio), volver a sincronizar y
#    comparar.
rclone sync origen:<bucket> destino:<bucket-nuevo> --checksum
rclone check origen:<bucket> destino:<bucket-nuevo>
# 3. Cambiar BUCKET, ACCESS_KEY_ID, SECRET_ACCESS_KEY, ENDPOINT (y REGION) en el
#    servicio y redesplegar.
```

Para volver atrás alcanza con restaurar las variables anteriores mientras el
bucket viejo exista.

**Respaldo y datos reales.** Railway no respalda los buckets (uno borrado se
puede recuperar durante 52 h). Mientras sea demo, con datos ficticios, se acepta
sin respaldo (decisión P3 del #171). **Antes de subir datos reales de
pacientes:** el bucket necesita copia a otro destino o haber migrado a la
infraestructura propia, y como Railway Buckets guarda los datos fuera de
Argentina hay que validar la transferencia internacional (Ley 25.326, art. 12) o
migrar antes. Railway tampoco ofrece cifrado configurable, versionado ni
bloqueo de objetos: si producción exige inmutabilidad (por ejemplo, para la
evidencia de consentimientos), hace falta otro proveedor.

Referencia: [Railway Storage Buckets](https://docs.railway.com/storage-buckets).

## 7. Qué no se puede deshacer

Conviene tenerlo presente antes de una operación de emergencia:

- **Una migración inversa destructiva** para salir de un incidente. Las decisiones
  financieras ya emitidas y las reservas de cobertura activas exigen reconciliación
  antes de retirar cualquier estructura.
- **Desactivar una pantalla** no libera cupos ni borra deudas. La reversión operativa
  del circuito de cobertura es: detener nuevas confirmaciones e importaciones,
  mantener lectura y recuperación de lo ya comprometido, y resolver los pendientes.
- **Borrar una institución.** No se puede: la auditoría clínica y los flujos la
  protegen. La única baja es la de estado.
- **HSTS**, una vez que el navegador lo recibió.

## Correo con Postmark (subdominio dedicado)

Decisión del dueño (#123): «Postmark en un subdominio dedicado». Aclaró «Aún no
tenemos nada de esto»: **no hay cuenta de Postmark ni DNS configurado**, así que
#123, #23 y #24 esperan esos pasos del dueño. El código ya está listo y no
agrega dependencias: usa el SMTP de Postmark por el backend SMTP de Django.

**Variables** (en el entorno del despliegue, nunca en el repositorio):

| Variable | Qué hace |
|---|---|
| `EMAIL_PROVEEDOR=postmark` | Activa Postmark. Vacío: SMTP genérico por `EMAIL_*`, sin cambios. |
| `POSTMARK_SERVER_TOKEN` | Server API token del *Server* (no el token de cuenta). Es usuario y contraseña SMTP. |
| `POSTMARK_MESSAGE_STREAM` | Opcional. Flujo de mensajes; por defecto `outbound` (transaccional). |
| `DEFAULT_FROM_EMAIL` | Remitente del subdominio verificado, p. ej. `PLEXO <no-responder@correo.<dominio>>`. |

Con Postmark activo, el sistema fija `smtp.postmarkapp.com`, puerto 587 con
STARTTLS y el token como usuario y contraseña (se ignoran `EMAIL_HOST`,
`EMAIL_PORT`, `EMAIL_HOST_USER` y `EMAIL_HOST_PASSWORD`), y agrega la cabecera
`X-PM-Message-Stream` a cada correo. Si falta el token: con `ENTORNO=produccion`
el backend no arranca (mensaje en español); fuera de producción el correo sale por
la consola con un aviso. El token no se escribe en logs.

**Pasos del dueño**

1. Crear la cuenta en Postmark (<https://postmarkapp.com>).
2. Crear un *Server* y copiar su *Server API token* al entorno como
   `POSTMARK_SERVER_TOKEN`.
3. En *Sender Signatures* agregar el dominio dedicado, p. ej. `correo.<dominio>`
   (un subdominio aparte protege la reputación del dominio principal).
4. En el proveedor de DNS, cargar los registros que Postmark muestra en *DNS
   Settings*:
   - **DKIM**: un TXT en `<selector>._domainkey.correo.<dominio>`; el selector y el
     valor los da Postmark.
   - **Return-Path**: un CNAME `pm-bounces.correo.<dominio>` que apunta a
     `pm.mtasv.net`. Con él Postmark maneja SPF y los rebotes; no hace falta tocar
     el SPF del dominio principal (guías de terceros recomiendan además
     `include:spf.mtasv.net`; no es necesario con el Return-Path propio).
   - **DMARC**: un TXT en `_dmarc.<dominio>`, empezando en modo observación, p. ej.
     `v=DMARC1; p=none; rua=mailto:dmarc@<dominio>`. Endurecer la política después
     de revisar los reportes.
5. En Postmark, verificar el dominio (DKIM y Return-Path pasan a «Verified»; puede
   tardar hasta 48 h tras el DNS).
6. Pedir la aprobación de la cuenta (botón *Request approval*). Hasta entonces
   está en modo de prueba: sólo se manda a dominios verificados, con tope bajo de
   envíos.
7. Cargar `EMAIL_PROVEEDOR`, `POSTMARK_SERVER_TOKEN` y `DEFAULT_FROM_EMAIL` en el
   despliegue y reiniciar `backend` y `monitor`.
8. Probar con el flujo del portal (registrarse o «olvidé mi contraseña») hacia una
   casilla del dominio verificado y revisar la entrega en *Activity* de Postmark.

Fuentes: [SMTP de Postmark](https://postmarkapp.com/developer/user-guide/send-email-with-smtp)
(host, puertos, token como usuario/contraseña, cabecera de flujo; leído
directamente), [primeros pasos](https://postmarkapp.com/support/article/1002-getting-started-with-postmark)
y [verificar un dominio](https://postmarkapp.com/support/article/how-do-i-verify-a-domain)
(Return-Path, DKIM y aprobación; obtenidos por búsqueda, sin leer la página
completa: confirmar los valores exactos en el panel de Postmark).

## Referencias

- [`.env.example`](../.env.example) — todas las variables, con cuáles son obligatorias.
- [`docs/funcionalidades/operacion-monitoreo/`](funcionalidades/operacion-monitoreo/README.md) — qué contesta cada endpoint de salud y por qué.
- [`docs/ESTADO-DEL-PROYECTO.md`](ESTADO-DEL-PROYECTO.md) — qué está validado y qué no.
- [`docs/entornos/`](entornos/README.md) — para levantarlo en tu máquina.
