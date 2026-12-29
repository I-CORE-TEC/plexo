# Vocabulario y ejemplos de costos

Una sola atención, seguida con las palabras del módulo, para no mezclar costo, arancel,
cargo y dinero. Los números salen de la demo de Hospital Central (`seed_finanzas_central`)
y se verificaron cargando la semilla; no son tarifas reales.

## Palabras del módulo

| Palabra | Qué es en el módulo | Qué no es |
|---|---|---|
| **Costo** | Lo que le sale al hospital realizar una atención: la suma de sus componentes directos más la parte que le toca de los gastos compartidos. | No es lo que se le cobra a nadie. |
| **Componente** | Una pieza del costo directo de una prestación (por ejemplo «Trabajo profesional por atención»), con su valor vigente en la fecha de la atención. Si falta el valor, la atención queda con un pendiente «sin valor vigente» y se recupera después. | No es un gasto: no se reparte. |
| **Precio promedio ponderado** | El costo unitario vigente de un insumo de farmacia: se recalcula en cada ingreso con costo, ponderando por el stock. El consumo se valúa con él y queda congelado en el hecho. | No es FIFO ni el precio de la última compra. |
| **Hecho operativo** | Consumo de farmacia, estudio realizado o traslado recibido, que se cuenta como fuente de costo aparte de las atenciones. | No es una atención completada ni un cargo. |
| **Arancel** | El importe que corresponde a una prestación según su política de cobro o su convenio. | No es el costo ni dinero cobrado. |
| **Cargo** | Lo que alguien debe por una prestación realizada: nace de aplicar el arancel a una atención. | No es un cobro. |
| **Gasto** | Una erogación del hospital en un área y un mes (electricidad, limpieza, mantenimiento), asociada a un concepto de gasto. | No es el costo de una atención hasta que se reparte. |
| **Reparto** | La regla que distribuye un gasto aprobado entre las atenciones del área y el mes: por igual (base «Cantidad de atenciones») o en proporción a las horas de internación de cada caso (base «Horas de internación»). Se calcula en centavos; el resto sobrante va a las primeras atenciones o, por horas, a los casos con mayor resto. Ejemplo por horas: $1.000,00 entre el caso A (4 h) y el B (8 h) da $333,33 y $666,67. | No toca el costo directo. |
| **Donación** | Algo recibido sin pago (una camilla, equipamiento), registrado con un **valor de referencia** para dimensionarlo, o como **sin valor conocido**. Se informa aparte, en «Donaciones (valor de referencia)». | No es un gasto ni dinero movido: no suma en gastos, repartos ni costos. |
| **Movimiento de dinero** | Un pago efectuado o un cobro registrado contra una cuenta (obligación). Puede quedar pendiente de aprobación. | No cambia el gasto ni el costo: son magnitudes aparte. |

Regla de oro: un mismo recurso es **componente directo** o **gasto compartido**, nunca
las dos cosas. En la demo, los componentes directos son «Trabajo profesional por
atención» (`PROF`) e «Insumos directos por atención» (`INS`); los conceptos compartidos
son Electricidad (`ELEC`), Limpieza (`LIMP`) y Mantenimiento (`MANT`). Una prueba
automática (`DemoSinDobleConteoTests`) falla si algún código o nombre se repite entre
ambos grupos.

## Ejemplo trazado: una consulta de clínica médica en septiembre

Servicio: **Consultorios de clínica médica**. Ese mes hubo 3 atenciones (días 5, 11 y 15).

1. **Costo directo.** Valores vigentes del componente: `PROF` $15.000 y `INS` $1.000.
   Costo directo de cada atención: 15.000 + 1.000 = **$16.000**.
2. **Gasto compartido.** Electricidad del mes: gasto aprobado de **$120.000**. El reparto
   lo divide entre las 3 atenciones: 120.000 / 3 = **$40.000** por atención.
3. **Costo con la parte compartida (sólo Electricidad).** 16.000 + 40.000 = **$56.000**.
   Limpieza y mantenimiento del mes se reparten igual y se suman del mismo modo.
4. **Arancel y cargo.** El arancel de la consulta es **$30.000**. El cargo de esa atención
   es de $30.000. Es un monto distinto del costo: compararlos es una decisión de análisis,
   el módulo no los resta.
5. **Movimiento de dinero.** La factura de electricidad ($120.000) tiene un pago aprobado
   de $60.000 y otro de $20.000 pendiente de aprobación: el dinero pagado no cambia el
   gasto repartido ni el costo.

## Paso para el guion de demo: conectar costo, configuración y gasto compartido

Tiempo sugerido: 3 minutos, dentro del tramo de costos de
[`guia-finanzas-central.md`](guia-finanzas-central.md).

1. Entrá a **Costos por atención**, mes en curso, **Consultorios de clínica médica**, y
   abrí una atención: muestra los componentes directos (`PROF` $15.000, `INS` $1.000) y
   la parte compartida. **Decí:** «Esto es el costo de esta consulta: lo directo más lo
   que le toca de los gastos del servicio».
2. Desde ese costo, abrí la configuración de la prestación (componentes y valores
   vigentes) y mostrá que ahí **no** figura Electricidad. **Decí:** «Los componentes son
   sólo lo que se consume por atención; la luz no se carga acá».
3. Pasá a **Distribución**, concepto Electricidad ($120.000) y su reparto: $40.000 a cada una
   de las 3 atenciones. **Decí:** «La electricidad es un gasto compartido; entra al costo
   sólo por el reparto, una vez».
4. Cerrá con **Pagos y cobros**: la cuenta de electricidad muestra el pago de $60.000 y el
   pendiente de aprobación. **Decí:** «Pagar la factura mueve dinero, no cambia el costo».

## Ejemplo trazado: consumo de farmacia al precio promedio ponderado

1. Ingresan **100** ampollas de dipirona a **$10** y luego **300** a **$20**.
2. Promedio ponderado: (100 × 10 + 300 × 20) / 400 = **$17,5000**.
3. La guardia consume **4** ampollas en un paciente: el hecho congela el costo unitario
   de $17,5000 y queda un costo de 4 × 17,5000 = **$70,00**.
4. En **Resumen → Costo conocido por fuente** aparece la fila «Consumo de farmacia» con
   $70,00 y, por insumo, «Dipirona · 4 unidades · costo unitario aplicado $17,5000».
5. Un insumo sin ningún ingreso con costo, consumido igual, aparece como **sin valor**
   (no como $0) hasta que haya promedio para los consumos siguientes.

La carga de listas de precios por CSV está **pendiente**: se construye con validación
previa cuando haya un archivo real de referencia.
