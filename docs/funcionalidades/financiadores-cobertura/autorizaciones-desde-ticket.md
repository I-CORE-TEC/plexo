# Solicitudes de autorización desde el ticket (#384)

Mesa de Entradas crea el pedido de autorización desde el ticket del afiliado, sin elegir prestador. PLEXO abre una solicitud por prestación, las muestra en la bandeja del financiador y deja ver en el ticket su estado y qué falta. Es parte de la épica M3 (#382) y se apoya en el circuito existente de `SolicitudAutorizacion`, sin cambiar los orígenes `institucion` y `manual`.

## Recorrido

1. En el ticket, quien opera Mesa de Entradas (o el área del ticket) pulsa «Nueva solicitud de autorización».
2. Carga afiliado, tipo de pedido, fecha de solicitud, médico y matrícula, prestaciones con cantidad y, si corresponde, diagnóstico CIE-10, prestador propuesto, alerta y adjuntos.
3. PLEXO crea un `PedidoAutorizacion` y una `SolicitudAutorizacion` pendiente por prestación, con `origen="ticket"` y sin `institucion` ni `convenio`.
4. La solicitud aparece en la bandeja del financiador (filtro «Origen: ticket»).
5. Si se observa, el ticket muestra «Qué falta: <motivo>». Mesa de Entradas adjunta lo pedido y reenvía; la solicitud vuelve a pendiente.

## Decisiones

| Tema | Decisión | Por qué |
|---|---|---|
| Varias prestaciones | Una `SolicitudAutorizacion` por prestación, agrupadas por `PedidoAutorizacion` | Cantidad aprobada, uso parcial (`UsoAutorizacion`), Compras y reglas de cobertura suponen una prestación por solicitud. Además, cada prestación puede ir a un área distinta (#383). |
| Datos comunes | En `PedidoAutorizacion`: ticket, tipo, fecha, médico, matrícula, CIE-10, prestador propuesto, alerta y fecha límite de amparo | Se cargan una vez y no se repiten por prestación. |
| Alerta | `urgente` y `amparo_limite` también se copian a cada solicitud | La bandeja y Compras ya ordenan por esos campos. |
| Adjuntos | `AdjuntoPedidoAutorizacion` con tipo: `indicacion_medica`, `documentacion`, `oficio_amparo` | Generaliza la prescripción a varios documentos sin tocar `PrescripcionAutorizacion`. Mismo almacenamiento privado (`prescripciones`). |
| Sin prestador | `institucion` y `convenio` admiten vacío sólo con `origen="ticket"`; ninguna solicitud se aprueba sin ellos | El prestador se elige en la auditoría (#387). |
| Ticketera | Sin cambios de modelo en `apps.ticketera`; el vínculo vive en `PedidoAutorizacion.ticket` | Otros trabajos (#358, #367) modifican la Ticketera en paralelo. |

## Reglas

| Regla | Dónde se cumple |
|---|---|
| Amparo exige oficio y fecha límite; sin amparo no se aceptan | Servicio `solicitar_desde_ticket` y restricción `fin_pedido_autorizacion_amparo` |
| Sólo prestaciones que requieren autorización para el plan (R2) | Servicio: si alguna no requiere, no se abre nada e informa cuál |
| Una solicitud abierta por afiliado y prestación de origen ticket | Restricción `fin_autorizacion_ticket_abierta` |
| Fecha de solicitud no futura; CIE-10 opcional con formato válido | Servicio |
| Origen coherente: ticket sin caso y con pedido; institución y manual sin pedido | Restricción `fin_autorizacion_origen_coherente` |
| Institución y manual siempre con prestador | Restricción `fin_autorizacion_prestador_por_origen` |
| Aprobada siempre con prestador | Restricción `fin_autorizacion_aprobada_con_prestador` y mensaje «Elegí el prestador antes de aprobar la solicitud.», tanto en la resolución en un paso como en el cierre del circuito entre áreas (#383). Las solicitudes desde ticket entran en la etapa Auditoría Administrativa. |
| `fin_autorizacion_manual_abierta` | Sin cambios: la manual siempre tiene convenio, así que su unicidad se mantiene. |

## Permisos

| Acción | Quién |
|---|---|
| Crear pedido, adjuntar, reenviar, anular | Membresía `admin` u `operador` del financiador (como la carga manual) **y** Mesa de Entradas o integrante operativo del área del ticket. El ticket no puede estar solucionado. |
| Ver el panel del ticket | Quien ve el ticket en la Ticketera. Los adjuntos sólo se listan del lado del área. |
| Ver en la bandeja y resolver | Igual que hoy (designación para resolver autorizaciones). |
| Descargar indicación médica o documentación | Sólo con designación de Auditoría Médica; queda registro en `AccesoClinico`. |
| Descargar oficio de amparo | También quien resuelve autorizaciones o quien opera el ticket. |
| Diagnóstico CIE-10 en el detalle | Sólo con designación de Auditoría Médica. Nunca en el panel del ticket. |

## API

Todas bajo `/api/autorizaciones-cobertura/` y con `?financiador=<id>`.

| Método y ruta | Uso |
|---|---|
| `POST desde-ticket/` (multipart) | Crea el pedido. Campos: `ticket`, `afiliado`, `tipo_pedido`, `fecha_solicitud`, `medico_solicitante`, `matricula`, `diagnostico_cie10`, `prestador_propuesto` o `prestador_propuesto_texto`, `alerta`, `amparo_limite`, `justificacion`, `prestaciones` (JSON `[{"comun", "cantidad"}]`), `clave`. Archivos: `indicacion_medica`, `documentacion`, `oficio_amparo`. Responde `{pedido, solicitudes}`. La misma `clave` con los mismos datos devuelve el pedido ya creado. |
| `GET ticket/?ticket=<id>` | Panel del ticket: `{puede_crear, pedidos: [{..., solicitudes: [{estado, observacion, puede_reenviar, puede_anular, ...}]}]}`. |
| `GET opciones-ticket/?ticket=<id>&search=&afiliado=` | Afiliados (sin búsqueda, sugiere por la identificación del solicitante), prestaciones que requieren autorización, instituciones con convenio y catálogos del formulario. |
| `POST <solicitud>/adjuntos/` (multipart `tipo`, `archivo`) | Agrega documentos al pedido mientras la solicitud está abierta. |
| `GET <solicitud>/adjunto/?id=<adjunto>` | Descarga protegida. |
| `POST <solicitud>/reenviar/`, `POST <solicitud>/anular/` | Las existentes; para origen ticket se llaman en el ámbito financiador. |

La lista y el detalle de la bandeja suman `pedido`, `tipo_pedido`, `alerta`, `ticket`, `ticket_codigo` y `sin_prestador`. El detalle agrega el bloque `pedido` con sus adjuntos. `institucion_nombre` puede ser `null`.

## Para los próximos tickets

| Ticket | Qué usar |
|---|---|
| #383 Etapas | Asignar la etapa inicial «administrativa» a `origen="ticket"`. Ampliar `puede_descargar_adjunto` a Odontológica y Servicio Social. |
| #386 Validaciones | `PedidoAutorizacion.fecha_solicitud` es la fecha para evaluar afiliación y cobertura (R3). Hoy se exige cobertura vigente al cargar. |
| #387 Prestador y cierre | Completar `institucion` y `convenio` de cada solicitud; el prestador propuesto está en el pedido. Las restricciones ya impiden aprobar sin prestador. Publicar el comprobante en `pedido.ticket`. |
| #388 Internaciones | `tipo="internacion"` ya existe en el pedido. |
| #389 Compras | Usar `pedido.alerta` y `amparo_limite` para priorizar. |

## Límites conocidos

- La bandeja de «Auditoría Administrativa» es, hasta #383, la bandeja del financiador con estado pendiente.
- Si la transacción falla después de guardar un adjunto, el archivo puede quedar huérfano en el almacenamiento privado (igual que la prescripción existente).
- Observar o reenviar no agrega un comentario ni un evento al ticket: el estado se ve en el panel de autorizaciones del ticket.
- Un ticket solucionado no permite reenviar ni anular sus solicitudes abiertas desde el ticket.

## Verificación

- `apps.financiadores.test_autorizaciones_ticket`: alta sin prestador y bandeja, amparo incompleto, observación visible en el ticket y reenvío, aprobación sin prestador rechazada, permisos, validaciones, reintento, descarga protegida y coherencia de origen en la base.
- Las suites existentes de autorizaciones (`test_autorizaciones`, `test_autorizaciones_manuales`, `test_uso_autorizaciones`, `test_esperas`) siguen pasando.
