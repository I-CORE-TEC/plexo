# Medicamentos, prótesis y órtesis: pase a Compras al cerrar (#389)

Épica #382 · Documento funcional M3: F5, R9 y R18 · Relacionados: #361 (casos de compra), #381 (marca de Gerencia en Compras), #383 (circuito entre áreas).

## Qué cambia

Con el circuito entre áreas en uso, una solicitud de una prestación clasificada como medicamento, prótesis u órtesis (`PrestacionComun.tipo_producto_compra`) sigue este recorrido:

```mermaid
flowchart LR
  A[Auditoría Administrativa] -->|deriva, sólo a Médica| M[Auditoría Médica]
  M -->|autoriza sin marca| C[En cierre]
  M -->|autoriza con marca de Gerencia| G[Gerencia]
  G -->|aprueba lo dictaminado| C
  G -->|rechaza| C
  M -->|rechaza| C
  C -->|cierra aprobada| P[Casos de compra «Por cotizar»]
  C -->|cierra rechazada| N[Nota de negativa, sin caso]
```

1. **Derivación (R9).** Auditoría Administrativa sólo puede derivarlas a Auditoría Médica. Otro destino responde 400: «Los medicamentos, prótesis y órtesis se derivan siempre a Auditoría Médica.»
2. **Resolución en un paso.** Administrativa puede observarlas o rechazarlas (control administrativo), pero no aprobarlas: «Los medicamentos, prótesis y órtesis se autorizan con el dictamen de Auditoría Médica. Derivá la solicitud.» La ficha lo indica con `compra_por_circuito=true` y no ofrece «Aprobar».
3. **Dictamen «autorizar» (R18).** Auditoría Médica carga el pedido de compra de #361 (producto, recupero sí/no con resolución, receta o CUIR, matrícula, diagnóstico opcional, amparo, períodos de entrega) y la marca «Requiere aprobación de Gerencia». Se valida con `compras.validar_pedido`, igual que en la aprobación en un paso. «Derivar a Gerencia» no se ofrece para estos tipos: lo reemplaza la marca.
4. **Gerencia.** Con la marca, la solicitud pasa a Gerencia y no la puede resolver quien dictaminó (R12). Gerencia aprueba la cantidad y vigencia dictaminadas (si difieren responde 400) o rechaza.
5. **Cierre.** Al cerrar aprobada, PLEXO crea el `PedidoCompraAutorizado` y un `CasoCompra` «Por cotizar» por período, con `requiere_gerencia` según la marca (la que Compras usa en #381) y el legajo SURGE si hay recupero. Si se cerró rechazada, se emite la nota de negativa de #387 y no hay caso.

## Cómo funciona

- El pedido validado se guarda en `DictamenAutorizacion.compra` (JSON, migración `0041_dictamen_compra`, columna nula: compatible con despliegue escalonado). Los PDF se guardan al dictaminar y el JSON conserva sus rutas.
- `circuito_autorizaciones.cerrar` toma el pedido del dictamen aplicado o, si lo aplicado es de Gerencia, del último «autorizar» de Médica anterior. Si la solicitud se devolvió desde el cierre y Médica volvió a dictaminar, vale el último dictamen: nunca quedan casos de un dictamen superado, porque no se crean hasta el cierre.
- La clave de reintento de `dictaminar` incluye una huella del pedido y de los adjuntos; el evento de auditoría no copia datos clínicos.
- El detalle de la solicitud expone `compra_dictaminada` sólo con datos administrativos (cantidad, vigencia, recupero, marca de Gerencia y cantidad de períodos). El JSON del dictamen no se serializa.
- `dictaminar/` acepta JSON o multipart (`compra` como JSON, `receta_papel` y `oficio` en PDF), igual que `resolver/`.
- Se corrigió un defecto de #383: el reintento exacto de `dictaminar` con la misma clave, después de un éxito, respondía 400 porque la solicitud ya había cambiado de área.

## Sin cambios

- Financiadores sin el circuito en uso (sin Auditoría Administrativa designada) aprueban estos productos en un paso como en #361.
- Las prácticas y el resto del circuito de #383 no cambian.

## Supuestos a confirmar con OSTEL

- A2: Administrativa puede rechazar u observar en un paso por motivos administrativos (afiliación, documentación).
- A4: Gerencia aprueba lo dictaminado sin modificar cantidad ni vigencia; para cambiarlas rechaza o se devuelve al área.
- A5: para estos tipos, la marca de Gerencia reemplaza a «derivar a Gerencia».

## Límites conocidos

- F5 dice «si los autoriza, no se elige prestador». La base exige prestador en toda solicitud aprobada (`fin_autorizacion_aprobada_con_prestador`), así que una solicitud desde un ticket (sin prestador) todavía necesita elegirlo antes de cerrar. Quitar ese requisito cambia una restricción de integridad y queda como decisión pendiente.
- Si una solicitud se devuelve y Médica vuelve a dictaminar con otra receta en papel, el PDF anterior queda guardado sin uso.
- Solicitudes de estos tipos que ya estén «En cierre» o en Gerencia al desplegar, con un «autorizar» sin pedido de compra, no cierran: responden «Falta el pedido de compra de Auditoría Médica. Devolvé la solicitud al área.» y se devuelven a Médica.
- Tras una decisión de Gerencia, Administrativa puede devolver la solicitud a Médica; un nuevo «autorizar» sin la marca va directo al cierre (misma semántica de devolución de #383).

## Verificación

- `apps.financiadores.test_circuito_compras`: derivación sólo a Médica, sin aprobación en un paso con circuito, recupero y datos obligatorios, caso creado sólo al cerrar, marca de Gerencia (caso después de Gerencia, separación de funciones, cantidad igual), rechazo con negativa sin caso, último dictamen tras devolución, receta en papel por multipart, reintento exacto y con otro cuerpo, datos clínicos fuera del historial y del detalle, y comportamiento de #361 sin circuito.
- `test_compras` (#361) sigue pasando.
- Frontend: `node --test src/pages/financiadores/circuito/circuito.test.mjs`.

## Capturas

Recorrido con datos sintéticos de la demo OSTEL (prótesis ficticia), en [`capturas/issue-389/`](capturas/issue-389/):

1. `01-un-paso-sin-aprobar.png`: Administrativa resuelve en un paso; sólo Observar o Rechazar, con el aviso de derivar.
2. `02-derivar-solo-medica.png`: el único destino es Auditoría Médica.
3. `03-dictamen-pedido-compra.png`: Auditoría Médica autoriza con pedido de compra, recupero y marca de Gerencia.
4. `04-gerencia-aprueba-lo-dictaminado.png`: Gerencia ve el resumen y la cantidad y vigencia dictaminadas, sólo lectura.
5. `05-cerrada-autorizada.png`: tras el cierre de Administrativa, la solicitud queda Autorizada.
6. `06-bandeja-compras.png`: recién entonces aparece el caso «Por cotizar» con recupero.
7. `07-dictamen-movil.png`: el formulario del dictamen en 390 px.
