# I-Core Salud

Lenguaje del sistema para los procesos asistenciales y su gestión administrativa.

## Pacientes y registros

**Paciente**:
Persona registrada en una institución para recibir atención. Cada institución registra a sus pacientes por separado.
_Evitar_: Ciudadano, afiliado.

**Padrón de pacientes**:
Conjunto de pacientes registrados en una institución. Es distinto del padrón de afiliados del financiador.

**Ficha administrativa**:
Identificación, domicilio, cobertura administrativa y consentimiento de un paciente. Se consulta sin acceso a datos clínicos.

**Historia clínica**:
Registro clínico de un paciente en una institución: evolución, antecedentes, estudios y recetas. Se abre con su primera atención registrada.

**Paciente sin historia clínica**:
Paciente registrado que todavía no tiene una atención registrada. Tiene ficha administrativa, pero no historia clínica.

## Finanzas y cobertura

**Financiador**:
Organización, como una obra social, mutual o prepaga, que asume el pago de prestaciones según las condiciones de cobertura aplicables. Sus usuarios son las personas que operan en su nombre.

**Afiliación**:
Vínculo administrativo de una persona con un financiador que identifica sus condiciones de cobertura.

**Afiliación del caso**:
Afiliación elegida al ingresar a un caso asistencial. Se conserva durante ese caso aunque luego cambie o venza; una corrección expresa queda registrada y no modifica cargos anteriores.

**Padrón de afiliados del financiador**:
Conjunto de afiliaciones administrado por el financiador. Incluye personas que todavía no fueron atendidas en un hospital de Salud.

**Ficha del afiliado**:
Consulta de la identificación y gestión administrativa de una afiliación, junto con sus prestaciones y autorizaciones en los hospitales dentro del alcance del financiador. No incluye el texto de las justificaciones; los datos de salud y cobranza del padrón tienen acceso propio y la historia clínica del financiador conserva su alcance separado.
_Evitar_: Historia clínica del afiliado, resumen clínico.

**Estado administrativo de la afiliación**:
Situación del trámite y de la baja registrada por el financiador, independiente del derecho actual a prestaciones.

**Baja administrativa**:
Fecha y causa informadas del cese administrativo de una afiliación. Puede coexistir con prestaciones vigentes mientras no se registre su finalización.

**Finalización de cobertura**:
Cierre explícito del derecho actual a nuevas prestaciones de una afiliación, con motivo y autor registrados; conserva las afiliaciones elegidas en casos anteriores.

**Legajo del afiliado**:
Registro de las presentaciones documentales, su verificación y sus vencimientos para el trámite de afiliación. Una presentación registrada no implica que exista un archivo adjunto.

**Datos de salud del padrón**:
Condiciones y certificados informados al financiador para administrar la afiliación, con acceso específico. Son distintos de las evoluciones clínicas de los hospitales.

**Situación de cobranza informada**:
Declaración del financiador sobre el estado de pago y la modalidad de cobranza de una afiliación, con fecha y fuente. No constituye una conciliación ni un cálculo de deuda y no modifica por sí sola el derecho a prestaciones.
_Evitar_: Cuenta corriente calculada, conciliación bancaria.

**Auditoría Médica designada**:
Usuarios expresamente designados por un financiador para consultar futuras prescripciones clínicas dentro de su alcance y registrar su evaluación. La institución prestadora incorpora la prescripción al solicitar autorización. La designación no se infiere de administración, operación, auditoría administrativa ni otros accesos clínicos; no concede historia clínica general. La evaluación médica no es, por definición, una prueba de prestación realizada, factura ni pago.

**Historia clínica del financiador**:
Evoluciones firmadas de los casos que ingresaron con la cobertura del financiador en hospitales dentro de su alcance, consultadas con un motivo registrado. No incluye alergias, antecedentes, estudios, recetas ni casos de otra cobertura.
_Evitar_: Historia clínica completa, historia del afiliado.

**Carga incremental del padrón**:
Incorporación o actualización de las afiliaciones incluidas en una carga. No realiza bajas y conserva las afiliaciones omitidas.

**Plan**:
Conjunto identificado de condiciones de cobertura ofrecido por un financiador.

**Cobertura de salud**:
Condiciones que determinan qué prestaciones financia un plan o financiador y con qué límites de cantidad o participación en el importe.
_Evitar_: Cobertura de actividad, que en el reparto de costos expresa otro concepto.

**Porcentaje de cobertura**:
Porción del arancel aplicable que cubre el financiador según la regla del plan.

**Tope de cantidad**:
Número máximo de prestaciones cubiertas bajo una regla durante el período definido. Es opcional y puede combinarse con un porcentaje de cobertura.

**Período de cobertura**:
Mes o año calendario en el que se cuentan los usos sujetos a un tope. El cupo mensual se renueva al comenzar cada mes y el anual el 1 de enero.

**Cupo disponible**:
Cantidad de prestaciones cubiertas que le quedan al afiliado bajo un tope, considerando usos en Salud, consumos externos y reservas activas. Se comparte entre hospitales y es independiente por financiador: cambiar de hospital o plan conserva los consumos del período, y regresar a un financiador conserva su acumulado previo.

