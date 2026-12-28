# Issue #386 — Auditoría: validaciones a la fecha de solicitud

Objective: P2 validation panel in the authorization file, evaluated at the request date (R3–R8, R23). Branch `juanikitro/issue-386-auditoria-validaciones` (base `qa`). Delivery: single PR. Runner: Django `manage.py test` (Docker, own test DB), `node --test` + vite build for frontend.

## Specs

- S1 «Panel de validaciones (P2): afiliación vigente a la fecha de solicitud usando el fin de cobertura por motivo de baja de #321; Futuro Afiliado «en trámite» con cobertura completa; el plan cubre la prestación; tope del período (usadas y disponibles, de `ReglaCobertura.cupo` y `periodo`); coseguro (porcentaje); requiere autorización o no; capitación con rechazo conformado; documentación presente y vigencia de la indicación; CUD y su vencimiento.»
- S2 «Las validaciones advierten, no bloquean: seguir con una advertencia exige motivo y queda en el historial. Excepción: capitada sin rechazo conformado sólo avanza por Gerencia (R7).»
- S3 «Si la prestación no requiere autorización, informarlo al cargar el pedido.»
- Acceptance (verbatim):
  - A1 «Afiliado dado de baja por despido: una solicitud con fecha dentro de los 3 meses posteriores al fin del mes de la baja aparece con afiliación vigente; una posterior, no.»
  - A2 «Afiliado dado de baja por cambio de obra social (motivo 38): vigente sólo hasta fin del mes de la baja.»
  - A3 «Un Futuro Afiliado aparece con cobertura y la marca «En trámite».»
  - A4 «Con 8 de 10 unidades usadas en el año, el panel muestra el tope con advertencia.»
  - A5 «Una prestación capitada sin rechazo conformado no se puede derivar al área profesional; sí a Gerencia.»
  - A6 «La indicación médica emitida hace 31 días aparece vencida.»

Design decisions / assumptions (reversible, documented in PR):
- D-a Request date = `PedidoAutorizacion.fecha_solicitud` when the request has a pedido (ticket origin), else `localdate(solicitud.creado)`.
- D-b Futuro Afiliado = affiliate whose administrative state is «en trámite» (`estado_tramite != "completo"` and no `baja_efectiva`), the same rule as `padron.estado_administrativo`. R5: covered from the start of the trámite, so `futura`/`sin_cobertura` are treated as covered with the mark «En trámite»; `finalizada` and `financiador_inactivo` still fail.
- D-c Rechazo conformado = new pedido attachment type `rechazo_conformado` (administrative, not clinical). Only ticket-origin requests carry attachments; other origins with a capitated prestación go through Gerencia.
- D-d Indicación emission date = new nullable `PedidoAutorizacion.fecha_indicacion`, captured in the ticket form. Validity uses `auditoria_parametros.vence_indicacion` and is evaluated today.
- D-e Capitation: any active capitated contract valid at the request date that includes the prestación (`contratos_capitados_vigentes(..., zona=None)`); affiliates have no zone yet.
- D-f Tope warning when `usadas + solicitadas > cupo` or `usadas >= 80 % of cupo`; usage via `cobertura.cantidades_periodo` (same source as consulta de derechos).
- D-g Warning motive is free text (≤255), stored in the event `peticion` and shown in the history.

## Tasks

- T1 [S1, S2, S3-backend] backend: validation service, detail field, derivar/resolver guard + warning motive, intake coverage at request date, migration (fecha_indicacion + adjunto type), opciones-ticket flag, tests, docs. Route: delegated writer (parallel unit, disjoint surface). Status: done — RED (KeyError validaciones/motivo_advertencia/sin_autorizacion), GREEN 24/24; parent fix: baja without computed end after the request date counts as covered (R3). Commit 29ef3dd.
- T2 [S1, S2, S3-frontend] frontend: P2 panel in DetalleAutorizacion, derivar form motive / Gerencia-only, ticket form emission date + «no requiere autorización» info. Route: delegated writer (parallel unit). Status: done — node:test 73/73, build OK, auditar OK; parent fix: rechazo conformado attachment in ticket form and «Completar y reenviar» (RED observed). Commit 8cf5fe5.
- T3 issue note, browser journey, screenshots, PR. Route: inline. Status: atlas F4 updated + built (c054413), issue note posted, browser journey done; PR pending.

## Log

- L1 (2026-12-21, user): «/issue-solver [#386](https://github.com/i-core-tec/plexo/issues/386)»
- L2: Map done (explorer). #383/#384/#385 merged in qa. Gaps resolved by D-a…D-g. Card moved Backlog → In progress.
- L3: Shared-worktree incident: #387 session wrote into this tree; coordinated, it moved to its own worktree and takes migration 0038.
- L4: Writer blocker: existing test approving after a same-day baja now needs a motive (S2). Decision: test updated with motive; plus R3 fix for bajas registered after the request date.
- L5: Browser journey (Orca tab, synthetic OSTEL demo, local :18386/:5386): panel shows tope 8/10 warning and indicación 31 días vencida (A4, A6); capitated without rechazo → only Gerencia offered (A5); with rechazo attached, derive to Médica requires motive and history shows «Advertencias aceptadas» (S2); ticket form shows «no requiere autorización» and blocks submit (S3); request created with fecha_indicacion stored. Mobile 390px readable. Screenshots in docs/funcionalidades/financiadores-cobertura/capturas/issue-386/.
- L6: Checks: 121 authorization tests OK; frontend 73 node tests, build, auditar OK; makemigrations --check clean; atlas review OK. ESLint not configured in repo.
