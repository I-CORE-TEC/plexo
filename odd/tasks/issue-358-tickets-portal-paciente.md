# Ticketera: tickets desde el portal del paciente — issue #358 (épica #345)

Objetivo: el afiliado carga y sigue sus tickets desde `/mi`, sin pasar por la mesa de entradas.
Rama: `juanikitro/issue-358-tickets-portal-paciente` desde `qa` (`3c5369b`). Entrega: `single-pr` contra `qa`; push, PR y merge son decisiones del usuario.
Pruebas: backend `python manage.py test apps.ticketera apps.portal` (Django runner, contenedor); frontend `node --test`, `npm run build`, Playwright `playwright.portal.config.js`.

## Specs

### Issue (texto literal)

- S1. “Alta de ticket desde el portal del paciente, con tipo de solicitante «afiliado» y los motivos que le corresponden.”
- S2. “«Mis tickets» y detalle en el portal: estado, comentarios visibles, adjuntos y respuesta cuando el área pide un dato.”
- S3. “Resolver cómo se liga la cuenta del portal con el solicitante del ticket y a qué obra social pertenece.”
- S4. “El afiliado solo ve sus propios tickets y nunca comentarios internos.”
- S5. “El ticket cargado desde el portal llega al área según el motivo, igual que los del core.”
- S6. “Tests de API con la sesión del portal y recorrido de UI.”
- Fuera de alcance: “Acceso propio para prestadores y terceros, y consulta pública sin login.”
- Depende de: “Validación del afiliado contra el padrón (pendiente de definición en #345).”

### Diseño (decisiones del agente, reversibles; ver L2)

- S7 (vínculo, resuelve S3). Solo cuentas con identidad validada (`IdentidadValidada`). La obra social sale de la cobertura vigente del documento validado, con la misma regla que `CoberturaView`: `afiliados_vigentes()` filtrado por `patron_documento(cuenta.documento)` y plan activo o sin plan. Se puede cargar un ticket solo en un financiador donde hoy hay cobertura vigente. Los tickets ya cargados se siguen viendo aunque la cobertura termine. Ninguna vista recibe ids que no sean del paciente; lo ajeno responde 404.
- S8 (modelo). `Ticket.cuenta_paciente` (FK `portal.CuentaPaciente`, nulo); `Ticket.creado_por` pasa a nulo; exactamente uno de los dos (CheckConstraint). Igual para la autoría de `ComentarioTicket` (`autor` / `autor_paciente`), `EventoTicket` (`actor` / `actor_paciente`) y `AdjuntoTicket` (`subido_por` / `subido_por_paciente`). Canal nuevo `portal` («Portal del paciente»). Tipo de solicitante `afiliado`. Solicitante: nombre y apellido validados, `DNI <documento>`, email de la cuenta. Migración sin cambio de datos existentes.
- S9 (reglas en `motor.py`). `crear_desde_portal` (motivo activo del financiador que admite `afiliado`, área del motivo, estado Recibido, número del contador, evento `alta`). `comentar_desde_portal`: solo su ticket, nunca interno, no en Solucionado; si estaba Esperando un dato tuyo → En análisis. El lado área opera estos tickets igual que los del core.
- S10 (API `/api/mi/tickets/`). `GET contexto/` → `{financiadores:[{id,nombre,motivos:[{id,nombre}]}], adjuntos:{max_bytes,extensiones,max_por_envio}}`. `GET` → `{tickets:[item]}`; item `{id,codigo,estado,estado_etiqueta,financiador:{id,nombre},motivo:{id,nombre},area:{id,nombre},creado,actualizado,cerrado,esperando_respuesta}`. `POST` multipart `financiador, motivo, descripcion, archivos*` → 201 detalle. `GET <id>/` → item + `descripcion, adjuntos:[adj], comentarios:[{id,lado:"afiliado"|"obra_social",autor,texto,es_pedido_dato,creado,adjuntos:[adj]}], acciones:{comentar}`; `adj={id,nombre,tamano,content_type,creado}`. `POST <id>/comentarios/` multipart `texto, archivos*` → detalle. `GET adjuntos/<id>/` → archivo. Errores `{detail, codigo}`. Al afiliado no se le muestran nombres del personal: `autor` es «Vos» o el nombre de la obra social.
- S11 (pantallas `/mi`). Fila «Mis consultas y reclamos» en Inicio; `/mi/tickets` (lista), `/mi/tickets/nuevo` (obra social si hay más de una → motivo → descripción → adjuntos; al guardar muestra el número), `/mi/tickets/:id` (estado, aviso destacado si el área pidió un dato, hilo, responder con adjuntos). Móvil, escritorio y teclado.

## Tasks

| ID | Specs | Ruta | Estado | Commit |
|---|---|---|---|---|
| T1 | S1, S3-S5, S7-S10 | inline (alto riesgo: ítems 1, 2 y 3) | hecho: RED (endpoints inexistentes) → GREEN `apps.ticketera` 300 OK; suite completa 4083 OK + OpenAPI | `befd18e` |
| T2 | S2, S6, S11 | writer delegado en paralelo (frontend, contrato S10) | hecho: build, auditar, e2e portal 76 OK, ticketera 14/14 | `f3f925b` |
| T3 | S6 | inline: recorrido real en navegador + docs | hecho: recorrido Orca + docs | `befd18e` (docs) |

## Log

- L1 (2026-12-18, pedido): `/issue-solver I-CORE-TEC/plexo#358`.
- L2 (2026-12-18). La validación contra el padrón figura «pendiente de definición» en #345. Se usa la regla que el portal ya aplica en «Mi cobertura» (cobertura vigente por documento validado) porque es la única fuente de pertenencia existente y no inventa otra; si #345 define algo distinto, se cambia en un solo helper. Se descartó crear un `Usuario` sombra por cada cuenta del portal: mezclaría dos sistemas de sesión y abriría un acceso al core. Atlas: sin impacto (ninguna ruta vigilada de F1/F4 cambia).
- L3 (2026-12-18). Implementación. Backend inline; frontend con un writer en paralelo contra el contrato S10. Hallazgos del propio cambio, corregidos: (1) el canal nuevo `portal` habría aparecido como opción en el alta a nombre de terceros del core → se excluye en `TicketeraTicketCrearSerializer` y en `NuevoTicket.jsx`; `contexto.canales` lo sigue listando para la etiqueta del detalle (contrato aditivo, test de forma actualizado). (2) `test_modelo.RellenoSinReferenteTests` leía con el modelo actual después de migrar a 0003 → ahora usa el modelo histórico. (3) colisión de `operationId` en OpenAPI → ids explícitos. Se extrajo `afiliaciones_de` de `CoberturaView` para que «Mi cobertura» y los tickets usen la misma regla.
- L4 (2026-12-18). Recorrido real (Orca, backend `plexo-358` + Vite): login del afiliado sembrado → lista vacía → alta con PDF (T-00001, Atención al afiliado, tipo afiliado) → lado área toma, deja nota interna y pide un dato → el afiliado ve el aviso, no ve la nota ni nombres del personal → responde solo con teclado con adjunto → vuelve a En análisis → el detalle del core muestra canal y «Cargado por». Escritorio y móvil 375px. Un primer envío dio 500 por permisos del volumen `media` creado como root por el seed que corrí con `exec`; entorno, no código. El e2e del core `ticketera.spec.js` falló una vez una prueba bajo carga y pasó 14/14 en dos corridas siguientes (intermitente).
- L5 (2026-12-18). La suite completa encontró una regresión del cambio: `test_admin_lecturas_auditoria172` exige que todo admin de un modelo con FK a datos de pacientes audite lecturas; `Ticket` y `EventoTicket` ahora apuntan a `CuentaPaciente` → `TicketAdmin` y `EventoTicketAdmin` usan `LecturaAuditadaAdmin`. Verificador independiente (lectura + 26 tests del portal + `makemigrations --check`): sin bloqueos; S11 no lo revisó (cubierto por e2e y recorrido real). Nota aceptada: revertir 0005 falla una vez que existen tickets del portal (las columnas vuelven a NOT NULL); es esperable y no se agrega una migración inversa con pérdida de datos.
- L6 (2026-12-18). Suite completa estilo CI (collectstatic, `spectacular --fail-on-warn`, `test --parallel 2`, repo entero montado): 4083 OK (1 skip). Commits: `befd18e` backend + docs, `f3f925b` frontend. Próximo paso: push y PR contra `qa` son decisión del usuario. Mirror de Engram pendiente (el hook rechazó la escritura).
- L7 (2026-12-18). Usuario: "arregla los merge conflicts y mergea, despues move el issue a in qa". Integración de `qa` (#367 variante para instituciones, #383/#385 auditoría): la migración pasa a `0006_tickets_portal_paciente` sobre `0005_bandeja_institucion`; el portal pasa organizaciones (`org.de`) a `_siguiente_numero`, `motivos_para` y `adjuntos.guardar`, que ahora reciben `Organizacion` y no ids; docs fusionadas (el portal y la variante para instituciones ya no figuran como pendientes). `apps.ticketera` + `apps.portal` + matriz #172: 472/473 OK; la única falla (`CorreoTests.test_settings_del_correo_segun_el_entorno`) es del entorno compose local (`RENAPER_MODO=simulado` + `ENTORNO=produccion`), ajena al cambio. `makemigrations --check`: sin cambios.