**Reserva de cupo de cobertura**:
Uso del cupo comprometido al confirmar que se realizará una prestación, que reduce la disponibilidad para otras confirmaciones. Se convierte en consumo al registrarse la realización y se libera si se cancela; consultar la cobertura no constituye una reserva.

**Reserva antigua**:
Reserva de cobertura aún abierta que requiere revisión del hospital. Se libera tras confirmar que la prestación no se realizó; su antigüedad por sí sola no produce el vencimiento.

**Consumo externo informado**:
Uso de cobertura de un afiliado en una institución ajena a Salud, declarado por el financiador con prestación, fecha y cantidad para computarlo en el cupo correspondiente.

**Identificación del afiliado**:
Combinación del número de afiliado y el documento de la persona dentro de un financiador. Permite contrastar a quién corresponde un consumo informado.

**Lote de consumos externos**:
Conjunto de consumos externos presentado por un financiador en una misma carga. Puede incluir varias prestaciones y varios afiliados.

**Referencia externa del consumo**:
Identificador de origen que permite reconocer un consumo del financiador cuando se informa nuevamente. Es un dato opcional.

**Posible duplicado**:
Consumo informado que coincide con otro en datos relevantes y requiere revisión para distinguir un reenvío de un uso diferente.

**Discrepancia de cobertura por información tardía**:
Situación en que un consumo informado tarde muestra que una prestación se había registrado como cubierta cuando el cupo ya estaba agotado. Conserva la decisión original y requiere revisión.

**Catálogo común de prestaciones**:
Conjunto de prestaciones de referencia de Salud, administrado por plataforma. Permite reconocer una misma prestación entre hospitales y financiadores.

**Catálogo de prestaciones del financiador**:
Selección del catálogo común que forma parte de la oferta de cobertura de un financiador. Sus planes pueden establecer condiciones de cobertura diferentes para esas prestaciones.

**Prestación no cubierta**:
Prestación para la que la cobertura evaluada no asigna un importe al financiador. El agotamiento del cupo es uno de sus motivos.

**Prestación**:
Servicio asistencial identificable, como una consulta o una radiografía, al que pueden aplicarse condiciones de cobertura y un arancel.

**Costo interno**:
Valor de los recursos utilizados para prestar la atención.
_Evitar_: Arancel, cargo, cobro.

**Arancel**:
Precio aplicable a una prestación. Es distinto de lo que le cuesta a la institución realizarla.

**Arancel general del hospital**:
Precio definido por el hospital para una prestación, aplicable por defecto a los financiadores.

**Arancel acordado**:
Precio de una prestación convenido entre un hospital y un financiador como excepción al arancel general del hospital.

**Aceptación de pago particular**:
Conformidad del paciente para pagar una prestación identificada, tras informarle el importe a su cargo. Se refiere a esa prestación y a ese importe.

**Copago**:
Parte del arancel a cargo del paciente en una prestación con cobertura parcial del financiador. Su pago requiere la aceptación de esa prestación y del importe informado.

**Rechazo de asumir un importe**:
Decisión del hospital de no hacerse cargo de la parte del arancel que el paciente no aceptó pagar. No constituye una aceptación del paciente ni una cancelación de la prestación.

**Saldo pendiente de resolución administrativa**:
Importe de una prestación realizada que el paciente no aceptó pagar y que el hospital rechazó asumir. Permanece identificado para resolver su tratamiento, sin atribuirlo automáticamente al paciente o al financiador ni considerarlo cobrado.

**Responsable de resolución administrativa**:
Persona de Finanzas designada por un hospital, con autorización expresa para decidir si esa institución asume un importe y gestionar los saldos pendientes de resolución administrativa.

**Resolución de un saldo pendiente**:
Decisión registrada que cierra la revisión porque el hospital asume el importe o porque el paciente o financiador acepta expresamente pagarlo, con respaldo para la prestación y el importe. Conserva el historial; el cobro se registra cuando ocurre.

**Solicitud manual de autorización**:
Pedido de autorización previa que el financiador registra a partir de un requerimiento directo, sin que lo origine un caso de un hospital. Se refiere a una prestación futura en una institución con convenio vigente y, una vez aprobada, se usa como cualquier otra autorización cuando esa institución realiza la prestación. El propio financiador actúa como solicitante y la institución la conoce recién al atender. No documenta autorizaciones de prestaciones ya realizadas.
_Evitar_: Autorización retroactiva.

**Cargo**:
Importe atribuido a un responsable de pago por una prestación realizada.
_Evitar_: Cobro, costo interno.

**Cobro**:
Entrada de dinero registrada para cancelar total o parcialmente un cargo.
_Evitar_: Cargo, cobertura.

**Finalización de afiliación**:
Fin explícito de la afiliación vigente de una persona. Impide elegirla para nuevos casos y conserva la afiliación fijada en los casos anteriores, su identidad y los consumos del período.

