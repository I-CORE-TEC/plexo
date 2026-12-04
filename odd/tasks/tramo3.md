# Tramo 3 — Salud board (I-CORE-TEC/plexo)

Objective: close tramo 3 (#30, #27, #172, #188-decisions) validated as real users, merged to main then qa, issues In QA.
Branches: one feature branch per unit from origin/main (211414a), worktrees under SistemaDeSalud-worktrees/. Delivery: feature PR -> main (merge commit) -> promotion main->qa. Test runner: Django `manage.py test` in Docker (Postgres), Vitest/Playwright for frontend.

## Specs

- S1 (#30) "La falla o lentitud de una tarea no bloquea las otras cadencias."
- S2 (#30) "Cada tarea tiene señal de éxito/fallo y un umbral operativo documentado."
- S3 (#30) "Un monitor consulta o recibe la condición expuesta por `/api/estado/`."
- S4 (#30) "Los comandos siguen siendo seguros ante ejecuciones concurrentes cuando corresponda."
- S5 (#30, from #7) "Un job exitoso deja el efecto esperado y un latido consistente." / "Un job fallido es detectable desde el mecanismo de monitoreo disponible." / "El escenario no usa la base de desarrollo ni borra respaldos reales."
- S6 (#27) "Un efecto elegido queda fuera de `casos.motor` con una interfaz explícita." / "El motor conserva la decisión de transacción y la transición de caso." / "Las pruebas de guardas y transiciones afectadas siguen cubriendo el comportamiento." / "No se introducen dependencias inversas nuevas entre apps."
- S7 (#172) Incorporate AUD findings that are in-repo code fixes (005, 006, 010, 018-repartos, 020, 024, 035, 039 gaps, 047, P1 verification #267); list owner/security-policy/production items without deciding.
- S8 (#188) Concise list of owner decisions D1–D12 (question, options, recommendation, consequence). No code, status unchanged.
- S10 (tramo 3b, #172) Follow-ups: A1 demo compose gives every service the demo environment; A2 admin shows AUD-006 deliveries to non-superuser staff limited to their institution (URL/body hidden); A3 dashboard labels for `integraciones`/`repartos_eventos`; B AUD-039 matrix over estadias-cama, traslados, /api/usuarios/<id>/, finance, /api/mis-tareas/, /api/pantalla/<token>/, /api/estado/, portal.
- S11 (owner decisions) C1 "Restringir a datos sin identificar al paciente" (reportes reads turnos without patient data); C2 "Quitar el flag para usar la variable" (drop `--workers 3` in .railway/app.ts); C3 "Correrlo solo de noche o a pedido" (backend.yml nightly + workflow_dispatch instead of every main push).
- S9 Method: "Deben de validarse como si fuesen usuarios reales. Al finalizarse, debe mergearse en qa si hay algun cambio y pasar los issues a In Qa".

## Tasks

| ID | Spec | Unit | Route | Status | Commit/PR |
|---|---|---|---|---|---|
| T1 | S1-S5 | #30 fix 3 red tests + monitor + repartos in ESPERADOS | delegated writer (parallel units) | done | PR #266 merged; integraciones in ESPERADOS via #287 |
| T2 | S6 | #27 verify PR #269 vs AC, validate | inline (no code expected) | done | PR #269 merged |
| T3 | S7 | AUD-047 reset_escuela | delegated writer | done | PR #286 merged |
| T4 | S7 | AUD-010 action throttles | delegated writer + verifier (guard) | done | PR #283 merged; UI 429 toast PR #291 |
| T5 | S7 | AUD-020 DB/gunicorn timeouts | delegated writer | done | PR #285 merged |
| T6 | S7 | AUD-035 legacy/rolling diagnostics | delegated writer | done | PR #290 merged |
| T7 | S7 | AUD-006 integration outbox ("Enviar y seguir") | delegated writer | done | PR #287 merged |
| T8 | S7 | AUD-005 egress/SSRF | strong tier + verifier (security) | done | PR #284 merged |
| T9 | S7 | AUD-024 nginx proto + /fhir/ on #264 | delegated writer + verifier (deploy) | done | PR #264 merged |
| T10 | S7 | AUD-039 matrix gaps on #263 | delegated writer; leak fix strong tier | done | PR #288 -> #263 merged |
| T11 | S7 | #267 rebase/merge | inline | done | PR #267 merged; flaky fix #289 |
| T12 | S8 | #188 D1–D12 decision list | inline | done | final report |
| T14 | S10 A1-A3, S11 C2 | demo compose, admin deliveries, labels, gunicorn flag | inline (A2 high-risk, verifier PASS) | done | PR #293 merged; qa via #297 (85b0dea) |
| T15 | S10 B | AUD-039 coverage (54 cells) | delegated writer; no leak | done | PR #295 merged; qa via #297 (85b0dea) |
| T16 | S11 C1 | reportes turnos without patient identity | inline strong tier + verifier PASS | done | PR #294 merged; qa via #297 (85b0dea) |
| T17 | S11 C3 | nightly backend evidence | inline (CI) | done | PR #296 merged; qa via #297 (85b0dea) |
| T13 | S9 | real-user validation, promotion main->qa, comments, In QA | inline | done | PR #292 merged to qa (91d5a00) |

## Log

- L1 (2026-12-03, user): "arrancá el tramo 3 con el mismo método"
- L2 method (user): "Deben de validarse como si fuesen usuarios reales. Al finalizarse, debe mergearse en qa si hay algun cambio y pasar los issues a In Qa"
- L3 evidence: PR #266 CI `test` fails 3 PlanificadorTests with `OperationalError: the connection is closed` (run 46465282240): `Planificador._fallo` calls `connections.close_all()` inside the TestCase transaction on PostgreSQL.
- L4 decision: #268 (AUD-031, +~40 min Actions per main push) held as owner decision (spending). #27 AC asks for one extracted effect; PR #269 meets it.
- L5 progress (2026-12-03): T8 AUD-005 inline -> PR #284 (274 OK, verifier PASS, hardening 6a1f050). T5 AUD-020 -> PR #285 (verifier PASS; Railway `--workers 3` overrides GUNICORN_WORKERS: owner/#188). T3 AUD-047 -> PR #286 (planner review PASS). T9 AUD-024 -> PR #264 ada16c8 (/fhir 404, D10 owner; verifier PASS, residual: header spoof on plain-http exposure). T10 -> #263 found real list leak; fixed inline -> stacked PR #288 (RED 8 fail, GREEN 32 OK, 1516 OK in affected apps; verifier pending). T1 #30 -> #266 0236da1 (monitor vigilar_estado, CI fix). #267/#269 merged main, CI pending.
- L6 (2026-12-03): CI flake root cause: test_esperas clock/approval race got RevisionObsoleta (409, since 1d5f35b) -> PR #289 merged. Merged to main: #269 (#27), #286 (AUD-047), #289, #267 (P1 verify), #288 -> #263 branch (AUD-039 list leak fix), #284 (AUD-005), #285 (AUD-020), #266 (#30). #283 (AUD-010) fixed missing-rates crash under geografia test settings (c09ae2c) + doc conflict merge; #287 (AUD-006) conflicts with #284 resolved + egress env on integraciones worker (cc01d8c); #264 merged main (bb94be1). All three CI rerunning. Docker Desktop engine returned 500 -> coordinator holds restart decision; real-user validation, AUD-035 (T6), promotion main->qa, comments and In QA pending. Owner-held: #268 (Actions spending).
- L7 (2026-12-03): Real-user validation on local stack t3-valid (Orca browser). #30 Mailpit ALERTA/RECUPERADO + dashboard banner; #27 receta+estudio on case 4310; AUD-006 timeline + receptor Idempotency-Key; AUD-039 lomas.admin (admin B + reportes A) reads 0 casos; AUD-047 reset-escuela 200 via tour, 400 on Hospital Central. Found: 429 on CSV export was silent in UI -> PR #291 (errorDeRespuesta + toast), validated desktop + 390px. Stack, tab and validation worktree torn down. Next: merge #291, promote main->qa, comments, In QA.
- L8 (2026-12-03): #291 merged to main (9f3a60d). Promotion #292 main->qa CI green, merged (91d5a00). Spanish comments on #30, #27, #172; Project status In QA for the three; issues stay OPEN; #188 unchanged (In progress). #268 held (owner).
- L9 (2026-12-03, user): "Ajustes chicos, apruebo que los desarrolles" / "La AUD-039, orquesta el desarrollo". Owner form answers: C1 "Restringir a datos sin identificar al paciente", C2 "Quitar el flag para usar la variable", C3 "Correrlo solo de noche o a pedido". #268 was already merged to main (push trigger) before C3 -> follow-up PR #296.
- L10 (2026-12-03): A2 RED 3 fail -> GREEN 46 OK. C1 RED 8F+7E -> GREEN; 588 OK related modules; verifier PASS both (note: serializer fail-open -> hardened e17f690). B writer: 54 cells OK; reported /api/usuarios/ union as leak -> re-classified: list read is open to any member by design (owner item), test pins "never more than the union". Owner items: traslados/estadías readable by any member incl. reportes (patient data), user directory read, shared legajo edit, /api/estado/ to any session. Docker Desktop engine 500 during real-user validation -> waiting.
- L11 (2026-12-03): Real-user validation on local demo stack t3b-valid (Orca browser; data partly shell-created: staff.central, reportes.central, cruzado users and 2 deliveries). A1 all 10 services up with ENTORNO=demo, 0 config crashes; negative control (tiempos with ENTORNO=produccion) -> RuntimeError DJANGO_DEBUG. A2 staff.central sees only Central delivery, detail without URL/body, other institution's id -> redirect "No existe". C1 reportes.central: menu without Turnos, /agenda "Acceso denegado", API turno 45 paciente/documento null, DNI search 0, grid paciente null; control administrativo sees "Rosa Álvarez"/DNI, search 2. B cruzado (admin Norte + reportes Central): agenda/administracion/red/internacion denied in Central; casos 0, historias 69 = Norte only. Docker engine returned 500 twice (recovered without restart). Admin login via 8082 fails CSRF (pre-existing local-demo nginx issue); used 8002. All 4 PRs CI green, merged to main; promotion #297 CI pending. Stack, tab, validation worktree removed.
- L12 (2026-12-03): Promotion #297 CI green (test pass), merged to qa (85b0dea). #172 stays In QA (open); Spanish comment posted with validation and owner items. #268 was already merged (nothing to close). Merged worktrees removed. Extra finding: base docker-compose.yml workers lack DJANGO_DEBUG -> crash under ENTORNO=produccion (not fixed).
