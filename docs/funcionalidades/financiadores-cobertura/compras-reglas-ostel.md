# Compras: reglas acordadas con OSTEL (#381)

Reglas vigentes de Compras después de las reuniones con OSTEL del 11/12/2026 y
15/12/2026. Reemplazan los criterios de #362 sobre «mínimo 3 presupuestos» y
«Gerencia por monto».

## Resumen

| Regla | Antes (#362/#363) | Ahora (#381) |
|---|---|---|
| Presupuestos | Mínimo fijo inicial de 3 | Parámetro por financiador, de 0 a 5 (inicial: 3) |
| Gerencia | Por monto (umbral) o por elegir otro precio | Solo si Auditoría marcó el caso |
| Motivo de elección | Solo con menos presupuestos o con otro precio | Siempre, de una lista |
| Proveedor | Un contacto general | Ingresos brutos y contactos por área |
| PDF de la AE | «Firma: …» | Forma de pago y «Autorizada por: …» |

## Cómo funciona

### Presupuestos (S1)

- «Parámetros de Compras» acepta un mínimo de 0 a 5 proveedores con presupuesto.
- Con menos presupuestos que el mínimo hay que indicar un motivo de excepción
  configurado. Los casos urgentes o con amparo no lo piden.
- Los motivos de excepción se configuran con un buscador: se elige un motivo
  sugerido (los iniciales y los ya configurados) o se escribe uno nuevo y se
  elige «Agregar «…»». Los elegidos se ven como etiquetas que se pueden quitar.
  Hasta 50 motivos de 160 caracteres.
- Si el caso **no tiene presupuestos cargados**, el Jefe de Compras puede «Elegir
  proveedor sin presupuestos»: informa total, plazo de entrega y modalidad. Queda
  guardado como presupuesto `directo`, sin PDF. Si el mínimo es mayor a 0 (y no
  hay urgencia ni amparo), igual pide el motivo de excepción.
- Si el caso ya tiene presupuestos con PDF, se elige uno de ellos.
- Los presupuestos `directo` no bloquean una nueva elección directa ni cuentan
  para el mínimo. Así, si Gerencia rechaza una elección directa, Compras puede
  elegir otro proveedor directamente.

### Gerencia (S2)

- El parámetro `umbral_gerencia` dejó de usarse (ya no se ve ni se edita). El monto ya no decide nada.
- `CasoCompra.requiere_gerencia` es la marca de Auditoría:
  - Auditoría Médica la pone al aprobar el pedido de compra («Requiere aprobación
    de Gerencia»). Vale para todos los períodos del pedido.
  - Puede cambiarla por caso desde la ficha
    (`POST /financiadores/{id}/compras/{caso}/marca-gerencia/`) mientras el caso
    está «Por cotizar» y sin proveedor elegido. Queda en el historial
    (`gerencia_marcada` / `gerencia_desmarcada`).
- Con la marca, la elección pasa a «En aprobación» (`requiere_por_auditoria`).
  Sin la marca, queda habilitada para emitir la orden, sea cual sea el monto.
- **Supuesto:** elegir un presupuesto que no es el más barato ya no deriva a
  Gerencia por sí solo; se justifica con el motivo de elección.
  `requiere_por_precio` se sigue guardando como dato informativo.

### Motivo de elección (S3)

Obligatorio en toda elección: precio, rapidez, stock, farmacia cercana u otro.
«Otro» exige un texto (hasta 300 caracteres). Se guarda en la selección
(`motivo_eleccion`, `motivo_eleccion_detalle`) y en el historial del caso.

### Firma de OC y AE (S4)

La orden de compra y la autorización de entrega las emite el Jefe de Compras. No
hay firma digital: queda el usuario emisor (`emitida_por`) y los eventos
`orden_emitida` y `entrega_emitida` (con el número de AE) en el historial.

### Proveedor (S5)

- `ingresos_brutos`: opcional, hasta 40 caracteres. También es una columna
  opcional de la planilla Excel.
- `contactos`: lista de contactos por área (presupuesto, facturación,
  tesorería). Cada uno lleva nombre y teléfono o correo. Se editan en la ficha
  del proveedor y quedan en su historial de cambios.
- La planilla Excel suma tres columnas opcionales: `contacto_presupuesto`,
  `contacto_facturacion` y `contacto_tesoreria`, con el formato
  `Nombre; teléfono; correo`. Un contacto mal formado da error en su fila. Las
  planillas anteriores (sin ingresos brutos o sin contactos) siguen importando.
- La modalidad «Cuenta corriente» (con plazo en días) ya existía junto a «Pago
  anticipado».

### PDF de la autorización de entrega (S6)

Incluye «Forma de pago» (modalidad y plazo) y «Autorizada por: nombre · Jefatura
de Compras». El autorizante se guarda al emitir (`datos_emitidos.autorizada_por`),
así un cambio de nombre posterior no altera la AE. Si la elección pasó por
Gerencia, agrega «Aprobación de Gerencia: nombre». Si el usuario no tiene
nombre cargado, se muestra su correo.

## Datos y migración

Migración `financiadores/0033_compras_ajustes_ostel`:

- Es solo aditiva (compatible con deploy rolling): `ParametrosCompras.umbral_gerencia`
  deja de usarse pero la columna se conserva; se borrará en un release posterior.
- Agrega, con `db_default`, `CasoCompra.requiere_gerencia`, `PresupuestoCompra.directo`,
  `SeleccionCompra.motivo_eleccion`, `motivo_eleccion_detalle`,
  `requiere_por_auditoria`, `Proveedor.ingresos_brutos` y `Proveedor.contactos`.
- Las selecciones anteriores conservan `requiere_por_monto` y
  `motivo_otro_precio` como historial.

## Verificación

- Backend: `apps.financiadores.test_ordenes_compra`, `test_compras`,
  `test_proveedores` y `test_entrega_compra` cubren cada criterio de aceptación.
- Frontend: build de Vite, `npm run auditar` y pruebas `node --test` de
  financiadores (incluye `motivosExcepcion.test.mjs`).

## Límites conocidos

- Los contactos por área son opcionales: el sistema no exige uno por cada área.
- Una selección ya «En aprobación» antes de la migración sigue su curso aunque
  el caso no tenga la marca de Auditoría.
- La columna `umbral_gerencia` sin uso se borra en un release posterior, cuando
  ya no quede código viejo corriendo (fase de contracción del deploy rolling).
