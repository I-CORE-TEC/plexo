# Issue #320 — OSTEL roster: identity, family group, precedence and age expiry

Objective: apply OSTEL's 04/12/2026 identity/family/validity rules (replaces internal decision DI-4). PM decision 09/12/2026: implement directly.
Branch: `feat/issue-320` in worktree `worktrees/SistemaDeSalud/issue-320` (base `origin/qa` c8ca7a1). Delivery: local work-unit commits; push/PR only when the user asks. Test runner: Django `manage.py test --settings=config.settings_financiadores_test` (SQLite) + node tests for frontend helpers.

## Specs

- **S1 — Identity keys.** "**Titular** = NROAFI + CODEMP + CODPAR «AAA»." "**Integrante** = NROAFI + CODEMP + CODPAR, o CARNET + NIV. Los duplicados se controlan con **CARNET + NIV**." "**NIV** es el nivel del integrante (titular = 00) y no define parentesco." "**NROREF** (referencia al titular) y **CUILTIT** (CUIL del titular) **no son intercambiables**." "Ninguna combinación asegura unicidad histórica sin fechas y movimientos: hay que conservar el historial."
- **S2 — Family group.** "Ajustar `familia_ostel.py`: el grupo se arma por NROAFI + CODEMP, y CUILTIT/NROREF corroboran cuando vienen. Si se contradicen, va a revisión humana, como hoy." Acceptance: "Un grupo familiar sin CUILTIT se arma bien por NROAFI + CODEMP."
- **S3 — Duplicates.** "Control de duplicados por CARNET + NIV dentro del lote y contra el padrón." Acceptance: "Un CARNET + NIV duplicado queda como conflicto."
- **S4 — Precedence.** "una baja con FECBAJ manda sobre el padrón; un reingreso necesita FECING posterior a la última baja; lo que se contradiga va a revisión humana, sin corrección automática." Acceptance: "Tests de los casos de precedencia."
- **S5 — Age expiry.** "Vencimiento por edad desde PARIENTE.VENCE: 21 años, motivo 06; 26 si estudia, motivo 16. Mostrar «próximo a vencer / vencido por edad» en la ficha y en el listado. **No da de baja sola:** la baja sigue saliendo del archivo." Acceptance: "Un hijo de 21 años (sin el motivo 16) aparece como vencido por edad, sin baja automática."
- **S6 — Titular change.** "**Cambio de titular:** vencimiento de 3 meses para el grupo familiar. Es un caso puntual, no una regla general."
- **S7 — Docs.** DI-4 is replaced: update `familia_ostel.py` docstring, `docs/funcionalidades/financiadores-cobertura/ostel-aceptacion.md` decision table, `docs/ostel/pendientes.md` P-09.

### Assumptions (reversible, recorded by coordinator)

- A1: CODEMP, CARNET and NIV are persisted as new nullable/blank fields on `Afiliado` (additive migration) so the roster can be compared across lots; existing rows stay blank. Values come from the lot row when an alta/modificación is applied.
- A2: Titular = CODPAR "AAA". If NIV is present and contradicts (AAA with NIV≠00, or NIV 00 without AAA) → human review conflict.
- A3: PARIENTE = the financier code dictionary `CodigoFinanciador(tabla="parentescos")`, attributes `VENCE` (years) and `MOTIVO`. "Si estudia" is the CODPAR whose PARIENTE row has VENCE 26 / MOTIVO 16; no separate student flag. Code is read from `SaludPadron.codpar_ostel`. Without birth date, CODPAR or VENCE → no age verdict.
- A4: "Próximo a vencer" = expiry within the next 60 days.
- A5: "Auditoría" has no import source today; precedence is implemented between base roster rows, bajas rows (same lot) and the stored padrón. Contradictions go to conflict.
- A6: Titular change = an explicit change of `titular` on a group through the ficha; members of the group get `vence_cambio_titular = date of change + 3 months`, shown in ficha/listado. It never ends affiliation automatically.

## Tasks

| ID | Specs | Route | Status | Commit |
|---|---|---|---|---|
| T1 | S1, S2, S3, S4, S6 (backend), S7 | delegated writer A; importer re-ported by writer C | done, verifier PASS | 9d3f06f |
| T2 | S5 (backend + frontend) | delegated writer B; salud-permission fix by writer E | done, verifier PASS | df8b682 |
| T3 | S6 display in ficha/listado | delegated writer D | done | df8b682 |

Risk: T1 item 1 (migration on `Afiliado`, import changes applied to stored afiliados) → independent verifier.

## Log

- L1 (09/12/2026, user): "Revisa el issue #320, analizalo, planifica su implementacion y orquesta su desarrollo."
- L2: Explorer map: grouping today keys on CUILTIT only (`familia_ostel._resolver`), CARNET/NIV/CODEMP only live in `Importacion.filas[].original`, no age logic, no titular-change handling, no auditoría import. Assumptions A1–A6 taken to proceed without blocking.
- L3: Writers A and B finished in the shared `discus` worktree. Another session (#319, optional CUILTIT/MOROSO) was editing the same files at the same time. #320 was moved to its own worktree: the #320-only files were copied/patched, and `ostel_importacion.py` plus `ostel-aceptacion.md` are re-ported without the #319 hunks. The 8 failures seen in `discus` (column counts, MOROSO, Postgres-only SQL, the codigos admin list) get re-checked on the clean base.
- L4: Independent verifier: S1-S7 PASS (8 probes; 2 kept as regression tests). Finding: `vencimiento_edad` exposed `motivo`/`edad_limite` (derived from the protected salud block) without salud access. Fixed: users without salud access get only `{estado, vence}`, and the ficha now passes the request context. Also `hoy` defaults to `timezone.localdate()`.
- L5: Evidence: focused backend suites OK (155 + 33 tests), node tests 22/22, `makemigrations --check` clean. Full `apps.financiadores`: 953 tests, 3 errors, 50 skipped. The same 3 errors reproduce on pristine origin/qa (staticfiles manifest; 2 Postgres-only concurrency tests on SQLite), so they are environmental. Not done: browser check and screenshots (no frontend node_modules in the worktree, Docker daemon unstable), `vite build`. RDD globally off. Next: push/PR when the user asks; rebase against #319 if it merges first.
- L6 (09/12/2026, user): "crea el PR a qa y documentalo en el issue con capturas". PR #334 to qa; merged origin/qa (#318) into the branch, migration renumbered to 0024. CI fixes: e2e family fixture marks the titular CODPAR AAA; the Postgres lock-wait test now breaks the group via CODEMP; PARIENTE lookup skipped without CODPAR (one-query list test). Mobile badges wrap below 640px. CI 8/8 green. Issue #320 comment with 9 screenshots in docs/ostel/capturas-320/.
