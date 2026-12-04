# Cómo correr las pruebas

> Leé esto **antes** de la primera corrida. Hay trampas del entorno que producen
> cientos de fallas que no son reales, y cada una cuesta una corrida perdida.

---

## La versión corta

```bash
DC="docker compose"

# Los procesos de fondo compiten por Postgres y tumban la corrida.
$DC stop tiempos costos repartos respaldos

$DC exec -T backend python manage.py test --noinput
```

Frontend:

```bash
cd frontend && npm run e2e
```

## Las tres trampas

### 1. Sin `DEBUG=true`, todo da 301

Con `DJANGO_DEBUG=false` se activa el redirect a HTTPS y **todas** las pruebas de API
reciben un 301 antes de llegar al código. Da cientos de fallas y ninguna es real.

El síntoma es inconfundible:

```
AttributeError: 'HttpResponsePermanentRedirect' object has no attribute 'data'
```

Se resuelve con `DJANGO_DEBUG=true` o `DJANGO_SSL_REDIRECT=false`. El override de
desarrollo ya trae `DEBUG=true`; los compose de `docs/entornos/` no, así que ahí hay
que pasar el override que corresponda.

### 2. Con los procesos de fondo vivos, Postgres se queda sin conexiones

`tiempos`, `costos`, `repartos` y `respaldos` mantienen conexiones abiertas. A mitad
de la suite Postgres se queda sin cupo y aparecen decenas de errores así:

```
ERROR: setUpClass (apps.finanzas.test_cobros.CobrosApiTests)
  ...
  File ".../django/db/backends/base/base.py", line 256, in connect
psycopg.OperationalError: connection failed
```

Son de infraestructura, no de código. **Pararlos antes de correr.**

