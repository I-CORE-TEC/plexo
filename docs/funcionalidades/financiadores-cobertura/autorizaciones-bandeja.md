# Bandeja de autorizaciones del financiador

Origen: auditoría UX/UI (issue #325, H01, H03, H04). Cambia la bandeja `/financiadores/autorizaciones` y el detalle de la solicitud. **No cambia la regla de negocio**: quién puede resolver y cuándo sigue definido por `puede_resolver`.

## Qué cambió

| Tema | Antes | Ahora |
| --- | --- | --- |
| Motivo | «Disponible sólo para consulta con tu acceso actual» | El motivo concreto (ver `motivo_sin_acciones`). |
| Botón de fila | «Revisar» según el estado | «Resolver» si `puede_resolver`, «Ver» si no. |
| Pestañas | Botones armados a mano | Componente compartido `Tabs` (subrayado) con contador por pestaña. |
| Orden | Por fecha de carga | Pendientes y observadas: por `plazo_respuesta` ascendente, sin plazo al final, luego fecha de carga. Resueltas y todas: sin cambios. |
| Plazo | Sólo en el detalle, sin etiqueta | Columna «Vence» y etiqueta «A tiempo» / «Vence hoy» / «Vencida» en la bandeja y junto al plazo del detalle. |
| Filtros | Había que pulsar «Aplicar filtros» | Se aplican al cambiar (el texto, a los 300 ms), con chips y «Limpiar todo». «Nueva solicitud manual» queda como única acción primaria. |
| Tras resolver | Se cerraba el detalle | Abre la siguiente solicitud abierta y resoluble de la página; si no hay, se cierra y refresca. |
| Plurales | «1 unidades» | `plural()`: «1 unidad», «3 unidades». |

## API

### `motivo_sin_acciones` (en la lista y el detalle)

`null` cuando la persona puede resolver. Si no, el primero que aplique:

1. `ambito`: se consulta desde la institución, no desde el financiador.
2. `estado_terminal`: la solicitud ya no está pendiente ni observada.
3. `sin_permiso`: falta el permiso «Resuelve autorizaciones» (lo otorga un administrador del financiador desde Usuarios).
4. `plazo_vencido`: el `plazo_respuesta` ya pasó.

El permiso va antes que el plazo para no mostrar un motivo que la persona no puede corregir.

### `GET /api/autorizaciones-cobertura/conteos/`

Acepta los mismos filtros que la lista (`financiador` o `institucion`, `hospital`, `origen`, `urgente`, `desde`, `hasta`, `search`, `caso`), **ignorando `estado` y `grupo`**. Mismos permisos que la lista; no serializa filas ni historia clínica.

| Campo | Significado |
| --- | --- |
| `pendiente`, `observada` | Solicitudes en ese estado (incluye las vencidas). |
| `resueltas` | aprobada + rechazada + vencida + anulada. |
| `todas` | Total. |
| `vencidas_abiertas` | pendiente u observada con `plazo_respuesta` ya pasado. |
| `pendiente_en_plazo`, `observada_en_plazo` | Abiertas sin plazo o con plazo futuro. |

Invariante: `pendiente + observada = pendiente_en_plazo + observada_en_plazo + vencidas_abiertas`. La tarjeta de Inicio debe usar este endpoint («pendientes · observadas · vencidas») para que su suma coincida con las pestañas.

## Cómo se verificó

- Backend: `apps.financiadores.test_autorizaciones_bandeja` (motivos y precedencia, conteos, filtros, ámbito, orden).
- Frontend: `node --test src/lib/plazoAutorizacion.test.mjs` (etiqueta de plazo en la zona America/Argentina/Buenos_Aires); Playwright con API simulada en `e2e/autorizaciones-ui.spec.js`.

## Limitaciones

- Pendiente de la diseñadora (P1): los tres botones directos de decisión. Se conserva el flujo en dos pasos («Resolver solicitud» y selector de decisión).
- «Vence hoy» y «A tiempo» comparan el día en la zona de Buenos Aires; la hora mostrada usa la zona del navegador.
- La paginación no cambió; se unifica en otra tarea.
