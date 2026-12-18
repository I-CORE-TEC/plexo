# #384 Solicitud de autorización desde el ticket (Mesa de Entradas) y sin prestador definido
Objective: I-CORE-TEC/plexo#384 (epic #382). Branch `juanikitro/issue-384-auditoria-solicitud-mesa-entradas` (base `qa` @ 3c5369b). Delivery: `single-pr` against `qa`, rebased on `qa` before opening; renumber the migration if a sibling (#383/#385) merges first.
Runners: Django `manage.py test` in a disposable container (`/tmp/plexo384/run.sh`, SQLite); frontend `node --test`, `npm run build`, Playwright where available.

## Specs
- S1 "Nuevo origen `ticket`: la solicitud se crea desde un ticket de la Ticketera y queda vinculada. Origen `manual` se mantiene para urgencias a posteriori e internaciones informadas por el prestador."
- S2 "`institucion` y `convenio` opcionales hasta que se elige el prestador (#387). Ajustar el constraint `fin_autorizacion_origen_coherente` y `fin_autorizacion_manual_abierta` sin romper el origen `institucion`."
- S3 "Tipo de pedido: práctica ambulatoria, internación, medicamento de alto costo, prótesis u órtesis, odontología, reintegro (dictamen pedido por M4)."
- S4 "Varias prestaciones del nomenclador por solicitud, cada una con cantidad. Definir si es un detalle de la solicitud o una solicitud por prestación agrupada por ticket (decisión técnica, documentarla)."
- S5 "Datos: fecha de solicitud, médico solicitante y matrícula, diagnóstico CIE-10 opcional, prestador propuesto por el afiliado (opcional), alerta urgente o amparo (oficio y fecha límite obligatorios en amparo)."
- S6 "Adjuntos: indicación médica y documentación como adjuntos protegidos (reutilizar `PrescripcionAutorizacion` o generalizarlo a varios adjuntos con tipo)."
- S7 "El estado de la solicitud y las observaciones para el afiliado se ven en el ticket."
- Acceptance:
  - A1 "Desde un ticket se crea una solicitud sin prestador y aparece en la bandeja de Auditoría Administrativa."
  - A2 "Un amparo sin oficio o sin fecha límite no se puede guardar."
  - A3 "Al observarse, el ticket muestra qué falta; al completarlo, la solicitud vuelve al área."
  - A4 "Las solicitudes de origen institución siguen funcionando como hoy."
- Context constraint (L1): keep changes additive to `SolicitudAutorizacion`; document the exposed models/APIs in the issue for #386–#391.
- Assumption: until #383 adds `etapa`, "bandeja de Auditoría Administrativa" is the existing financiador inbox (`estado=pendiente`).

## Tasks
- T1 [S1–S7, A1–A4] Backend: `PedidoAutorizacion` + `AdjuntoPedidoAutorizacion`, nullable `institucion`/`convenio`, `origen="ticket"`, constraints, service `solicitar_desde_ticket`, attachments, reenviar/anular for ticket origin, API (`desde-ticket`, `ticket`, `opciones-ticket`, `adjuntos`), tests. Route: inline (high-risk item 1 migration/constraints, item 3 API contract) — status: pending.
- T2 [S7, A1, A3] Frontend: ticket detail panel (create, status, observation, attach + resend) and financiador inbox/detail support for origin `ticket` without provider. Route: delegated writer (sonnet) against the T1 contract — status: pending.
- T3 [all] Docs (`docs/funcionalidades/financiadores-cobertura/contrato-clinico-autorizaciones.md`), atlas check, issue comment with exposed models/APIs for #386–#391, PR. Route: inline — status: pending.

## Log
- L1 (2026-12-18) User request: "/issue-solver I-CORE-TEC/plexo#384 — Context: part of epic I-CORE-TEC/plexo#382 (M3 Auditoria Medica y Autorizaciones). Sibling sessions run in parallel right now on #383, #384 and #385 in separate worktrees, plus #367 (ticketera for institutions). All touch the existing authorization circuit (SolicitudAutorizacion): keep changes additive, rebase on qa before opening the PR, and if a Django migration number collides with an already-merged sibling, renumber yours. Later tickets (#386-#391) depend on these, so document in the issue the models/APIs you expose for them."
- L2 Decision S4: one `SolicitudAutorizacion` per prestación, grouped by a `PedidoAutorizacion` header linked to the ticket. Why: quantity approval, partial use (`UsoAutorizacion`), Compras and coverage rules all assume one `comun` per solicitud; per-prestación rows also let #383 route each item to its own area (odontología vs médica). The header holds the shared data (ticket, tipo, fecha, médico, matrícula, CIE-10, prestador propuesto, alerta/amparo) and the attachments.
- L3 Decision S6: new `AdjuntoPedidoAutorizacion` (typed: indicacion_medica, documentacion, oficio_amparo) stored in the same private `prescripciones` storage; `PrescripcionAutorizacion` (one per institutional solicitud) stays untouched. Clinical types download only with Auditoría Médica designation (same rule as prescriptions); `oficio_amparo` is administrative.
- L4 Avoid ticketera model/migration changes (#367/#358 edit those files in parallel): the link lives on the financiadores side (`PedidoAutorizacion.ticket`).
- L5 Baseline: `apps.financiadores.test_autorizaciones_manuales` 12 OK.
