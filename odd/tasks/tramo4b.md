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
| T1 | S9-S14 | Permissions P1-P4 + compose | inline strong tier (high-risk item 2) + verifier | pending | |
| T2 | S2 | Remove free-text obra social | inline strong tier (high-risk item 1) + verifier | pending | |
| T3 | S3-S5 | Weighted average, costable facts, internación by hours | delegated writer | pending | |
| T4 | S6 | Credit balance | writer + planner review + verifier (item 1) | pending | |
| T5 | S7 | Donations category | delegated writer | pending | |
| T6 | S8 | Postmark email config + docs | delegated writer | pending | |
| T7 | S1 | Validation, promotion, comments, statuses | inline | pending | |

## Log

- L1 (2026-12-04, user): "listo ya respondi" + decisions table (see Specs, verbatim option texts).
