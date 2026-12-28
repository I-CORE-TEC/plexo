# Ticketera: ticket asignado al área, sin referente nominal — issue #380

Objetivo: el ticket queda en el área sin responsable; cualquier integrante lo toma; roles genéricos por área con un rol coordinador; alerta al coordinador si nadie lo toma en N días.
Rama: `juanikitro/issue-380-ticket-area-sin-referente` desde `origin/qa` (`0c26a2b`). Entrega: un PR contra `qa` (`single-pr`); el merge lo decide el usuario.
Pruebas: backend `python manage.py test apps.ticketera` en contenedor descartable (script de la sesión `run.sh`, Postgres 16); frontend `node --test` + `npm run build` + `npm run auditar` (Node nativo).

## Specs

### Issue #380 (texto literal)

- S1. “El ticket queda asignado al área, sin responsable nominal hasta que alguien lo toma.” Criterio: “Un ticket derivado a un área aparece en la bandeja de todos sus integrantes.”
- S2. “Acción "Tomar": quien lo toma queda como responsable; el resto del área lo ve como tomado.” Criterio: “Al tomarlo, queda registrado quién y cuándo; el resto del área lo ve tomado y no puede volver a tomarlo.”
- S3. “Roles genéricos por área (NN1, NN2…) configurables como datos, no en código.” Criterio: “Cambiar los integrantes de un rol no altera el historial de los tickets anteriores.”
- S4. “Cada área tiene un coordinador (rol, no persona fija).”
- S5. “Las delegaciones del interior se pueden dar de alta como áreas.” Criterio: “Una delegación del interior se crea como área sin deploy.”
- S6. “Alerta al coordinador si un ticket no se toma en N días (parámetro; valor inicial propuesto: 5).” Criterio: “Con el parámetro en 5 días, un ticket sin tomar al día 5 genera la alerta al coordinador (en QA se puede probar con el parámetro en 0 o 1).”
- Fuera de alcance (literal): “Definición final de áreas y coordinadores de OSTEL (pendiente del cliente).” “Avisos por WhatsApp.”

### Diseño (decisiones del coordinador; el issue es «tentativo», todas reversibles)

