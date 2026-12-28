# #387 Auditoría: prestador sugerido, cierre y comprobante
Objective: I-CORE-TEC/plexo#387 (epic #382, F3, P3, P4, R13–R16, D5, D6, D11). Branch `juanikitro/issue-387-auditoria-prestador-comprobante` (base `qa` @ 2f49527). Delivery: `single-pr` against `qa`; renumber the migration if a sibling (#386, #388–#391) merges first.
Runners: Django `manage.py test` in a disposable container (SQLite settings `config.settings_financiadores_test`, PostgreSQL 16 for locks/constraints); frontend `node --test`, `npm run build`.

## Specs
- S1 "Sugerencia de prestadores con convenio activo y arancel vigente para la prestación, ordenados por cercanía al domicilio del afiliado y después por arancel. Si no hay en la zona, ampliar y avisarlo. Si no hay datos de zona, lista completa."
- S2 "Elegir uno que no sea el primero exige motivo de la lista. Al elegir se completan `institucion` y `convenio`."
- S3 "Cierre por Auditoría Administrativa: pasa a `aprobada` (o `rechazada`) con cantidad y vigencia (desde la solicitud + parámetro)."
- S4 "Comprobante PDF AUT-AAAA-NNNN correlativo por financiador y año, con los datos de la sección F3. Nota de negativa con motivo administrativo, sin datos clínicos."
- S5 "Publicar comprobante o negativa en el ticket del afiliado y enviar por correo si tiene."
- S6 "Autorizaciones emitidas consultables para Liquidaciones (número, prestador, prestaciones, cantidad, vigencia)."
- Acceptance:
  - A1 "Para un afiliado con domicilio cargado, la lista muestra primero el prestador más cercano con convenio."
  - A2 "Elegir el segundo sin motivo no se permite."
  - A3 "El cierre genera AUT-2027-0001 y el siguiente AUT-2027-0002; el PDF tiene todos los campos de F3."
  - A4 "La nota de negativa no incluye texto clínico."
  - A5 "El comprobante aparece en el ticket del afiliado."
- F3 comprobante fields (doc v2): "número, fecha de solicitud y de autorización, afiliado (nombre, documento, número, plan), prestaciones con código del nomenclador y cantidad autorizada, prestador e institución, coseguro a cargo del afiliado si corresponde, vigencia, observaciones para el prestador y usuario que autorizó."
- Assumptions (reversible, D6 pending OSTEL):
  - "Cercanía" = zone match. The afiliado's zone is the financiador zone (#385 `ParametrosAuditoria.zonas`) whose name matches the afiliado `localidad` or `partido` (accent/case-insensitive). There are no afiliado coordinates nor geocoding, so no km distance. Order: prestadores in the afiliado's zone, then the rest (aviso "ampliada"), each tier by arancel ascending.
  - "Arancel vigente" = `cobertura.arancel_aplicable` for the prestador's hospital prestación linked to the `comun` (`VinculoPrestacion`). Prestadores without it are not suggested.
  - Choice motive list = `motivos["eleccion_prestador"]` (#385) plus "Otro" with mandatory text.
  - Comprobante/negativa is emitted for every solicitud that ends `aprobada`/`rechazada` (any origin), so Liquidaciones sees all. Ticket publication and email only when the solicitud has a ticket (`pedido.ticket`); email only if the afiliado has `email`.
  - Negativa motive = the rejection motive from the list (dictamen) or, when absent, the Administrativa closing motive; never the dictamen free text, diagnosis or prescription.
  - Year of AUT number = emission date year.

## Tasks
- T1 [S1, S2, A1, A2] Backend: `prestadores_sugeridos(solicitud)` + `elegir_prestador` service, API `prestadores-sugeridos/` and `elegir-prestador/`, tests. Route: inline. Status: done (6ba63f7).
- T2 [S3–S6, A3–A5] Backend: `ComprobanteAutorizacion` + sequence, emission on aprobada/rechazada, PDF, ticket comment with PDF + email, R15 vigencia from `pedido.fecha_solicitud`, API `comprobante/` and `emitidas/`, tests. Route: inline (Risk: item 1 migration, item 4 numbering concurrency). Status: done (6ba63f7, da81e14).
- T3 [S1, S2, S6, A5] Frontend: prestador picker + motive modal in DetalleAutorizacion, comprobante download, "Autorizaciones emitidas" page. Route: delegated writer (context backstop, after T1/T2 contract). Status: done (be17e3e + issued-list fix).
- T4 [all] Docs, atlas F4 check, browser evidence, issue note, PR. Route: inline. Status: done (10c672a + evidence commit).

## Log
- L1 (2026-12-21) User request: "/issue-solver [#387](https://github.com/i-core-tec/plexo/issues/387)"
- L2 Dependencies #383 (PR #398), #384 (PR #395), #385 (PR #394) are merged in qa. #386 is open and may run in parallel (migration renumber risk).
- L3 Existing hooks: `autorizaciones.efectos_resolucion` runs after `resolver` and `circuito_autorizaciones.cerrar`; numbering pattern `SecuenciaOrdenCompra`; PDF helper `apps/documentos_pdf.pdf_una_pagina`; ticket comment `ticketera.motor._comentario` + `ticketera.adjuntos.guardar`.
- L4 T1/T2 RED→GREEN observed (404s, then 18 OK). SQLite suites financiadores+ticketera+simulacion+portal: 1734, 3 known Postgres-only errors. PostgreSQL 16: 542 OK, makemigrations --check clean.
- L5 Independent verifier (sonnet): S1–S6 and A1–A5 met, no blockers. Three non-blocking findings fixed in da81e14 with RED→GREEN tests: clinical dictamen text in voucher observations, voucher 404 after the agreement closed, unguarded email send.
- L6 Browser journey (Orca, isolated profile, synthetic Postgres demo): order, mandatory motive, keyboard, AUT-2026-0001 PDF with F3 fields, denial with no clinical data, ticket comments and panel, issued list desktop/mobile. Fixed on the issued list: search icon alignment, number wrapping, pagination label. Not exercised in the browser: the Médica dictamen circuit path (covered by tests).
- L7 Migration 0037 collides with #386's 0037; renumber at merge time (the #386 session suggested 0038).
