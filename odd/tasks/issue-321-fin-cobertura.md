# Feature: issue-321-fin-cobertura — coverage end after a baja, by motivo and régimen (OSTEL)
Objective: compute "Fin prestacional" for a dado-de-baja afiliado from a versioned, editable rules table (motivo × régimen) and make `tiene_cobertura` honor it. Issue: https://github.com/I-CORE-TEC/plexo/issues/321 (unblocks #216).
Branch: `juanikitro/issue-321-fin-cobertura` from `origin/qa`. Delivery strategy: ask-on-risk (local work-unit commits; push/PR only when the user asks). Test runner: Django `manage.py test` (docs/PRUEBAS.md), frontend `node --test` (*.test.mjs).

## Specs
Quoted fragments are verbatim from issue #321 (Spanish); everything else is English.

- S1 Rules table: "Tabla de reglas de fin de cobertura, con vigencia desde/hasta: motivo (tabla 02 de OSTEL), régimen, tipo de cálculo («mismo día», «fin de mes», «fin de mes + N meses») y N." Per financiador. Motivo and régimen may be "any". Add calc type `segun_motivo_notificado` for motivo 20. Rules are never mutated in place: an edit closes the current version (`vigente_hasta`) and creates a new one.
- S2 Preload: "Precargar la tabla con las reglas de arriba." Rules (from the issue table):
  - 03 Despido / 04 Renuncia, Relación de dependencia → "Último día del mes de la baja + 3 meses". Also 05 Retiro voluntario, dependencia → same ("05 Retiro voluntario: se trata como 03/04").
  - 09 / 73 / 38, Todos → "Último día del mes de la baja".
  - 02 Fallecimiento, Todos → "El mismo día del fallecimiento".
  - 12 A pedido del titular, Todos → "Último día del mes en que se pidió".
  - 20 Notificación de la empresa, Relación de dependencia → "Según el motivo notificado: despido o renuncia → regla 03/04; fallecimiento → regla 02."
  - Cualquier baja, Monotributo y adherentes → "Último día del mes de la baja, sin extensión de 3 meses".
  - 89: no rule (default applies).
  Preload is an idempotent service exposed as an admin action ("precargar reglas OSTEL" when the table is empty) and used by the demo seeds; no data migration that guesses which production financiador is OSTEL. Default `vigente_desde` 2026-01-01 (parameter).
- S3 Motivo 20: "al registrar la baja, pedir el **motivo notificado** y aplicar su regla." Motivo 20 without motivo notificado is rejected with a validation error.
- S4 "Calcular automáticamente «Fin prestacional» en la ficha. Ya existe separado de «Baja administrativa efectiva»." Computed at baja registration (finalización: UI endpoint and OSTEL import) from the fecha de baja, stored with the rule version applied; shown read-only in the ficha with the rule applied. `fin_prestacional_informado` stays as the financiador-informed value (not overwritten).
- S5 "La regla de derechos (#216) usa el fin prestacional calculado. El grupo familiar hereda el del titular." `tiene_cobertura` and its ORM twins (`q_cobertura`, `derecho_padron`, `expr_derecho_padron`) must stay equivalent: a finalized afiliado is covered on `fecha` iff `fecha <= fin_prestacional` (plus the existing conditions). "Grupo familiar: mantiene la misma cobertura que el titular durante la extensión."
- S6 "Pantalla para que el admin del financiador edite la tabla, con historial de cambios." Write requires financiador admin (`requerir_financiador(..., admin=True)`); changes audited (`services.auditar`); history = all versions with author and dates.
- S7 "Un motivo sin regla cargada → fin de cobertura = último día del mes de la baja, con aviso «motivo sin regla configurada»."
- S8 Precedence (coordinator decision, documented as assumption): (motivo, régimen) > (motivo, any) > (any, régimen) > default S7. Consequence: a monotributista fallecido ends the same day (02 beats the régimen rule) — gap not stated by OSTEL; flag in docs.
- S9 Scope guard (coordinator decision): a financiador with NO rules keeps today's behavior (finalized ⇒ not covered, `fin_prestacional` null). Already-finalized afiliados are not recomputed.
- Acceptance tests (verbatim, each must be an automated test through the public interface):
  - S10 "Dependencia, renuncia (04), baja 15/03 → cubierto el 20/03 y el 25/06; **no** cubierto el 01/07."
  - S11 "Monotributista, cualquier motivo, baja 15/03 → cubierto el 31/03; **no** cubierto el 01/04."
  - S12 "Cambio de O.S. (09, 73 o 38), baja 10/05 → cubierto el 31/05; **no** cubierto el 01/06."
  - S13 "Fallecimiento (02) el 15/03 → **no** cubierto el 16/03."
  - S14 "Baja a pedido (12) solicitada el 05/08 → cubierto hasta el 31/08."
  - S15 "Motivo 20 con motivo notificado «despido», baja 15/03 → mismo resultado que el 03."
  - S16 "Un familiar del titular del primer caso → cubierto el 25/06."
  - S17 "Si cambia la tabla, las bajas anteriores conservan la regla que tenían cuando se dieron."