- S7 (modelo). `Ticket` suma `tomado_por` (FK usuario, null, PROTECT), `tomado_en` (null), `en_area_desde` (fecha de llegada al área actual; alta o última derivación) y `alerta_sin_tomar_en` (null; cuándo se avisó por la llegada actual). Migración aditiva con relleno de los tickets existentes desde el historial (`en_area_desde` = última derivación o `creado`; `tomado_por/en` = último evento Recibido→En análisis posterior a esa llegada). Reversa: no-op del relleno.
- S8 (tomar). `motor.tomar` registra `tomado_por` y `tomado_en` además del evento de cambio de estado existente (actor = quien toma). Un ticket ya tomado no se vuelve a tomar (mensaje claro: «Este ticket ya lo tomó <nombre>.»). `motor.derivar` deja el ticket sin tomar en el área nueva (`tomado_por/en` y `alerta_sin_tomar_en` en null, `en_area_desde` = ahora). El historial de quién tomó vive en los eventos y no se borra.
- S9 (roles). Nuevo modelo `RolArea(area, nombre ≤60, coordinador bool)`, único por (area, nombre); a lo sumo un rol coordinador por área. `IntegranteArea.rol` FK nullable (SET_NULL). Los roles no dan permisos: son etiquetas de datos. Ningún ticket ni evento referencia roles: cambiar integrantes de un rol no toca el historial.
- S10 (API áreas). `TicketeraAreaConfigSerializer` suma `roles: [{id, nombre, coordinador}]` e `integrantes[].rol_area: <nombre>|null` (`integrantes[].rol` sigue siendo el rol de membresía). Escritura (`POST/PATCH /ticketera/areas/`): `roles: [{nombre, coordinador}]` reemplaza el conjunto del área (si viene); `integrantes[].rol_area` referencia un rol por nombre (del payload o existente). Errores claros: nombre vacío/duplicado, más de un coordinador, rol inexistente.
- S11 (parámetro). Nuevo modelo `ConfiguracionTicketera(DeOrganizacion)` con `dias_alerta_sin_tomar` (default 5, rango 0..365), uno por organización, creado perezosamente. API admin: `GET /ticketera/parametros/?financiador=ID` → `{"dias_alerta_sin_tomar": 5}`; `POST` mismo path (reemplaza el registro), body `{"dias_alerta_sin_tomar": n}` → mismo formato. Solo `configura` (admin); miembro no admin 403; sin membresía 403.
- S12 (alerta). Comando `alertar_tickets_sin_tomar` (registrado en `apps/auditoria/periodicas.TAREAS`): para cada ticket de financiador en Recibido, sin tomar, sin alerta para su llegada actual y con `en_area_desde <= ahora - N días`, crea una `apps.casos.Notificacion` por destinatario y marca `alerta_sin_tomar_en`. Destinatarios: integrantes del área con el rol coordinador (usuarios activos con membresía activa); si no hay, los admin activos del financiador. Título «Ticket T-00012 sin tomar»; detalle «Lleva N días en <área> sin que nadie lo tome.» Idempotente: una sola alerta por llegada al área; una nueva derivación habilita una nueva alerta.
- S13 (lectura). Item y detalle del ticket suman `tomado_por: {id, nombre}|null`, `tomado_en`, `en_area_desde`. El listado admite `?tomado=si|no`.
- S14 (frontend). Configuración: en el diálogo del área, sección «Roles» (alta/baja de roles, marcar uno como coordinador) y selector de rol por integrante; tarjeta «Parámetros» con «Días para avisar al coordinador si nadie toma un ticket» (0..365). Bandeja/lista: «Sin tomar» o «Tomado por X»; filtro Tomado (todos / sin tomar / tomados). Detalle: «Tomado por X el <fecha>» o «Sin tomar · en el área desde <fecha>». Delegación del interior: sin campo nuevo; el texto de ayuda de «Nueva área» aclara que una delegación se da de alta como área.
- S15 (docs y controles). Documentar en `docs/funcionalidades/` (ticketera) y `docs/NOTIFICACIONES.md`; agregar la tarea al runbook de workers (`docs/entornos/workers-railway.md`) como paso operativo pendiente (no se toca Railway). Controles del repo: `simulacion/contexto.py` (clasificar `tomado_por`), `admin_alcance.py` si se registran modelos en el admin, matriz de permisos para el viewset nuevo, `makemigrations --check`, `spectacular --fail-on-warn`, tests de frontend en `calidad.yml`.

- S16 (sin infraestructura nueva). “Hace falta agregar alertar_tickets_sin_tomar? no se puede hacer sin infraestructura nueva?” → la alerta corre dentro de `correr_tiempos` (el worker ya lo corre cada 120 s); `--seco` no avisa; el resumen suma «N ticket(s) sin tomar avisado(s)». S12 y S15 dejan de pedir un paso en Railway.
- S17 (configuración genérica). “Si bien a OSTEL todavia le falta definir sus areas y coordinadores. Quiero que dejes la configuracion generica hecha y modificable” → cada área nace con los roles Coordinación (coordinador), NN1 y NN2 (catálogo inicial y `crear_area`); la migración `0004_roles_genericos` los agrega a las áreas existentes sin roles; siguen editables.
- S18 (alineación). “Alinea la UI aca (Que los inputs queden en el mismo lugar, que los checkboxes queden alineados al input y que quitar quede al final de cada card)”.
- S19 (filtros). “Mejora el layout de los filtros en la mesa de entrada, que no se pongan en dos filas si no que se abra un plegable y desplegable con los filtros (como en el padron de afiliados)”.
- S20 (detalle). “Que las acciones en el detalle del tickekt queden en al parte superior y mejora su organizacion”.

## Tasks