El presupuesto de conexiones de producción (cuántas entran en `max_connections`) está
en [DESPLIEGUE.md](DESPLIEGUE.md#conexiones-y-límites-de-tiempo); sus pruebas son
`config.test_conexiones` (incluyen consultas reales contra `statement_timeout`).

### 3. Dos corridas a la vez se destruyen entre sí

Las dos usan la misma base `test_salud`. La que termina primero la borra, y la otra
empieza a fallar con:

```
FATAL: database "test_salud" does not exist
DETAIL: It seems to have just been dropped or renamed.
```

O, si la primera todavía está migrando, un `deadlock detected` durante la creación
de la base.

Pasa más de lo que parece: el contenedor es compartido, y basta con que otra persona
—o un agente— esté corriendo la suite.

**Antes de una corrida larga, comprobá que no haya otra:**

```bash
docker compose exec db psql -U salud -d postgres \
  -c "select pid, datname, state from pg_stat_activity where datname like 'test%';"
```

Si hay una y no es tuya, usá una base propia en vez de pelear por la misma. Creá un
módulo de settings efímero:

```python
# backend/settings_local_test.py  (no lo commitees)
from config.settings import *  # noqa: F401,F403

DATABASES["default"]["TEST"] = {"NAME": "test_salud_lo_que_sea"}  # noqa: F405
```

```bash
docker compose exec backend python manage.py test --settings=settings_local_test --noinput
```

Y limpiá al terminar:

```bash
docker compose exec db psql -U salud -d postgres -c "drop database if exists test_salud_lo_que_sea;"
```

## Correr una parte

```bash
# Una app
... manage.py test apps.finanzas

# Un módulo
... manage.py test apps.finanzas.test_editor_permisos

# Una prueba
... manage.py test apps.finanzas.test_editor_permisos.EditorPermisosApiTests.test_consulta_conserva_alcances_y_separa_otra_membresia_sin_filtrar_otra_institucion
```

Para diagnosticar, `-v 2` muestra el nombre de cada prueba a medida que corre.

## Suite de backend en GitHub Actions

La suite completa conserva el descubrimiento de Django y usa cuatro procesos en
el mismo runner estándar. Django crea la base de prueba en PostgreSQL 16 y la
clona para cada proceso. Los pasos de migraciones, estáticos, padrón (#184) y
geografía (#136) conservan sus comandos y su orden. No cambia la configuración
del backend desplegado.

Para reproducir la suite en Linux o Docker, con PostgreSQL aislado y las variables
de CI, ejecuta desde `backend/`:

```bash
pip install -r requirements-ci.txt
python manage.py collectstatic --noinput
python manage.py test --noinput --parallel 4 --verbosity 2 --timing
```

Revisa `Found`, `Ran`, los resultados individuales y los tiempos en el log de
Actions. Si un fallo no muestra un traceback útil o sospechas que depende del
orden, reproduce la prueba con `--parallel 1`. No uses una base compartida entre
dos corridas independientes.

## Qué hay

| Suite | Qué cubre |
|---|---|
| `apps.*` (backend) | ~1767 pruebas. Incluye concurrencia real con PostgreSQL: dos conexiones compitiendo por el último cupo de cobertura, dos aprobadores sobre el mismo gasto, dos workers sobre el mismo reparto |
| `frontend/e2e/*.spec.js` | 35 suites de Playwright, en dos temas |
| `npm run auditar` | Clases de Tailwind que no existen. Como el escaneo es textual, una clase mal escrita no rompe el build: simplemente no pinta |
| `manage.py spectacular --fail-on-warn` | El esquema OpenAPI se genera sin avisos |
| `manage.py check --deploy` | Endurecimiento para producción. Hay una prueba que lo corre |

Las pruebas de concurrencia **exigen PostgreSQL**; contra SQLite no valen y se
saltean. Por eso CI levanta un Postgres 16, la misma mayor que producción.

## Contención real (#6)

Carreras por la API pública, con PostgreSQL real: un `APIClient` por hilo, los
dos hilos entran juntos a la transacción con `Barrier` (sin `sleep`) y se
comprueba que queda **un único efecto**, que el segundo actor recibe un 4xx
manejable (nunca 500 ni estado parcial) y que el rastro tiene **una** entrada.
No son pruebas de carga ni cambian la estrategia de candados.

| Carrera | Prueba | Resultado esperado |
|---|---|---|
| Dos operadores, una cama | `casos.test_contencion_issue6.CamasContencionIssue6Tests.test_dos_operadores_por_una_cama_dejan_una_estadia_y_un_evento` | 200 + 400; una estadía abierta y un evento |
| Un caso, dos camas | `...CamasContencionIssue6Tests.test_dos_camas_para_el_mismo_caso_dejan_una_sola_internacion` | 200 + 400; una internación |
| Dos boxes, el mismo paciente | `...LlamadoBoxContencionIssue6Tests.test_dos_boxes_por_el_mismo_paciente_dejan_un_box_y_un_llamado` | 200 + 400; un box y un evento «Llamado» |
| Doble entrega de un pedido | `farmacia.test_contencion_issue6.EntregaDobleContencionIssue6Tests.test_doble_entrega_del_mismo_pedido_mueve_stock_una_sola_vez` | 200 + 400; una transferencia, stock 70/30 |
| Dos consumos, última unidad | `...UltimoStockContencionIssue6Tests.test_dos_consumos_sobre_la_ultima_unidad_dejan_stock_cero_y_un_movimiento` | 201 + 400; stock 0 y un movimiento |
| Dos pacientes, el mismo box | `...LlamadoBoxContencionIssue6Tests.test_dos_pacientes_en_el_mismo_box_dejan_uno_solo_adentro` | 200 + 400 («está ocupado»); un paciente adentro y un llamado |

**Defecto encontrado y corregido:** `motor.llamar` comprobaba «un consultorio,
un paciente» con una lectura sin candado; dos llamados de pacientes distintos
al mismo box devolvían 200 los dos. Ahora bloquea la fila del `Box` antes del
chequeo (orden de candados: fila del caso, después box).

## Dos specs que conviene borrar

`e2e/_tmp_caso7.spec.js` y `e2e/_tmp_turnos.spec.js` quedaron de una prueba manual,
apuntan a una interfaz que ya cambió y cada uno consume 120 s de timeout. No prueban
nada que las otras no cubran. Junto con los `_tmp_A*.png` del mismo directorio.

`e2e/finanzas-feedback.spec.js` conserva expectativas de una versión anterior de
Finanzas: **revisarlo antes de usarlo como evidencia**. Necesita
`FINANZAS_DEMO_PASSWORD` en el entorno y su configuración es
`playwright.finanzas.config.js`. No confundirlo con `playwright.finanzas-ui.config.js`,
cuya suite usa respuestas simuladas y no requiere credenciales ni escribe datos.

## En CI

Dos workflows corren en cada pull request (y sobre `main`, como se indica en cada uno):

- **`backend.yml`** — la suite de Django contra Postgres 16, y la consistencia de
  migraciones. Desactiva el redirect a HTTPS por la trampa de arriba. Sobre `main`
  no corre en cada push (decisión del dueño, #172 AUD-031: ~40 min de Actions por
  commit): corre todas las noches a las 03:00 de Buenos Aires (`schedule`, 06:00
  UTC, con checkout explícito de `main` porque GitHub dispara el cron desde la
  rama por defecto, `qa`) y a mano desde «Run workflow» (`workflow_dispatch`).
- **`calidad.yml`** — build del frontend, auditor de clases, comprobaciones de
  Django y generación del esquema OpenAPI. Va aparte porque tarda segundos y no
  necesita una base: juntarlo haría esperar lo rápido por lo lento.

Los recorridos de Playwright que necesitan el stack completo y datos sembrados
(unos 15 minutos) **no** corren ahí todavía, salvo el recorrido de Guardia (abajo).
Sí corren tres workflows de Playwright:

- **`e2e-ui.yml`** — los recorridos con la API interceptada: alcanza con Vite.
- **`e2e-portal.yml`** — la app del paciente (`playwright.portal-app.config.js`)
  contra el backend real, en SQLite, con un escenario mínimo: `seed_guardia` y
  `seed_portal_e2e`. Corre también si cambia el backend.
- **`e2e-guardia.yml`** — el recorrido clínico de Guardia, con navegador, Django y
  PostgreSQL 16 (ver «Guardia E2E en CI (#5)»).

### Guardia E2E en CI (#5)

**`e2e-guardia.yml`** protege el recorrido clínico de referencia con un paciente que
camina por la interfaz real (navegador, Django y PostgreSQL 16, nada interceptado):
admisión → triage (prioridad) → fila y box (llamada y vuelta a la cola) → conducta
(derivar a Cardiología) → estudio a Laboratorio → retorno del resultado →
internación con cama asignada. Corre en cada pull request, en `main` y `qa`, y a
mano; sin filtro de rutas, porque lo puede romper el backend, el frontend o un seed.

| Pieza | Qué hace |
|---|---|
| `frontend/playwright.guardia.config.js` | Config propia: levanta su Django y su Vite, un solo worker. Es independiente de `playwright.config.js` (la demo compartida). |
| `frontend/e2e/guardia/setup.js` | Siembra con `seed_guardia` (borra los casos y recrea flujos, boxes, camas y usuarios) y **falla con el motivo** si falta algo: base no descartable, usuario que no ingresa, flujo sin publicar, cola con gente. No hay `test.skip` en este recorrido. |
| `frontend/e2e/guardia-aceptacion.spec.js` | El recorrido: ocho pasos con nombre, cinco personas con sesión propia. Cada paso afirma el efecto (prioridad Urgente, «llamado a Consultorio 1», box ocupado, paciente de vuelta en la fila, caso esperando, resultado «Alterado», derivaciones, cama asignada). |

**Aislamiento.** La base tiene que ser descartable: sin `GUARDIA_E2E_BASE_DESCARTABLE=1`
el setup se niega a correr, porque `seed_guardia` borra los casos de la institución.
En CI es un servicio PostgreSQL vacío del job. Cada corrida deja la base en estado
conocido y crea su propio paciente (sufijo del reloj): no usa a nadie de la demo.

**Dos corridas consecutivas.** El workflow ejecuta la suite **dos veces seguidas contra
la misma base** (pasos «primera corrida» y «segunda corrida»). Si la segunda
dependiera de lo que dejó la primera, se vería ahí.

**Diagnóstico.** Todo error empieza con `[Guardia E2E · paso N · nombre]` y cada
expectativa lleva un mensaje que dice qué debía pasar («el triage Rojo debía dejar el
caso en prioridad Urgente»). Si falla, el workflow sube trazas y capturas
(`playwright-guardia-<sha>`, 7 días).

Para correrla en local, sobre una base **propia y vacía** (`DATABASE_URL`):

```bash
cd backend && python manage.py migrate --noinput
cd ../frontend && GUARDIA_E2E_BASE_DESCARTABLE=1 npm run e2e:guardia
```

**Límites.** Cubre la rama «derivar → estudio → internación»; las ramas de alta,
observación y las otras especialidades siguen sin E2E propio. El `test.skip` de
`fila.spec.js` («adelantar un lugar») no está en este recorrido y se conserva: es de
la suite de la demo compartida. La suite de backend sigue en `backend.yml`.

### Evidencia por SHA (#172, AUD-031)

Cada corrida de `backend.yml` (cada PR, la nocturna de `main` y las manuales)
deja, aunque algo falle, un resumen en la página de la corrida y el artefacto
`evidencia-backend-<sha>-<intento>` (90 días). Un commit de `main` queda cubierto
por la corrida de su PR y por la primera nocturna que lo incluye. Ahí queda:

- El SHA probado (en un PR, el merge con `main`) y el SHA de la rama.
- La versión de PostgreSQL y el resultado de cada compuerta: migraciones al día,
  `check --deploy`, esquema OpenAPI sin avisos, suite completa, padrón (#184) y
  geografía (#136). Las compuertas cortan en orden: si una falla, las siguientes
  figuran como `skipped`, no como aprobadas.
- `suite.log` con `Ran N tests` y el resultado; `openapi.yaml` con su sha256,
  para comparar el contrato entre dos commits; `evidencia.json` con todo junto.

`check --deploy` corre con una configuración de producción ficticia
(`ENTORNO=produccion`, `DEBUG=false`, TLS y HSTS prendidos, hosts no locales) y
falla con cualquier aviso. Silencia sólo `plexo.W001` (respaldo continuo, #188)
por `DJANGO_CHECKS_SILENCIADOS`: CI no tiene respaldo que vigilar. Un aviso nuevo
se silencia ahí sólo con motivo escrito en el workflow.

Lo que esta evidencia **no** cubre se lista en el mismo resumen: los recorridos
de Playwright con stack completo de la demo compartida (`playwright.config.js`) no
corren en CI, y `e2e-portal.yml` usa SQLite. El recorrido de Guardia tiene su
propio check (`e2e-guardia.yml`). Un verde de `backend.yml` no los acredita.

## El estado de hoy

**`main` está en rojo**: unas 50 fallas y 3 errores. No es aleatorio y no es del
entorno.

La causa es `c4eefbb` del 18/09, que amplió la herencia financiera del admin de
institución de dos acciones a las dieciocho —decisión aprobada—. Los fixtures usan
una membresía con rol `admin` como portador neutro para comprobar que un permiso
viene de la concesión y no del rol; al heredar todo, esas afirmaciones negativas
pasan solas y la prueba falla.

Está medido: revirtiendo esa línea en una corrida aislada, las mismas 724 pruebas
bajan a 4 fallas. **La regla de producción es la correcta; lo viejo son los
fixtures**, en unos 16 módulos.

El diagnóstico completo y el plan para atacarlo están en
[`docs/plans/2026-09-22-prompt-main-en-rojo.md`](plans/2026-09-22-prompt-main-en-rojo.md).
