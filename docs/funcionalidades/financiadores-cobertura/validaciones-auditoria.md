# Validaciones de Auditoría a la fecha de solicitud (#386)

El detalle de una solicitud trae `validaciones`: un panel que **advierte, no bloquea**. Seguir con una advertencia exige un motivo, que queda en el historial. La única excepción es una prestación capitada sin rechazo conformado, que sólo avanza por Gerencia.

## Qué valida

| Clave | Regla | Qué mira |
|---|---|---|
| `afiliacion` | R3, R5 | Vigencia **a la fecha de solicitud**, con el fin de cobertura por motivo de baja (#321). Un Futuro Afiliado «en trámite» aparece con cobertura completa y la marca «En trámite» |
| `plan` | R4 | La regla de cobertura aplicable (porcentaje mayor que 0) |
| `tope` | R6 | `ReglaCobertura.cupo` del período: usadas, disponibles y advertencia. Se omite si no hay cupo |
| `coseguro` | R6 | 100 menos el porcentaje de cobertura. Es informativo |
| `requiere_autorizacion` | R4 | Advierte si el plan no exige autorización |
| `capitacion` | R7 | Contrato capitado vigente a la fecha que incluya la prestación |
| `cud` | R23 | Número y vencimiento. Se omite si el afiliado no tiene CUD |
| `indicacion`, `medico`, `diagnostico` | R8 | Sólo presencia, nunca el contenido. La indicación vence según el parámetro del financiador |
| `rechazo_conformado` | R7 | Sólo si la prestación es capitada |

## Contrato JSON

```json
{"fecha_solicitud": "2026-12-28", "en_tramite": false, "advertencias": 1, "solo_gerencia": false,
 "items": [{"clave": "tope", "nivel": "advertencia", "texto": "Tope anual: 8 de 10 unidades usadas · disponibles 2"}],
 "documentacion": [{"clave": "indicacion", "nivel": "ok", "texto": "Indicación médica emitida el 28/12/2026 · vence el 27/01/2027"}]}
```

- `nivel`: `ok`, `advertencia`, `error` o `info`.
- `advertencias` cuenta los niveles `advertencia` y `error` de las dos listas.
- `solo_gerencia` es verdadero si la prestación es capitada, el pedido no tiene adjunto `rechazo_conformado` y Gerencia no autorizó la solicitud.
- Cada ítem del historial suma `motivo_advertencia` (vacío si no hubo).

## Guardas

- **Derivar** a un área profesional (`POST derivar/`, campo opcional `motivo_advertencia`, hasta 255 caracteres):
  - Con `solo_gerencia`: «Prestación capitada sin rechazo conformado: sólo Gerencia puede liberarla (R7).»
  - Con advertencias y sin motivo: «Indicá el motivo para seguir con advertencias.»
  - Derivar a Gerencia o a Administrativa no exige motivo.
- **Aprobar en un solo paso** (`POST resolver/`, decisión `aprobar`): mismas dos reglas para solicitudes de ticket o manuales.
- Al avanzar, el evento guarda `advertencias` (las claves aceptadas) en la petición. Un reintento con la misma clave sigue siendo idempotente.

## Alta desde el ticket

- La vigencia del afiliado se evalúa a la fecha de solicitud: un pedido fechado dentro de la ventana posterior a la baja se acepta.
- Nuevo campo opcional `fecha_indicacion` (no futura ni posterior a la fecha de solicitud).
- Nuevo adjunto `rechazo_conformado`, administrativo (no clínico). Mesa de Entradas lo adjunta al crear el pedido o en «Completar y reenviar» cuando Auditoría Administrativa lo observa.
- `opciones-ticket` agrega `sin_autorizacion`: prestaciones activas cuyo plan no exige autorización, para informarlo al cargar (S3). `prestaciones` no cambia.

## Decisiones tomadas (supuestos, reversibles)

- **D-a** Fecha de solicitud: la del pedido; sin pedido, el día de creación.
- **D-b** «En trámite»: `estado_tramite` distinto de `completo` y sin `baja_efectiva` (igual que `estado_administrativo`). Se levantan `futura` y `sin_cobertura`; una baja o un financiador inactivo siguen fallando.
- **D-c** Rechazo conformado: adjunto del pedido. Las solicitudes sin pedido y capitadas pasan por Gerencia.
- **D-d** La vigencia de la indicación se evalúa hoy, con `vence_indicacion`.
- **D-e** Capitación: cualquier contrato activo y vigente a la fecha que incluya la prestación.
- **D-f** Tope: advierte si `usadas + solicitadas` supera el cupo o las usadas llegan al 80 %.
- **D-g** El motivo es texto libre.
- Sin pedido (otros orígenes), `documentacion` va con nivel `info` y no suma advertencias.
- Una baja sin fin de cobertura calculado (financiador sin reglas) corta desde el día de su registro: una solicitud fechada antes figura vigente (R3). El mismo día ya no.

## Verificación

- `apps.financiadores.test_validaciones_autorizacion` cubre los criterios A1–A6 por la API, las guardas, el alta con fecha dentro de la ventana de baja, la baja posterior a la solicitud y `sin_autorizacion`.
- `frontend/src/pages/financiadores/validacionesSolicitud.test.mjs` y `frontend/src/pages/ticketera/autorizacionesTicket.test.mjs` cubren la lógica del panel y del formulario.
- Recorrido en el navegador con datos ficticios (21/12/2026): panel con tope 8/10 e indicación vencida; derivación sólo a Gerencia sin rechazo; con rechazo adjunto, derivación a Médica con motivo que queda en el historial; aviso «no requiere autorización» y alta con fecha de emisión.

## Límites

- Sin zona del afiliado: la capitación se evalúa sin filtrar por zona.
- El rechazo conformado sólo se adjunta en pedidos de ticket.
- Las solicitudes viejas no tienen `fecha_indicacion`: muestran «Falta la fecha de emisión o la indicación médica».
- La aprobación en un paso de solicitudes del hospital (origen `institucion`) muestra el panel pero no exige motivo: esas solicitudes ya traen la evaluación de cobertura del caso, y una baja o un consumo posterior no deben impedir resolver el hecho original.
