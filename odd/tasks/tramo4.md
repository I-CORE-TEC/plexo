# Tramo 4 — Salud board (I-CORE-TEC/plexo)

Objective: close the pending scope of the long-close epics (Financiadores, Finanzas, AUD-042, Calidad, Portal), validated as real users, merged to main then qa in batches, issues In QA.
Branches: one feature branch per unit from origin/main (078731d), worktrees under SistemaDeSalud-worktrees/. Delivery: feature PR -> main (merge commit) -> promotion main->qa per batch. Test runner: Django `manage.py test` in Docker (shared Postgres t4-pg, image built from the worktree), Vitest/Playwright for frontend.

## Specs

- S1 Method: "Deben de validarse como si fuesen usuarios reales. Al finalizarse, debe mergearse en qa si hay algun cambio y pasar los issues a In Qa".
- S2 (#15) "La traza… sin importes" — prove coverage events carry no amounts.
- S3 (#18) seed "con escenario de práctica que requiere autorización en el flujo programado" (flow with `esperar_autorizacion`).
- S4 (#20) demo guide for the financier portal.
- S5 (#215, internal OSTEL decision) "Matriz regla → configuración o brecha → caso esperado → evidencia, con fuente identificada." / "Prescripción e historial protegidos; no ampliar lectura médica ni crear borrados/reemplazos implícitos."
- S6 (#36) "Identidad de comprobante/origen y prevención de duplicados de altas".
- S7 (#37) availability cost (`SIN_ACTIVIDAD`) visible in reports apart from "sin distribuir" and missing data; warn when the same resource is a direct component and a shared expense.
- S8 (#39) report dimensions (flujo, profesional) and "datos pendientes junto al resultado" including expected expenses not loaded.
- S9 (#12/#11/#9) "Reproducir con prueba aislada que un lote de pendientes antiguos SIN_VALOR puede impedir alcanzar hechos posteriores."; "Recorrido clínico antes/después conserva pasos y cargas obligatorias."; "Verificar que la configuración del ejemplo de demo no represente el mismo recurso como directo y gasto compartido."; "Ejemplos y documentación explican costo, arancel, cargo y movimiento de dinero con el vocabulario del módulo."
- S10 (#11/#12) "4 h en sector A + 8 h en B producen 12 h de base temporal, sin mínimos por sector." / "Meses, inicio del módulo y estadías abiertas/cerradas conservan duración e importes sin doble cómputo." (contracts the agent resolves per #12).
- S11 (#172 AUD-042, owner: "Sí, registrarlas") "Registrar lecturas en el admin y rol de operador excepcional"; pending items: "registro de lecturas en el Admin, contrato del operador excepcional y Admin del portal exento".
- S12 (#58) count of the 43 findings remaining; H-25 skip link.
- S13 (#6) "En cada carrera queda un único efecto válido." / "El segundo actor recibe una respuesta manejable, no un 500 ni estado parcial." / "Los tests son repetibles y no dependen de timing arbitrario."
- S14 (#5) "Dos corridas consecutivas no dependen del estado dejado por la anterior." / "Una regresión en prioridad, llamada, retorno o transición final falla de forma diagnosticable." / "La ejecución es una señal de CI verificable."
- S15 (#23/#24) portal acceptance evidence for items that do not depend on #123.

## Triage

| Issue | Class | Evidence / remaining |
|---|---|---|
| #13 | d (+c) | Tenant, invitation, affiliation, isolation done (`financiadores/models.py`, `test_clinica.py`). Free-text "obra social" conversion -> owner decision (c). |
| #15/#16 | d (+a) | `cobertura.py` evaluar/arancel/cupo; guardia never waits (`test_esperas.py`). (a) test: coverage trace without amounts. |
| #17 | d | `esperas.py` registrar/resolver/vencer, `test_esperas.py`. |
| #18 | d (+a) | (a) seed with scheduled flow waiting for authorization. `validar_version` blocks (error) instead of warning: stricter, kept and documented. |
| #19/#20 | d (+a) | Portal screens, CSV consumos, sweep in `test_matriz_permisos_auditoria172`. (a) demo guide. |
| #215 | b | Only OSTEL's clinical contract missing -> internal decision on OSTEL's behalf (L3). |
| #9 | d (+a, c) | Catalog, validity, zero vs unknown done. (a) docs/vocabulary, seed check. (c) consumption valuation method, CSV import. |
| #11 | d (+a, c) | Attention fact, costing, recovery done. (a) intervals for inpatient stays, before/after test. (c) pharmacy/study/transfer sources. |
| #12 | d (+a) | (a) regression test recuperator, demo guide. |
| #36 | d (+a) | (a) expense duplicate identity. |
| #37 | d (+a, c) | (a) availability figure, double-count warning. (c) other allocation bases. |
| #38 | d (+c) | (c) advances/overpayments (kept rejected). |
| #39 | d (+a, c) | (a) dimensions + pending expected expenses. (c) donations, volume target. |
| #33 | parent | Closes when children accepted/deferred (owner acceptance). #34/#35 Roadmap, not started. |
| #172 AUD-042 | a | Admin read log + exceptional operator + portal admin (strong tier). |
| #58 | d (+a) | 42/43 done (plan §8); H-09 -> #59 (external). (a) verify H-25 skip link. |
| #6 | a | Missing races: bed, same queue item from two boxes, double delivery, last stock unit. |
| #5 | a | Guardia E2E in CI (Postgres, seed_guardia, Playwright). |
| #23/#24 | a (+c) | Code done; acceptance evidence (a); out-of-scope features (c). |
| #123 | c | Provider/domain/DNS/cost owner decision. |

## Tasks

| ID | Spec | Unit | Route | Status | Commit/PR |
|---|---|---|---|---|---|
| T1 | S2-S5 | Financiadores closing (trace test, seed, demo guide, #215 matrix) | delegated writer | merged main | PR #301 (657c555) |
| T2 | S6 | #36 expense identity | delegated writer | merged main | PR #298 (c9b58e3) |
| T3 | S7-S8 | #37/#39 reports | delegated writer | merged main | PR #299 (3b95337) |
| T4 | S9 | #9/#11/#12 tests + docs | delegated writer | merged main | PR #302 (adc0065) |
| T5 | S10 | inpatient hours by interval (cost report base) | delegated writer | merged main, promoted qa | PR #305 (eb33f05), promotion #307 |
| T6 | S11 | AUD-042 admin reads + exceptional operator | inline strong tier + verifier | merged main, verifier PASS | PR #303 (a00c75c) |
| T7 | S12-S14 | #6 contention tests (+ box lock fix inline), #5 Guardia E2E CI; H-25 already done (Shell.jsx:481) | delegated writers; fix strong tier + verifier | merged main, verifiers PASS | PR #300 (dd2ed95), PR #304 (cf83c3b) |
| T8 | S15 | portal acceptance evidence | inline | CI evidence (App del paciente, backend real) | |
| T9 | S1 | batches: validation, promotion, comments, In QA | inline | done | #306, #307 merged to qa |

## Log

- L1 (2026-12-03, user): "Despues de todo eso avanzamos con la limpieza y luego con el tramo 4" / form answer "Sí, con el mismo método".
- L2 method (user): "Deben de validarse como si fuesen usuarios reales. Al finalizarse, debe mergearse en qa si hay algun cambio y pasar los issues a In Qa". AUD-042 owner answer: "Sí, registrarlas".
- L3 (2026-12-03) Decisión interna en nombre de OSTEL (#215, standing rule "Aceptación interna alcanza"): the current authorization circuit is the clinical contract. (1) PMO catalog: none applied, nothing inferred; (2) prescription stays optional per current policy; (3) validity/renewal/quantities: as the financier's auditor records them on approval; (4) no correction/replacement of attachments: only resubmission with a new revision; (5) authorization is not attention, invoice or payment.
- L4 (2026-12-03) Triage by 4 read-only explorers on main 078731d; table above.
- L5 (2026-12-03) PRs: #298 (#36 retry key + comprobante warning; same-key race fixed to 409), #299 (#37 disponibilidad, double-count warning; #39 flujo/profesional dimensions, pending expected expenses), #300 (#6 races; real defect found: two patients called into the same box both 200 -> `motor.llamar` now locks Box, RED [200,200] -> GREEN, 608 OK), #301 (#15/#18/#20/#215), #302 (#9/#11/#12 regression tests + vocabulary doc), #303 (AUD-042, RED 12F+3E -> GREEN 77 admin tests). #58: 42/43 done, H-25 skip link exists (Shell.jsx:481), H-09 -> #59.
- L6 (2026-12-04) Real-user validation on local stack t4-valid (seed_entorno_demo): AUD-042 reason form, list/detail logged, portal Admin superuser-only, access log shows the Admin read (172-01..05); Finanzas summary disponibilidad + horas de internación + datos pendientes, flujo/profesional grouping, desktop + 390px (37-*, 39-*); duplicate comprobante warning (36-*); financier approves scheduled RXP request, case wait released, attention still pending (18-*); CSV export (20-*); skip link by keyboard (58-01). Shell-created data: none besides seeds; dates in the approval form set through the native input setter. Fix found in validation: internación hours used '927.67 h' -> es-AR format (eb33f05). Merged #303, #304 to main; promotion PR #306.
- L7 (2026-12-04) #306 (batch 1) and #307 (batch 2) merged to qa, CI green (cancelled duplicates superseded by passing runs). Spanish comments posted on all scoped issues. In QA: 5, 6, 12, 15, 16, 17, 18, 19, 20, 36, 58, 172, 215. In progress with owner-decision comment: 9, 11, 13, 23, 24, 33, 37, 38, 39; #123 Ready with decision comment. Local stacks, images, network and worktrees removed.