- S18 Docs: extend docs/funcionalidades/financiadores-cobertura/derechos.md (or a new sibling) with rules, precedence, assumptions, and the OSTEL pending items ("89 Afiliado no aportante", "05 Retiro voluntario", "Ley 23.660 art. 10").

## Tasks
| ID | Specs | Route | Status | Commit |
|---|---|---|---|---|
| T1 | S1, S2, S7, S8, S17 | delegated writer W-BE (parallel units, disjoint surfaces) | in progress | |
| T2 | S3, S4, S5, S9, S10-S16 | delegated writer W-BE (same backend unit as T1: one behavior) | in progress | |
| T3 | S6 (API: W-BE; screen: W-FE) | split by surface: API in W-BE, screen in W-FE | in progress | |
| T4 | S4 ficha UI, S3 motivo notificado UI (W-FE); S18 docs (W-BE) | delegated writers | in progress | |

## Log
- L1 (2026-12-09, user): "Revisa el issue #321, analizalo, planifica su implementacion y orquesta su desarrollo."
- L2 (2026-12-09, coordinator): explored origin/qa. Key facts: `tiene_cobertura` at backend/apps/financiadores/vigencias.py:31 treats any `finalizado_en` as not covered regardless of date; ORM twins at :54/:61/:83. `Afiliado.regimen` (models.py:191) = dependencia/monotributo/pasivo/desempleo/adherente; `titular` FK self (models.py:210). OSTEL tabla 02 lives in `CodigoFinanciador(tabla="02")` (models.py:470, diccionario.py:18). OSTEL import finalizes via `vigencias.finalizar_afiliacion(fecha=FECBAJ, ...)` and keeps raw `MOTIVO` (ostel_prevalidacion.py:32) unmapped. Endpoint `finalizar-afiliacion` views.py:308. Latest migration 0022. Decisions S8/S9 taken by coordinator as reversible assumptions.
- L3 (2026-12-09, user): "cuando termine, crea PR a qa y mergealo" — coordinator pushes the branch, opens the PR to `qa` and merges it after the planner reports done with green checks.
- L3 (2026-12-09, planner): route = two writers in parallel (Writer trigger (a): backend unit and frontend unit, each several files / 100+ lines, disjoint edit surfaces). Baseline `c8ca7a1` (origin/qa). Baseline tests: test_tiene_cobertura + test_vigencias → 59 OK. Tests run in isolated Docker: image `fc321-backend:task`, Postgres `fc321-db`, runner container `fc321-test` (source synced by tar; the `Repos` junction breaks bind mounts and `docker cp`), node container `fc321-node`.
- L4 (2026-12-09, planner design — contract for both writers):
  - Model `ReglaFinCobertura` (models.py): financiador FK PROTECT related_name `reglas_fin_cobertura`; `motivo` Char(40) blank ("" = any; tabla 02 code); `regimen` Char(12) blank, Afiliado.regimen choices ("" = any); `calculo` Char(24) choices `mismo_dia` «El mismo día», `fin_de_mes` «Fin de mes», `fin_de_mes_mas_n` «Fin de mes + N meses», `segun_motivo_notificado` «Según el motivo notificado»; `meses` PositiveSmallInteger default 0 (1..120 only for `fin_de_mes_mas_n`, else 0); `vigente_desde` Date; `vigente_hasta` Date null (exclusive); `motivo_cambio` Char(255); `creado_por` FK user; `creado` auto_now_add; `cerrado_por` FK user null; `cerrado_en` DateTime null; `reemplaza` FK self null. Constraints: one open version per (financiador, motivo, regimen) where `vigente_hasta` is null; meses check; `vigente_hasta > vigente_desde`.
  - Afiliado new fields: `fin_prestacional` Date null; `fin_prestacional_regla` FK ReglaFinCobertura null PROTECT; `fin_prestacional_origen` Char(8) blank choices `regla`/`defecto`/`titular`; `motivo_baja_codigo` Char(40) blank; `motivo_notificado` Char(40) blank. Migration 0023. Not editable via padrón ficha (`CAMPOS_GENERALES`).
  - Rule resolution (S8): version vigente on the baja date (`vigente_desde <= fecha < vigente_hasta`); precedence (motivo, régimen) > (motivo, "") > ("", régimen) > ("", "") > default (fin de mes, origen `defecto`, aviso «motivo sin regla configurada»). Régimen = afiliado.regimen, or titular's when blank. `segun_motivo_notificado`: requires `motivo_notificado` (else ValidationError), resolves the notified motivo's rule with the same régimen and stores THAT rule (motivo_baja_codigo keeps 20). Rule-driven, not hardcoded to "20".
  - S9: financiador with no rules at all → nothing computed (old behavior). No backfill.
  - Family (S5/S16): a familiar whose baja date is within [titular baja date, titular fin_prestacional] inherits the titular's fin/regla with origen `titular`, in both orders (familiar after titular; titular after familiar → propagate to already-finalized familiares in that window). Familiares never dados de baja keep their own vigencia (unchanged).
  - Coverage (S5): finalized afiliado covered on `fecha` iff `fin_prestacional` not null and `fecha <= fin_prestacional` (plus existing conditions). Same in `tiene_cobertura`, `q_cobertura`, `derecho_padron`, `expr_derecho_padron`.
  - API (S6): `GET /api/financiadores/<id>/reglas-fin-cobertura/` (members) → `{"reglas": [...all versions], "motivos": [{"codigo","descripcion"}] (tabla 02 activos), "regimenes": [{"valor","etiqueta"}], "calculos": [{"valor","etiqueta"}], "puede_editar": bool}`; each regla: `id, motivo, motivo_descripcion, regimen, calculo, calculo_etiqueta, meses, vigente_desde, vigente_hasta, vigente, creado_por_nombre, creado, cerrado_por_nombre, cerrado_en, motivo_cambio, reemplaza`. `POST` same URL (admin) `{regla?, motivo, regimen, calculo, meses, vigente_desde?, motivo_cambio}` → 201 regla (with `regla` = new version of that rule). `POST .../cerrar-regla-fin-cobertura/` `{regla, vigente_hasta?, motivo_cambio}`. `POST .../precargar-reglas-fin-cobertura/` `{vigente_desde?}` → `{"creadas": n, "reglas": [...]}`. `POST .../finalizar-afiliacion/` adds optional `fecha`, `motivo_baja_codigo`, `motivo_notificado`. Afiliado/padrón detail serializers add read-only `fin_prestacional`, `fin_prestacional_origen`, `fin_prestacional_aviso`, `fin_prestacional_regla` (summary dict or null), `motivo_baja_codigo`, `motivo_notificado`.
