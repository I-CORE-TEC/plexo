# Auditoría: etapas y circuito entre áreas — issue #383 (épica #382)

Objetivo: cada `SolicitudAutorizacion` muestra en qué área está, pasa entre Administrativa, Médica, Odontológica, Servicio Social y Gerencia, y la cierra Auditoría Administrativa. Cambio aditivo sobre el circuito existente.
Rama: `juanikitro/issue-383-auditoria-etapas-circuito` desde `qa` (`3c5369b`). Entrega: un PR contra `qa` (`single-pr`), rebase sobre `qa` antes de abrir; migración renumerada si choca con #384/#385. Merge: decisión del usuario.
Pruebas: backend `python manage.py test apps.financiadores` en compose aislado `-p plexo-383`; frontend `node --test` + `npm run build`.

## Specs

### Issue #383 (texto literal)

- S1. “Campo `etapa` en `SolicitudAutorizacion`: ingresada, administrativa, medica, odontologica, servicio_social, gerencia, cierre. Los estados existentes no cambian; agregar «Autorizada parcial» como vista de aprobada con cantidad menor a la solicitada (no estado nuevo) y el cierre «Derivada a Integración».”
- S2. “Acciones con evento en el historial: derivar (a un área, con motivo), dictaminar (autorizar total o parcial, observar, rechazar con motivo de lista, derivar a Gerencia con motivo), resolver Gerencia, cerrar. La aprobación final (estado `aprobada`) ocurre al cerrar, no al dictaminar.”
- S3. “Observada vuelve al área que observó al reenviarse.”
- S4. “Designaciones nuevas por persona en `MembresiaFinanciador`: auditoría administrativa, odontológica, servicio social, gerencia (la médica ya existe). Lectura clínica sólo para médica, odontológica y servicio social.”
- S5. “Separación de funciones: quien derivó a Gerencia no puede resolver como Gerencia.”
- S6. “Bandeja por área (P1): orden por alerta, después por plazo de respuesta del área; filtros por área, tipo y «sólo mías»; estado y advertencias con texto.”
- S7. “Plazo de respuesta por área como parámetro (D12, valor inicial 2 días hábiles).”
- Criterios (literal):
  - C1 “Una solicitud pasa por Administrativa → Médica → Gerencia → cierre y el historial muestra cada paso con usuario, fecha y motivo.”
  - C2 “Un auditor médico que dictamina «autorizar» no deja la solicitud aprobada: queda «En cierre» hasta que Auditoría Administrativa cierra.”
  - C3 “Un usuario de Servicio Social no ve la bandeja de Auditoría Médica y viceversa.”
  - C4 “El usuario que derivó a Gerencia no tiene la acción de resolver como Gerencia.”
  - C5 “Las pruebas existentes de `test_autorizaciones.py`, `test_esperas.py` y `test_uso_autorizaciones.py` siguen pasando.”
- Contexto del usuario (L1): cambios aditivos, rebase sobre `qa`, renumerar migración si choca, documentar en el issue los modelos/APIs que exponen para #386–#391.

### Diseño (decisiones del coordinador, reversibles; fuente: documento funcional v2 F2, P1, R9–R14, R19, R22, D12)

