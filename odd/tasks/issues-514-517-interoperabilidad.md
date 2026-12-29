# Interoperabilidad: FHIR CORE-AR, LOINC, DICOM y HL7 v2 (#514–#517)

Objetivo: una sola entrega con los cuatro issues. Rama `juanikitro/issues-514-517-interoperabilidad`, base `qa`.
Entrega: `exception-ok` (la persona dueña autorizó un único PR que excede el tamaño). Pruebas: `python manage.py test`.

## Specs

- S1 (#514): alinear Patient, Encounter, Organization y Coverage con CORE-AR, con matriz campo por campo y validación en CI con versión fijada; sumar `Practitioner`, `Condition`, `ServiceRequest`. Solo lectura, sin códigos inventados, misma capacidad que la API interna, todo en `AccesoClinico`.
- S2 (#515): catálogo LOINC importable «dos veces no genera duplicados»; varios resultados por estudio, con y sin código; «Un valor fuera del rango informado se distingue sin depender solo del color»; evolución que «no mezcla unidades»; `Observation` y `DiagnosticReport`.
- S3 (#516): PACS y visor evaluados; «Un usuario sin permiso, o de otra institución, no puede abrirlo, tampoco copiando el enlace»; «El acceso temporal vence y no sirve para otro estudio»; «Con el PACS apagado, la ficha del paciente sigue funcionando»; `ImagingStudy`.
- S4 (#517): «responder ACK recién cuando quedó guardado»; duplicados, correcciones, bandeja, reproceso; «Ante la duda sobre el paciente, no se asigna»; sin datos personales en logs.

## Tasks

- [x] T1 (S2, S4) app `laboratorio`: catálogo, resultados, recepción, bandeja — en línea — 71d1d883, da735936, d9d491ce, c02f617e
- [x] T2 (S3) app `imagenes`, pasarela y compose — en línea — 3f02cbf9
- [x] T3 (S1, S2, S3) recursos FHIR y validador CORE-AR — en línea — 22f2508d
- [x] T4 (S2, S3, S4) pantallas — en línea — f3b5958f
- [x] T5 documentación, evidencia, verificación independiente, PR y comentarios
- [x] T6 (S1-S4) segunda revisión realista: datos, pantallas y PR (L2) — en línea — b8237eaa, 9639f724, a744ac3b
- [x] T7 (S3, S4) encendido por defecto (L3) — en línea
- [x] T8 (S3) servicios de imágenes en Railway QA (L4) — en línea — a3adf379

Risk: item 2 (acceso a imágenes y credencial de prestadores) e item 4 (mensajes concurrentes).

## Log

- L1 (2026-12-28), pedido original: «Quiero que orquestes el uso de /issue-solver en las 4 tareas que me asignaron relacionadas a los estandares que debe seguir Plexo para comunicarse con otros sistemas. Los issues son 514, 515, 516 y 517. Autorizo que ejecutes linearmente o paralelamente, me da igual siempre y cuando manejes bien los 4 issues y sus conexiones. El objetivo es que termines creando 1 solo PR (autorizo que se exceda de tamaño) con la solucion de los 4 issues completamente funcional y documentada. Ademas de explicar en los comentarios de cada issue un resumen de lo hecho para el analista funcional».
- #516 y #517 piden aprobación o piloto antes de desarrollar. El pedido L1 los incluye explícitamente; se construyen apagados por defecto y las decisiones pendientes quedan a la vista en la documentación y el PR.
- CORE-AR publicada: `ar.fhir.core#0.5.0` (borrador, CC0). Solo perfila Patient, Practitioner, Organization y Location (más vacunas y documentos).
- LOINC: códigos del subconjunto verificados contra tx.fhir.org (LOINC 2.83) y NLM. loinc.org rechaza lecturas automáticas: la licencia no se pudo leer en la fuente.
- 2026-12-28, recorrido en navegador: carga con valor ambiguo rechazado, evolución, confirmar por teclado, asignar desde la bandeja, visor OHIF, PACS detenido, escritorio y 390 px. Corregido por lo visto: cabecera HL7 con letras como separadores daba un ACK ilegible; marcas del eje sin redondear; mensaje genérico con el PACS caído; la bandeja no mostraba la ficha elegida.
- 2026-12-28, suite completa: detectó cuatro declaraciones faltantes (auditoría del listado de la bandeja y alcance de catálogos globales), corregidas en da735936. Los 91 errores del Admin eran del entorno local: faltaba `collectstatic`.
- `docker-compose.imagenes.yml` se levantó con sus tres servicios: la pasarela llega al PACS con credencial y el PACS no tiene salida a internet.
- 2026-12-28, verificación independiente: S2 y S3 cumplen; S1 parcial por los datos que PLEXO no pide; S4 no cumplía. Defectos corregidos en d9d491ce, con pruebas: un mensaje atrasado podía pisar un valor más nuevo o una corrección manual; la librería HL7 escribía datos del paciente en el log; dos lecturas sin atribuir al paciente; un botón que siempre fallaba ante un retiro; código de matrícula sólo válido para médicos; cambio de fecha o tipo de un estudio con resultados confirmados. La reverificación los dio por resueltos.
- La reverificación encontró que una cabecera con separadores repetidos respondía 500: corregido en c02f617e con prueba previa. Ese último arreglo no pasó por el verificador.
- Decisión: una corrección del laboratorio sobre un valor que corrigió una persona va a la bandeja; no lo reemplaza sola.
- L2 (2026-12-28), pedido: «revisa todo lo hecho. testea que todo funcione de manera realista. tambien que la UI/UX sea correcta y tenga sentido. arregla todos los hallazgos y mejora el PR».
- Hallazgos de L2, corregidos: valores con coma o comparador entraban como texto; un crítico se veía como «Alto» y así salía por FHIR; nombres de análisis en inglés; cambiar el código dejaba el nombre y la unidad del anterior; confirmar de a uno; nadie se enteraba de lo que faltaba confirmar; la bandeja y la revisión de imágenes no mostraban con qué comparar; el comentario general del informe no se veía; un estudio con imágenes seguía «Pendiente»; el administrador veía «Confirmar» aunque nunca puede; sin pruebas de navegador.
- Las tres migraciones de `laboratorio` se unieron en `0001`: ninguna se había integrado, y la prueba de despliegue gradual rechaza agregar una columna obligatoria aparte.
- Visor: el panel de series quedaba vacío, así que un estudio con varias series no se podía recorrer. La pasarela ahora rechaza la búsqueda de estudios anteriores en vez de devolver una lista vacía. Probado con 300 cortes.
- 2026-12-28, verificación independiente de L2: dos defectos graves (`10*12/L` se mostraba mal; un rango con puntos de miles marcaba desvíos falsos) y tres menores, corregidos con pruebas. También se fijó un mismo orden de bloqueo entre recibir y confirmar varios; no se probó con carreras reales.
- Reverificación de L2: el arreglo de los puntos de miles tomaba como dudosos rangos legítimos (pH, densidad urinaria). Corregido con pruebas; ese último ajuste no volvió a pasar por el verificador.
- El CI sobre 95aa5782 falló en «Geografía aislada (#136)»: esa configuración de pruebas tiene su propia lista de aplicaciones y faltaban `laboratorio` e `imagenes`. Agregadas; los mismos comandos del CI pasan en local.
- L3 (2026-12-29), pedido: «Veo que dice "lo que se conecta  con terceros nace apagado". Quiero cambiarlo, que por defecto venga encendido».
- L3, resultado: `docker-compose.yml` incluye PACS, visor y pasarela, y reemplaza a `docker-compose.imagenes.yml`. Sin indicar institución, la dueña es la primera creada; no se comparte entre varias. HL7 ya estaba encendido: solo exige la credencial de cada laboratorio, que se mantiene. Railway no cambia: crear servicios tiene costo y requiere autorización.
- L4 (2026-12-29), pedido: «si», en respuesta a si autorizaba crear los servicios de imágenes en Railway (tres servicios y un disco, con costo mensual).
- L4, resultado: creados solo en QA. Visor 200; sin permiso, 503 hasta que la API tenga este código. Pendiente tras el merge: recorrido completo con un estudio cargado.
