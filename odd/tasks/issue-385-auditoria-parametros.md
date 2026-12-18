# Issue #385 — Auditoría: nomenclador, parámetros y contratos capitados

Objective: per-financiador configuration of the authorization circuit (P6) without code changes. Branch `juanikitro/issue-385-auditoria-nomenclador-parametros` (base `qa`). Delivery: single PR (`single-pr`), additive changes only. Runner: Django `manage.py test` in Docker (`plexo-385` project), Vitest/ESLint for frontend.

## Specs

- S1 (issue task 1): «Importar el Nomenclador Prestacional Nacional como catálogo (`PrestacionComun` o tabla propia vinculada), con vista previa, versión y equivalencias con los códigos existentes.» Acceptance: «Importar un nomenclador de ejemplo muestra vista previa y no duplica códigos ya cargados.»
- S2: «En la regla de cobertura por plan y prestación: «requiere autorización» (ya existe), «sin dictamen profesional» y área de dictamen.»
- S3: «Parámetros por financiador: vigencia de la indicación médica (30 días), vigencia de la autorización desde la solicitud (30 días), plazo a posteriori (1 día hábil), plazo de respuesta por área.» Acceptance: «Cambiar la vigencia de la autorización a 45 días cambia la vigencia de las nuevas autorizaciones sin tocar las emitidas.»
- S4: «Listas editables de motivos: observación, rechazo, derivación a Gerencia, anulación, elección de prestador.»
- S5: «Contratos capitados: prestador, zona, prestaciones incluidas, vigencia.» Acceptance: «Un contrato capitado vencido no se tiene en cuenta en las validaciones.»
- S6: «Zona o ubicación del prestador (institución) para la sugerencia de #387.»
- S7: «Pantalla P6 con permiso de administrador del financiador.»
- S8 (user context): keep changes additive; rebase on `qa` before the PR; renumber migrations on collision; document in the issue the models/APIs exposed for #386–#391.

Assumptions (reversible, documented in the PR/issue):
- Nomenclador rows land in the global `PrestacionComun` catalog (national nomenclature). Existing codes are never modified. A row with `equivalente` pointing to an existing code records an equivalence instead of a new entry. Only `.xlsx`.
- Areas use the keys of #383 `etapa`: `administrativa`, `medica`, `odontologica`, `servicio_social`, `gerencia`.
- Zones are a per-financiador editable list; a prestador's zone is assigned per financiador (institutions are shared across tenants).
- Response terms are stored in business days (Mon–Fri, no holiday calendar yet).

## Tasks

- T1 [S1–S6, S8] backend: models + migration, services, API, tests, approval vigencia default. Route: inline (strong tier; Risk item 1 migration + item 2 permissions). Status: done — RED observed (module missing), GREEN 23/23 `apps.financiadores.test_auditoria_parametros`.
- T2 [S2, S3, S7] frontend: P6 page «Parámetros de auditoría», rule form fields, approval prefill. Route: delegated writer (parallel unit, disjoint surface). Status: done — node:test 22/22, vite build OK, `npm run auditar` OK; follow-up: server-side search in contract modal; parent fix: scrollable tabs on mobile.
- T3 [S8] docs + issue note + PR. Route: inline. Status: docs done (`docs/funcionalidades/financiadores-cobertura/parametros-auditoria.md`, contract matrix, README); PR #394 opened against qa; API note posted on #385.

## Log

- L1 (2026-12-18, user): «/issue-solver I-CORE-TEC/plexo#385 — Context: part of epic I-CORE-TEC/plexo#382 (M3 Auditoria Medica y Autorizaciones). Sibling sessions run in parallel right now on #383, #384 and #385 in separate worktrees, plus #367 (ticketera for institutions). All touch the existing authorization circuit (SolicitudAutorizacion): keep changes additive, rebase on qa before opening the PR, and if a Django migration number collides with an already-merged sibling, renumber yours. Later tickets (#386-#391) depend on these, so document in the issue the models/APIs you expose for them.»
- L2: Map done. Template = `ParametrosCompras` (one-to-one params) + fin-cobertura `puede_editar`. Import reuses `importaciones._leer_archivo/_verificar_zip/limites_importacion`. Vigencia today is typed by the auditor in `autorizaciones.resolver`; new default fills it from the parameter when omitted.
- L3: Browser journey (Orca tab, synthetic data, local servers :18385/:5385): saved vigencia 45 → DB 45; zones added by keyboard and assigned; contract created via server search; nomenclador preview 2 nuevas/1 equivalencia/1 ya cargada, import kept 1 row per code; approval form prefilled 18/12/2026→01/02/2027 with hint «45 días»; rule with área odontológica saved. Mobile 390px: tab strip clipped → fixed with `overflow-x-auto`. Screenshots in Orca chat scratch `385-*.png`.
- L4: Atlas: F1 sin impacto (no cambia cobertura/copago); F4 sin impacto en actores/decisiones — la aprobación sigue «con vigencia y cantidad», ahora precargada por parámetro.
- L5: Independent verify: S1–S8 met, no blockers; note (expired default validity) fixed with test. FK authorship classified in `simulacion.contexto`. Full suite 4081 tests: remaining 5 `test_workers_railway` errors were environment-only (repo root not mounted) and pass with it. Commits ea4cfa0 (backend), 2295630 (frontend), a472b9b (docs). Next: review/merge by humans; renumber 0034 if a sibling merges first.
