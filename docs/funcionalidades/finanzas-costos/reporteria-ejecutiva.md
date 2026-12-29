# Reportería ejecutiva — issue #39

La pestaña **Reportes** permite comparar lo registrado, explicar sus variaciones y
abrir las fuentes. Se incorpora a Resumen, Evolución y Pagos y cobros; esas vistas
siguen disponibles. La implementación parte de `origin/main` `0c15551`, que ya
contiene los PR #40 y #41.

## Decisión de alcance

Recomendación técnica del agente, a quien el usuario delegó el estudio y las
decisiones de calidad: separar gasto económico de dinero efectivo y utilizar los
vínculos estructurados de cobertura para identificar cobros del financiador.
No atribuir gastos generales a obras sociales por coincidencia de nombres ni por
la afiliación de un paciente. Un copago es un cobro del paciente.

La alternativa de presentar un total que sume gastos, cargos y dinero duplicaría
partidas. Distribuir costos entre financiadores exigiría una regla de atribución
adicional; no se inventa en este incremento. El cruce de cobros usa **prestación**,
mientras que el de gastos y pagos usa **concepto de gasto**.

## Contrato de las cifras

| Lectura | Fuente, fecha y fórmula | Población y detalle |
| --- | --- | --- |
| Gastos aprobados | Gasto vigente + ajustes aprobados, por mes económico | Misma institución, área y sensibilidad del resumen; abre gastos aprobados, con o sin control mensual |
| Gastos por aprobar | Gasto pendiente; ajustes pendientes no alteran el aprobado | Listado con estado pendiente de aprobación |
| Cobros netos | Cobros aprobados − reintegros de cobros aprobados, por fecha efectiva | Movimientos de cuentas por cobrar, incluidos reintegros |
| Pagos netos | Pagos aprobados − reintegros de pagos aprobados, por fecha efectiva | Movimientos de cuentas por pagar, incluidos reintegros |
| Diferencia | Cobros netos − pagos netos | Todos los movimientos aprobados del período; no es disponibilidad ni rentabilidad |
| Disponibilidad (sin actividad) | Saldo aprobado cuyo reparto vigente quedó sin actividad acreditada, por mes económico | Ya está incluida en el aprobado; abre los repartos «Sin actividad» de ese mes |
| Pagos por contraparte | Pagos netos agrupados por el nombre escrito en cada cuenta por pagar | Suma áreas y conceptos dentro del filtro; abre exactamente esos movimientos |
| Variación | Actual − anterior; porcentaje = diferencia / anterior × 100 | Porcentaje sólo con base anterior positiva y registros en ambos períodos; sin inflación |
| Área × prestación × financiador | Obligación → distribución de cobertura o resolución → reserva → financiador/prestación | Relaciones 1:1 desde la obligación; nunca una unión con todas las reservas de la atención |

Se compara el mes elegido con el inmediato anterior o el mismo mes del año
anterior, y se ofrece una serie de 6/12 meses. Son meses calendario completos;
un mes abierto se señala como provisional, sin extrapolar ni prorratear.

La ausencia de registros no demuestra ausencia de actividad económica: las
tarjetas muestran **Sin registros**, la serie deja huecos y no calcula variaciones
contra una base ausente. Los valores cero registrados sí se conservan. Un neto
negativo por reintegros conserva su signo. La ausencia de configuración de
controles mensuales no se interpreta como carga completa.

Ambos períodos muestran cuántos controles conocidos siguen pendientes de carga,
reutilizando `calendario_mensual` y su alcance autorizado. El contador abre esos
controles en el mes y área correspondientes. Un mes con carga o aprobación
pendiente conserva una marca provisional aunque su mes calendario haya terminado.

Los pendientes se consultan aparte. Rechazados no participan del reporte de
dinero. El reparto sigue incluido en el aprobado, sin sumarlo dos veces, y se
mantiene desconocido mientras hay procesamiento pendiente. No se estima un
porcentaje de cobertura hospitalaria sin un universo verificable.

