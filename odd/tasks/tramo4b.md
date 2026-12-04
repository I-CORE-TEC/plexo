# Tramo 4b — owner decisions (I-CORE-TEC/plexo)

Objective: implement the owner's answers to the tramo 4 decisions form, validated as real users, merged to main then qa, issues In QA (or Blocked/In progress where the owner still owes something).
Branches: one feature branch per unit from origin/main (dd143e9), worktrees under SistemaDeSalud-worktrees/. Delivery: feature PR -> main (merge commit) -> promotion main->qa. Test runner: Django `manage.py test` in Docker (image built from the worktree, Postgres), Vitest for frontend.

## Specs

- S1 Method: "Deben de validarse como si fuesen usuarios reales. Al finalizarse, debe mergearse en qa si hay algun cambio y pasar los issues a In Qa".
- S2 (#13) "Borrarlos después de revisar" + "Borrarlos directamente, ya que no hay datos reales aun cargados": remove the legacy free-text "obra social" data and field; nothing reads/writes it (API, UI, seeds, exports, tests, docs).
- S3 (#9) "Precio promedio ponderado" for consumption valuation. CSV import: "Sí, con validación previa, cuando haya un archivo real" -> not built now, pending on a real file.
- S4 (#11) Costable facts: "Todas a la vez" (pharmacy, studies, transfers). Internación cost split: "Por horas de internación".
- S5 (#37) Internación costs split "Por horas de internación".
- S6 (#38) "Guardar un saldo a favor": advances/overpayments become an auditable credit balance applied to later charges; no silent rounding.
- S7 (#39) Donations: "Categoría aparte con valor de referencia". Targets: "Definirlas con datos reales de OSTEL" -> pending, documented.
- S8 (#123) "Postmark en un subdominio dedicado" + "Aun no tenemos nada de esto": env-configurable provider support, safe fallback, owner steps documented. No accounts, DNS or spending. #123/#23/#24 Blocked: "espera cuenta de Postmark y DNS del dueño".
- S9 (AUD-039 P1) Traslados and estadías de cama: "Ocultar datos del paciente a reportes, como en turnos" (mirror #294).
- S10 (P2) /api/usuarios/: "Solo administradores ven la lista completa".
- S11 (P3) Shared user editing: "Solo puede editarlo un superusuario o ambas instituciones".
- S12 (P4) /api/estado/: "Limitarlo a administradores y operación".
- S13 (P5) Auditor sees turnos in full: "Dejarlo" -> no change.
- S14 (compose) Base docker-compose.yml workers lack DJANGO_DEBUG under ENTORNO=produccion: "Arreglarlo".

## Tasks

| ID | Spec | Unit | Route | Status | Commit/PR |
|---|---|---|---|---|---|
| T1 | S9-S14 | Permissions P1-P4 + compose | inline strong tier (high-risk item 2) + verifier | merged to main, in qa | PR #308 (188b374) (806e3ee, 6ef8d6c, 0b08bc9, 97b1437) |
| T2 | S2 | Remove free-text obra social | inline strong tier (high-risk item 1) + verifier | merged to main | PR #309 (merge 9c685ba) |
| T3 | S3-S5 | Weighted average + facts (costos); internación by hours | delegated writers (parallel units) | merged to main, in qa | PR #311 (bad2aa2), PR #314 (80cc328) |
| T4 | S6 | Credit balance | writer + planner review + verifier (item 1) | merged to main, in qa | PR #313 (bc03e84) |
| T5 | S7 | Donations category | delegated writer | merged to main, in qa | PR #312 (88a3d03) |
| T6 | S8 | Postmark email config + docs | delegated writer | merged to main | PR #310 (merge 56cc5bd) |
| T7 | S1 | Validation, promotion, comments, statuses | inline | done | PR #315 (eea3063) |

## Log

- L1 (2026-12-04, user): "listo ya respondi" + decisions table (see Specs, verbatim option texts).
- L2 (2026-12-04) Permissions: RED 18F+9E -> GREEN 66 OK; accounts legajo test 403->404 (P2 consequence). #13: RED 4F; CI found fhir test leftover, e2e assertion and AUD-035 rolling baseline (RemoveField accepted with justification, b43017c). Correo writer done (0b7ff2b) + env example.
- L3 (2026-12-04) Two Orca restarts killed writers/suites; uncommitted writer work checkpointed and pushed (costos ea79e93, donaciones 9d038e7, internacion d62827e, saldo b71aafb). Relaunched writers with resume rules (foreground tests, push every step); CI used as full-suite runner. Finanzas migrations 0030 collide across units: renumber at merge.
- L4 (2026-12-04) Verifier P1-P4/#13: PASS (66 OK; 492 OK/6 skipped). Follow-ups on #308 (0b08bc9): cama motivo blanked, ?caso= on estadias pinned as non-filtering, institution/area boards hide paciente/caso ids for reportes (RED 2F+4E -> GREEN 185 OK). #311 schema warning fixed (5702779). #310 merged. P4 'operación' = superuser or gobierno_plataforma (coordinator-confirmed).
- L5 (2026-12-04) Verifier costos PASS (concurrency probe 15x2 serial-equivalent). Verifier #313 PASS with cross-area exposure (fixed a12a210: entries scoped, saldo only with full reach, aplicar 403). Verifier P1 blocker: items-fila/movimientos-stock/trazar-lote leaked patient to reportes (fixed 97b1437 + GET-route sweep test). Recheck: both FIXED. CI fixes: simulacion authorship for Donacion/MovimientoSaldo; internacion db_default + horas_base. Decision: operative costs reported separately, not fed into reparto (first step of 'Todas a la vez'). #309 merged (9c685ba).
- L6 (2026-12-04) Merges to main: #308, #311, #312 (finanzas 0031_donacion), #313 (0032_saldo_a_favor, bc03e84); #314 renumbered 0033_operativos_y_costo_promedio, CI pending. Real-user validation on local demo (t4b-demo, all tramo 4b changes): P1-P4 as reportes/medico/admin/platform users; #9 two UI ingresos (2000 then 1000) -> average 1800, consumo via API valued ARS 3.600 in Finanzas; #38 credit applied from the account dialog (ARS 6.000 of 10.000); #11/#37 OSTEL seed reparto by hours 4 h/8 h -> 333,33/666,67; #39 donation registered from Resumen (gastos unchanged); compose config under ENTORNO=produccion gives DJANGO_DEBUG=false to every worker. Validation found the pharmacy ingreso form missing the #172 operation key (fixed in #314, 124feac); consumo (CasoDetalle), transferencia, baja, ajuste, pedido entregas and the tutorial ingreso have the same pre-existing gap: reported, not fixed (scope decision).
- L7 (2026-12-04) Promotion #315 main->qa merged (eea3063), CI green. Comments posted on #13, #9, #11, #37, #38, #39, #33, #123, #23, #24, #172. Statuses: #13/#11/#37/#38 In QA; #9 In progress (CSV import only), #39 In progress (OSTEL targets only), #33 In progress (#34/#35 Backlog, #9/#39 open); #123/#23/#24 Blocked; #172 In QA. Cleanup: demo stack, t4b-pg/net, t4b images, feature worktrees and merged remote branches removed; this tracking branch kept. Open finding: stock consumo/transferencia/baja/ajuste/pedido entregas/tutorial ingreso do not send the #172 operation key (owner decision).
