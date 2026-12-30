# Finanzas, costos y cobros

## Para qué sirve

Permite registrar y revisar los gastos del hospital, controlar que la carga mensual
esté completa, distribuir los gastos aprobados entre las atenciones elegibles, saber
cuánto cuesta una atención, y seguir el dinero que corresponde pagar y cobrar.

Cuatro magnitudes distintas que el módulo nunca suma entre sí:

| | Qué es | Qué **no** es |
|---|---|---|
| **Costo** | Lo que le sale al hospital prestar la atención | No es un precio ni un cargo al paciente |
| **Gasto** | Una erogación del hospital: electricidad, insumos, mantenimiento | No es el costo de una atención hasta que se reparte |
| **Cargo** | Lo que alguien debe por una prestación realizada | No es dinero cobrado |
| **Cobro** | Dinero efectivamente registrado | No es saldo disponible ni rentabilidad |

Lo que el módulo **no** es: contabilidad general, facturación fiscal, conciliación
bancaria, ni el costo total del hospital. Todavía pueden faltar fuentes que no
incorpora.

## Quién usa cada parte

- El personal administrativo carga gastos en las áreas autorizadas.
- Una persona con permiso de aprobación acepta o rechaza las cargas delegadas.
- Quien configura Finanzas define qué gastos se esperan y qué conceptos se
  distribuyen.
- El personal clínico registra la atención como parte de su trabajo habitual; los
  componentes financieros configurados se calculan automáticamente.
- Finanzas sigue las cuentas, registra los cobros y resuelve los saldos.

### Permisos

Finanzas **no se gobierna por roles ni por capacidades clínicas**, sino por
concesiones explícitas ligadas a una membresía, con su institución, sus áreas y si
alcanzan información sensible. Son dieciocho acciones:

| Grupo | Acciones |
|---|---|
| Costos | `ver_costos`, `configurar_componentes`, `corregir_costos`, `aprobar_costos` |
| Gastos | `ver_gastos`, `registrar_gastos`, `corregir_gastos`, `aprobar_gastos`, `configurar_gastos_esperados` |
| Reparto | `configurar_repartos` |
| Dinero | `ver_dinero`, `registrar_dinero`, `aprobar_dinero`, `corregir_dinero`, `configurar_cobros` |
| Cobertura | `registrar_aceptacion`, `resolver_cobertura` |
| Auditoría | `auditar_finanzas` |

> **Cambió el 18/09/2026.** El **administrador de institución hereda las dieciocho
> acciones** dentro de su institución, para todas las áreas e información sensible.
> Antes heredaba solamente `ver_costos` y `ver_gastos` y el resto se otorgaba a
> mano. Las heredadas se identifican como **Por rol** y no se revocan desde las
> casillas.

