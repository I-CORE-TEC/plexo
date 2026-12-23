# #389 Auditoría: medicamentos de alto costo y prótesis, pase a Compras al cerrar

Objective: with the area circuit in use, medication/prosthesis/orthosis requests always go through Auditoría Médica and the purchase case is created at administrative closing. Branch `juanikitro/issue-389-auditoria-compras-al-cerrar` (base `qa`). Delivery: single PR. Runners: `manage.py test apps.financiadores`, `node --test` (frontend pure logic), `npm run build`.

## Specs

- S1 «Estos tipos de pedido se derivan siempre a Auditoría Médica.» (R9: «medicamentos de alto costo y prótesis siempre a Auditoría Médica»).
- S2 «Al dictaminar «autorizar»: marca de recupero (sí o no, con resolución) y marca de Gerencia obligatorias, como ya pide #361.» (R18).
- S3 «Mover la creación del caso de compra del momento de aprobar al momento de cerrar (#383). Si la marca de Gerencia está puesta, el caso se crea después de la aprobación de Gerencia.»
- S4 «Si se rechaza, cierre con nota de negativa, sin caso de compra.»
- S5 Acceptance: «Una prótesis autorizada por Auditoría Médica no crea el caso de compra hasta el cierre administrativo.» · «Con marca de Gerencia, el caso de compra se crea sólo después de que Gerencia aprueba.» · «Los criterios de aceptación de #361 siguen cumpliéndose.»

### Assumptions (to confirm with OSTEL)

- A1 Without the circuit in use (no Auditoría Administrativa designated) the single-step approval of #361 stays as is.
- A2 With the circuit in use, Auditoría Administrativa may still observe or reject these requests in one step (administrative control); only «aprobar» requires Auditoría Médica.
- A3 (dropped) F5: «Si los autoriza, no se elige prestador». The DB constraint `fin_autorizacion_aprobada_con_prestador` requires a provider on every approved request; relaxing it is a data-integrity change outside scope. Ticket-origin purchase requests still choose a provider before closing (documented limitation).
- A4 Gerencia approves the medical dictamen as is: its quantity and validity must match Auditoría Médica's (to change them, reject or return).
- A5 For these types the generic «derivar a Gerencia» is replaced by the Gerencia mark on «autorizar».

## Tasks

| ID | Specs | Route | Status | Evidence |
|---|---|---|---|---|
| T1 Backend: derivation guard, dictamen with purchase data + Gerencia mark, Gerencia step, closing creates cases | S1-S5 | inline | done | RED 9/11 → GREEN 11/11 `test_circuito_compras` |
| T2 Frontend: dictamen form with purchase data, destinations filtered, Gerencia prefill, one-step hides approve | S1-S3 | inline | done | node --test 11/11, `npm run build` OK |
| T3 Docs + atlas check + screenshots | S1-S5 | inline | done | atlas build OK, 7 PNG in capturas/issue-389 |

## Log

- L1 (2026-12-21) User: `/issue-solver [#389](https://github.com/I-CORE-TEC/plexo/issues/389)`.
- L2 Analysis: #383 left explicit guards («El pase a Compras al cerrar llega con #389») in `dictaminar`/`resolver_gerencia`. Purchase data is stored on the authorizing dictamen (`DictamenAutorizacion.compra`, JSON) and materialized into `PedidoCompraAutorizado` + `CasoCompra` at `cerrar`, so a returned-and-redictated request never leaves stale purchase rows.
- L3 Adjacent fix: exact retry of `dictaminar` after success returned 400 (#383), because the area was read from the moved request. Now it is taken from the original event.
- L4 Browser journey (Orca isolated tab, synthetic OSTEL demo, local :5389 → plexo-389 backend): one-step offers only Observar/Rechazar; derive offers only Auditoría Médica; Médica authorizes with purchase data + Gerencia mark → stage Gerencia, 0 cases; Gerencia sees read-only dictated quantity/validity → cierre, 0 cases; Administrativa closes → aprobada and 1 case «Por cotizar», requiere_gerencia=True. Mobile 390 px readable.
- L5 Independent verifier (sonnet, Risk: item 2 — one-step permission guard): S1–S5 PASS, no blockers. Probe turned into regression test (retry with other body, clinical data absent from event peticion and detail). Spot-check 53 tests OK. RDD globally off: no native review.
