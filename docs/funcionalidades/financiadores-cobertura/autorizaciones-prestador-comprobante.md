# Autorizaciones: prestador sugerido, cierre y comprobante (#387)

La auditoría elige el prestador de una solicitud que nació sin él y, al cerrarla, PLEXO emite el comprobante numerado o la nota de negativa. Si la solicitud viene de un ticket, el documento queda en el ticket del afiliado y sale por correo. Liquidaciones consulta las autorizaciones emitidas.

Base funcional: documento v2 de la épica #382 (F3, P3, P4, R13–R16, D5, D6, D11). Se apoya en el circuito de #383, la solicitud desde el ticket de #384 y los parámetros de #385.

## Recorrido

1. Mesa de Entradas carga el pedido desde el ticket (#384). La solicitud queda sin prestador.
2. Quien tiene la etapa abre el detalle y ve **Prestador sugerido**. Puede ser Auditoría Administrativa o el área profesional.
3. Elige un prestador. Si no es el primero, indica el motivo.
4. Auditoría Administrativa cierra, en un paso o desde «En cierre». La solicitud queda `aprobada` o `rechazada`.
5. PLEXO emite el comprobante `AUT-AAAA-NNNN` o la nota de negativa. Si hay ticket, deja un comentario con el PDF y envía el correo.

## Prestador sugerido (R13, D6)

| Regla | Cómo se cumple |
|---|---|
| Sólo prestadores con convenio vigente | `convenios_vigentes` del financiador |
| Sólo con arancel vigente para la prestación | `cobertura.arancel_aplicable` sobre la prestación del prestador vinculada a la prestación común (`VinculoPrestacion`). Sin arancel, no se sugiere |
| Primero la zona del afiliado | La zona del afiliado es la zona del financiador (#385) cuyo nombre coincide con su **localidad** o, si no, con su **partido**. No distingue mayúsculas ni tildes |
| Después, por arancel | De menor a mayor dentro de cada grupo |
| Sin prestadores en la zona | Lista con el resto y aviso «la búsqueda se amplió» |
| Sin zona del afiliado | Lista completa por arancel, con aviso |
| Sin ningún prestador | Lista vacía y aviso para derivar a Gerencia |

**Elegir.** Elegir el primero no pide motivo. Elegir otro exige un motivo de la lista **Elección de prestador** de los parámetros de auditoría. También está «Otro», que pide texto. Al elegir se completan `institucion` y `convenio`. El historial guarda la posición y el motivo (`elegir_prestador`). Se puede volver a elegir mientras la solicitud está pendiente.

**Quién elige.** Elige quien actúa en la etapa actual. En Ingresada, Administrativa o En cierre, elige quien resuelve en un paso. En un área profesional, elige quien tiene esa designación. Sólo aplica a solicitudes de origen `ticket`. En las de hospital o manuales, el prestador viene del origen.

## Cierre y vigencia (R14, R15)

El cierre sigue como en #383: la aprobación ocurre sólo al cerrar. Al aprobar sin fechas se usa la vigencia del parámetro. Para las solicitudes de ticket, la vigencia se cuenta desde la **fecha de solicitud del pedido**, no desde la carga.

## Comprobante y nota de negativa (R15, R16, D11)

Se emite una sola vez por solicitud, al quedar `aprobada` o `rechazada`, en cualquier origen. Lo emiten `resolver` y `cerrar`, a través de `autorizaciones.efectos_resolucion`. El modelo `ComprobanteAutorizacion` guarda una copia de los datos. Así, el PDF sale igual aunque después cambien el afiliado, el prestador o los parámetros.

| | Comprobante | Nota de negativa |
|---|---|---|
| Número | `AUT-AAAA-NNNN`, correlativo por financiador y año de emisión (`SecuenciaComprobanteAutorizacion`, con bloqueo) | Sin número. No consume la secuencia |
| Datos | Número, fechas de solicitud y de autorización, afiliado (nombre, documento, número y plan), prestación con código y cantidad autorizada, prestador y dirección, coseguro, vigencia, observaciones para el prestador, quién autorizó y quién cerró con fecha y hora | Fechas, afiliado, prestación pedida, motivo y quién cerró |
| Motivo u observación | Texto de Auditoría Administrativa: el motivo del cierre o, en un paso, la evidencia de aprobación. El texto del dictamen profesional no se imprime porque puede ser clínico | Motivo de rechazo de la **lista**. Si no hay, el motivo de cierre de Administrativa |

**Sin datos clínicos.** La nota de negativa nunca incluye el texto libre del dictamen, el diagnóstico, el médico, la matrícula ni la indicación. El comentario del ticket y el correo tampoco.

**Coseguro.** Sale de la regla de cobertura del plan: `100 − porcentaje` a cargo del afiliado. Si cubre el 100 %, dice «No corresponde».

**Firma (D11).** No hay firma digital. El comprobante muestra usuario, área, fecha y hora. El historial conserva el resto.

## Ticket y correo

- Si la solicitud viene de un ticket, PLEXO agrega un comentario **visible para el afiliado** con el PDF adjunto. El texto es corto: número, prestación, prestador y vigencia, o el motivo de la negativa.
- Si el afiliado tiene `email`, el correo sale después de confirmar el cierre, con el mismo texto y el PDF.
- Si falla la publicación en el ticket o el envío del correo, **el cierre no se revierte**. La falla queda en el log, sin el destinatario.
- El panel de autorizaciones del ticket muestra el número o «Nota de negativa».

## Autorizaciones emitidas (Liquidaciones)

Pantalla **Autorizaciones emitidas** del portal del financiador. Muestra número, afiliado, prestador, prestaciones, cantidad, vigencia y fecha de emisión, con el PDF. Busca por número, afiliado o prestador, y filtra por fechas de emisión. La ve cualquier miembro del financiador.

## API

Todas bajo `/api/autorizaciones-cobertura/` con `?financiador=<id>`.

| Método y ruta | Uso |
|---|---|
| `GET <id>/prestadores-sugeridos/` | `{zona_afiliado, sin_zona, ampliada, aviso, prestadores: [{institucion, nombre, direccion, zona, en_zona, convenio, arancel}], eleccion_prestador}` |
| `POST <id>/elegir-prestador/` | `{revision, institucion, motivo?, texto?, clave}`. Devuelve el detalle |
| `GET <id>/comprobante/` | PDF del comprobante o de la negativa, para cualquier miembro del financiador, aunque el convenio o la cobertura ya hayan cerrado. Se registra en la auditoría (`descargar_comprobante_autorizacion`) |
| `GET emitidas/` | Paginado. Admite `search`, `desde`, `hasta` y `hospital` |
| Detalle y lista | Suman `comprobante: {id, tipo, tipo_texto, numero, emitido_en}`. El detalle suma `puede_elegir_prestador` |

Para #390 y #391: el número y la vigencia están en `ComprobanteAutorizacion` (`solicitud.comprobante`). Una autorización vencida conserva su comprobante.

## Verificación

- `apps.financiadores.test_prestador_comprobante`: 18 casos. Cubren el orden por zona y arancel, la búsqueda ampliada, la falta de zona, el motivo obligatorio y «Otro», los prestadores no sugeridos, el origen hospital y los permisos por área. También cubren la numeración correlativa y que la negativa no consume número, los campos F3 en el PDF, la vigencia desde el pedido, el ticket y el correo, el caso sin correo, la negativa del circuito sin texto clínico, quién autorizó en el circuito, el listado para Liquidaciones, la descarga con el convenio ya cerrado y el reintento sin doble emisión.
- Siguen pasando las suites de `apps.financiadores`, `apps.ticketera`, `apps.simulacion` y `apps.portal`.
- En PostgreSQL 16 pasan las suites de autorizaciones, circuito, ticket, parámetros de auditoría, simulación y ticketera (542 casos), y `makemigrations --check` no detecta cambios.
- Recorrido en el navegador con datos sintéticos: orden sugerido, motivo obligatorio (también con teclado), comprobante AUT-2026-0001, nota de negativa sin datos clínicos, ticket con ambos PDF y la pantalla de emitidas en escritorio y móvil (390 px, sin desborde).

### Capturas

| Captura | Qué muestra |
|---|---|
| ![Prestador sugerido](capturas/issue-387/387-01-prestador-sugerido-desktop.png) | Prestadores en la zona primero, ordenados por arancel; fuera de zona al final. |
| ![Motivo obligatorio](capturas/issue-387/387-02-motivo-obligatorio-desktop.png) | Elegir otro prestador pide un motivo antes de confirmar. |
| ![Comprobante en la ficha](capturas/issue-387/387-03-aprobada-comprobante-desktop.png) | Solicitud aprobada con su comprobante y descarga del PDF. |
| ![PDF del comprobante](capturas/issue-387/387-04-comprobante-pdf.png) | PDF AUT-2026-0001 con los datos de F3. |
| ![Comentarios del ticket](capturas/issue-387/387-05-ticket-comentarios-desktop.png) | El ticket recibe el comprobante y la nota de negativa como comentarios con PDF. |
| ![Panel del ticket](capturas/issue-387/387-06-ticket-panel-desktop.png) | Panel de autorizaciones del ticket con comprobante y negativa. |
| ![Emitidas en escritorio](capturas/issue-387/387-07-emitidas-desktop.png) | Autorizaciones emitidas para Liquidaciones. |
| ![Emitidas en móvil](capturas/issue-387/387-08-emitidas-mobile.png) | La misma pantalla en 390 px. |
| ![Motivo en móvil](capturas/issue-387/387-09-prestador-motivo-mobile.png) | Elección de prestador con motivo en 390 px. |

## Limitaciones

- **Cercanía = zona.** No hay coordenadas del afiliado ni geocodificación, así que no se muestran kilómetros. El criterio y la definición de zonas los confirma OSTEL (D6). Si cambian, se ajusta `prestador_autorizacion.zona_afiliado`.
- Un prestador sin arancel cargado para la prestación no se sugiere, aunque tenga convenio.
- El formato del PDF es provisorio, de una página y en texto. Se ajusta con los ejemplos de OSTEL.
- El correo usa el proveedor configurado (`EMAIL_*`). Un reinicio justo después del cierre puede perder el envío. El comprobante sigue en el ticket y se puede descargar.
- Los medicamentos, prótesis y órtesis siguen el pase a Compras (#389). Igual reciben comprobante al aprobarse en un paso.
