# :material-puzzle-outline: Iniciativas

!!! abstract "Mapa de módulos y acceso a la documentación funcional"
    OSTEL pidió **nueve módulos** sobre PLEXO. Cada uno tiene su estado, su documento funcional y el acceso directo a sus Issues en GitHub. Lo que no figura en el documento funcional aprobado de un módulo está fuera de su alcance.

!!! warning "Estado de la documentación"
    - El documento funcional del **módulo 1** está **aprobado por OSTEL** (04/12/2026). Sigue faltando información de datos para la migración.
    - El **módulo 2** tiene su propuesta presentada, con la aprobación pendiente.
    - El **módulo 3** tiene su documento funcional v2 publicado (16/12/2026), con la validación pendiente.
    - El **módulo 4** tiene documentación **parcial**, con la validación de OSTEL pendiente.
    - El **módulo 6** tiene su documento funcional presentado (10/12/2026), con la validación pendiente.
    - Los módulos **5, 7, 8 y 9** todavía **no tienen documentación**: hasta recibirla no se pueden analizar, proponer ni estimar.

    Ver [Pendientes de OSTEL](pendientes.md).

!!! info "Ajuste acordado en el kick off (24/11/2026)"
    **Compras y Suministros pasa a la Etapa 1.** La Etapa 1 se extiende unos días, que se descuentan de la Etapa 2: el programa sigue siendo de 80 días hábiles. Los días de cada módulo se fijan en el plan ajustado (ver [Plan del programa](plan.md)).

---

## :material-view-dashboard-outline: Resumen