**Disponibilidad (#37).** El resumen operativo de gastos separa la *disponibilidad*
(gastos aprobados cuyo reparto vigente quedó sin actividad acreditada) de «sin
distribuir». Invariante: aprobado = distribuido + disponibilidad + sin distribuir. Los
reportes ejecutivos y el PDF la muestran para el mes elegido y el de comparación (#39).
Mientras el reparto se recalcula dice «Actualización pendiente», nunca cero. No es
dinero en caja.

**Pagos por contraparte (#39).** Es el tercer desglose de «Detalle de pagos y cobros», en
pantalla y en el PDF. `comparativa` agrega `contrapartes`; `agrupaciones` no cambia.

- El sistema no tiene un padrón de proveedores. Se agrupa por el texto registrado, sin
  unificar: el mismo proveedor escrito de dos formas ocupa dos filas, y dos con el mismo nombre
  comparten una. La referencia no separa filas: identifica la factura.
- Sólo incluye pagos. En un cobro ese texto puede nombrar a un paciente y no identifica al
  pagador, que sigue saliendo del vínculo de cobertura.
- La búsqueda del desglose ignora mayúsculas, tildes y espacios en los bordes.
- `movimientos-dinero` acepta `reporte_contraparte`, limitado a cuentas por pagar.

Los nombres de las dimensiones son etiquetas actuales del catálogo. Renombrar un
concepto no divide sus importes en grupos con un mismo enlace; el detalle conserva
los nombres históricos de cada registro.

## API y permisos

- `GET /api/reportes-finanzas/comparativa/`: requiere el alcance de `ver_gastos`.
- `GET /api/reportes-dinero/comparativa/`: requiere el alcance de `ver_dinero`.
- Ambos reciben `institucion`, `periodo_economico` (primer día del mes), `area` o
  `area_sin_asignar`, `comparar=mes_anterior|anio_anterior` y `meses=6|12`.
- `GET /api/movimientos-dinero/` admite filtros aditivos de detalle:
  `tipo_cuenta`, `reporte_pagador`, `reporte_financiador`, `reporte_prestacion` y
  `reporte_concepto`. `null` selecciona una dimensión sin identificar; omitir el
  parámetro no la filtra. Se combinan con fechas, área y estado.
- El reporte devuelve los filtros exactos de cada grupo. El listado aplica los
  mismos vínculos sobre su queryset autorizado; ningún filtro otorga permisos.
- La auditoría incluye las fuentes de todos los meses consultados y conserva el
  mes económico de la cuenta, aunque el dinero se haya movido en otro mes.
  Si falla la auditoría, no se devuelven los importes.
- Se reutiliza la aritmética de los endpoints operativos. El total de dinero
  actual y su desglose se calculan sobre las mismas filas agregadas de una sola
  consulta. Los importes se envían como decimales exactos en cadenas.

No hay nuevas tablas, migraciones, permisos ni cachés. La descarga PDF agrega
jsPDF y AutoTable al frontend, con aprobación del usuario. No se agrega
acceso del portal del financiador a las finanzas institucionales.

## Diseño y navegación

Recharts **3.10.1**, ya instalado; carga diferida de los gráficos. Tipografía Inter
y superficies, bordes, controles y foco del sistema existente.

- Petróleo `#287f92` para gasto/cobros, ocre `#ad7133` para pagos y gris azulado
  `#82949e` para el período anterior. No califican un aumento como bueno o malo.
- Líneas rectas, sin suavizado que invente trayectorias; pagos también llevan
  guiones. Meses provisionales con puntos huecos, ausencia sin unir huecos.
- Barras horizontales pareadas para comparar importes en una escala común;
  admiten negativos. Se muestran hasta ocho grupos por gasto actual, con todos
  los grupos disponibles en la tabla exacta.
- Ayudas con importes completos en ARS y tablas navegables con teclado. Los
  números de punto flotante sólo posicionan el dibujo; no calculan los importes
  mostrados. Estados de carga, vacío, error y fallo del módulo gráfico explícitos.
- La cifra actual y la anterior abren sus fuentes. El enlace del informe de
  gastos no activa el filtro de control mensual de Evolución. El dinero abre
  movimientos, luego la cuenta y su identificación de origen.
  Cada apertura reinicia la página del listado para no heredar una página inválida
  de una cifra anterior.
- Pantallas verificables en escritorio y a 390 px, usando las tablas adaptables
  del módulo. La etiqueta breve **Reportes** conserva el espacio de las vistas
  operativas.

## Verificación reproducible

### Variaciones y descarga PDF

Las variaciones positivas usan el verde del sistema; las negativas, rojo. Cero,
ausencia de registros y falta de base siguen neutros. Los signos permanecen
visibles: el color no es el único indicador ni expresa conveniencia económica.

**Descargar PDF** genera un archivo local, sin servicios de conversión externos.
Se incorporaron **jsPDF 4.2.1** y **jsPDF-AutoTable 5.0.8**, aprobados por el
usuario. El generador se carga al pulsar el botón; no agrega consultas financieras.

- Incluye institución, área, períodos, trayectoria, ARS, alcance autorizado y
  fecha de consulta por fuente. Distingue registros vigentes de una versión
  histórica congelada; los períodos pasados no constituyen un cierre contable.
- Los gráficos reutilizan los SVG de Recharts, con fondo blanco y texto oscuro
  para imprimir. Conservan las series, escalas, huecos y paleta de pantalla.
  Las barras incluyen referencias numeradas de área y concepto: en papel no hay
  tooltips para distinguir conceptos repetidos en áreas diferentes.
- Las tablas toman la selección y orden de `TablaAgregadaFinanzas` antes de
  paginar: incluyen todas las filas filtradas y las series mensuales aunque su
  detalle esté cerrado. Los filtros locales no alteran gráficos ni indicadores.
- Formato A4, texto seleccionable, encabezados de tabla repetidos y páginas
  numeradas. Importe y porcentaje tienen columnas separadas para mantener el
  cero y la falta de base neutros independientemente del signo del otro valor.
- Consultas pendientes o fallidas bloquean la descarga. Los filtros numéricos
  inválidos muestran un error. Ante fallo de generación no se entrega un PDF
  parcial; se indica recargar, necesario si el navegador retuvo un import fallido.

Archivos principales: `ReportesEjecutivos.jsx` (botón, instantánea y colores),
`TablaAgregadaFinanzas.jsx` (selección completa sin duplicar filtros) y
`reportePdf.js` (documento y paginación). No cambia cálculos ni permisos.

La skill `pdf` orientó la inspección de páginas rasterizadas y extracción de
texto con PyMuPDF; Playwright verificó descarga, contenido, filtros, orden,
permisos, estados vacíos, errores, recuperación y móvil oscuro. El escenario de
31 filas filtradas verifica que cambiar de página no recorte la exportación.
También se descargó y revisó un PDF autenticado con la población ficticia de la
demo. No se repoblaron bases ni se modificó la demo compartida.

Límites: gráficos rasterizados a triple resolución y texto en fuentes PDF
estándar para español; el archivo no contiene los enlaces interactivos al detalle
de la aplicación. No hay prueba de volumen hospitalario ni de todos los lectores
PDF. Los dos riesgos señalados por el usuario (filtros poco visibles y confusión
entre información histórica/actual) se abordan con contexto explícito en el
documento y pruebas de contenido; su aceptación visual sigue pendiente.

### Interfaz y tablas del 17/09/2026

El estado de repartos acompaña la descripción del módulo. La comparación usa
controles compactos con nombres accesibles. Gastos y dinero forman dos columnas
independientes: cada una reúne sus indicadores, tendencia y desglose; el detalle
por área y concepto queda junto a su gráfico. Abrir una tabla mensual no desplaza
la otra columna. En móvil se apilan. Los controles de pagos y cobros comparten fila
cuando hay espacio y ya no dejan un hueco sobre su título.

Las tablas conservan filas y columnas a cualquier ancho; no se convierten en
fichas ni repiten el encabezado en cada registro. Los controles de orden y filtro
están siempre en el encabezado. Si falta ancho, se desplaza sólo el contenedor
de la tabla, también con teclado; no se ensancha el documento. En el desglose de
la demo a 1440 px entran las cuatro columnas. La densidad Compacta sigue disponible.

Todas las tablas del módulo ofrecen filtros y ordenamiento, reutilizando
`DataTable`, `useTablaUrl` y los controles financieros existentes:

- Los agregados completos usan `TablaAgregadaFinanzas`: filtros por columna,
  rangos de importes, orden exacto en centavos y paginación. Un desconocido no
  coincide con cero y queda al final al ordenar en ambos sentidos. Los filtros
  del listado no cambian gráficos ni indicadores.
- Los filtros aplicados indican su valor y permiten quitarlos individualmente
  o limpiar la tabla, incluidas las búsquedas de las listas remotas y el desglose.
  El período seleccionado/comparado y las fechas efectivas quedan sobre los
  importes; una versión histórica de reparto se identifica como tal y no suma
  al total vigente. Un mes pasado puede contener registros vigentes: no equivale
  a una versión reemplazada ni a un cierre contable.
- Al abrir otra cifra de dinero se retira la búsqueda previa del detalle para
  que su listado explique la cifra completa. Se conserva el filtro de período,
  área, estado y contraparte definido por el origen seleccionado.
- Cuentas, movimientos, pendientes, recuperables, historiales y atribuciones
  agregan búsqueda y orden sobre el queryset autorizado, antes de paginar.
  Cuentas ordena por tipo y contraparte; los saldos calculados conservan su fuente
  actual, sin duplicar sus reglas para ofrecer ordenamientos adicionales.
- Las búsquedas de atribuciones y recuperables usan referencias financieras;
  no permiten buscar información clínica no visible. El detalle de reparto
  comprueba todo su alcance antes de filtrar y conserva sus totales completos.
- Los títulos accesibles ocultos de tablas se posicionan dentro de su contenedor.
  Esto corrige el scroll invisible sin recortar contenido ni esconder overflow.

La validación cubre alineación, columnas independientes, teclado, móvil, filtros
reversibles con resultados vacíos, centavos grandes, valores desconocidos,
paginación y conservación del alcance. La demo aislada conserva sus 13 meses,
895 cuentas y 918 movimientos; se verificó además búsqueda, orden y paginación
contra su API real. El usuario identificó como riesgos los filtros poco visibles
y la confusión entre información histórica y vigente; las etiquetas y pruebas
anteriores responden a esos casos. La aceptación de esta presentación queda pendiente.

Skills: interface-design para reutilizar componentes y jerarquía del sistema;
Playwright para interacción y geometría en navegador; systematic-debugging para
identificar el caption fuera de su contenedor como causa del scroll sobrante.

Backend aislado del entorno compartido:

```powershell
cd backend
$env:DJANGO_SETTINGS_MODULE = 'config.settings_financiadores_test'
python -m pytest apps/finanzas/ -q --tb=short
python manage.py check
python manage.py makemigrations --check --dry-run
```

Frontend con Vite en un puerto propio y API simulada, sin escrituras en la demo:

```powershell
cd frontend
npm ci --no-audit --no-fund
npm run dev -- --host 127.0.0.1 --port 5187 --strictPort
# En otra terminal, dentro de frontend:
$env:SALUD_URL = 'http://127.0.0.1:5187'
npx playwright test --config=playwright.finanzas-ui.config.js
npm run build
npm run auditar
```

Las pruebas nuevas cubren comparativas, centavos, ajustes, ausencia/base cero,
base negativa, fechas, permisos, fallo de auditoría, reintegros, copagos, vínculos
de resoluciones, conceptos renombrados y conciliación con filtros de detalle.
Playwright cubre ambos períodos, navegación completa, estados, permisos y móvil.
Resultado final: 280 pruebas backend aprobadas, 24 omitidas por requerir
PostgreSQL y 60 subpruebas aprobadas al ejecutar `apps/finanzas/` junto con
`apps/financiadores/test_cobertura.py` y `apps/financiadores/test_recuperacion.py`.
Playwright: 138 pruebas aprobadas en la suite completa con PDF, colores y el
cambio concurrente de marca integrado. Tras agregar referencias impresas de
área y concepto, se repitieron los 17 casos de reportería/PDF: todos aprobados.
Backend se repitió con `config.settings_financiadores_test`: 280 aprobadas,
24 omitidas por requerir PostgreSQL y 60 subpruebas aprobadas. La sesión usa
`SALUD_URL=http://127.0.0.1:5190` en un checkout aislado para preservar la tarea
concurrente. `npm run build` y `git diff --check` correctos.
Una corrida previa sufrió una recarga durante el caso de error 403; el caso
aisladamente y la suite completa sin ediciones simultáneas pasaron después.
Build, comprobaciones de Django, ausencia de migraciones y validación de OpenAPI
correctos en la implementación original; en esta iteración se repitieron build,
pytest y Playwright. La auditoría CSS conserva los dos hallazgos preexistentes
descritos abajo. `npm audit --omit=dev` señala dos moderados preexistentes en
`react-router`/`react-router-dom`, ninguno en las nuevas dependencias PDF.

Se aplicaron brainstorming para delimitar magnitudes, interface-design para la
jerarquía y navegación, Playwright para verificar escritorio/móvil y code-review
para revisar estándares y requisitos por separado. systematic-debugging orientó
el diagnóstico de dependencias de pruebas y regresiones de espacio en las pestañas.
Las comprobaciones usan el entorno Python temporal y un Vite propio; no modifican
los datos ni la configuración de la demo compartida.

### Standards

La revisión detectó paginación heredada al cambiar de cifra. Se corrigió y el e2e
verifica que el detalle comienza en la primera página. Sin hallazgos adicionales
concretos en la revisión estática de las correcciones.

### Spec

La revisión detectó la misma paginación y la falta de visibilidad de cargas
mensuales conocidas pendientes. Ambos hallazgos están corregidos y cubiertos por
pruebas; los controles conservan período, alcance y vigencia.

Hallazgos pendientes: Standards 0; Spec 0. Las revisiones son evidencia estática,
no aceptación funcional humana ni prueba de los escenarios pendientes de entorno.

## Donaciones (valor de referencia)

Decisión del titular (#39): «Categoría aparte con valor de referencia». Las donaciones
se registran en un modelo propio (`Donacion`) y los reportes las informan en una línea
aparte, «Donaciones (valor de referencia)», con total, cantidad y cuántas no tienen valor
conocido, por período. Nunca
integran Gastos aprobados, Por aprobar, repartos ni costos, ni las tablas PDF/CSV por área y
concepto. El PDF las informa en una línea aparte del resumen de gastos. `GET /api/reportes-finanzas/` y `/comparativa/` devuelven
`donaciones: {total, cantidad, sin_valor, moneda, nota}` por período. Detalle en
[README](README.md#donaciones-valor-de-referencia).

## Volumen y latencia (#39)

**Qué se corrigió.** El reporte de costos (`GET /api/reportes-costos/`) superaba 20 segundos
en una sola consulta aun con 1.000 atenciones por mes. Dos causas:

- El filtro `reemplazado_por__isnull=True` generaba un `LEFT JOIN` que PostgreSQL estimaba
  en una fila. Elegía bucles anidados y volvía a recorrer las atenciones del mes por cada
  atribución. Ahora el reparto vigente se resuelve con `NOT EXISTS`.
- Cada fuente se leía una vez por dimensión (área, prestación, flujo y profesional). Ahora se
  lee una sola vez y se acumula en las cuatro.

Las cifras, los permisos y la evidencia de auditoría no cambian: la respuesta completa de la
versión anterior y la nueva se comparó con administrador y usuario limitado, con y sin filtro
de área, sobre una base ficticia chica (60 atenciones por mes) con repartos reemplazados,
ajustes, datos sensibles y dimensiones vacías, y resultó idéntica.

**Medición.** 28/12/2026, PostgreSQL 16 local en contenedor (4 CPU, 3 GB), datos ficticios, 13
meses de historia y tres instituciones en la misma base (338.000 atenciones y cerca de 1,5
millones de atribuciones). Mediana del servidor, un usuario a la vez, sin red ni navegador:

| Reporte | 1.000 atenciones/mes | 5.000 | 20.000 |
| --- | ---: | ---: | ---: |
| Gastos del mes | 15 ms | 43 ms | 53 ms |
| Gastos, comparativa de 12 meses | 280 ms | 732 ms | 744 ms |
| Evolución de 12 meses | 197 ms | 499 ms | 834 ms |
| Dinero del mes | 24 ms | 35 ms | 49 ms |
| Dinero, comparativa de 12 meses | 312 ms | 386 ms | 581 ms |
| Costos, administrador (antes) | más de 20 s | más de 20 s | 4,8 s |
| Costos, administrador (ahora) | 0,2 s | 0,7 s | 1,8 s |
| Costos, usuario sin datos sensibles (ahora) | 1,9 s | 2,4 s | 3,2 s |

«Más de 20 s» es el corte de la medición: una sola consulta no había terminado.

**Límites.** No mide concurrencia ni reproduce el servidor de destino. El usuario sin permiso
sobre datos sensibles paga el filtro que los excluye; ese filtro de permisos no se modificó.

**Objetivo.** Confirmado por el titular el 28/12/2026: hasta 20.000 atenciones por mes, con
respuesta del servidor en 5 segundos o menos. La medición local lo cumple; falta comprobarlo
en el servidor de destino y con varios usuarios a la vez.

## Límites y operación

- SQLite no valida los bloqueos concurrentes de PostgreSQL. Las pruebas que
  requieren ese motor se omiten explícitamente; no equivalen a una aprobación.
- Los e2e usan HTTP simulado y se complementaron con inspección autenticada en la
  demo ficticia SQLite. Sigue pendiente validación con PostgreSQL y aceptación
  funcional de administración.
- Las consultas son lecturas vivas, no un cierre contable inmutable. Una carga o
  aprobación posterior puede cambiar el detalle al abrirlo. Se informa la fecha
  de consulta; no se promete una instantánea transaccional común entre meses ni
  entre el reporte de gastos y el de dinero.
- El cálculo recorre un máximo de 13 meses (12 de serie y uno de comparación).
  La cantidad de grupos no tiene un límite artificial que omita fuentes. No hay
  un SLA de latencia; ver la medición en [Volumen y latencia](#volumen-y-latencia-39).
- El costo por caso o paciente es parcial: suma lo conocido y no lo llama total. Ver
  [Costo de todo un caso o paciente](README.md#costo-de-todo-un-caso-o-paciente-39).
- La auditoría CSS global detecta `text-2xl` y `max-w-sm` en
  `CoberturasHospital.jsx`, ya presentes en la base `0c15551`; quedan fuera del diff.
- Reversión: revertir el cambio de aplicación. No hay esquema ni datos de negocio
  que revertir; las lecturas sólo producen la auditoría existente.

El diseño y los riesgos están documentados para revisión. La delegación del
usuario permite ejecutar el trabajo; no demuestra aceptación visual ni comprensión
humana del diff, que continúan pendientes antes de incorporar el cambio.
