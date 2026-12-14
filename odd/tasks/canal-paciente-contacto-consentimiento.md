# Canal con el paciente: contacto y consentimiento de comunicaciones

Objective: implement epic #21 / analysis #22 (patient contact + communications consent). Branch: `juanikitro/issue-21-canal-paciente` (from `qa`).
Delivery strategy: ask-on-risk. Test runner: Django `manage.py test` (docker compose `backend` service); frontend `npm run build` + Playwright e2e.

## Specs

Source of truth: issue #22 body plus decision comment https://github.com/I-CORE-TEC/plexo/issues/22#issuecomment-7708971131. Rules quoted verbatim from #22.

- **S1 Models.** «RF1 Modelo `ContactoCiudadano(ciudadano, tipo, valor, verificado, verificado_at, verificado_via, preferido, activo)`.» «RF2 Modelo `ConsentimientoComunicaciones(ciudadano, otorgado, modo, alcance[], tomado_por, institucion, momento, observaciones)`.» Placed in `apps/registros` next to `ConsentimientoDatos` (technical decision; the analysis named a new `apps/pacientes`).
- **S2 Normalization.** «RN1 Contacto normalizado a E.164 al guardar. Inválido = rechazado.» «RF3 Normalización y validación de números (librería de parseo de teléfonos), con país por defecto configurable por institución.» Acceptance: «Dado un número «11 5555-1234» con país Argentina, cuando se guarda, entonces queda `+541155551234` y `verificado = False`.» «Dado un texto «abc», cuando se guarda como celular, entonces se rechaza con mensaje claro.»
- **S3 Contact rules.** «RN2 Un contacto nace `verificado = False`.» «RN3 Un ciudadano puede tener varios contactos; uno `preferido` por tipo.» «RN4 No hay unicidad de número entre ciudadanos» — «Dado dos ciudadanos con el mismo número, cuando se guardan, entonces ambos quedan, cada uno con su verificación.» «Cambio de número: se agrega el nuevo contacto sin verificar; el viejo se desactiva. Nada se borra.»
- **S4 Consent rules.** «RN5 Consentimiento con alcance cerrado: `turnos`, `llamados`, `resultados`. Sin alcance, no hay consentimiento válido.» «RN6 Los consentimientos no se editan: cada cambio es un registro nuevo; el vigente es el último.» «RN7 Revocar es inmediato y total.» Acceptance: «Dado un consentimiento vigente con alcance `turnos`, cuando se registra una revocación, entonces el vigente es la revocación y el anterior queda en el historial.»
- **S5 NN.** «RN8 Pacientes sin documento (NN) no pueden tener contacto verificado ni consentimiento» — «Dado un paciente sin documento, cuando se intenta tomar consentimiento, entonces se rechaza con motivo.»
- **S6 Audit + permissions.** «RN9 Toda lectura de contactos queda en auditoría como el resto de la ficha administrativa.» Capability `padron_admision`, same as the ficha.
- **S7 Ficha UI.** «RF4 Ficha del padrón: sección Contactos y sección Consentimiento de comunicaciones, con historial.» «RF5 Verificación presencial (acción del administrativo) y punto de entrada para verificación por código (E9).» Decisions: communications consent offered in the same step as data consent (two records); default scope «los tres, y el paciente desmarca».
- **S8 FHIR.** «RF6 FHIR: `Patient.telecom` con los contactos activos.» «Dado un ciudadano con contacto activo, cuando se pide su `Patient` FHIR, entonces trae `telecom`.»
- **S9 Seed.** «RF7 Seed: contactos y consentimientos de ejemplo para parte del padrón de demo.»
- **S10 Docs.** «Documentación funcional `docs/funcionalidades/canal-paciente/`.»
- Out of scope (decisions): portal `CuentaPaciente` email untouched; financiador padrón phones/emails not imported; message sending and code delivery (E9).

## Tasks

| ID | Specs | Route | Status | Commit |
|---|---|---|---|---|
| T1 | S1-S6, S8-S10 backend + docs | delegated writer (parallel unit A) | done | see git log |
| T2 | S7 frontend ficha + e2e | delegated writer (parallel unit B) | done | see git log |
| T3 | all | independent verifier (risk items 2, 5) + browser check | done | 05fbda4 |

Route evidence: T1 and T2 are independent units with disjoint edit surfaces (backend/docs vs frontend), each several files, launched together against the API contract in L3.

## Log