| # | Módulo | Estado | Plan (días hábiles) | Documento funcional | Issues | Pendientes |
|:-:|---|---|:-:|---|---|---|
| 1 | :material-account-group-outline: **Padrón, Afiliaciones y Aportes** | :material-circle:{ style="color: #4f46e5" } Aprobado (04/12/2026) | 1 – 25 | Pendiente de publicación | [Ver](https://github.com/I-CORE-TEC/plexo/issues?q=label%3Am1-padron) | [Ver](pendientes.md#m1) |
| 2 | :material-ticket-outline: **Mesa de Entradas** | :material-circle:{ style="color: #f59e0b" } Propuesta presentada — aprobación pendiente | 1 – 25 | Pendiente de publicación | [Ver](https://github.com/I-CORE-TEC/plexo/issues?q=label%3Am2-mesa-entradas) | [Ver](pendientes.md#m2) |
| 3 | :material-stethoscope: **Auditoría Médica** | :material-circle:{ style="color: #f59e0b" } Documentado (v2) — validación pendiente | 16 – 40 | [Ver](propuestas/ostel-m3-auditoria-autorizaciones-v2.html) | [Ver](https://github.com/I-CORE-TEC/plexo/issues?q=label%3Am3-autorizaciones) | [Ver](pendientes.md#m3) |
| 4 | :material-cash-multiple: **Liquidaciones y Reintegros** | :material-circle:{ style="color: #f59e0b" } Parcial — validación pendiente | 31 – 50 | Pendiente de publicación | [Ver](https://github.com/I-CORE-TEC/plexo/issues?q=label%3Am4-liquidaciones) | [Ver](pendientes.md#m4) |
| 5 | :material-wheelchair-accessibility: **Integración / Discapacidad** | :material-circle:{ style="color: #dc2626" } Sin documentación | 41 – 60 (*) | Pendiente de OSTEL | [Ver](https://github.com/I-CORE-TEC/plexo/issues?q=label%3Am5-discapacidad) | [Ver](pendientes.md#m5) |
| 6 | :material-package-variant: **Compras y Suministros** | :material-circle:{ style="color: #f59e0b" } Documentado — validación pendiente | Etapa 1 (†) | [Ver](propuestas/ostel-m6-compras-recupero-v1.html) | [Ver](https://github.com/I-CORE-TEC/plexo/issues?q=label%3Am6-compras) | [Ver](pendientes.md#m6) |
| 7 | :material-chart-bar: **Estadísticas** | :material-circle:{ style="color: #dc2626" } Sin documentación | 61 – 80 (*) | Pendiente de OSTEL | [Ver](https://github.com/I-CORE-TEC/plexo/issues?q=label%3Am7-estadisticas) | [Ver](pendientes.md#m7) |
| 8 | :material-bank-outline: **Administración, Contabilidad y Finanzas** | :material-circle:{ style="color: #dc2626" } Sin documentación | 61 – 80 (*) | Pendiente de OSTEL | [Ver](https://github.com/I-CORE-TEC/plexo/issues?q=label%3Am8-administracion) | [Ver](pendientes.md#m8) |
| 9 | :material-scale-balance: **Legales** | :material-circle:{ style="color: #dc2626" } Sin documentación | 51 – 65 (*) | Pendiente de OSTEL | [Ver](https://github.com/I-CORE-TEC/plexo/issues?q=label%3Am9-legales) | [Ver](pendientes.md#m9) |

(*) Etapa 2: alcance preliminar, sujeto a la documentación de OSTEL. Los días se ajustan en el plan ajustado.<br>
(†) Pasó a la Etapa 1 en el kick off. El documento funcional propone 15 días hábiles después de Auditoría Médica; la fecha se fija en el plan ajustado. Ver [Plan del programa y estimaciones](plan.md).

```mermaid
flowchart LR
    S1([Sin documentación]) --> S2[Documentación parcial]
    S2 --> S3[Propuesta presentada]
    S3 --> S4{Aprobada<br/>por email}
    S4 --> S5[En desarrollo]
    S5 --> S6([Desplegada])

    classDef red fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
    classDef amber fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef blue fill:#eef2ff,stroke:#4f46e5,color:#1e1b4b
    classDef green fill:#dcfce7,stroke:#16a34a,color:#14532d
    class S1 red
    class S2,S3 amber
    class S4,S5 blue
    class S6 green
```

---

## :material-file-document-edit-outline: Módulos con documentación

=== "1 · Padrón, Afiliaciones y Aportes"

    **Objetivo:** que el padrón deje de ser una foto mensual y pase a ser un historial de movimientos con fecha de vigencia.

    - Alta, baja, reingreso, cambio de empresa y cambio de condición laboral como movimientos registrados.
    - Grupo familiar y vínculo con el titular.
    - Circuito de Futuros Afiliados, cierre mensual y alta efectiva.
    - Importación del padrón actual y proceso de bajas.

    **Estado:** documento funcional aprobado por OSTEL el 04/12/2026.

    **Avance:** la importación se probó en un entorno aislado con el padrón de octubre de 2026: 5.746 de las 5.754 personas se importaron sin observaciones. Las 8 restantes requieren corrección (P-32). Queda por desarrollar la asignación de planes y grupos familiares para todo el padrón.

    **Pendiente:** completar el diccionario de datos y las exportaciones para migrar (P-09 a P-14 y P-26 a P-29), el fin de cobertura para los motivos 89 y 05 (P-30) y las correcciones del padrón (P-32).

=== "2 · Mesa de Entradas"

    **Objetivo:** una puerta única de entrada y salida para todos los trámites, con estado, responsable y tiempos.

    - Registro de trámites como tickets con estados (Recibido, En análisis, Pendiente de información, Escalado, Resuelto, Cerrado, Reabierto).
    - Bandejas por área y escalamiento.
    - Trámites de afiliados y soporte de uso de PLEXO sobre el mismo motor, en bandejas separadas.
    - Cerrar un ticket no ejecuta operaciones: la decisión de fondo se toma en Auditoría Médica (autorizar) y en Liquidaciones (pagar).

    **Avance:** circuito de tickets desarrollado y probado internamente: bandejas por área, toma, derivación y avisos al coordinador.

    **Pendiente:** aprobación por email de la propuesta de la ticketera (P-15), tratada en la reunión del 11/12/2026.

=== "3 · Auditoría Médica"

    **Objetivo:** que cada pedido de autorización muestre en qué área está, quién lo resolvió y por qué.

    - Prácticas, internaciones, medicamentos de alto costo y prótesis.
    - Paso por Auditoría Administrativa, Auditoría Médica, Servicio Social y Gerencia.
    - Validaciones de cobertura contra el padrón (módulo 1).
    - Las autorizaciones vinculadas a discapacidad se coordinan con el módulo 5.

    **Estado:** documento funcional v2 publicado el 16/12/2026, con las respuestas de OSTEL recibidas ese día. [:octicons-arrow-right-16: Ver documento funcional](propuestas/ostel-m3-auditoria-autorizaciones-v2.html)

    **Avance:** circuito principal desarrollado y probado internamente, desde el pedido hasta el comprobante o la nota de negativa. Quedan funciones por desarrollar.

    **Pendiente:** validar las definiciones D1 a D12 y enviar la documentación que lista el documento (P-16).

=== "4 · Liquidaciones y Reintegros"

    **Objetivo:** ordenar el recorrido desde el pedido o la factura hasta el pago, con documentación y validaciones en cada paso.

    - Recepción de facturas de prestadores y débitos.
    - Reintegros a afiliados con su documentación, aprobación y pase a pago.
    - El pase a pago y los registros contables se coordinan con el módulo 8.

    **Avance:** versión de prueba del circuito de reintegros, probada internamente. La liquidación a prestadores está en análisis.

    **Pendiente:** validación de OSTEL (P-17).

=== "6 · Compras y Suministros"

    **Objetivo:** seguir cada compra de medicamentos, prótesis y órtesis desde la autorización de Auditoría hasta la entrega al afiliado, y presentar su recupero ante la Superintendencia.

    - Alcance: solo el circuito de medicamentos, prótesis y órtesis. Las compras generales y los insumos van con el módulo 8.
    - Presupuestos, orden de compra y autorización de entrega al afiliado.
    - Remito, control de la factura del proveedor y pase a Tesorería.
    - Recupero ante el SURGE (Res. SSSalud 731/2023): el auditor indica si el caso tiene recupero, y el legajo se arma con la documentación médica y contable.
    - Alerta de urgencia o amparo en todo el circuito.

    **Estado:** documento funcional v1 presentado el 10/12/2026. [:octicons-arrow-right-16: Ver documento funcional](propuestas/ostel-m6-compras-recupero-v1.html)

    **Avance:** circuito desarrollado y probado internamente, desde el presupuesto hasta el recupero. Quedan correcciones pendientes.

    **Pendiente:** validar las definiciones que siguen abiertas (P-31) y enviar el listado de proveedores (P-21). Las reglas acordadas en diciembre se incorporan en la próxima versión del documento.

---

## :material-folder-alert-outline: Módulos sin documentación

El alcance de estos módulos se define cuando OSTEL entregue su documentación: procesos actuales, normativa aplicable, formularios, reportes que se usan hoy y ejemplos reales (sin datos personales). Hasta entonces, la descripción es solo orientativa.

<div class="grid cards" markdown>

-   :material-wheelchair-accessibility:{ .lg .middle } **5 · Integración / Discapacidad**

    ---

    Prestaciones por discapacidad e integración escolar, con su documentación respaldatoria y su relación con la Superintendencia (SUR).

-   :material-chart-bar:{ .lg .middle } **7 · Estadísticas**

    ---

    Indicadores y reportes de gestión sobre los datos de los demás módulos.

-   :material-bank-outline:{ .lg .middle } **8 · Administración, Contabilidad y Finanzas**

    ---

    Circuitos administrativos, contables y financieros, incluidos recaudación, pagos, retenciones y conciliación bancaria.

-   :material-scale-balance:{ .lg .middle } **9 · Legales**

    ---

    Seguimiento de temas, reclamos y expedientes legales de la obra social.

</div>

---

## :material-cancel: Fuera del alcance actual

Estos temas no están incluidos en ningún módulo. Se revisan si aparecen al relevar los módulos 5 a 9, y en ese caso se estiman aparte:

- Intercambio en línea con ARCA, ANSES y la Superintendencia de Servicios de Salud.
- Portal del afiliado y portal de prestadores.
- Base de conocimiento, bots y WhatsApp Business.
- Lectura automática de documentos (OCR).

---

!!! note "Cómo se actualiza esta página"
    Cuando OSTEL aprueba por email el documento funcional de un módulo, se publica el enlace en la columna **Documento funcional** y el estado pasa a **Aprobada por email**. Cada versión posterior del documento se publica con su número de versión; la versión vigente es la última aprobada.
