# :material-timer-sand: Pendientes de OSTEL

!!! abstract "Información y confirmaciones que el proyecto espera de OSTEL"
    Cada fila es una dependencia: mientras siga abierta, los ítems que dependen de ella quedan **"En espera de OSTEL"** y sus plazos se corren en la misma medida (ver [Plazos, dependencias y responsabilidades](methodology.md#plazos-dependencias-y-responsabilidades)). Se actualiza en cada reunión y al cierre de cada versión.

!!! danger "Sin datos personales"
    Esta página nombra lo que falta; nunca incluye datos de afiliados. Los archivos se envían por el repositorio seguro acordado.

**Estados:** :material-circle:{ style="color: #dc2626" } Abierto · :material-circle:{ style="color: #f59e0b" } Respuesta parcial · :material-circle:{ style="color: #16a34a" } Cerrado (con email de confirmación)

**Última actualización:** 02/12/2026

---

## :material-flag-checkered: Generales (kick off) { #generales }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-01 | Designar al referente institucional | Aprobaciones finales y nexo con ICORE | A designar | Kick off | — | :material-circle:{ style="color: #dc2626" } |
| P-02 | Designar referentes por módulo | Reglas de negocio y validación por módulo | Referente institucional | Kick off | — | :material-circle:{ style="color: #dc2626" } |
| P-03 | Informar las casillas oficiales de email | Saber qué emails valen como aprobación | Referente institucional | Kick off | — | :material-circle:{ style="color: #dc2626" } |
| P-04 | Definir la prioridad de módulos | Alcance de la Versión 001 | Referente institucional | Kick off | — | :material-circle:{ style="color: #dc2626" } |
| P-05 | Definir el repositorio seguro para archivos con datos personales | Intercambio de padrones (Ley 25.326) | Referente institucional | Kick off | — | :material-circle:{ style="color: #dc2626" } |
| P-06 | Confirmar el paquete de horas inicial | Validar estimaciones contra el saldo | Referente institucional | Kick off | — | :material-circle:{ style="color: #dc2626" } |
| P-18 | Validar la documentación parcial entregada de los módulos 1 a 4 | Cerrar las propuestas y poder estimar | Referente institucional | Presentación de las propuestas | — | :material-circle:{ style="color: #dc2626" } |
| P-19 | Definir el orden de relevamiento y una fecha de entrega de documentación para cada módulo del 5 al 9 | Planificar las próximas versiones | Referente institucional | Kick off | — | :material-circle:{ style="color: #dc2626" } |

## :material-account-group-outline: 1 · Padrón, Afiliaciones y Aportes { #m1 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-07 | Tabla de motivos de baja (columna MOTIVO), priorizando los códigos 38, 73, 02, 89, 09, 20, 12, 06 y 80 | Interpretar y migrar las bajas | Afiliaciones / Padrón | 21/10/2026 | — | :material-circle:{ style="color: #dc2626" } |
| P-08 | Valores de tipo de documento (columna TIPODOC). Decisión interna en nombre de OSTEL del 02/12/2026 (#223): 1=DNI, 2=LE, 3=LC, 4=CI, 5=PAS; ver `docs/funcionalidades/financiadores-cobertura/ostel-aceptacion.md` (sección Tramo 2) en el repositorio. Sigue abierto hasta la confirmación oficial | Migración del padrón | Afiliaciones / Padrón | 21/10/2026 | — | :material-circle:{ style="color: #f59e0b" } |
| P-09 | Significado de las columnas NROREF, NIV, TABVAL, FACTURA, CARNET, NROBENE, NROPENS, CODEST y CODZON. Parcialmente respondido por OSTEL el 04/12/2026 (#320), que reemplaza la decisión interna DI-4: titular = NROAFI + CODEMP + CODPAR «AAA»; CUILTIT y NROREF no son intercambiables y sólo corroboran; NIV es el nivel del integrante (titular = 00) y no define parentesco; los duplicados se controlan por CARNET + NIV; ver `docs/funcionalidades/financiadores-cobertura/ostel-aceptacion.md` (sección #320). Siguen abiertos TABVAL, FACTURA, NROBENE, NROPENS, CODEST y CODZON | Diccionario de datos completo | Afiliaciones / Padrón | 21/10/2026 | — | :material-circle:{ style="color: #f59e0b" } |
| P-10 | Confirmar el vínculo del grupo familiar: NROREF o exportación con CUILTIT. Decisión interna en nombre de OSTEL del 02/12/2026 (#223): CUILTIT identifica al titular, NROREF corrobora y una discrepancia va a revisión humana; ver `docs/funcionalidades/financiadores-cobertura/ostel-aceptacion.md` (sección Tramo 2) en el repositorio. Sigue abierto hasta la confirmación oficial | Armar el grupo familiar | Afiliaciones / Padrón | 21/10/2026 | — | :material-circle:{ style="color: #f59e0b" } |
| P-11 | Fuente oficial del padrón y de las bajas, y si cada archivo es foto o movimientos del período | Evitar doble conteo | Afiliaciones / Padrón | 21/10/2026 | — | :material-circle:{ style="color: #dc2626" } |
| P-12 | Exportación de afiliados en trámite (Futuros Afiliados) | Migrar el estado "en trámite" | Afiliaciones / Padrón | 21/10/2026 | — | :material-circle:{ style="color: #dc2626" } |
| P-13 | Aclarar diferencias entre lo informado y los archivos: categoría A/P, significado de COD_PLAN y fechas de alta y baja fuera de la regla de inicio y fin de mes. Respondido el 06/11/2026: se admiten bajas fuera de fin de mes. Siguen pendientes la categoría A/P y COD_PLAN | Validar reglas antes de migrar | Afiliaciones / Padrón | 21/10/2026 | — | :material-circle:{ style="color: #f59e0b" } |
| P-14 | Definir si la primera entrega incluye solo el padrón administrativo o también los derechos de cobertura, y quién aprueba cambios | Alcance del módulo 1 | Referente institucional | 21/10/2026 | — | :material-circle:{ style="color: #dc2626" } |

## :material-ticket-outline: 2 · Mesa de Entradas { #m2 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-15 | Documentación pendiente listada en el documento funcional del módulo 2 | Cerrar la propuesta | Mesa de Entradas | Presentación de la propuesta | — | :material-circle:{ style="color: #dc2626" } |

## :material-stethoscope: 3 · Auditoría Médica { #m3 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-16 | Documentación pendiente listada en el documento funcional del módulo 3 | Cerrar la propuesta | Auditoría Médica | Presentación de la propuesta | — | :material-circle:{ style="color: #dc2626" } |

## :material-cash-multiple: 4 · Liquidaciones y Reintegros { #m4 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-17 | Documentación pendiente listada en el documento funcional del módulo 4 | Cerrar la propuesta | Liquidaciones / Tesorería | Presentación de la propuesta | — | :material-circle:{ style="color: #dc2626" } |

## :material-wheelchair-accessibility: 5 · Integración / Discapacidad { #m5 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-20 | Documentación del módulo: circuito actual, normativa, formularios, reportes y ejemplos sin datos personales | Relevar y definir el alcance | A designar | Kick off | — | :material-circle:{ style="color: #dc2626" } |

## :material-package-variant: 6 · Compras y Suministros { #m6 }

| ID | Qué se necesita | Para qué | Responsable OSTEL | Primer pedido | Escalado | Estado |
|---|---|---|---|---|---|:-:|
| P-21 | Documentación del módulo: circuito actual, normativa, formularios, reportes y ejemplos sin datos personales | Relevar y definir el alcance | A designar | Kick off | — | :material-circle:{ style="color: #dc2626" } |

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