- **L1** (2026-12-14) User: «Revisa el issue #21 y decime si podemos avanzar con el» → after review, user: «si» (accept both analysis proposals), then chose «Separados» for portal email and «Ignorarlos» for financiador padrón contacts.
- **L2** Mapping: `/padron/:id` redirects to `/pacientes/:id` (`PacienteDetalle.jsx`); data consent is only taken from the ficha (`ConsentimientoModal` in `PadronDetalle.jsx`), not at admission, so "same step" = the ficha consent step. `phonenumbers` not installed; `Institucion` has no country field.
- **L3** API contract (shared by T1/T2):
  - `GET/POST /api/contactos-ciudadano/?ciudadano=<id>`; `PATCH /api/contactos-ciudadano/<id>/` only `preferido`, `activo` (activo can only go true→false); `POST /api/contactos-ciudadano/<id>/verificar/` body `{"via": "mostrador"}`. Item: `{id, ciudadano, tipo: "celular"|"correo", valor, verificado, verificado_at, verificado_via: ""|"mostrador"|"codigo", verificado_por_nombre, preferido, activo, creado}`. Errors: 400 `{"valor": ["…"]}`, 400 `{"detail": "…"}` for NN/inactive verify.
  - `GET/POST /api/consentimientos-comunicaciones/?ciudadano=<id>` (no update/delete). Item: `{id, ciudadano, otorgado, modo: "escrito"|"verbal"|"digital", alcance: ["turnos","llamados","resultados"], tomado_por_nombre, institucion, momento, observaciones}`. Revocation: `otorgado=false`, `alcance=[]`. Errors 400 `{"alcance": […]}`, `{"ciudadano": ["…sin documento…"]}`.
  - `GET /api/ciudadanos/<id>/` adds `consentimiento_comunicaciones`: `null` or `{id, otorgado, modo, alcance, momento}` (latest row).
- **L4** (2026-12-14) T2 done by writer: `CanalPaciente.jsx` (new), `PadronDetalle.jsx`, `e2e/canal-paciente-ui.spec.js`, `pacientes-ui.spec.js` mock, `playwright.issue111.config.js`; build OK, Playwright 12/12 (mocks, system Chrome, claro project). Writer choice: in the data-consent modal the "also communications" checkbox starts unchecked, scopes inside start all checked.
- **L5** Incident: the grayling worktree is shared with a live #216 session (financiadores files, `odd/tasks/issue-216-cierre-fin-cobertura.md`). Heads were identical (ab4fc43), so the worktree was switched back to `juanikitro/issue-216-completion-orchestration`; this feature's files move to a dedicated worktree on `juanikitro/issue-21-canal-paciente` once T1 returns. Never commit #216 files here.
- **L6** T1 done by writer: S1-S6, S8-S10. `phonenumbers==9.0.45`; "11 5555-1234"/AR → `+541155551234` natively (pinned by test). Two guard registrations added outside the original surface and accepted by the parent: `backend/apps/admin_alcance.py` (RUTA_INSTITUCION) and `backend/apps/simulacion/contexto.py` (FK-to-Usuario classification). Serial full suite 3949 tests: 2 failures, both fixed afterwards (guard tests); `--parallel 4` crashed with a pickling TypeError (unproven vs base). The #216 session committed its own work on its branch and left this worktree; the L5 move was not needed.
- **L7** T3: independent verifier — S1-S10 PASS, no blockers; full suite `--parallel 4` with tblib: 3940 tests, only 5 env errors (missing repo-root files in its copy; pass when present). The pickling crash reproduces on baseline ab4fc43 without tblib (environmental). Verifier probes committed as `tests_canal_paciente_seguridad.py` (41 tests with the writer's, green in the stack). Real browser journey against seeded stack (guardia.adm, patient 61): invalid number rejected inline, `11 4444-9876` → `+541144449876`, counter verification (DB: verificado_via=mostrador, verificado_por set), grant verbal with two scopes, revocation + history, audit rows for contactociudadano/consentimientocomunicaciones; mobile 390px without horizontal overflow; modal opens with Enter, Tab order Cerrar→Modo→Turnos, Escape closes. Non-blocking notes: front treats only empty documento as NN (other NN markers get the backend 400 message); FHIR telecom guarded by `registros` capability.
- **L8** (2026-12-14) User: «testealo de punta a punta, mergealo y pasa el issue a in qa». Merged latest `qa` (e471658) into the branch without conflicts; `makemigrations --check` clean; feature + FHIR + simulacion tests green on the merged tree. End-to-end on a fresh seeded stack: data consent + communications consent registered in the same modal step (two POSTs 201; DB: data verbal granted, communications verbal `['turnos','llamados']`); NN patient: communications consent button disabled, counter verification disabled, API returns 400 with the NN reason; contact deactivation keeps the row (`activo=False`) under "Ver contactos inactivos"; FHIR `Patient/61` returns `telecom` (phone mobile rank 1 + email), patients without active contacts omit it.
