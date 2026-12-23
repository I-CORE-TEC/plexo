# SURGE · Máquina de estados de la solicitud de cobertura

Borrador funcional para validar con Belén y OSTEL. La lista de estados
sigue la minuta del [#404]. Los valores propuestos en las decisiones
pendientes permiten revisar el flujo del [#411].

## Transiciones

```mermaid
stateDiagram-v2
    state "Pendiente" as P
    state "Observado" as O
    state "Esperando confirmación" as C
    state "En apelación" as E
    state "Aceptado" as A
    state "Rechazado" as R

    [*] --> P: Afiliado envía
    P --> O: Auditor observa
    O --> P: Afiliado completa y reenvía
    P --> A: Auditor autoriza el pedido completo
    P --> C: Auditor autoriza parcialmente
    P --> R: Auditor rechaza con motivo
    C --> A: Afiliado confirma lo autorizado
    C --> E: Afiliado apela un ítem habilitado
    R --> E: Afiliado apela un rechazo con intentos disponibles
    E --> A: Auditor autoriza el pedido completo
    E --> C: Auditor mantiene o modifica la autorización parcial
    E --> R: Auditor rechaza con motivo
    A --> P: Auditor reabre el expediente con motivo
```

| Evento | Responsable | Aviso al afiliado |
| --- | --- | --- |
| Envío inicial | Afiliado | Correo de recepción |
| Observación | Auditor médico | Correo con enlace a la solicitud |
| Reenvío de la observación en plazo | Afiliado | Confirmación en el portal |
| Autorización parcial | Auditor médico | Correo con estado y enlace. El portal muestra lo autorizado y el plazo para confirmar o apelar |
| Confirmación de lo autorizado | Afiliado | Confirmación en el portal |
| Presentación de apelación | Afiliado | Confirmación en el portal |
| Autorización completa o rechazo, incluida la resolución de una apelación | Auditor médico | Correo con enlace al resultado |
| Reapertura del expediente | Auditor médico | Estado actualizado en el portal |

El [#412] define los eventos de correo configurables, con plantilla
editable y registro de envío en el historial. El mensaje incluye el
estado y un enlace al trámite. Los datos clínicos, las cantidades y
los motivos quedan en el portal autenticado. El [#411] pide que el
correo de autorización parcial informe lo autorizado. El supuesto de
este borrador es informarlo al abrir el enlace para respetar el alcance
del correo del [#412]. Validar esta decisión con OSTEL. WhatsApp queda
suspendido según el [#412].

Una autorización parcial requiere confirmación según el supuesto de
trabajo. La apelación vuelve al mismo auditor por defecto. El [#415] permite que
el financiador configure una segunda instancia externa en **Circuito de
apelaciones**. Esa instancia usa cuentas activas de PLEXO vinculadas al
financiador. Si no hay otro integrante habilitado, la apelación vuelve
al auditor de la decisión. El límite se controla por
ítem y el historial conserva lo pedido, lo autorizado y su motivo en
cada decisión. El rechazo requiere motivo.

Cada transición registra fecha, responsable, estado anterior, estado
resultante y motivo cuando corresponda. El chat y sus adjuntos quedan
vinculados a la solicitud. El [#411] pide rechazar las transiciones inválidas, cerrar el expediente al
autorizar y conservar el historial al reabrir. El supuesto de trabajo
es que el auditor reabre con motivo y devuelve el expediente a
**Pendiente** para una nueva revisión. El estado de cobertura se registra por
separado de la presentación de reintegro y del empadronamiento.

## Decisiones pendientes con Belén y OSTEL

| Punto abierto | Supuesto de trabajo para revisión |
| --- | --- |
| Autorización parcial | Pasa a **Esperando confirmación**. La confirmación lleva a **Aceptado**. Una apelación habilitada lleva a **En apelación**. |
| Vence el plazo de una observación | Conserva **Observado** y muestra el plazo vencido. El reenvío tardío requiere revisión de OSTEL. La minuta retira **Cerrado por vencimiento**. |
| Vence el plazo para confirmar o apelar | Conserva **Esperando confirmación** y muestra el plazo vencido. OSTEL define cómo resolver el trámite antes de habilitar un cambio automático. |
| Año calendario y vencimiento más próximo de RNP o CUD | Evaluar la regla solo para discapacidad. Su aplicación queda pendiente de validación. |
| Valores iniciales | Usar como ejemplos de revisión 5 días hábiles para auditoría, 10 días para responder una observación, 7 días para confirmar o apelar y 1 apelación por ítem. Definir el cómputo de los plazos del afiliado antes de configurar producción. |
| Prestaciones de la primera versión | Usar kinesiología y esclerosis múltiple como escenarios sintéticos de revisión. OSTEL confirma el catálogo habilitado para la primera entrega. |

Validar también con OSTEL qué pasa si, al resolver una apelación, queda
una autorización parcial y el afiliado ya agotó sus intentos. El
borrador permite confirmar lo autorizado y aplica el límite por ítem a
nuevas apelaciones.

## Dependencias para implementación y publicación

| Issue | Requiere |
| --- | --- |
| [#404], #405, #406, #407 y #408 | Sin predecesor declarado |
| #409 | #405 |
| #410 | #405, #407, #408 y #409 |
| [#411] | #410 para implementar y [#404] para cerrar |
| [#412] y #414 | [#411] |
| #413 | [#411] y #406 |
| [#415] y #416 | #413 |
| #417 | [Confirmación externa sobre el formato, canal y acceso](SURGE-INTEGRACION-SUPERINTENDENCIA.md) |
| #418 | #417 y #413 |

La [épica #403] agrupa el trabajo. El criterio de aceptación del [#404]
pide un enlace de T4 a este archivo publicado. Al publicar, agregar en
el [#411] el enlace al documento en GitHub. Los demás issues declaran
sus dependencias en sus descripciones.

## Acceso del afiliado a SURGE (#407)

El ingreso vive en `/mi/surge` y usa la cuenta del portal `/mi`, con
correo e identidad previamente validados. El afiliado ingresa DNI y
número de afiliación. El DNI debe coincidir con el de la cuenta y el
número debe identificar una afiliación vigente en el padrón usado por
«Mi cobertura». El mismo mensaje cubre datos incorrectos y afiliaciones
sin vigencia. El portal limita los intentos por cuenta y por IP.

La validación confirma la afiliación para la sesión del portal. El envío
de solicitudes del #410 deberá volver a comprobar la afiliación vigente
en el servidor antes de crear el trámite.

## Alertas para Auditoría (#416)

La bandeja y el detalle muestran alertas informativas. Si el formulario
incluye las fechas de vigencia, se usan para el período de comparación.
Cuando faltan, la revisión usa el año calendario de la solicitud como
supuesto de trabajo. La autorización se registra hasta el cierre del
año o el vencimiento más próximo de RNP o CUD, según el #413.
Queda por validar con OSTEL si corresponde limitar esta regla a
discapacidad. Un certificado vencido permite presentar la solicitud
y puede renovarse en respuesta a una observación antes de autorizar.

Las disciplinas se configuran en los ítems de la prestación. El
formulario puede pedir el profesional o la matrícula por ítem. Los
documentos pueden identificarse como RNP o CUD y las alertas toman su
fecha declarada de vencimiento.

[épica #403]: https://github.com/I-CORE-TEC/plexo/issues/403
[#415]: https://github.com/I-CORE-TEC/plexo/issues/415
[#404]: https://github.com/I-CORE-TEC/plexo/issues/404
[#411]: https://github.com/I-CORE-TEC/plexo/issues/411
[#412]: https://github.com/I-CORE-TEC/plexo/issues/412