> **Corregido el 01/12/2026 (#10).** `corregir_costos` heredado por rol no se
> aplicaba en la puerta de entrada de **Corregir costo** y **Corregir snapshot**:
> el administrador veía «Corregir costos · Por rol» pero recibía 403. Ahora la
> herencia vale también ahí; el alcance por institución lo sigue validando el
> servicio (un administrador de A no corrige hechos de B). Aprobar el ajuste sigue
> exigiendo una concesión explícita a otra persona, y una concesión explícita de
> corrección sin información sensible sigue sin alcanzar.

Cualquier otra persona las recibe de a una. Una persona de contabilidad puede
tenerlas sin convertirse en administradora ni obtener permisos clínicos; y poder
ver un gasto no concede acceso al registro financiero completo.

Se administran en **Administración → Usuarios → Editar usuario → Permisos
financieros**: sección plegable, hasta tres columnas, con **Guardar permisos
financieros** separado de los datos personales. Si alguna acción no es válida no se
aplica ninguna modificación; si otro administrador los cambió mientras tanto, se
exige volver a consultarlos.

Dos combinaciones que conviene conocer:

- Para el resumen de verificación de actividad hacen falta **los dos permisos**:
  configurar repartos y consultar gastos, en la misma institución y área.
  Configurar por sí solo muestra cantidades de atenciones, no importes.
- Operar dinero desde pantalla requiere también lectura de dinero del mismo alcance.

Cada consulta autorizada queda registrada en auditoría financiera. Si no se puede
guardar ese registro, el resumen no se entrega y se informa que hay que reintentar.

## Los cuatro momentos

| Momento | Qué ocurre |
|---|---|
| Abrir un caso | Se inicia el recorrido de atención. No genera por sí solo un costo |
| Completar la atención | Se conserva un registro financiero con paciente y área de origen, y se procesan los componentes directos disponibles |
| Aprobar un gasto | Se acepta una fuente de gasto del hospital. No altera silenciosamente los componentes directos previos |
| Repartir un gasto | Se distribuye su importe efectivo entre las atenciones elegibles. Se conserva el total exacto y el historial |

La firma posterior de la atención no duplica su registro financiero. Un costo
directo completo sólo cubre los componentes configurados: no implica que se conozca
el costo total del paciente ni del hospital.

## Las pestañas

`/finanzas` tiene siete pestañas, y cada una aparece según los permisos:

| Pestaña | Requiere | Qué muestra |
|---|---|---|
| Resumen | `ver_gastos` | El panorama del mes: gastos, pagos y cobros, costos por atención |
| Gastos registrados | `ver_gastos` | Cada gasto con su importe original, sus ajustes y el resultante |
| Gastos mensuales | `ver_gastos` | La lista de comprobación de lo que cada área espera cargar |
| Repartos | `ver_gastos` | La distribución de cada gasto aprobado entre atenciones |
| Costos por atención | `ver_costos` | Costo directo y compartido de cada atención, y su configuración |
| Pagos y cobros | `ver_dinero` | Cuentas, movimientos y devoluciones |
| Reportes | `ver_gastos` o `ver_dinero` | Comparación entre períodos y descarga en PDF |

Además, **Coberturas y copagos** (`/finanzas/coberturas`) es una pantalla aparte:
ver [Financiadores, cobertura y copagos](../financiadores-cobertura/README.md).

Los botones principales dependen de la pestaña; **Acciones de finanzas**, siempre a
la derecha, conserva las demás acciones autorizadas. Ocultar una acción por pestaña
no concede ni revoca permisos. Inicio ofrece un acceso rápido a Finanzas según
permisos efectivos.

## Resumen: el panorama del mes

Reúne tres bloques. **Cada uno consulta su propia fuente y falla por separado**: un
error o una restricción de permisos en uno no oculta ni convierte en cero a los
demás. Son magnitudes distintas del mismo período y **no se suman**: el Resumen no
publica un total común.

**Gastos** muestra seis cifras: aprobados, por aprobar, distribuido, disponibilidad
(sin actividad), sin distribuir y gastos mensuales pendientes. El aprobado ya contiene
lo distribuido: **aprobado = distribuido + disponibilidad + sin distribuir**
(#37, 03/12/2026). La *disponibilidad* es el saldo de gastos cuyo último reparto
quedó «Sin actividad acreditada» (el área no tuvo atenciones en el mes): es un
resultado conocido, distinto de «sin distribuir» (reparto pendiente o sin calcular) y
de un dato faltante. La invariante se cumple en el total y en cada fila por área y
concepto (prueba `DisponibilidadReportesTests`); mientras el reparto se actualiza,
`distribuido`, `disponibilidad` y `sin_distribuir` se muestran como «Actualización
pendiente». Abrir «Disponibilidad» lleva a los repartos con resultado «Sin actividad». Las cifras corresponden al mes, área y
permisos elegidos, no necesariamente a todo el hospital.

**Pagos y cobros** muestra cobros netos, pagos netos, su diferencia y la cantidad de
movimientos por aprobar, con un gráfico por área. Se cuentan por **fecha efectiva**
dentro del mes calendario seleccionado, no por mes económico: una cuenta puede
pertenecer a otro mes. La diferencia no es saldo disponible ni rentabilidad, y los
movimientos por aprobar están excluidos de los netos.

**Costos por atención** muestra las atenciones del mes, el costo directo conocido, el
gasto compartido atribuido y cuántas atenciones tienen componentes pendientes, con un
gráfico agrupable **por área o por prestación**. Las dos series se dibujan lado a
lado y nunca apiladas: el compartido explica un gasto aprobado que ya figura en el
bloque de Gastos, no es un costo adicional. La prestación proviene del catálogo
congelado al completarse cada atención; las que no tenían prestación configurada se
agrupan aparte y **no equivalen a costo cero**.

### Del gráfico a los registros

El bloque de gastos ofrece cuatro representaciones: **Barras**, **Dos niveles**,
**Evolución mensual** y **Listado**.

- Clic en una barra abre los gastos o repartos correspondientes, conservando mes,
  área, concepto y estado.
- El selector compara **Gastos** (aprobado y por aprobar) o **Distribución del
  aprobado** (distribuido y sin distribuir). Los dos niveles representan el mismo
  dinero: no se suman.
- **Ordenar** permite ver de mayor a menor importe, de menor a mayor o por
  área/concepto. Compara la suma de las dos series elegidas, no ambas comparaciones
  entre sí.
- Los colores interiores recorren una escala fría → cálida según la participación.
  Se recalculan con los filtros y no identifican permanentemente un concepto. **Rojo
  no significa error ni gasto indebido.** El exterior es neutro: sólido para
  aprobado/distribuido, rayado para por aprobar/sin distribuir.
- **Listado** conserva todas las cifras exactas y sus enlaces, y está disponible
  aunque falle la descarga del gráfico. Los dibujos usan una escala aproximada; el
  detalle y el listado conservan los centavos originales.
- Los ajustes negativos se muestran con su signo; no se dibujan como porciones
  positivas de los anillos.
- Si hay una distribución pendiente, no se dibuja como cero ni como resultado
  definitivo.
- Las animaciones se omiten si el dispositivo pide movimiento reducido.

### Evolución mensual

Consulta 6 o 12 meses hasta el mes económico seleccionado. Comienza con **todos los
conceptos visibles seleccionados**. Cada concepto tiene una línea y un color estable
que no cambia al variar el importe, el período o la selección. Usa el importe
aprobado con sus ajustes, sólo de áreas con control vigente en cada mes y dentro de
los permisos.

- Línea y puntos llenos: meses con carga declarada completa (o «no corresponde») y
  sin gastos pendientes de aprobación.
- Puntos huecos: importes provisionales porque falta completar carga o aprobación, o
  el mes sigue abierto. No se unen como tendencia confirmada.
- Sin control o sin carga: **se deja un hueco, no una caída ficticia a cero.** Un
  cero con carga declarada completa sí se muestra como dato.
- **Comparar con referencias** las dibuja con el mismo color y trazo discontinuo.
  Las referencias conservan todo el período aunque el filtro oculte gastos de
  algunos meses. Cero es válido; donde falta referencia no se inventa ni se arrastra.
- **Ver importes mensuales** conserva las cifras exactas aunque no pueda dibujarse el
  gráfico. Si cambian las áreas con control vigente cambia la cobertura del total:
  no interpretar esa variación como ahorro.
- Son pesos de cada mes, **sin ajuste por inflación**.

## Gastos mensuales

Es el nombre visible que reemplaza «Control mensual» y «Gastos esperados». Las claves
de API, modelos y permisos conservan sus nombres técnicos por compatibilidad; no son
dos funcionalidades distintas.

Es una lista de comprobación de los gastos que un área espera cargar cada mes durante
una vigencia. Por ejemplo: electricidad de Consultorios desde septiembre. Sirve para
detectar lo que falta **incluso cuando nadie cargó una factura**. Los conceptos salen
del catálogo de la institución; configurar este control no crea conceptos ni facturas.

El **monto de referencia** es opcional y permite comparar lo esperado con lo
aprobado: **diferencia = referencia − aprobado**. Positiva en verde, negativa en
rojo, cero neutro, siempre con importe y signo. Alcanzar exactamente la referencia
**no declara la carga completa**: podría faltar otra factura o haber un error
compensado por otro. `-` indica que no hay referencia.

Tres estados de carga:

- **Falta cargar**: no se declaró terminada la carga de ese concepto y mes.
- **Carga completa**: una persona autorizada informó que terminó de cargar.
- **No corresponde**: se declaró que no corresponde cargar ese concepto ese mes.

Puede haber carga completa y gastos todavía pendientes de aprobación. El estado de
carga **no es un requisito automático del reparto**.

**Agregar gasto mensual** establece lo esperado. El lápiz de cada fila reúne la
edición de vigencia y los historiales. Una nueva versión conserva la anterior; no se
usa para cargar la próxima factura ni hace falta una versión nueva cada mes. Los
conteos **Por aprobar** y **Aprobados** abren los gastos del mismo concepto, área y
mes, y no cuentan cargas reemplazadas.

## Gastos registrados

El listado distingue importe original, ajustes e importe resultante. Por ejemplo:
ARS 10.000 originales, ajuste de −ARS 250, resultado ARS 9.750.

Un **ajuste** modifica el valor efectivo mediante un registro adicional con motivo,
conservando el original. Un **reemplazo** crea una carga nueva vinculada a una
anterior pendiente o rechazada; se muestran las referencias de ambos. Un registro
reemplazado se conserva como evidencia histórica: no es otro gasto vigente para el
conteo ni para el reparto.

**Institucional — sin área asignada** identifica gastos del hospital completo. No
equivale a «todas las áreas».

## Donaciones (valor de referencia)

Una **donación** (por ejemplo, una camilla donada por una cooperadora) se registra
como **categoría aparte**, con un **valor de referencia** en ARS (mayor que cero) o la
declaración de que **no se conoce**, el donante y una descripción opcional. Decisión del titular (#39): «Categoría aparte con
valor de referencia».

- **Registro separado del gasto** (`Donacion`, endpoint `reportes-finanzas/donaciones/`).
  Se eligió un modelo propio y no una marca sobre `Gasto` o `ConceptoGasto` porque así
  ninguna consulta, total, control mensual, reparto ni costo por atención puede
  mezclarla con un gasto real por descuido de un filtro.
- **Nunca suma** en Gastos aprobados, Por aprobar, gastos esperados, repartos ni costo
  por atención, y **no crea obligaciones ni movimientos de dinero**: no se gastó nada.
- **Sin aprobación**: al no mover dinero ni afectar costos, se registra directamente.
  No se edita ni se elimina; una carga equivocada se informa a administración.
- **Valor desconocido (#39)**: se marca «No se conoce el valor». La donación cuenta en la
  cantidad y se informa como «sin valor conocido»; si ninguna del mes lo tiene, no se muestra
  un total. En la API, `valor_referencia: null` lo declara; omitirlo o enviarlo vacío es un
  error. Migración `finanzas.0034`: sólo permite nulos, no toca los registros existentes. Para
  revertirla no puede haber donaciones sin valor.
- **Permisos**: registrar requiere **registrar gastos** en la institución y el área
  (o institucional); verlas, **ver gastos**, con el mismo alcance por área.
- **Dónde se ve**: tarjeta «Donaciones (valor de referencia)» en Resumen (total y
  cantidad del mes y filtro de área, con botón para registrar), y una línea aparte en
  Reportes ejecutivos y en su PDF (mes actual y anterior). **Ver detalle de donaciones** lista
  donante, descripción, área y valor, y permite saber cuál no lo tiene. La API de resumen y de comparativa
  incluye `donaciones: {total, cantidad, sin_valor, moneda, nota}` por período; `total` es
  nulo si ninguna tiene valor conocido.
- **Límites**: las tablas exportadas (CSV/PDF) listan gastos por área y concepto y no
  incluyen donaciones (el PDF las informa en una línea aparte del resumen); la donación es de un mes económico (día 1), sin ajustes.

Objetivo de volumen y latencia, confirmado por el titular: hasta 20.000 atenciones por mes,
con respuesta del servidor en 5 segundos o menos. Medición en
[Reportería ejecutiva](reporteria-ejecutiva.md#volumen-y-latencia-39).

## Aprobación

«Aprobado» comienza marcado si la persona tiene el permiso de aprobación en esa área
y nivel de sensibilidad; en un gasto nuevo se determina después de elegir área y
concepto, y puede desmarcarlo. Sin ese permiso queda pendiente, y **ser
administración central no aprueba por sí solo**.

Gastos y sus ajustes usan `aprobar_gastos`; dinero y reducciones, `aprobar_dinero`;
ajustes de costo, `aprobar_costos`.

| Registro de pago 30 sobre cuenta 100 | Pagado confirmado | Pendiente de la cuenta | Por aprobar | Disponible para otro pago |
| --- | --- | --- | --- | --- |
| Pendiente de aprobación | 0 | 100 | 30 | 70 |
| Aprobado | 30 | 70 | 0 | 70 |
| Rechazado | 0 | 100 | 0 | 100 |

Los pendientes se muestran aparte y **reservan sus límites**: no vuelven a sumarse
como pagado/cobrado ni permiten registrar dos veces el mismo pendiente. Rechazarlos
libera la reserva y conserva motivo, autoría e historia. Un registro ya aprobado no
se desmarca retroactivamente: se corrige con el movimiento o ajuste correspondiente.

Los ajustes pendientes o rechazados no afectan importes confirmados ni repartos. Los
históricos mantienen el efecto que ya tenían, sin inventar un aprobador. Resumen,
Gastos mensuales y Evolución muestran la cantidad de ajustes por aprobar **separada**
de los importes: una corrección pendiente no se suma ni se resta del confirmado.

## Reparto de gastos entre atenciones

Para distribuir un gasto hacen falta tres cosas: que el **gasto esté aprobado**, que
exista una **regla vigente** para ese concepto y ámbito, y que haya **atenciones
elegibles** en el período. Si falta alguna, se muestra el motivo y se conserva el
saldo sin distribuir.

**Aviso de posible doble conteo (#37).** Al registrar una regla, la API responde
`advertencias` y la pantalla las muestra tras guardar (la regla se registra igual;
no bloquea). Hay un aviso cuando el código o el nombre del concepto de gasto es
igual —sin distinguir mayúsculas ni tildes— al código o nombre de un componente
directo activo, de una prestación activa de la misma institución: allí el mismo
recurso podría contarse como costo directo y como gasto compartido. La heurística
usa sólo campos existentes. **Límites:** no detecta sinónimos («Luz» vs «Energía
eléctrica») ni recursos con nombres distintos, y puede marcar homónimos que en
realidad no se solapan; no revisa conceptos ya configurados, sólo la regla recién creada.

### Ámbito: por área o institucional

Desde el 18/09/2026 el ámbito puede ser un **área** o la **institución completa**. Un
gasto institucional con regla institucional se reparte entre las atenciones elegibles
de **todas las áreas** de la institución, en proporción a su cantidad durante el
período. Un gasto de un área no se atribuye a atenciones de otra.

### Actividad verificada

La verificación combina un control técnico y una decisión humana:

1. **Control de registros**: el sistema comprueba que las atenciones terminadas que
   puede contrastar tengan su registro financiero y que las asociaciones sean
   coherentes con el ámbito y el mes. Este control se ejecuta **en cada cálculo** y
   si falla, no se habilita el reparto.
2. **Estado del ámbito**: desde el 18/09/2026 la actividad se considera **habilitada
   de forma implícita**, también para períodos históricos. Antes hacía falta una
   confirmación previa. Lo que existe hoy es una **excepción versionada** que puede
   bloquear o habilitar un ámbito a partir de un mes determinado.

El sistema no puede detectar atenciones anotadas sólo en papel o en otro programa: el
control técnico verifica coherencia interna, no completitud del mundo real.

Si hay una diferencia, **no debe registrarse nuevamente la atención** para intentar
eliminarla: hay que identificar el origen con soporte y corregirlo preservando la
evidencia. La interfaz no incluye una herramienta para recuperar registros
financieros ausentes.

Una persona autorizada para configurar repartos puede verificar la actividad sin
tener permiso para consultar gastos. En ese caso ve cantidades de atenciones y no
importes: no se los reemplaza por cero ni se le concede acceso financiero adicional.

### Cuándo se actualiza

Guardar un gasto, aprobarlo, ajustarlo o reemplazarlo solicita automáticamente el
cálculo. También lo hacen los cambios de reglas o de cobertura y las atenciones
nuevas del ámbito y mes. **El guardado confirma el registro; el cálculo comienza en
segundo plano**, sin dejar la pantalla abierta ni esperar un horario programado.

La pantalla distingue actualización pendiente, procesamiento, resultado actualizado y
error recuperable. Mientras hay cambios pendientes, el reporte no presenta la
distribución anterior como si estuviera al día. Si el servicio está detenido, el
trabajo se conserva para recuperarlo al volver. **«Actualizado» no significa «todo
distribuido»**: terminar el cálculo puede dejar un saldo sin distribuir con su motivo.

Si la actividad vuelve a tener diferencias después de haberse distribuido, el
siguiente procesamiento deja una versión pendiente y conserva la anterior sólo como
historia. Repetir un procesamiento sin cambios no crea otra versión.

El historial está separado de los repartos vigentes: **una versión anterior no se
suma a su reemplazo**. El saldo sin distribuir se obtiene del importe efectivo menos
lo atribuido, también al consultar versiones antiguas.

### Ver atenciones

La columna de atenciones despliega las atribuciones cuando la persona tiene los
permisos necesarios: referencias, fecha, área e importe; **nunca narrativa clínica**.
Sus totales corresponden al reparto completo, no sólo a la página abierta.

El enlace muestra el título de la atención original —por ejemplo, «Consulta
kinesiológica»— o, si falta, el nombre del circuito del caso; el número de caso queda
como referencia secundaria. El nombre y el enlace aparecen **sólo si el caso existe y
la persona tiene acceso clínico en esa institución**; no se muestran nombres de
pacientes. Si dice **Sin enlace**, la ayuda explica el límite: tener permisos
financieros no otorga acceso clínico.

Si una nueva consulta del detalle falla o el acceso se revoca, la pantalla retira los
importes anteriores y muestra el error. **No se debe interpretar un dato guardado en
la pantalla como confirmación de acceso o actualización vigente.**

## Costos por atención

Permite abrir el detalle de los componentes directos, sus valores, los importes
compartidos y los faltantes. **Una cifra conocida no se presenta como costo completo
cuando faltan datos.**

La configuración tiene tres pasos:

1. Elegir una atención publicada del circuito y asociarle una prestación financiera.
2. Definir qué componentes de costo utiliza, por ejemplo insumos o uso de equipo.
3. Registrar el valor y desde cuándo rige para cada componente.

Después, el personal realiza su atención habitual y Finanzas permite consultar su
costo. **Cambiar hoy la configuración no modifica silenciosamente los costos
históricos**, y los valores de referencia del control mensual no fijan el costo de una
atención.

Los valores actuales se destacan, los futuros se identifican y los históricos se
atenúan sin ocultarse. Preparar un cambio recupera el importe anterior —incluido
cero— y propone hoy como «Vigente desde». Una vigencia futura no invalida
anticipadamente la actual.

**Prestación inactiva (01/12/2026, #10).** Una prestación desactivada conserva sus
componentes, valores y costos históricos, pero ya no admite nuevas configuraciones:
la API rechaza con 400 un componente o un valor nuevo («La prestación está
inactiva: no admite nuevos componentes ni valores.») y la pantalla muestra
«Inactiva: sólo historial» en lugar de los botones de alta y cambio de valor.
Reactivarla vuelve a habilitarlos. Verificado con pruebas de API
(`apps.finanzas.test_tramo1_validacion`) y de interfaz (`frontend/e2e/finanzas-ui.spec.js`).

**Bajas, reactivaciones y corrección de importes desde la pantalla (30/12/2026, #9).**
Antes sólo se podían hacer por API. Ahora la configuración de costos ofrece:

| Acción | Dónde | Permiso | Qué envía |
|---|---|---|---|
| Dar de baja / Reactivar la atención | Encabezado «Componentes de …» | `configurar_componentes` | `PATCH /api/prestaciones-costo/<id>/` con `{activo}` |
| Dar de baja / Reactivar el componente | Tarjeta «Valores y vigencias» | `configurar_componentes` (con alcance sensible si el componente lo es) | `PATCH /api/componentes-costo/<id>/` con `{activo}` |
| Corregir importe | Cada valor sin sucesor | `corregir_costos` (con alcance sensible si corresponde) | `POST /api/valores-componentes/` con `reemplaza`, `motivo_correccion` y **la misma vigencia** del valor corregido |

- Cada baja o reactivación pide confirmación y explica el efecto: afecta sólo a las
  atenciones que se completen desde ahora; las ya registradas conservan sus componentes
  e importes. Nada se borra.
- Un componente inactivo muestra «Componente inactivo» y sigue admitiendo valores, para
  completar atenciones anteriores que lo tenían y quedaron «Sin valor vigente».
- «Reactivar la atención» queda deshabilitado, con una explicación, si otra
  configuración activa ya usa el mismo nodo del flujo. Así se evita contar dos veces sus
  componentes. **Límite:** la API no bloquea ese caso; la protección está sólo en la
  pantalla.
- «Corregir importe» reenvía sin cambios las fechas que devolvió el servidor, porque la
  API sólo trata como corrección un valor con la vigencia idéntica. Exige motivo, rechaza
  un importe igual al registrado y pide «Motivo del valor cero» si el importe es $0. El
  valor anterior queda en el historial («Tiene sucesor; este registro se conserva»).
  Las atenciones que se costeen desde ese momento usan el importe corregido. Las ya
  costeadas conservan el suyo y se corrigen con «Registrar ajuste» en «Ver composición».
- «Cambiar valor desde otra fecha» (sucesor con nueva vigencia) no cambia.

Verificación: pruebas de interfaz con API simulada en `frontend/e2e/finanzas-ui.spec.js`
(baja y reactivación de ambos, reactivación bloqueada, corrección con vigencia exacta y
sin permiso). Las pruebas de backend existentes cubren las mismas operaciones
(`test_configurador_da_de_baja_logica_prestacion_y_componente`,
`test_corregir_un_valor_requiere_concesion_especifica` y `test_un_valor_solapado_exige_correccion_explicita`).

**Valor cero con motivo, pendientes y ajustes desde la pantalla (02/12/2026, #10).**

- **Valor cero.** Un valor de $0 exige un «Motivo del valor cero» (texto libre, hasta
  255 caracteres; por ejemplo, insumo donado). La pantalla muestra el campo sólo cuando
  el importe es 0 (acepta `0`, `0,00` y `0.00`), bloquea el guardado si está vacío y la
  API lo rechaza con 400 en `motivo_importe_cero`. El motivo se muestra en la lista de
  valores del componente.
- **Pendientes de configuración.** Un faltante «Sin valor vigente» muestra el nombre del
  componente (ya no su código). Quien tiene `configurar_componentes` los ve en la
  configuración de costos (sección «Pendientes de configuración», con «Cargar valor»,
  que selecciona la prestación y el componente) y en Inicio, en «Requiere atención»,
  como «Costos sin valor vigente» con el enlace «Revisar» a
  `/finanzas?tab=costos&configurar=costos`, que abre la configuración una sola vez.
  Fuente: `GET /api/componentes-costo/pendientes-valor/?institucion=<id>` (403 sin ese
  permiso). «No hay pendientes de configuración.» sólo aparece si no hay pasos de
  puesta en marcha ni costos pendientes; si la consulta de costos falla, Inicio no se rompe.
- **Ajustes y corrección de snapshot.** En «Ver composición» (detalle de la atención),
  quien tiene `corregir_costos` con alcance sensible sobre el área ve «Registrar
  ajuste» por componente (importe con signo distinto de cero y motivo; no modifica el
  importe original) y, si el hecho tiene un faltante `snapshot_incompleto`, «Corregir
  snapshot de componentes» (motivo obligatorio). Los demás no ven esos botones. La
  autoaprobación no cambia: si quien registra también puede aprobar costos el ajuste
  queda aprobado; si no, pendiente de aprobación. La pantalla nunca envía `aprobado`.

Verificación: pruebas de interfaz con API simulada en `frontend/e2e/finanzas-ui.spec.js`
(valor cero, nombre del faltante, pendientes, enlace `configurar=costos`, ajuste,
snapshot, permisos, teclado y 390 px) y `frontend/e2e/inicio-ui.spec.js` (fila de
Inicio, sin permiso, sin pendientes y consulta fallida). Límite: los contratos de API se
simularon; el backend se prueba por separado.

**Dimensiones y datos pendientes (#39).** El resumen de costos agrupa también
**por flujo** (el del nodo de la atención; «Sin flujo registrado» si no hay) y **por
profesional** (quien confirmó la atención, `autor` del hecho; «Sin profesional
registrado» cuando la atención la cerró el sistema o no tiene autor). Se calculan con
el mismo alcance de costos y sensibilidad que el resto: un hecho fuera de alcance no
aparece en ninguna dimensión. No existe dimensión por paciente. El profesional es
quien registra la atención en el sistema, no necesariamente quien la brindó.
Junto al resultado, `datos_pendientes.gastos_esperados_sin_cargar` informa los
controles de gasto esperado del mes aún sin cargar (cantidad y hasta 20 conceptos),
con el mismo calendario y alcance de gastos; quien no tiene permiso de gastos recibe
`visible: false` y `cantidad: null`, nunca un cero.

### Costo de todo un caso o paciente (#39)

En **Costos por atención**, filtrá un número de caso y elegí **Ver costo de todo el caso**, o
abrí **Ver composición** y elegí el caso o el paciente; **Volver a la atención** regresa a esa
composición. El número debe ser entero y mayor que cero. Reúne **todos los meses y áreas** de tu
acceso, no sólo el mes elegido.

| Cifra | Qué suma |
| --- | --- |
| Directo conocido | Componentes imputados y sus ajustes aprobados |
| Compartido conocido | Gasto aprobado ya atribuido por el reparto vigente; no es un costo adicional |
| Consumos y servicios | Farmacia, estudios y traslados con costo calculado, por fuente |

- **No hay un total único.** Faltan fuentes por integrar y el compartido explica un gasto ya
  contado. La pantalla lo rotula «Costo parcial».
- **Lo desconocido no es cero.** Dice «Sin costo directo conocido», «Sin valor conocido» o
  «Actualizando reparto», y cuántas atenciones tienen directos pendientes.
- **Quién lo ve.** Quien tiene **ver costos**, con el mismo recorte por institución, área y
  sensibilidad del listado. Puede haber atenciones fuera de su acceso y la pantalla lo avisa.
- **Consumos reservados.** Sin permiso para sensibles, no se muestran los consumos valuados con un
  componente sensible, los de un caso con alguna atención sensible, ni los de un caso del que no se
  puede abrir ninguna atención: revelarían que existe.
- **Qué no muestra.** Nombre, medicamentos, tipo de estudio, cobros ni pagos.
- **Auditoría.** Cada consulta que devuelve datos queda registrada a nombre de la persona. Por eso se pide con un
  botón y no al escribir el número.

`GET /api/hechos-costo/resumen/?caso=N` o `?ciudadano=N` (uno de los dos; `institucion` es
opcional). Con `area` o `periodo_economico` responde 400: no recorta en silencio.

### Base del reparto: atenciones u horas de internación (#11, #37)

Respuesta del titular: «Por horas de internación». Cada regla elige su **base** al
crearla (campo `base`, pantalla «Repartir según»):

- **Cantidad de atenciones** (`actividad`, valor por defecto): comportamiento histórico,
  partes iguales entre las atenciones del área y el mes. Las reglas anteriores quedan así,
  sin cambios.
- **Horas de internación** (`horas_internacion`): requiere un **área**. El gasto se reparte
  entre los **casos** en proporción a los minutos que cada uno pasó en camas del área
  durante el mes del gasto, con las mismas reglas que la base temporal de más abajo
  (estadías abiertas hasta el corte, sin doble cómputo, medianoche local del día 1).

**Cómo se calcula.** Importes en centavos enteros con el método del mayor resto: cada
caso recibe `saldo × minutos ÷ minutos totales` hacia abajo y los centavos sobrantes van a
los casos con mayor resto; los empates se resuelven por identificador de caso ascendente,
así el resultado es determinista y **la suma da exactamente el gasto** (sin redondeo
silencioso). La parte de cada caso se divide en partes iguales entre sus atenciones
costeables del área en el mes (el sobrante, a las primeras).

**Ejemplo.** Gasto de $1.000,00 de Internación; el caso A estuvo 4 h y el caso B 8 h
(12 h en total): A recibe $333,33 y B $666,67 (suma $1.000,00).

**Qué queda sin distribuir, y por qué (siempre visible).**

| Situación | Resultado | Motivo mostrado |
|---|---|---|
| El área no tiene horas de internación en el mes | «Sin actividad»: todo el importe queda como *disponibilidad* | «Sin horas de internación en el período» |
| Hay casos con horas pero sin una atención a la que atribuir su parte | Se distribuye lo demás; esa parte queda *sin distribuir* | «Casos con horas de internación sin atención a la que atribuir su parte» |
| Hay horas, pero ningún caso tiene atención atribuible | «Pendiente» | «Hay horas de internación pero ninguna atención a la que atribuirlas» |

No se inventan atenciones. Se mantiene `aprobado = distribuido + disponibilidad + sin
distribuir` (la parte de casos sin atención cuenta como *sin distribuir*, no como
disponibilidad).

**Auditoría.** Cada reparto por horas guarda `minutos_base_total` (la API lo muestra como
`horas_base`) y cada atribución guarda `minutos_base` (horas del caso, `horas_base`); la
pantalla Distribución muestra «Horas usadas como base» en el resultado y en el detalle.
La huella de idempotencia incluye la base y los minutos por caso: si las horas cambian
(por ejemplo, una estadía abierta del mes en curso) se genera una nueva versión; si no
cambian, se reutiliza la existente. Las reglas por actividad conservan su huella anterior.

**Límites.** Las horas del mes en curso son una foto al momento del cálculo (las estadías
abiertas siguen sumando hasta que se recalcule el reparto); los meses cerrados son estables.
Las reglas son versionadas e inmutables: para cambiar de base se registra una corrección con
motivo. En la demo OSTEL, el sanatorio incluye un gasto de Internación del mes anterior con
casos de 4 h y 8 h para ver el reparto. Código: `services._plan_horas_internacion`,
`_repartir_proporcional`; pruebas: `test_reparto_horas.py`.

## Internación por intervalos (base temporal)

Mide cuántas horas estuvo internado cada caso en cada área a partir de las
estadías en cama (`EstadiaCama`), como base temporal; el reparto «Horas de internación» (arriba) la usa para distribuir un
gasto. Esta medición es
**sólo tiempo**: no genera costos, imputaciones ni asignaciones por sí sola.

- **Cálculo:** `backend/apps/finanzas/internacion.py`, función pura de los intervalos.
  4 h en un sector + 8 h en otro producen 12 h de base temporal, sin mínimos por sector.
- **Exposición:** el reporte `GET /api/reportes-costos/` agrega `horas_internacion`
  (`por_area` con `horas` y `estadias_abiertas`, `total_horas`, `corte`). Usa los mismos
  permisos de "ver costos" y el mismo alcance por institución y área; no tiene dimensión
  de paciente ni de caso. Parámetro opcional `desde` (ver abajo).

### Decisiones del corte (resueltas por el equipo, #12)

- **Zona horaria:** `TIME_ZONE` (America/Argentina/Buenos_Aires). Los meses se cortan en la
  medianoche local del día 1. Precisión de minutos; se informan horas con 2 decimales, sin
  redondear por sector ni aplicar mínimos.
- **Estadías abiertas:** cuentan hasta el corte `min(ahora, fin del mes pedido)` y se marcan
  como abiertas. Cerrar la estadía después no recuenta meses ya informados: cada mes siempre
  da las mismas horas porque depende sólo de los intervalos.
- **Sin doble cómputo:** por caso, los intervalos solapados se unen antes de sumar; un instante
  cubierto por varias estadías se atribuye a la que empezó antes. Un pase A→B suma 4 h a A,
  8 h a B y 12 h al caso.
- **Inicio del módulo:** parámetro opcional `desde`; los intervalos anteriores se recortan.
  No se guarda una fecha institucional de inicio (decisión pendiente del titular).
- **Reparto por horas:** implementado como base de regla (ver «Base del reparto»); el reporte de horas sigue sin costos.
- Las camas pertenecen a un área: la base se agrupa por el área de la cama.

## Pagos y cobros

Separa lo que corresponde pagar o cobrar del dinero efectivamente registrado. **No
ejecuta transferencias ni conecta bancos.** Tres datos centrales: importe de la
cuenta, pagado/cobrado neto y pendiente.

1. **Desde un gasto aprobado**, crear explícitamente su cuenta por pagar e
   identificar al proveedor o responsable. Esto no vuelve a sumar el gasto ni
   registra dinero, y los gastos anteriores no se convierten automáticamente en
   deuda. Desde un gasto con cuenta y permiso de lectura se puede abrirla; no se
   ofrece crear una segunda.
2. **Para atenciones**, configurar expresamente si se cobran y su arancel. Arancel y
   costo interno son distintos. La regla se aplica a nuevas atenciones y cada cambio
   conserva la versión anterior. **Quién debe pagar no se configura por prestación**:
   varía según el paciente, así que se define por atención en **Cobros por completar**,
   o lo determina su cobertura. El paciente no se convierte automáticamente en pagador.
   Mientras falte el arancel o el responsable, la atención aparece en **Cobros por
   completar**, sin crear deuda ni pedir datos nuevos al profesional. Las políticas
   históricas que sí fijaron un responsable lo conservan: recuperar una atención vieja
   reproduce lo que regía ese día.
3. **Abrir la cuenta** y registrar importe, fecha real y referencia. Se permiten
   varios parciales, sólo hasta el pendiente: una cuenta de 100 con un pago de 30 deja
   70 pendientes. **Excepción:** si la cuenta es un cobro cuya contraparte está
   identificada (un financiador o un ciudadano de una cobertura), un cobro mayor al
   pendiente no se rechaza: la diferencia queda como [saldo a favor](#saldo-a-favor).
   En una cuenta por pagar, o sin contraparte identificada, el exceso se sigue
   rechazando.
4. **Para devolver dinero**, elegir el movimiento original, importe y motivo, e
   indicar si se mantiene la cuenta, si se reduce, o si esa reducción ya se registró.
   El resultado se ve antes de confirmar. Cargo de 100 cobrado completo: devolver 30
   manteniendo la cuenta deja 30 pendientes; reducir la cuenta a 70 y devolver 30 deja
   cero. Las reducciones existentes se vinculan sin repetirse.
5. **Consultar el dinero por fecha real** y abrir sus movimientos, incluso si la
   cuenta es de otro mes económico. Se muestran importes originales, devoluciones y
   netos.

Reducir o cancelar una cuenta **no devuelve dinero por sí solo**. Una devolución no
modifica automáticamente gastos, costos clínicos, repartos ni stock. Si cuenta y
gasto difieren se muestra un aviso para revisión explícita. No hay borrado ni edición
de originales.

Desactivar una prestación del catálogo de costos **no suspende por sí solo su cobro**:
hay que indicarlo en Configuración de cobros. Esa suspensión está disponible aunque la
prestación esté inactiva y sólo afecta futuras atenciones.

### Operaciones inciertas

Las operaciones monetarias llevan una **clave de reintento**. Ante una respuesta
incierta, reintentar el mismo formulario conserva esa clave, también al actualizar la
vista previa o volver a datos ya enviados. Cambiar el contenido económico representa
otra intención. **No cerrar y recrear una operación incierta sin consultar primero su
historial.** La devolución confirma la versión previsualizada: si otra persona cambió
la cuenta, hay que actualizar la vista previa.

Las respuestas monetarias se auditan; si falla la auditoría de una operación, ésta no
se guarda.

Una captura fallida puede recuperarse administrativamente desde el hecho de atención
durable, incluso si no llegó a crearse su registro de captura. Se conserva la
configuración aplicable a la fecha de atención y repetir la recuperación no duplica el
cargo. Las cuentas conservan la referencia de atención aunque ésta no tenga paciente
identificado; el pagador sigue siendo explícito e independiente.

## Reportes

Compara el mes elegido con el **mes anterior** o con el **mismo mes del año
anterior**, sobre una trayectoria de 6 o 12 meses, y descarga el informe en PDF.

- La variación es actual menos anterior. Sólo se calcula un porcentaje si ambos
  períodos tienen registros y la base anterior es positiva. **Una suba o baja no
  indica por sí sola una mejora.**
- Gastos y movimientos de dinero son magnitudes diferentes: no se suman.
- El desglose de dinero agrupa **cobros por área, prestación y financiador**, y pagos
  por área y concepto de gasto, o **por contraparte** (el nombre escrito en cada cuenta, #39).
  Los copagos se muestran a nombre del paciente. El
  financiador proviene del vínculo de cobertura de la cuenta, **no de coincidencias de
  nombres**: sin ese vínculo queda sin identificar.
- Un **mes abierto** se compara de forma provisional y puede mostrar una baja
  aparente frente a uno cerrado. Terminar el mes o completar sus controles no
  garantiza que toda la carga esté registrada.
- El **PDF** incluye los gráficos, los totales y todas las filas que cumplen los
  filtros de cada tabla, aunque estén en otra página. Identifica los períodos, el
  alcance y la fecha de consulta, y se descarga sólo cuando las consultas autorizadas
  están completas. El botón está sólo dentro de Reportes.
- Los filtros de tabla no modifican los gráficos ni los totales.

Detalle del contrato de las cifras, la API y su verificación:
[`reporteria-ejecutiva.md`](reporteria-ejecutiva.md).

## Cómo consultar las tablas

- Mes y área actualizan automáticamente la vista. Las pestañas comparten tarjeta con
  mes y área; en pantallas angostas se acomodan en otra fila con desplazamiento
  horizontal.
- Las listas financieras, incluidos detalles e historiales, **no requieren
  desplazamiento horizontal**: el texto se acomoda en varias líneas y, cuando falta
  ancho, cada registro se presenta verticalmente conservando toda la información. En
  esa presentación, **Ordenar y filtrar columnas** abre los controles.
- **Gastos mensuales** cambia antes a esa presentación porque tiene más columnas: en
  pantallas intermedias muestra cada registro en dos columnas; en móvil, en una.
- El encabezado de cada columna de datos permite ordenar; la columna de acciones no.
- Los filtros de columna admiten selecciones o rangos según el tipo de dato, y se
  aplican al conjunto completo **antes de paginar**. Los filtros activos se muestran,
  pueden quitarse, y la vista filtrada queda en la dirección de la página.
- Al abrir **Sin distribuir** desde el resumen se muestran sólo repartos de gastos
  aprobados, no reemplazados, con saldo distinto de cero. Pueden aparecer saldos
  negativos por ajustes: excluirlos daría una explicación incompleta del total.
- **Gastos registrados** muestra el importe vigente; el original, los ajustes y sus
  motivos se consultan en **Detalle**.
- Las ayudas (?) se abren con mouse, teclado o toque sin desplazar los datos.
- Los códigos internos de conceptos, prestaciones y componentes se generan
  automáticamente si se omiten al crear. Una referencia manual sigue siendo opcional y
  los códigos existentes no se reemplazan al editar.

## Saldo a favor

Decisión del dueño (#38, «Guardar un saldo a favor»): un sobrepago o adelanto no se
rechaza ni se redondea; queda como un crédito auditable de la contraparte, que se
aplica después a otra cuenta suya.

**Contraparte.** Un saldo pertenece a *(institución, contraparte, dirección)*. La
contraparte sale sólo de vínculos estructurados de la cuenta: el **financiador** (cargo
del financiador o aceptación expresa del financiador) o el **ciudadano** (copago o
aceptación expresa del paciente). **Nunca se interpreta** el nombre ni la referencia
escritos a mano: dos grafías de un mismo nombre no comparten saldo, y escribir
«financiador:7» en una referencia no se apropia del saldo del financiador 7. Una cuenta
por pagar (un gasto) sólo conoce a su proveedor como texto libre, por eso hoy **no
genera saldo a favor**; un cobro sin vínculo estructurado tampoco.

**Cómo nace.** Al registrar un cobro mayor a lo pendiente, el movimiento guarda sólo lo
que cancela la cuenta (`importe`) y la diferencia aparte (`excedente`). La pantalla lo
muestra antes de confirmar («De $ 130,00, $ 100,00 se aplican a esta obligación y
$ 30,00 quedan como saldo a favor de …»). El excedente se **acredita recién cuando el
cobro está aprobado**: un cobro por aprobar no crea saldo utilizable, y si se rechaza
no queda nada. Si la cuenta ya está saldada o su pendiente está reservado por otros
registros por aprobar, un cobro adicional se rechaza como antes (no hay un adelanto
sin cuenta; ver límites).

**Libro de asientos** (`MovimientoSaldo`, sólo se agrega; no se edita ni se borra):

| Asiento | Efecto | Vínculos |
|---|---|---|
| `origen` | suma | cobro aprobado que generó el excedente (uno por cobro: aprobar dos veces no acredita dos veces) |
| `aplicacion` | resta | movimiento `aplicacion_saldo` sobre la cuenta destino |
| `reversion` | suma | la aplicación rechazada que compensa (uno por aplicación) |

Cada asiento guarda quién lo hizo y cuándo. El saldo (`SaldoContraparte.saldo`) es la
suma de los asientos y **no puede ser negativo**: lo exige la base (`CHECK saldo >= 0`)
y, antes, la lógica bajo bloqueo de fila. Toda operación bloquea primero la cuenta y
después la fila del saldo (siempre en ese orden), así que dos aplicaciones simultáneas
del mismo crédito no lo gastan dos veces: una gana y la otra recibe «El importe supera
el saldo a favor disponible».

**Cómo se aplica.** En el detalle de una cuenta por cobrar, **Aplicar saldo a favor**
(permiso `registrar_dinero`, el mismo que para registrar un cobro). El importe llega
hasta el menor entre el saldo y lo pendiente de la cuenta, con la misma contraparte y
dirección. Crea un movimiento `aplicacion_saldo`: reduce lo pendiente igual que un
cobro, aparece en el historial de la cuenta («Saldo a favor aplicado») y **no mueve
caja**. Sigue el circuito de aprobación de siempre: lo registra sin permiso de aprobar
queda por aprobar. El saldo se **reserva al pedir la aplicación** (para no gastarlo dos
veces mientras espera); si se rechaza, un asiento de `reversion` lo devuelve y la
cuenta queda como estaba. Una aplicación no se devuelve como dinero (no hubo caja).

**Importes.** Siempre ARS, `Decimal(14,2)`, más de dos decimales se rechaza («Ingresá un
importe positivo de hasta dos decimales»); nunca se redondea en silencio.

**Reportes.** El resumen de dinero agrega `cobros_recibidos` (lo aplicado a cuentas más
el saldo a favor generado), `saldo_a_favor_generado`, `aplicado_saldo` y
`saldo_a_favor_por_acreditar` (excedentes de cobros por aprobar). `cobros_brutos` y
`cobros_netos` conservan su significado (lo aplicado contra cuentas); así concilia:
**dinero recibido = cobros aplicados a cuentas + saldo a favor generado**, y el saldo a
favor generado menos lo aplicado es lo que queda disponible. Las aplicaciones no entran
en cobros ni en pagos porque no mueven caja.

**Visibilidad.** `GET /api/obligaciones-financieras/saldos/` (permiso `ver_dinero`)
lista los saldos con sus últimos 50 asientos. Cada persona ve sólo los saldos que
nacieron o se usaron en cuentas de su alcance (institución, área, sensibles), y de cada
saldo sólo los asientos cuya cuenta está en su alcance. El saldo de una contraparte es
uno por institución, así que su total sólo se muestra (`saldo`, `saldo_completo: true`)
a quien alcanza **todas** las cuentas donde nació o se usó; si no, `saldo` sale en
`null` y `saldo_completo: false`, porque el total revelaría lo cobrado en otra área o
en cuentas sensibles. Lo mismo vale para `saldo_a_favor` en el detalle de una cuenta, y
**Aplicar saldo a favor** responde 403 a quien no puede registrar en todas esas cuentas
(antes de mirar el importe, para que el error no diga cuánto hay). La lectura queda
auditada.

**Inmutabilidad.** El libro (`MovimientoSaldo`) no se edita ni se borra desde la
aplicación: el modelo rechaza `save()` sobre un asiento existente y `delete()`, como
`RegistroDineroInmutable`. Es una protección a nivel de instancia; un `update()` o
`delete()` masivo sobre el queryset, o SQL directo, no pasa por ella (igual que en el
resto de los registros de dinero).

**Endpoints nuevos** (sobre `obligaciones-financieras`): `POST {id}/previsualizar-movimiento/`
(cómo se repartiría un cobro, sin escribir), `POST {id}/aplicar-saldo/`, `GET saldos/`.
La cuenta devuelve además `admite_saldo`, `contraparte_saldo`, `saldo_a_favor` y `saldo_completo`, y cada
movimiento su `excedente`.

**Demostración.** El seed de demo (`seed_entorno_demo`) deja un cobro de Mutual del Valle
liquidado con $ 10.000 de más: queda saldo a favor aprobado y otra cuenta de la misma
mutual sin cobrar para aplicárselo a mano desde **Pagos y cobros**.

## Entidades y endpoints

| Bloque | Recursos |
|---|---|
| Costos | `hechos-costo` (con `resumen/` por caso o paciente), `reportes-costos` (con `por_fuente` y `farmacia_por_insumo`), `prestaciones-costo`, `componentes-costo`, `valores-componentes`, `ajustes-costo` |
| Gastos | `gastos`, `ajustes-gasto`, `conceptos-gasto`, `expectativas-gasto` (y su acción `calendario`), `reportes-finanzas/donaciones` (donaciones, aparte del gasto) |
| Reparto | `coberturas-actividad`, `reglas-reparto`, `repartos-gasto`, `procesamiento-finanzas` |
| Dinero | `obligaciones-financieras` (con `saldos/`, `previsualizar-movimiento/`, `aplicar-saldo/`), `movimientos-dinero`, `politicas-cobro`, `pendientes-cobro` |
| Reportes | `reportes-finanzas`, `reportes-dinero`, `reportes-costos` |
| Permisos y auditoría | `concesiones-financieras`, `accesos-financieros` |

`reportes-costos` es de sólo lectura y agrega las mismas atenciones que
`hechos-costo`, con el alcance de **ver costos** y el mismo registro de auditoría por
área y sensibilidad. Devuelve totales del mes y desgloses por área y por prestación;
no expone ciudadano, caso ni composición.

Los procesos de fondo son los servicios `repartos` (que escucha y procesa las
solicitudes) y `costos` (que recupera hechos pendientes). Reciben el aviso por
PostgreSQL después de confirmar el guardado y conservan el trabajo en base de datos.
Al iniciar y cada diez minutos hacen una conciliación de seguridad, que **no es el
disparador normal**. Detenerlos conserva las solicitudes pendientes y no borra nada.
Su latido se consulta en `/api/estado/`.

## Fuentes de costo: farmacia, estudios y traslados

Decisiones del dueño (#9 y #11): el consumo se valúa con **"Precio promedio ponderado"**
(no FIFO) y las fuentes costeables son **"Todas a la vez"**. Además de las atenciones
completadas, ahora generan hechos costeables:

| Fuente | Cuándo nace el hecho | Cómo se valúa |
|---|---|---|
| **Consumo de farmacia** | Al registrar el consumo (un hecho por movimiento de consumo; si el consumo sale de varios lotes, uno por lote) | Cantidad × precio promedio ponderado del insumo vigente en ese momento |
| **Estudio** | Cuando el estudio queda marcado como **realizado** (al cargarlo o al editarlo después) | Catálogo de componentes con fuente «Estudio» |
| **Traslado** | Cuando el traslado pasa a **recibido**; se imputa a la institución de origen y al área del caso de origen | Catálogo de componentes con fuente «Traslado» |

El hecho se crea dentro de la misma transacción que el acto (stock, estudio, traslado),
sin pasos extra para el personal clínico. Es único por origen (reintentar no duplica),
inmutable y no guarda datos del paciente ni texto clínico. Si falla el costeo, el acto
clínico o de stock **no** se deshace: el hecho queda sin costo y se recupera.

### Precio promedio ponderado (farmacia)

- Un **ingreso** puede informar el **costo unitario** (opcional, no negativo, hasta 4
  decimales; un valor de más decimales se rechaza, no se redondea). Un costo de **$0**
  exige un motivo (por ejemplo, insumo donado), igual que un valor de componente en $0.
- Cada ingreso con costo recalcula el promedio del insumo, **en la misma transacción y
  bajo candado**:

  `nuevo promedio = (stock actual × promedio + cantidad que entra × costo) / (stock actual + cantidad que entra)`

  El stock actual es el de todos los depósitos del insumo. El cociente se redondea una
  sola vez a 4 decimales (`ROUND_HALF_UP`) y se usa `Decimal`, nunca decimales binarios.
- Consumir, transferir, ajustar o dar de baja **no** cambian el promedio.
- El consumo se valúa con el promedio vigente en ese instante; ese **costo unitario queda
  congelado en el hecho** (auditable). El importe es cantidad × costo unitario, a
  centavos con `ROUND_HALF_UP`.
- Si el promedio no se conocía (todavía no hubo un ingreso con costo), el consumo queda
  **sin valor**: nunca se asume $0. Un precio cargado después **no** revalúa hacia atrás
  los consumos ya registrados. Un ingreso sin costo no cambia el promedio.

Ejemplo: ingresan 100 ampollas a $10 y después 300 a $20. El promedio pasa a
(100 × 10 + 300 × 20) / 400 = **$17,5000**. Se consumen 4: costo de **$70,00**
(4 × 17,5000). Otro caso: entran 100 a $10, se consumen 60 (quedan 40) y entran 60 a
$20; el nuevo promedio es (40 × 10 + 60 × 20) / 100 = **$16,0000**.

### Casos límite del promedio ponderado

- **Stock sin precio previo.** Las unidades que ya estaban en stock sin precio se
  mezclan al promedio vigente cuando llega el próximo ingreso con costo. Si todavía no
  había promedio, el primer ingreso con costo lo fija en ese costo. Ejemplo: hay 10
  unidades sin precio, ingresan 2 a $3 (promedio $3,0000) y luego 1 a $9; el nuevo
  promedio es (12 × 3 + 1 × 9) / 13 = **$3,4615**. Es la interpretación elegida: no se
  inventa un precio para el stock viejo, se lo valúa al promedio que ya se conoce.
- **Operaciones sin precio y orden.** Un ingreso sin costo, un ajuste o una baja no toman
  el candado del promedio. El resultado es equivalente a ejecutarlas en serie, pero el
  promedio final depende del orden en que ocurren (cambia el stock que se pondera).
- **Consumo sin promedio.** Un consumo registrado cuando el insumo no tiene promedio
  queda **sin valor** de forma permanente: no hay revaluación posterior, aunque después
  se cargue un precio.

### Estudios y traslados: catálogo

Se configuran como las atenciones: una prestación con componentes y valores vigentes,
con la fuente del componente en «Estudio» o «Traslado». La prestación se elige así:
primero la que tiene por **código** el tipo de estudio (por ejemplo `Ecografía`) y, si no
hay, la genérica con código `estudio` o `traslado`. Se aplica el primer componente
activo. El valor es el vigente en el momento del hecho; sin valor queda **sin valor** y
`procesar_costos` lo costea cuando se carga el valor.

### Dónde se ve

En **Resumen → Costos por atención** el bloque **Costo conocido por fuente** muestra,
para atenciones, farmacia, estudios y traslados, cuántos hechos hay, cuántos están sin
valor y el costo conocido, y debajo el consumo de farmacia **por insumo con el costo
unitario aplicado**. El costo operativo (farmacia, estudios y traslados) se informa
aparte: no se suma al directo conocido de las atenciones. La respuesta de
`reportes-costos` agrega `por_fuente`, `costo_operativo_conocido` y
`farmacia_por_insumo`; respeta el mismo alcance de **ver costos** por institución y área.

### Pendientes y límites

- **Importación de listas de precios por CSV: pendiente.** El dueño respondió «Sí, con
  validación previa, cuando haya un archivo real». No se construye ahora: se hará con
  validación previa cuando haya un archivo real de referencia.
- Un consumo sin promedio conocido queda sin valor; no hay una carga de «precio
  retroactivo» (decisión consciente: el costo es el vigente al consumir).
- Los componentes de estudios y traslados usan unidad y base «por atención» (un hecho = una
  unidad). Un traslado «no llegó» no genera costo.
- El costo operativo no entra todavía en el reparto ni en el costo por atención: se
  informa como fuente aparte.

## Relación con cobertura y obras sociales

El circuito de financiadores **está implementado** y se conecta con este módulo: la
distribución del cobro de una prestación cubierta genera las obligaciones del
financiador y del paciente, que viven en `obligaciones-financieras` como cualquier
otra cuenta. El precio y el dinero siguen siendo de Finanzas; la cobertura, el cupo y
la reserva son del módulo de financiadores.

Ver [Financiadores, cobertura y copagos](../financiadores-cobertura/README.md).

## Límites conocidos

Sin movimientos libres, cajas o cuentas bancarias, facturación fiscal, conciliación
bancaria ni generación retrospectiva automática de cargos. El **saldo a favor** cubre
sobrepagos de cobros con contraparte estructurada; quedan fuera: un adelanto sin cuenta
(un cobro sobre una cuenta ya saldada se rechaza), saldo en cuentas por pagar (el
proveedor es texto libre), **devolver en efectivo** un saldo a favor, y revertir una
aplicación ya aprobada (se corrige con una reducción o un cobro, no deshaciendo asientos). Otras bases de reparto distintas de la actividad y las horas de internación, la contabilidad general y
el costo total institucional siguen fuera del alcance.

## Validación funcional

Comparar un área técnicamente completa y otra con diferencias; probar con un perfil
de área y con administración; seguir los conteos hasta sus registros; comprobar un
ajuste y un reemplazo; ordenar y filtrar con varias páginas; verificar que las
atribuciones sumen exactamente el importe del gasto y sus ajustes.

### Recorrido para practicar

Hacelo en una institución de prueba, sin información real de pacientes. El entorno
para esto es el **vacío** (`localhost:8081`); para ver el módulo ya cargado, el
entorno **demo** (`localhost:8082`) — ver [`docs/entornos/`](../../entornos/README.md).

1. **Preparar permisos.** Con administración institucional, otorgá a la persona de
   contabilidad las acciones y áreas que realmente necesita. Habilitá sensibles sólo
   cuando corresponda. Probá con esa persona que entra a Finanzas pero no obtiene por
   eso acceso al diseño clínico ni a otras instituciones.
2. **Configurar el costo directo antes de atender.** Elegí una atención publicada,
   agregá un componente y un valor vigente, por ejemplo ARS 1.500 por atención. Si no
   aparece ninguna atención publicada, primero hay que preparar y publicar el circuito
   clínico: Finanzas no lo publica ni lo modifica.
3. **Realizar una atención habitual.** Iniciá el caso y completá la atención. Abrí
   Costos por atención y luego Ver composición. Abrir el caso sin completar la
   atención no alcanza.
4. **Preparar el control y cargar un gasto.** Definí el concepto y área en Gastos
   mensuales, con una referencia opcional. Registrá el gasto y, si queda por aprobar,
   aprobalo con otro usuario autorizado. Compará referencia, aprobado y diferencia.
5. **Configurar la distribución.** Verificá el ámbito y su actividad; agregá la regla
   del concepto, en el mismo mes y ámbito. Al guardar, observá cómo pasa de
   actualización pendiente a resultado actualizado, y revisá la explicación si
   conserva saldo sin distribuir.
6. **Seguir el dinero.** Desde Resumen abrí los gastos que componen cada cifra y las
   atribuciones del reparto. Comprobá que aprobado sea distribuido más sin distribuir.
   Registrá un ajuste con motivo y esperá la actualización: debe cambiar el importe
   efectivo, conservar el original y no sumar el reparto histórico al vigente.

Dos comprobaciones importantes: un importe mal cargado no se vuelve correcto por
alcanzar la referencia, y un gasto de un área no debe atribuirse a atenciones de otra.
Si algo no coincide, anotá el mes, área y referencia del registro **antes** de cambiar
datos.

### Pruebas de interfaz

`frontend/e2e/finanzas-feedback.spec.js` es un recorrido autenticado que requiere
`FINANZAS_DEMO_PASSWORD` en el entorno local; su configuración es
`playwright.finanzas.config.js`. **Conserva expectativas de una versión anterior de la
interfaz y debe revisarse antes de usarlo como evidencia actual.** No confundirlo con
`playwright.finanzas-ui.config.js`, cuya suite usa respuestas HTTP simuladas y no
requiere credenciales ni escribe datos.

No guardar contraseñas en código ni en documentación.

## Escenario de referencia

El escenario ficticio de **Hospital Central** —doce meses que terminan en el mes de
la carga— lo siembra `seed_finanzas_central` y vive en el entorno demo.
El recorrido de presentación de 25–30 minutos, con sus cifras, está en
[`guia-finanzas-central.md`](guia-finanzas-central.md).

`seed_finanzas_central` requiere PostgreSQL, Hospital Central y sus roles ya
cargados, y `ENTORNO` distinto de producción. No borra ni mezcla el escenario
si ya está cargado. La clave de los usuarios nuevos sale de `DEMO_PASSWORD`.

## Antecedentes

## Identidad de la carga de un gasto

- **Reintento seguro.** `POST /api/gastos/` acepta `clave_reintento` (UUID, opcional,
  única por institución). La misma clave con la misma carga devuelve el gasto ya
  creado (HTTP 200, sin segunda fila); con otra carga responde 409 y no registra
  nada. Sin clave, el comportamiento no cambia. El formulario web genera una clave
  por apertura.
- **Comprobante de origen.** `referencia_documento` (texto libre, hasta 120
  caracteres, opcional). No hay validación fiscal. Si otro gasto de la institución
  tiene el mismo comprobante (sin distinguir mayúsculas ni espacios en los
  extremos), el gasto igual se crea y la respuesta trae `advertencias` con el
  número del gasto previo. El aviso no bloquea.
- **Límite.** La detección de comprobantes repetidos es sólo informativa: no
  garantiza unicidad ni sustituye una validación contra el sistema fiscal.

El diseño lote por lote —reparto por actividad, unidad monetaria, aprobaciones,
dinero, reportería y usabilidad— y el cierre de la demo del 15/09/2026 están
archivados en [`docs/historico/plans/`](../../historico/plans/) y
[`docs/historico/estado-post-demo-2026-09-15.md`](../../historico/estado-post-demo-2026-09-15.md).

Vocabulario y un ejemplo trazado con la demo: [`vocabulario-y-ejemplos.md`](vocabulario-y-ejemplos.md).