**Reactivación de afiliación**:
Restablecimiento explícito de una afiliación finalizada. Conserva la identidad y los consumos anteriores; no ocurre por incluir a la persona en una importación.

**Cierre de convenio**:
Fin del acuerdo vigente entre un hospital y un financiador. Conserva las prestaciones y cargos registrados; una nueva relación requiere otro convenio.

**Acceso histórico pendiente**:
Consulta limitada del financiador a operaciones propias que todavía requieren atención o resolución económica, aunque haya terminado la afiliación o el convenio. Un saldo del paciente no habilita por sí solo ese acceso.

**Registro de factura**:
Constancia que un financiador guarda sobre una factura, nota de crédito o nota de débito recibida de una contraparte o emitida por él fuera de Salud. Salud no la emite ni verifica su validez fiscal, y su importe no genera cargos ni cobros.
_Evitar_: Factura emitida por Salud, factura aprobada, factura paga.

**Factura recibida**:
Registro de factura emitida por una contraparte al financiador.

**Factura emitida por el financiador**:
Registro de una factura que el financiador emitió en su propio sistema fiscal.
_Evitar_: Factura emitida, sin aclarar por quién.

**Contraparte de la factura**:
Institución o afiliado que emite una factura recibida o recibe una factura emitida por el financiador. Puede estar vinculada a un convenio o a una afiliación del financiador, o identificarse sólo por su nombre.

## Gestión institucional

**Requiere atención**:
Pendientes que la persona puede resolver desde su rol en la institución activa. Se agrupan en pendientes de configuración, que son pasos de puesta en marcha sin completar, y alertas de operación, que son casos urgentes activos, una espera promedio de 30 minutos o más, y turnos pasados sin presente ni ausente registrado.
_Evitar_: Alertas a secas, porque no distingue configuración de operación.

**Pendiente de configuración**:
Paso de puesta en marcha que la institución todavía no completó, como publicar un flujo o cargar horarios de una agenda.

**Alerta de operación**:
Situación de la atención en curso que requiere que alguien intervenga, calculada sobre los datos de la institución activa.
## Agenda y turnos

**Agenda**:
Lo que se reserva en un horario: un profesional o un recurso, como un equipo o un consultorio. Se elige por su nombre, sea de profesional o de recurso.
_Evitar_: Profesional, para referirse a la agenda; un profesional puede no tener agenda y un recurso no es un profesional.

## Ticketera

**Ticketera**:
Módulo de mesa de entradas digital de una organización: registra pedidos y consultas como tickets, los dirige al área que corresponde según el motivo y conserva su historial. Hoy se resuelve para el financiador. Ficha: [`docs/funcionalidades/ticketera/README.md`](docs/funcionalidades/ticketera/README.md).
_Evitar_: Mesa de ayuda, helpdesk, cuando se hable del módulo en pantalla; el menú se llama Mesa de entradas.

**Ticket**:
Pedido o consulta registrado en la ticketera, con número de seguimiento por organización (`T-00001`), motivo, área actual, estado y prioridad. Su historial no se edita. No tiene relación con `ItemFila.ticket` de los casos, que es el número de turno de la fila de espera.
_Evitar_: Caso, que es el recorrido de un paciente por un circuito asistencial; turno, que es una reserva de agenda.

**Motivo**:
Razón de consulta que elige quien carga un ticket. Define a qué tipos de solicitante se ofrece y a qué área llega. «Otros» siempre existe y llega a la mesa de entradas. Se desactiva, no se borra.
_Evitar_: Categoría, tipo de ticket; el tipo es el del solicitante.

**Área de la ticketera**:
Grupo de personas del financiador que atiende los tickets de ciertos motivos. Se configura en la ticketera y es distinta de `instituciones.Area`, que es un área del hospital. Una persona integra un área con el rol que ya tiene en el financiador, y el referente del área además marca la prioridad.
_Evitar_: Área, sin aclarar de cuál de las dos se habla; equipo.

**Derivar**:
Pasar un ticket de su área actual a otra área activa de la misma organización, con el motivo de la derivación. El ticket queda Recibido en el área nueva y conserva su historial. Es distinto de derivar un caso a otro establecimiento.
_Evitar_: Reasignar, que no cambia de área.

**Referente**:
Integrante de un área de la ticketera, con rol operador o administrador, marcado para fijar la prioridad (Normal o Alta) de los tickets de su área.
_Evitar_: Jefe de área, que es un rol del hospital.

**Mesa de entradas**:
Área de la ticketera que recibe los tickets del motivo «Otros» y cuyos operadores cargan tickets a nombre de terceros que llegan por papel, mail o teléfono. La crea la carga inicial del catálogo y no se desactiva.
_Evitar_: Admisión, que es la recepción del paciente en el hospital.

**Solicitante**:
Quien hizo un pedido, o para quien se cargó el ticket. No es un rol ni una cuenta propia: en el sistema es quien cargó el ticket, aunque el pedido sea de un afiliado, un prestador u otra persona sin acceso. El tipo de solicitante (afiliado, prestador, otro, personal interno) sólo decide qué motivos se ofrecen.
_Evitar_: Usuario, paciente.