| ID | Specs | Ruta | Estado | Evidencia |
|---|---|---|---|---|
| T1 backend | S1-S13, S15 (backend) | delegado (writer sonnet; paralelo con T2) | hecho | commit 1; `apps.ticketera` 266→267 OK |
| T2 frontend | S14, S15 (frontend) | delegado (writer sonnet; paralelo con T1) | hecho | commit 2; node --test 30/30, build, auditar |
| T3 docs + PR | S15 | inline | hecho | commit 3; PR contra qa |
| T4 campana financiador | S12 | delegado (writer sonnet) + inline | hecho | commits 1-2; recorrido visual |
| T5 alerta en el reloj + roles genéricos | S16, S17 | inline (unidad chica, ~100 líneas) | hecho | RED 14 fallas → GREEN `apps.ticketera` 274 OK; módulos de `correr_tiempos` 250 OK |
| T6 UI: grilla de áreas, filtros plegables, acciones arriba | S18-S20 | inline (unidad chica) | hecho | e2e ticketera 14/14, financiadores-ui 222 OK; recorrido en Orca desktop + 390 px |

Ruta: Writer trigger (a) — dos unidades independientes con superficies disjuntas (backend/ frontend), contrato fijado en S10-S13; además, delegación por capas del usuario.

## Log

- L1 (2026-12-16, usuario): “Analiza el issue [380](https://github.com/I-CORE-TEC/plexo/issues/380). Haz un plan para su implementacion y orquesta su desarrollo. Documenta todo lo necesario en el issue. Al terminar crea un PR y analizalo, dejalo listo para mergear /goal”
- L2: baseline `apps.ticketera` 235 tests OK en contenedor descartable sobre `0c26a2b`.
- L3: el writer de frontend detectó que `integrantes[].rol` ya es el rol de membresía; S10 pasa a `rol_area` (avisado a ambos writers).
- L4: choque de worktree con la sesión del #381 (mismo directorio `octopus`); HEAD devuelto a su rama y el trabajo del #380 se mueve a `octopus-380`.
- L5: revisión del coordinador: la migración dependía de `financiadores.0033` (sin commitear, del #381) → corregida a `0032`; el router global con `PUT` en listas se reemplazó por `POST /ticketera/parametros/` (`create`) para no tocar las rutas de otros recursos.
- L6: recorrido visual: la campana solo se mostraba en contexto hospital (`hospital && <Campana />`), así que el coordinador de un financiador nunca veía el aviso. Se agregó `Notificacion.enlace` (migración aditiva `casos.0016`), la campana en el portal del financiador y `/notificaciones` en el armazón de cuenta. La alerta lleva a `/financiadores/tickets/<id>`.
- L7: suite completa: los 92 errores eran `Missing staticfiles manifest` (CI corre `collectstatic`; reproducido y resuelto con collectstatic). La falla real (`ticketera/parametros` sin declarar en la barrida de permisos) se corrigió.
- L8: verificador independiente: S1-S6 y S8-S15 PASS, S7 PARTIAL (relleno sin test), sin bloqueadores. Seguimiento aplicado: test de datos de la migración, revalidación de `en_area_desde` bajo candado en `registrar_alerta_sin_tomar` y `enlace` de solo lectura en la API de notificaciones. Suite completa previa: 4026 OK.
- L9 (2026-12-17, usuario): “1. Hace falta agregar alertar_tickets_sin_tomar? no se puede hacer sin infraestructura nueva? 2. Revisa, planifica y desarrolla todo lo faltante 3. Si bien a OSTEL todavia le falta definir sus areas y coordinadores. Quiero que dejes la configuracion generica hecha y modificable 4. Alinea la UI aca (Que los inputs queden en el mismo lugar, que los checkboxes queden alineados al input y que quitar quede al final de cada card) 5. Mejora el layout de los filtros en la mesa de entrada, que no se pongan en dos filas si no que se abra un plegable y desplegable con los filtros (como en el padron de afiliados) 6. Que las acciones en el detalle del tickekt queden en al parte superior y mejora su organizacion”
- L10: el worker `plexo-qa-tiempos` lista sus tareas a mano (`correr_periodicas correr_tiempos ...`), así que la tarea nueva nunca corría. Se llama `alertar_sin_tomar` desde `correr_tiempos`, igual que `vencer_autorizaciones`: sin cambio en Railway. Áreas existentes reciben roles genéricos solo si no tenían ninguno (insert puro, rolling-safe). Bandeja: barra con búsqueda, Estado y Tomado + botón «Filtros» (contador, `aria-expanded`) con Área, Prioridad y fechas; arranca abierto si hay alguno aplicado. Detalle: barra de herramientas en la cabecera; el error de un comentario se muestra solo en su formulario.
