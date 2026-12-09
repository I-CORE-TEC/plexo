# Issue #318 — OSTEL official catalogs (TIPODOC, PARIENTE, MOTIVO, PROVIN/LOCALIDA, TAB_NOVE)

Objective: replace internal equivalences DI-2/DI-3 with OSTEL's official catalogs, read as data from the funder code dictionary (`CodigoFinanciador`). Branch `juanikitro/issue-318-catalogos-ostel` (base `qa` 4f049a0), worktree `SistemaDeSalud-worktrees/issue-318-catalogos`.
Delivery: local work-unit commits; push/PR only when the user asks. Runner: `python manage.py test apps.financiadores --settings=config.settings_financiadores_test --noinput` (SQLite, in a disposable container).

## Specs

- S1 TIPODOC: «0 = ET en trámite, 1 = CI inactivo, 2 = LE, 3 = LC, 4 = DU, 5 = PA, 6 = CM. Hoy están cruzados el 1 (DNI) y el 4 (CI), y el 0 y el 6 caen como desconocidos. Subir `VERSION_EQUIVALENCIAS` y sacar el comentario de «decisión interna en nombre de OSTEL».» Acceptance: «Un archivo con TIPODOC 4 queda como DU; con 0 y 6 no se generan advertencias de código desconocido.»
- S2 «Re-homologar los lotes ya aplicados a partir de `original` (se conserva la fila completa).»
- S3 «PARIENTE (136 códigos) como tabla de datos versionada: CODPAR, descripción, GRUPO, VENCE, TITULAR (AAA), CODSSS y CODAFIP. Reemplaza la clasificación por prefijo (`_CONYUGE`, `_HIJO_SEGUN_SEXO`, …).» Acceptance: «Todos los CODPAR del catálogo se clasifican sin heurística, y uno que no está en el catálogo queda pendiente de clasificar.»
- S4 «PROVIN / LOCALIDA: reemplazar el supuesto «CODPROV = letra ISO del DNI» (`PROVINCIAS` en `ostel_importacion.py`) por el catálogo de OSTEL. La localidad es CODPROV + CODLOCA (o + CODPOS), **nunca solo el código postal**. Guardar CODSSS.» Acceptance: «Provincia y localidad salen del catálogo; un código que no existe queda como advertencia sin traducir.»
- S5 «MOTIVO (TABLAS, tabla 02) con su descripción, incluidos los 9 prioritarios (02, 06, 09, 12, 20, 38, 73, 80, 89). La columna LOGICO se guarda tal cual; su significado está pendiente.»
- S6 «TAB_NOVE (38 novedades SSSalud): solo cargarlo como catálogo. Se usa en #146.»
- S7 «Los catálogos se actualizan con datos, sin tocar código.»

### Design decisions (coordinator, 2026-12-09)

- D1 Source of truth = `CodigoFinanciador` rows of the funder, loaded by the existing `cargar_diccionario_ostel` command from OSTEL's xlsx (tables `tipos_documento` = TABLAS 03, `parentescos` = PARIENTE, `motivos_baja` = TABLAS 02; all columns kept raw in `atributos`). No new JSON/copy of the catalog in code. Issue #320 already reads PARIENTE VENCE/MOTIVO from the same table (one source).
- D2 TIPODOC: model value = row's `CODSSS` (ET, CI, LE, LC, DU, PA, CM) with the single alias `PA` -> existing model value `PAS`. Model choices gain `DU`, `ET`, `CM` (additive). Literal model values in the file (`DNI`, `PAS`…) keep being accepted as today.
- D3 PARIENTE generic class from official SSS/AFIP codes of the row, never from the CODPAR prefix: CODSSS `00` titular; `01` conyuge; `02` conviviente; `03`,`04`,`05`,`09` hijo/hija by SEXO; `07`,`08` otro. Empty CODSSS -> CODAFIP `1` conyuge, `2` hijo/hija by SEXO, `3`,`5`,`6`,`7`,`9` otro. Code not in the dictionary, or unmapped value -> "" (pending). Checked: all 136 OSTEL rows classify (68 hijo/hija, 58 otro, 5 conviviente, 4 conyuge, 1 titular) and match the old prefix result for every catalog code, so already-confirmed `parentesco` values need no re-homologation.
- D4 Funder without a loaded dictionary: TIPODOC keeps today's behavior for literal values; numeric codes warn «TIPODOC sin equivalencia: el financiador no tiene cargado el diccionario de tipos de documento» (explicit, no silent fallback).
- Assumption A1: `OSTEL_Diccionario_de_codigos.xlsx` (ERIC export) matches the 04/12 zip for these tables (TIPODOC identical to the table quoted in #223 QA; PARIENTE has 136 rows; MOTIVO has the 9 priority codes). PROVIN, LOCALIDA and TAB_NOVE are NOT in it.

- D5 (T3) `cargar_diccionario_ostel` also accepts OSTEL's ERIC zip (`ERIC_pariente.csv`, `ERIC_tablas.csv`, `ERIC_provin.csv`, `ERIC_localida.csv`, `ERIC_tab_nove.csv`; `;`-separated, UTF-8 with BOM, ACTIVO `T`/`F`). New tables: `provincias` (codigo = CODPROV; atributos CODSSS, CODJURI), `localidades` (codigo = `CODPROV-CODLOCA`; atributos CODPROV, CODLOCA, CODPOS, CODSSS), `novedades_sss` (codigo = CODMOV; atributos ACCION, TIPAC, INFORMA). The xlsx path keeps working.
- D6 (T3) Province: valid only when CODPROV exists in the funder's `provincias` table and is not `I` (NO IDENTIFICADA); the stored name stays the official Georef name (existing `PROVINCIAS` letter table, now confirmed by OSTEL's PROVIN: letters match ISO 3166-2:AR) so the review's province list keeps working. Code absent from the catalog, `I`, or a letter without a Georef name -> warning, province not updated.
- D7 (T3) Locality: key CODPROV+CODLOCA in `localidades` -> `localidad` = catalog DESLOCA and, when the file has no CODPOS, `codigo_postal` = catalog CODPOS. CODLOCA informed but not in the catalog -> warning, locality not translated nor updated. Without CODLOCA: CODPROV+CODPOS matching exactly one catalog locality -> that one; several -> warning, file DESLOCA text kept as today; none -> file DESLOCA text as today. Never derived from CODPOS alone.
- Assumption A2: «Guardar CODSSS» = the SSS code is stored in the catalog rows (`provincias`/`localidades` atributos) and stays derivable from the row's `original` (CODPROV, CODLOCA); no new Afiliado fields (avoids a second migration clashing with #320).

