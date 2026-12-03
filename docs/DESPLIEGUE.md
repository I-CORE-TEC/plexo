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
| `frontend` | nginx que sirve la app y proxea `/api/`, `/admin/` y `/static/` | Todo se cae, y se nota |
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
- [ ] **Portal del paciente.** `EMAIL_HOST` y sus credenciales, `DEFAULT_FROM_EMAIL`
      y `PORTAL_URL_BASE` con el dominio real; sin correo nadie puede confirmar su
      cuenta ni recuperar la contraseña. `RENAPER_MODO` en `real` (con `simulado`
      y `ENTORNO=produccion` el backend no arranca), con `RENAPER_URL` (https),
      `RENAPER_USUARIO` y `RENAPER_CLAVE`; sin ellas, validar identidad responde
      «no disponible».
      El correo es un SMTP genérico provisorio: el proveedor se elige en el #123.
- [ ] **Nombre del sistema.** `NOMBRE_SISTEMA` en el backend y `VITE_NOMBRE_SISTEMA`
      como variable de *build* del frontend (por defecto, PLEXO). Ver
      [`NOMBRE-DEL-SISTEMA.md`](NOMBRE-DEL-SISTEMA.md).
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

### Comprobación

```bash
python manage.py check --deploy
```

Tiene que salir limpio. Hay un test que lo corre, así que si algo se afloja se nota
en CI.

### Lo que falta resolver antes de un despliegue real

Esto no está construido y hay que decidirlo con el cliente:

- **Dónde se hospeda.** Es el bloqueo declarado del proyecto.
- **A quién alerta el `monitor`** y por qué canal (hoy sólo log), y el chequeo
  externo de `/api/health/` que vigila al propio monitor.
- **Política de alertas, guardias técnicas y escalamiento.**
- **Indicadores de disponibilidad** exigidos por contrato o jurisdicción.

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

## Referencias

- [`.env.example`](../.env.example) — todas las variables, con cuáles son obligatorias.
- [`docs/funcionalidades/operacion-monitoreo/`](funcionalidades/operacion-monitoreo/README.md) — qué contesta cada endpoint de salud y por qué.
- [`docs/ESTADO-DEL-PROYECTO.md`](ESTADO-DEL-PROYECTO.md) — qué está validado y qué no.
- [`docs/entornos/`](entornos/README.md) — para levantarlo en tu máquina.
