# #39 · Reportería restante: contrapartes, disponibilidad, donaciones sin valor y costo por caso o paciente
Rama `juanikitro/issue-39-reporteria-restante` · base `juanikitro/issue-39-costos-rendimiento` (PR #511) · entrega `ask-on-risk`, PR aparte aprobado por el titular.
Verificación: `manage.py test apps.finanzas` en Docker (SQLite y PostgreSQL 16); Playwright `playwright.finanzas-ui.config.js`; recorrido en Orca con datos ficticios.

## Specs

- S1. «Pagos agrupados por contraparte»: el informe hoy muestra todo pago como «Proveedores». Un total por contraparte registrada, con acceso exacto a sus movimientos.
- S2. «Disponibilidad en Reportes ejecutivos y en el PDF» (hoy sólo en Resumen).
- S3. «Donaciones sin valor conocido»: lo desconocido queda explícito y nunca se muestra como cero. «necesitan una migración».
- S4. «Costo total por paciente o caso», «lo limitaría a quienes ya pueden ver esos costos».

Supuestos (reversibles):

- S1: no hay proveedor estructurado. Se agrupa por el nombre registrado, sin unificar variantes de escritura. Sólo pagos: el pagador de un cobro no se infiere de texto libre.
- S3: `valor_referencia` sigue siendo obligatorio en el pedido; `null` declara que no se conoce. Omitirlo es un error, no un desconocido.
- S4: sin permiso para sensibles, los consumos heredan la reserva de su caso. Suma todos los meses. Directo, compartido y operativo se muestran separados, sin un total único, porque hay fuentes no integradas. No muestra nombre, insumos ni pagos.

## Tasks

- [x] T1 · S1 · inline · Risk: none
- [x] T2 · S2 · inline · Risk: none
- [x] T3 · S3 · inline · Risk: item 1 (migración)
- [x] T4 · S4 · inline · Risk: item 2 (acceso a datos por paciente)
- [x] T5 · verificación independiente, navegador, evidencia y PR · inline

## Log

- L1 (2026-12-28): `/issue-solver https://github.com/i-core-tec/plexo/issues/39`
- L2 (2026-12-28): `confirmo el objetivo, pero el issue solo pedia esa optimizacion?`
- L3 (2026-12-28): propuesta de avanzar con los cuatro pendientes en un PR aparte; respuesta: `si`
- Corrección en el recorrido real: la referencia de la cuenta es el número de factura. Agrupar por ella partía a cada proveedor en una fila por factura; S1 agrupa sólo por nombre.
- Ruta: todo inline. Las cuatro partes comparten archivos (`ReportesEjecutivos.jsx`, `ResumenFinanzas.jsx`, documentación); no hay superficies separadas.
- Verificación independiente (ítems 1 y 2): S1, S2 y S3 correctos. S4 con un bloqueo: los consumos de un caso con atenciones reservadas se mostraban a quien no podía abrirlas. Corregido en `operativos_de_casos_en_alcance`, con prueba que falló antes. También `1.0` daba 500 (ahora 400) y una consulta sin resultados ya no se anota en la historia de esa persona.
- Suite de contratos de interfaz: 46 fallas en esta rama, todas presentes también en `qa` sin este cambio. Las 4 pruebas nuevas pasan.
- Reversión de la migración 0034: falla si ya hay donaciones sin valor; habría que valuarlas o quitarlas antes.
- Segunda revisión del bloqueo: quedaba un camino, un consumo valuado con un componente sensible. Corregido con prueba que falló antes.