## Tasks

| ID | Specs | Route | Status | Commit |
|---|---|---|---|---|
| T1 | S1, S3, S5, S7 | delegated writer (Layered delegation; parallel with T2) | done (no RED observed; code written before tests) | 98a6fd7 |
| T2 | S2 | inline by coordinator (high risk item 1: rewrites stored afiliado data) | done; verifier no blockers; QA execution pending authorization | 53e34c8 |
| T3 | S4, S6 | delegated writer (Layered delegation) | done (RED observed for geography import; loader written before tests) | 65234b6 |

## Log

- L1 (2026-12-09) User: «Revisa el issue #318, analizalo, planifica su implementacion y orquesta su desarrollo.»
- L2 Found `OSTEL_Diccionario_de_codigos.xlsx` in Downloads with Parentescos (136), Tipos_documento (7), Motivos_baja (46) and Catalogo_completo (tables 01-13, 99). No PROVIN/LOCALIDA/TAB_NOVE anywhere on disk.
- L3 Concurrency incident: another session (#320) works in the `discus` worktree; my branch switch briefly carried its uncommitted changes. Restored that worktree to `feat/issue-320-padron-identidad` with its changes intact and moved this work to its own worktree.
- L4 T1 writer report: equivalencias read `CodigoFinanciador`; DU/ET/CM choices + migration 0023; `aplicar` recomputes tipo from original; `validar_generales` CUIL check extended to DU; frontend options; docs. Full suite 930 tests, 3 errors (names partly unread).
- L5 Parent check: `test_codpar_importacion` 2 errors (`pg_backend_pid`, Postgres-only on SQLite) also fail on base 4f049a0 with identical names. T2 tests: 22 OK (with equivalencias). Full branch suite rerun to identify the 3rd error. T2 docs added to ostel-aceptacion.md.
- L6 Independent verifier (T2, item 1): no blockers; S1/S2/S3/S5/S7 met. Fixed note 1 (a later applied row without TIPODOC hid the row that wrote it): RED `{'sin_equivalencia': 1} != {'corregida': 1}` -> GREEN; focused 81 tests OK. Accepted notes: lots ordered by pk (no apply timestamp; out-of-order case ends as conflicto), CUIL check now also on DU (message still says DNI), funder without dictionary no longer maps numeric TIPODOC (D4), migration 0023 clashes with #320's 0023 (renumber whichever merges second), S3 136-code check was manual (no xlsx in repo).
- L7 Full suite on branch (snapshot before the L6 fix; L6 covered by the focused 81-test run): 930 tests, 2 errors, 50 skipped (~60 min). Both errors are `test_codpar_importacion.CodparImportacionConcurrenciaTests` (Postgres-only `pg_backend_pid` under SQLite) and fail identically on base 4f049a0. No third error reproduced. Frontend `altaAfiliado.test.mjs` 8/8 (T1). `makemigrations --check`: no changes (T1).
- L8 Next: T3 needs OSTEL's 04/12 zip (PROVIN, LOCALIDA, TAB_NOVE). Running the re-homologation in QA needs user authorization (load dictionary + dry-run + --aplicar). No push/PR requested.
- L9 (2026-12-09) User provided `Información complementaria – Afiliaciones OSTEL.zip` (ERIC CSVs + ERIC_catalogos.pdf). A1 confirmed: TIPODOC identical; PARIENTE 136 rows, 0 differences in CODSSS/CODAFIP/VENCE vs the xlsx; MOTIVO 46 rows incl. the 9 priority codes. PROVIN 25 rows (ISO letters + I NO IDENTIFICADA), LOCALIDA 18169 rows (no duplicate CODPROV+CODLOCA), TAB_NOVE 38 rows. T3 unblocked (D5-D7, A2).
- L10 T3 writer: ERIC zip loader, province/locality from catalog, TAB_NOVE as `novedades_sss`. Real zip smoke load: 18421 rows (localidades 18169, parentescos 136, motivos_baja 46, novedades_sss 38, provincias 25, tipos_documento 7); reload idempotent. Parent fix: geography loaded only with `catalogo(..., geografia=True)` (preview), so family/apply/re-homologation avoid 18k rows; test added. Focused 113 OK.
- L11 Full suite (apps.financiadores + geografia.issue136_test_ostel): 964 tests, 2 errors, 50 skipped — same two Postgres-only `test_codpar_importacion` concurrency errors as base 4f049a0. Next: push/PR to qa and QA dictionary load + re-homologation need user authorization.
