# #508 · Módulo Reintegros (afiliado y financiador)
Rama `juanikitro/issue-508-reintegros-mockups` · base `qa` (`b292b6d6`) · entrega `ask-on-risk`; push y PR requieren autorización.
Verificación: `python manage.py test` en Docker sobre PostgreSQL 16; `node --test` y build del frontend; recorrido en Orca con datos sintéticos.

Especificación visual y funcional: `docs/mockups/ostel-reintegros-v1.html` (P1–P9, F1–F3).

## Specs

- S1. Circuito: «1. Solicitud del afiliado 2. Mesa de Entradas 3. Auditoría administrativa, que puede derivar a auditoría médica o a gerencia 4. Autorización 5. Liquidación (valorizar y cerrar) y pase a Tesorería. Una vez autorizado, pasa solo a Liquidaciones.»
- S2. «Cada paso puede pedir documentación o rechazar, siempre con motivo.»
- S3. «El rechazo vuelve a Mesa de Entradas con el motivo y se notifica al afiliado (por ejemplo, por mail).»
- S4. «La evaluación de patología y medicación la hace solo un médico.» Las demás áreas ven el resultado, no la patología.
- S5. «El afiliado se valida contra el padrón.»
- S6. «La solicitud lleva motivo del reintegro, certificado de CBU, indicación médica y factura. Cada adjunto va identificado con su nombre y algunos son obligatorios.»
- S7. «Se aceptan fotos y PDF. Mostrar un aviso que pida fotos de buena calidad: lo ilegible se rechaza en la primera instancia.»
- S8. «El afiliado acepta los términos con un botón, que vale como firma.»
- S9. «Al autorizar se genera un documento de autorización con los datos clave.»
- S10. «el afiliado carga solo los datos básicos de la factura. CAE, punto de venta, CUIT del emisor y validación QR/ARCA los completa un administrativo o auditor.» (tentativo; sin integración QR/ARCA)
- S11. Pantallas del afiliado: «P1. Nueva solicitud», «P2. Confirmación con número de trámite», «P3. Mis reintegros: estado, motivo de rechazo y pedido de documentación».
- S12. Pantallas de la obra social: «P4. Bandeja de Reintegros con filtros por estado», «P5. Detalle en Mesa de Entradas: control de adjuntos y de padrón», «P6. Auditoría administrativa: datos fiscales de la factura y acciones aprobar, pedir documentación, rechazar o derivar», «P7. Auditoría médica: indicación, patología y dictamen», «P8. Autorización y documento generado», «P9. Liquidación: valorización, cierre y pase a Tesorería».
- S13. «Reintegros y Liquidaciones (pago a prestadores) son dos módulos separados: no mezclarlos.» Aislamiento por financiador, historial y acceso clínico auditado (#148).

## Valores provisorios (supuestos reversibles; el cliente no respondió)

Las reglas viven en `backend/apps/reintegros/reglas.py`.

- D1: factura, indicación médica y certificado de CBU obligatorios.
- D2: el importe reconocido es manual, mayor a cero y no supera la factura; sin topes.
- D3: sin plazos. D4: titularidad del CBU sin control automático; aviso.
- D5: una factura repetida avisa, no bloquea. D6: CAE manual.
- D7: derivación a Gerencia manual; autoriza quien tenga la designación «Autorización de reintegros».
- D8: texto provisorio, versionado y rotulado. D9: nombres del mockup.
- D10: completa Auditoría administrativa. D11: el rechazo cierra el trámite; se puede presentar otro.
- D12: correo sin datos de salud ni motivo, más el portal.
- D13: sólo la afiliación vigente propia; sin familiares.
- D14: Mesa puede rechazar o pedir otro archivo; no pasa a auditoría un documento sin leer.
- D15: el circuito termina al llegar a Tesorería; no registra pagos.
- El módulo se habilita en un financiador cuando designa Mesa de reintegros.

## Tasks

- [x] T1 · S1–S10, S13 · dominio, permisos, API del financiador y del portal · inline · `a7e0e968` · Risk: items 1, 2, 3, 4
- [x] T2 · S5–S8, S11 · pantallas del afiliado P1–P3 · writer paralelo · `34182c0b` · Risk: none
- [x] T3 · S12 · pantallas del financiador P4–P9 y designaciones · writer paralelo · `d0b8e03f` · Risk: item 3
- [x] T4 · maqueta `ca7b6252`, datos demo `5eefdde9`, documentación, atlas, recorrido en Orca y verificación independiente · inline

## Log

- L1: `/issue-solver [#508](https://github.com/I-CORE-TEC/plexo/issues/508)`
- L2 (2026-12-23): `aunque el issue hable de prototipos, quiero que materialices los mockups en la app. planifica su implementacion y orquesta el desarrollo. utiliza /issue-solver`
- L2 reemplaza el límite del issue «No se implementa la funcionalidad». Push, PR y despliegue siguen sin autorización.
- Diseño: app propia `apps.reintegros` según el patrón de `apps.surge`. Tres designaciones nuevas en `MembresiaFinanciador` (Mesa, Autorización y Liquidación de reintegros); se reutilizan Auditoría Administrativa, Médica y Gerencia.
- Verificación independiente: seis bloqueantes (NUL en el nombre, «otro» ilegible sin salida, documentos no pedidos, CBU nuevo sin aplicar, aprobación con documentos sin leer, PDF sin auditar). Corregidos en una tanda. La revisión posterior los dio por cerrados y encontró tres huecos en los arreglos; se corrigieron con pruebas RED → GREEN y sin otra revisión independiente.
- Decisión: una factura o un CBU nuevos borran sus datos fiscales. Si llegan después de auditar, vuelven a Auditoría administrativa y exigen otra autorización; la anterior queda guardada y sin vigencia.
- El recorrido en Orca encontró: pérdida de foco al corregir un error (`Field` cambia de envoltorio; se agregó `estable` sólo para Reintegros), aviso de error que no se iba en el alta y un 404 en inglés. Corregidos.
- Evidencia: suite backend completa 4268 OK (antes de los tres últimos arreglos, que sólo tocan `apps.reintegros`); `apps.reintegros` 41/41; `makemigrations --check` y `spectacular --fail-on-warn` sin avisos; unitarias 35/35; Playwright portal 82/82 y financiador 95/96. El caso restante venció por tiempo con la máquina cargada y pasó 5/5 al repetirlo.
- Atlas: F1 y F4 sin impacto. Reintegros es un circuito aparte; no cambia cobertura, copago ni autorizaciones. Declararlo en el PR.
- RDD desactivado globalmente: sin revisión nativa. Tamaño: unas 5200 líneas; la estrategia de PR se define al publicar.
- Pendiente: autorización para push y PR.
