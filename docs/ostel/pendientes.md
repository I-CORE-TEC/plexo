# :material-timer-sand: Pendientes de OSTEL

!!! abstract "Información y confirmaciones que el proyecto espera de OSTEL"
    Cada fila es una dependencia: mientras siga abierta, los ítems que dependen de ella quedan **"En espera de OSTEL"** y sus plazos se corren en la misma medida (ver [Plazos, dependencias y responsabilidades](methodology.md#plazos-dependencias-y-responsabilidades)). Se actualiza en cada reunión y al cierre de cada versión.

!!! danger "Sin datos personales"
    Esta página nombra lo que falta; nunca incluye datos de afiliados. Los archivos se envían por el repositorio seguro acordado.

**Estados:** :material-circle:{ style="color: #dc2626" } Abierto · :material-circle:{ style="color: #f59e0b" } Respuesta parcial · :material-circle:{ style="color: #16a34a" } Cerrado (con email de confirmación)

**Última actualización:** 30/12/2026

---

## :material-flag-checkered: Generales (kick off) { #generales }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-01 | Designar al referente institucional | Aprobaciones finales y nexo con ICORE | A designar | Kick off | — | :material-circle:{ style="color: #dc2626" } |
| P-02 | Designar referentes por módulo | Reglas de negocio y validación por módulo | Referente institucional | Kick off | — | :material-circle:{ style="color: #dc2626" } |
| P-03 | Informar las casillas oficiales de email | Saber qué emails valen como aprobación | Referente institucional | Kick off | — | :material-circle:{ style="color: #dc2626" } |
| P-04 | Definir la prioridad de módulos. Acordado en el kick off del 24/11/2026: la Etapa 1 incluye Padrón, Mesa de Entradas, Auditoría Médica, Liquidaciones y Reintegros, y Compras y Suministros. Falta la confirmación por email de la minuta | Alcance de la Versión 001 | Referente institucional | Kick off | — | :material-circle:{ style="color: #f59e0b" } |
| P-05 | Definir el repositorio seguro para archivos con datos personales | Intercambio de padrones (Ley 25.326) | Referente institucional | Kick off | — | :material-circle:{ style="color: #dc2626" } |
| P-06 | Confirmar el paquete de horas inicial | Validar estimaciones contra el saldo | Referente institucional | Kick off | — | :material-circle:{ style="color: #dc2626" } |
| P-18 | Validar la documentación parcial entregada de los módulos 1 a 4. **Módulo 1 aprobado el 04/12/2026.** Módulo 2: la propuesta de la ticketera se reenvió por email el 01/12/2026 y se trató en la reunión del 11/12/2026; falta la aprobación por email. Módulo 3: respuestas recibidas el 16/12/2026 e incorporadas en la versión 2 del documento, que falta validar (P-16). Módulo 4: falta la validación (P-17) | Cerrar las propuestas y poder estimar | Referente institucional | Presentación de las propuestas | — | :material-circle:{ style="color: #f59e0b" } |
| P-19 | Definir el orden de relevamiento y una fecha de entrega de documentación para cada módulo del 5 al 9 | Planificar las próximas versiones | Referente institucional | Kick off | — | :material-circle:{ style="color: #dc2626" } |
| P-25 | Confirmar la fecha de inicio del proyecto (día 1 del plan) | Fijar las fechas del plan ajustado | Referente institucional | Minuta del kick off (25/11/2026) | — | :material-circle:{ style="color: #dc2626" } |

## :material-account-group-outline: 1 · Padrón, Afiliaciones y Aportes { #m1 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-07 | Tabla de motivos de baja (columna MOTIVO), priorizando los códigos 38, 73, 02, 89, 09, 20, 12, 06 y 80. Respondido el 04/12/2026 con el catálogo del sistema actual: están los nueve códigos prioritarios con su descripción. Lo que falta, el significado de la columna LOGICO, sigue en P-26 | Interpretar y migrar las bajas | Afiliaciones / Padrón | 21/10/2026 | — | :material-circle:{ style="color: #16a34a" } |
| P-08 | Valores de tipo de documento (columna TIPODOC). Respondido el 04/12/2026 con el catálogo del sistema actual: 0 = en trámite, 1 = CI (inactivo), 2 = LE, 3 = LC, 4 = DU, 5 = pasaporte, 6 = CM. Reemplaza el valor provisorio publicado antes, que tenía cruzados los códigos 1 y 4 | Migración del padrón | Afiliaciones / Padrón | 21/10/2026 | — | :material-circle:{ style="color: #16a34a" } |
| P-09 | Significado de las columnas NROREF, NIV, TABVAL, FACTURA, CARNET, NROBENE, NROPENS, CODEST y CODZON. Respondido en parte el 04/12/2026: NROREF es la referencia al titular; NIV es el nivel del integrante (titular = 00) y no define parentesco; CARNET + NIV controla duplicados. Falta el significado de TABVAL, FACTURA, NROBENE, NROPENS, CODEST y CODZON | Diccionario de datos completo | Afiliaciones / Padrón | 21/10/2026 | — | :material-circle:{ style="color: #f59e0b" } |
| P-10 | Confirmar el vínculo del grupo familiar: NROREF o exportación con CUILTIT. Respondido en parte el 04/12/2026: el titular se identifica con NROAFI + CODEMP + CODPAR «AAA», y CUILTIT y NROREF no son intercambiables. Con el padrón de octubre, que ya trae CUILTIT, los 1.080 familiares encuentran un único titular. **Regla que propone ICORE:** agrupar por NROAFI + CODEMP y confirmar el titular con CUILTIT. Falta que OSTEL la apruebe y aclare el NIV: hay titulares con un valor distinto de 00 y familiares con 00 | Armar el grupo familiar | Afiliaciones / Padrón | 21/10/2026 | — | :material-circle:{ style="color: #f59e0b" } |
| P-11 | Fuente oficial del padrón y de las bajas, y si cada archivo es foto o movimientos del período. Respuesta del 04/12/2026: no hay una regla general y los casos contradictorios requieren revisar antecedentes. ICORE propone una regla de precedencia y OSTEL la aprueba | Evitar doble conteo | Afiliaciones / Padrón | 21/10/2026 | — | :material-circle:{ style="color: #f59e0b" } |
| P-12 | Exportación de afiliados en trámite (Futuros Afiliados) | Migrar el estado "en trámite" | Afiliaciones / Padrón | 21/10/2026 | — | :material-circle:{ style="color: #dc2626" } |
| P-13 | Aclarar diferencias entre lo informado y los archivos: categoría A/P, significado de COD_PLAN y fechas de alta y baja fuera de la regla de inicio y fin de mes. Respondido en parte: el 06/11/2026 se admiten bajas fuera de fin de mes, y el 04/12/2026 se explicó que las demás fechas fuera de regla vienen de reingresos y rectificaciones. El diccionario de códigos indica que A es activo y P es pasivo, y describe los 12 planes que usa el padrón. Falta confirmar qué cobertura corresponde a cada plan | Validar reglas antes de migrar | Afiliaciones / Padrón | 21/10/2026 | — | :material-circle:{ style="color: #f59e0b" } |
| P-14 | Definir si la primera entrega incluye solo el padrón administrativo o también los derechos de cobertura, y quién aprueba cambios | Alcance del módulo 1 | Referente institucional | 21/10/2026 | — | :material-circle:{ style="color: #dc2626" } |
| P-26 | Significado de la columna LOGICO de la tabla de motivos de baja | Interpretar las bajas | Afiliaciones / Padrón | 04/12/2026 | — | :material-circle:{ style="color: #dc2626" } |
| P-27 | Exportación del padrón con las columnas CUILTIT, CODEMP, ESTADO y MOROSO. Recibido el padrón de octubre de 2026 (5.754 personas) con CUILTIT y CODEMP completos. Faltan ESTADO, que llegó vacía, y MOROSO | Vincular el grupo familiar y migrar el estado del afiliado | Afiliaciones / Padrón | 04/12/2026 | — | :material-circle:{ style="color: #f59e0b" } |
| P-28 | Exportación de la auditoría de movimientos del sistema actual (altas, bajas, modificaciones, reingresos y vencimientos). El padrón de octubre no la reemplaza: no trae fechas de baja | Migrar el padrón con su historial | Afiliaciones / Padrón | 04/12/2026 | — | :material-circle:{ style="color: #dc2626" } |
| P-29 | Formato de los archivos de aportes y del archivo de novedades de la Superintendencia | Importar aportes y novedades | Afiliaciones / Padrón | Propuesta del módulo 1 | — | :material-circle:{ style="color: #dc2626" } |
| P-30 | Fin de cobertura después de una baja. Respondido el 09/12/2026: la cobertura es mensual; en renuncia o despido sigue hasta el último día del mes de la baja más 3 meses, con el grupo familiar; en cambio de obra social (09, 38, 73) hasta fin de mes; en fallecimiento (02), hasta ese día. Faltan el motivo 89 (afiliado no aportante) y confirmar que el 05 (retiro voluntario) se trata como renuncia | Calcular el fin de cobertura según el motivo de baja | Afiliaciones / Padrón | 27/11/2026 | — | :material-circle:{ style="color: #f59e0b" } |
| P-32 | Corregir 8 personas del padrón de octubre cuyo documento no coincide con el CUIL. El detalle se envía por el repositorio seguro (P-05) | Completar la importación del padrón | Afiliaciones / Padrón | 30/12/2026 | — | :material-circle:{ style="color: #dc2626" } |

## :material-ticket-outline: 2 · Mesa de Entradas { #m2 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-15 | Aprobar la propuesta de la ticketera (documento funcional del módulo 2, reenviado por email el 01/12/2026). Se trató en la reunión del 11/12/2026; falta la aprobación por email | Cerrar la propuesta | Mesa de Entradas | Presentación de la propuesta | — | :material-circle:{ style="color: #dc2626" } |

## :material-stethoscope: 3 · Auditoría Médica { #m3 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-16 | Validar el [documento funcional v2](propuestas/ostel-m3-auditoria-autorizaciones-v2.html) del módulo 3 y sus definiciones D1 a D12. Recibidas el 16/12/2026 las respuestas al cuestionario. Faltan: archivo del nomenclador, prestaciones que requieren autorización y topes por plan, contratos capitados, zona de los prestadores, motivos de rechazo y ejemplos de comprobante, negativa e informe de terreno | Cerrar el documento funcional | Auditoría Médica | Presentación de la propuesta | — | :material-circle:{ style="color: #f59e0b" } |

## :material-cash-multiple: 4 · Liquidaciones y Reintegros { #m4 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-17 | Validar el documento funcional del módulo 4, entregado con la propuesta de implementación, y enviar la documentación que lista como pendiente | Cerrar la propuesta | Liquidaciones / Tesorería | Presentación de la propuesta | — | :material-circle:{ style="color: #dc2626" } |

## :material-wheelchair-accessibility: 5 · Integración / Discapacidad { #m5 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-20 | Documentación del módulo: circuito actual, normativa, formularios, reportes y ejemplos sin datos personales | Relevar y definir el alcance | A designar | Kick off | — | :material-circle:{ style="color: #dc2626" } |

## :material-package-variant: 6 · Compras y Suministros { #m6 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-21 | Documentación del módulo. Recibidos el circuito (01/12/2026) y las respuestas a las 11 preguntas (10/12/2026): el alcance es el circuito de medicamentos, prótesis y órtesis, y el recupero SURGE. Faltan el listado de proveedores separado del de prestadores, los ejemplos que OSTEL va a confeccionar y el volumen mensual | Relevar y definir el alcance | A designar | Kick off | — | :material-circle:{ style="color: #f59e0b" } |
| P-31 | Validar las definiciones D1 a D10 del documento funcional. Respondidas en las reuniones del 11/12 y del 15/12/2026: el mínimo de presupuestos es configurable (de 0 a 5), el pase a Gerencia lo decide Auditoría y no depende del monto, el motivo de elección se registra siempre, y la orden de compra y la autorización de entrega las firma el responsable de Compras. Falta confirmar el resto | Cerrar el documento funcional | Compras y Suministros | 10/12/2026 | — | :material-circle:{ style="color: #f59e0b" } |

## :material-chart-bar: 7 · Estadísticas { #m7 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-22 | Listado de indicadores y reportes que se usan hoy o que se necesitan, con su frecuencia y destinatario | Relevar y definir el alcance | A designar | Kick off | — | :material-circle:{ style="color: #dc2626" } |

## :material-bank-outline: 8 · Administración, Contabilidad y Finanzas { #m8 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-23 | Documentación del módulo: circuitos administrativos, contables y financieros, plan de cuentas, reportes y ejemplos sin datos personales | Relevar y definir el alcance | A designar | Kick off | — | :material-circle:{ style="color: #dc2626" } |

## :material-scale-balance: 9 · Legales { #m9 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-24 | Documentación del módulo: tipos de temas legales, circuito actual, plazos y ejemplos sin datos personales | Relevar y definir el alcance | A designar | Kick off | — | :material-circle:{ style="color: #dc2626" } |

---

!!! note "Cómo se usa esta página"
    - Cada pedido nuevo se envía por email y se agrega acá el mismo día, con su ID.
    - **Escalado** registra la fecha en que el pedido se escaló al referente institucional (día hábil 5 sin respuesta).
    - Un pendiente pasa a **Cerrado** solo cuando la respuesta llega por email desde una casilla oficial y resuelve lo pedido.
    - Los pendientes cerrados se mantienen en la tabla para conservar el historial de esperas.