- S8 (modelo). `SolicitudAutorizacion` suma `etapa` (default `administrativa`; `ingresada` queda para Mesa de Entradas #384), `etapa_desde`, `plazo_etapa`, `etapa_observo`, `derivo_gerencia_por` (FK usuario) y `cierre` (`""|autorizada|autorizada_parcial|rechazada|derivada_integracion`). Nuevo modelo append-only `DictamenAutorizacion` (área, decisión, cantidad/vigencia propuestas, motivo de lista, motivo, usuario). `EventoAutorizacion` suma `etapa_anterior` y `etapa`. Relleno: abiertas → `administrativa`; terminales → `cierre`.
- S9 (permisos). Cada acción del circuito exige `resuelve_autorizaciones` + la designación del área (Administrativa: derivar y cerrar; Médica/Odontológica/Servicio Social: dictaminar en su etapa; Gerencia: resolver Gerencia). Lectura clínica (prescripción) se amplía a odontológica y servicio social; administrativa y gerencia no la dan.
- S10 (compatibilidad). `resolver` (un solo paso) sigue igual, pero sólo mientras la solicitud está en `ingresada`/`administrativa` (R10: Administrativa resuelve sola). Aprobar/rechazar por `resolver` deja `etapa=cierre`; observar recuerda el área para el reenvío.
- S11 (cierre). `cerrar` aplica el último dictamen: autorizar → `aprobada` con la cantidad/vigencia del dictamen (mismas validaciones y pase a Compras que `resolver`); rechazar → `rechazada`; integración → `anulada` con `cierre=derivada_integracion`.
- S12 (bandeja). Filtros `area`, `tipo` (`practica|medicamento|protesis|ortesis`), `mias`; con `area` el orden es alerta (amparo/urgente) y luego `plazo_etapa`. Ver la bandeja de un área exige su designación (Administrativa ve todas). Serializador suma `etapa`, textos de situación/alerta/plazo y acciones disponibles.
- S13 (parámetro). Plazo por área desde `ParametrosAuditoria.plazo_respuesta_areas` de #385; sin parámetro, 2 días hábiles (lunes a viernes; feriados fuera de alcance). Motivos de rechazo desde `ParametrosAuditoria.motivos["rechazo"]`.
- S14 (frontend). Bandeja con selector de área, tipo y «Sólo mías»; columnas Etapa/Alerta/Plazo con texto; detalle con acciones derivar/dictaminar/resolver Gerencia/cerrar e historial con etapas; portal de usuarios con las cuatro designaciones nuevas.
- S15 (docs). `docs/funcionalidades/financiadores-cobertura/autorizaciones-etapas.md`, enlaces en README y contrato; comentario en el issue con modelos/APIs para #386–#391.

## Tasks

| ID | Specs | Ruta | Estado | Evidencia |
|---|---|---|---|---|
| T1 | S1–S5, S7–S11, S13 | inline (alto riesgo: permisos + migración) | hecho (`6f2ed22`, `7a220b8`) | 16 pruebas nuevas OK; suites C5 OK (114 pruebas, 1 ajuste de prueba de migración) |
| T2 | S6, S12 | inline | hecho | `test_bandeja_*` OK |
| T3 | S14 | delegado (writer sonnet, paralelo al backend; superficie disjunta) | hecho | node --test 28/28, build OK, auditar OK |
| T4 | S15 + issue | inline | hecho | docs + atlas F4 (`e9865db`); comentario en #383; PR #398 |

## Log

- L1 (2026-12-18, usuario): «/issue-solver I-CORE-TEC/plexo#383 — Context: part of epic I-CORE-TEC/plexo#382 (M3 Auditoria Medica y Autorizaciones). Sibling sessions run in parallel right now on #383, #384 and #385 in separate worktrees, plus #367 (ticketera for institutions). All touch the existing authorization circuit (SolicitudAutorizacion): keep changes additive, rebase on qa before opening the PR, and if a Django migration number collides with an already-merged sibling, renumber yours. Later tickets (#386-#391) depend on these, so document in the issue the models/APIs you expose for them.»
- L2: base `3c5369b` = `origin/qa`. Documento funcional v2 leído desde GitHub Pages (no está en el repo). Sin helper de días hábiles en el repo: se agrega uno simple (lun–vie).
- L3: RED no observado en backend: las pruebas del circuito se escribieron después del código (riesgo: menor poder de detección; se cubren todos los criterios C1–C4 con aserciones de efecto). Frontend: RED observado por el writer.
- L4: `test_auditoria_medica.MigracionAuditoriaMedicaTests` enumera columnas nuevas de la membresía; se extendió con las 4 designaciones (mismo patrón que tesorería/compras). Admin de `PlazoAreaAutorizacion` registrado como sólo superusuario y agregado a `SIN_INSTITUCION`. CI: paso nuevo en `calidad.yml` para `circuito.test.mjs`.
- L5: decisiones: «Derivada a Integración» = estado `anulada` + `cierre=derivada_integracion` (sin estado nuevo); medicamentos/prótesis no se autorizan por el circuito hasta #389; resolución en un paso queda para etapas ingresada/administrativa.
- L6: recorrido en navegador (Orca, escenario sintético en base `escenario383`) encontró: (a) médico con «resuelve» veía «Resolver» en un paso sobre una solicitud en Administrativa → regla «circuito en uso» (`permisos.puede_resolver_en_un_paso`), RED→GREEN, 124 pruebas OK; (b) textos duplicados de etapa/urgencia y etiqueta cruda del filtro → corregidos en frontend.
- L7: suite completa en paralelo aborta sin `tblib`; corrida secuencial. `test_workers_railway` falla en el contenedor porque sólo se monta `backend/` (entorno, no regresión).
- L8: verificador independiente (sonnet, sólo lectura): sin bloqueantes. Se corrigieron dos observaciones con RED→GREEN: `anular` deja etapa `cierre` sin plazo; `circuito_en_uso` ignora usuarios inactivos. Suites afectadas: 115 pruebas OK. Observaciones aceptadas como límite: lista general visible a todo miembro del financiador (comportamiento previo); `dictamenes` visible a todo miembro del financiador; ventana de despliegue con pods viejos.
- L9: `origin/qa` sin cambios desde la base (sin rebase). #394 y #395 también usan `0034` y no están mergeados: renumera el que entre segundo. Contrato publicado en #383; PR #398.
- L10 (2026-12-18, usuario): «arregla los conflictos de merge, mergea y move el issue a in qa (añade las capturas como evidencia)». #394 (#385) se mergeó con `0034_auditoria_parametros`: la migración de #383 pasa a `0035`. Se integró con los parámetros de #385: se eliminó `PlazoAreaAutorizacion` (duplicaba D12) y la lista fija de motivos de rechazo; `resolver` conserva la vigencia por parámetro de #385 y la validación común. Capturas copiadas a `docs/funcionalidades/financiadores-cobertura/capturas/issue-383/` (convención de #385).
