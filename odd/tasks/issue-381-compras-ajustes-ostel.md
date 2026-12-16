# Issue #381 — Compras: ajustes acordados con OSTEL (11/12 y 15/12)

Objective: align Compras with OSTEL's decisions (quotes minimum per funder 0–5, Gerencia only by Auditoría mark, mandatory choice reason, supplier IIBB/contacts, AE PDF payment + authorizer).
Branch: `feat/issue-381-compras-ajustes-ostel` (base `qa`). Delivery: `single-pr`. Runner: Django `manage.py test` in disposable container (`/tmp/plexo381-run.sh`, SQLite).

## Specs

- **S1 Presupuestos.** "la cantidad mínima es un parámetro por obra social, de 0 a 5. Se quita el mínimo fijo de 3. En urgencias o con droguería ya contratada puede no pedirse ninguno."
  AC: "Con el parámetro de presupuestos en 0, se puede elegir proveedor sin cargar presupuestos. Con el parámetro en 3 y solo 2 cargados, pide motivo."
  Design: `ParametrosCompras.minimo_presupuestos` accepts 0..5 (default stays 3 for existing funders). When no quote is loaded, Compras chooses a supplier directly informing total/plazo/modalidad; a `PresupuestoCompra(directo=True)` without PDF is created and selected. Below the minimum (and not urgent/amparo) the existing exception reason is required.
- **S2 Gerencia.** "el pase a Gerencia no depende del monto. Lo decide Auditoría según el caso. Se quita la aprobación por monto."
  AC: "Una compra de cualquier monto sin la marca de Gerencia de Auditoría no pide aprobación. Con la marca, sí."
  Design: `umbral_gerencia` removed. New `CasoCompra.requiere_gerencia`, set by Auditoría Médica when approving the purchase request (applies to every period) and editable per case by Auditoría while «Por cotizar» without an open selection (history event). Selection goes to Gerencia only when the mark is on (`SeleccionCompra.requiere_por_auditoria`). Assumption: choosing a non-cheapest quote no longer sends to Gerencia by itself; it is justified with S3's reason (`requiere_por_precio` remains informative).
- **S3 Motivo de elección.** "se registra siempre, de una lista (precio, rapidez, stock, farmacia cercana, otro con texto), no solo cuando faltan presupuestos."
  AC: "No se puede elegir proveedor sin indicar el motivo de elección."
  Design: `SeleccionCompra.motivo_eleccion` (choices) + `motivo_eleccion_detalle` (required for «otro»).
- **S4 Firma.** "la OC y la AE las firma el responsable de Compras. Queda registrado por usuario y logs, sin firma digital."
  AC: "El historial del caso conserva quién emitió la OC y la AE."
- **S5 Proveedor.** "sumar ingresos brutos y contactos por área (presupuesto, facturación, tesorería). Sumar la modalidad \"cuenta corriente\" además de \"pago anticipado\"."
  AC: "El proveedor guarda ingresos brutos y al menos un contacto por área, y admite la modalidad \"cuenta corriente\"."
  Design: `Proveedor.ingresos_brutos`, `Proveedor.contactos` (JSON list `{area, nombre, telefono, correo}`). «Cuenta corriente» already existed (verified, covered by test).
- **S6 Autorización de entrega.** "el PDF muestra la forma de pago y quién autorizó."
  AC: "El PDF de la AE incluye la forma de pago y el usuario que autorizó."

## Tasks

| ID | Specs | Route | Status | Commit |
|---|---|---|---|---|
| T0 | S1–S5 | inline (planner, migration = high-risk item 1) | done | 114c75e, 69257d8 |
| T1 | S1, S2, S3 | delegated writer A (parallel) | done | 114c75e |
| T2 | S5 | delegated writer B (parallel) | done | 646fc1e |
| T3 | S4, S6 | delegated writer C (parallel) | done | 6f8d8a0 |
| T4 | docs + issue + PR | inline | in progress | 73af1ef |

Route evidence: T1–T3 are independent units with disjoint edit surfaces launched together (Writer trigger (a)); user's Layered delegation sends code writing to cheap-tier writers.

## Log

- L1 (2026-12-16, user): "Analiza el issue [381 ](https://github.com/I-CORE-TEC/plexo/issues/381). Haz un plan para su implementacion y orquesta su desarrollo. Documenta todo lo necesario en el issue. Al terminar crea un PR y analizalo, dejalo listo para mergear /goal"
- L2: T0 model changes + migration `0033_compras_ajustes_ostel`. Baseline after T0: Compras tests fail on removed `umbral_gerencia` (expected, fixed by T1).
- L3: Writers A/B/C done. Focused suites green (test_ordenes_compra, test_compras, test_proveedores, test_entrega_compra, factura, surge, portal: 184 OK). Frontend: vite build, `npm run auditar`, `node --test` financiadores (18 pass).
- L4: Peer session (#380) reported the rolling-migration check flagging 0033 (RemoveField + NOT NULL without db_default). Fixed expand-only: `umbral_gerencia` column kept unused, `db_default` on new columns (69257d8). `apps.auditoria.test_migraciones_rolling_aud035` OK.
- L5: Browser journey (Orca, synthetic seed): parameters 0..5, Auditoría mark toggle + history, direct choice with reason (with mark → En aprobación; without → habilitada, OC emitted), supplier IIBB + 3 contacts persisted, AE PDF shows forma de pago + «Autorizada por». Mobile 390px without overflow. Pre-existing: empty user name prints blank authorizer.
- L6: Local test env must mirror CI (Postgres 16, no DEBUG, collectstatic, requirements-ci); DEBUG/SQLite produced false accounts failures that also fail on base.
