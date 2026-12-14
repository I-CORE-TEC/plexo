# #375 · Búsqueda, filtros y vista personal del padrón
Rama: `juanikitro/feature-issue-375`. Entrega solicitada: un PR a `development`; esa rama no existe en el remoto verificado, por lo que la publicación queda pendiente de una base confirmada.
Verificación: Django/DRF y PostgreSQL en Docker, tests/build del frontend, recorrido sintético autenticado y capturas en Orca.

## Specs

- S1: «**Búsqueda libre:** además de DNI, apellido parcial y número de afiliado, que encuentre por número de socio o carnet.» «Buscar por parte del apellido devuelve todas las coincidencias, con o sin acentos.»
- S2: «**Filtros por campo, combinables:** localidad, provincia, plan, estado de cobertura, estado administrativo, activo o pasivo (régimen) y titular o familiar. Ejemplo: vigentes de una localidad en plan Base.» «Los filtros se combinan y la cantidad de resultados coincide con lo filtrado.»
- S3: «**Lista de filtros configurable:** agregar un filtro sobre un campo existente del padrón es configuración, no un cambio de código.» «Se puede agregar un filtro nuevo sobre un campo existente sin desplegar código.»
- S4: «**Vista guardada por usuario:** columnas visibles, su orden y los filtros aplicados quedan guardados por usuario y se recuperan al volver a entrar.» «Lo que configura un usuario no cambia la vista de otro usuario.»
- S5: «**Vista por defecto:** sin la columna "N.º individual" (no viene informada en ningún registro). OSTEL definirá después el orden final de columnas por defecto.»
- S6: Fuera de alcance: «Pantalla de consulta rápida del afiliado en una sola vista (tema abierto con OSTEL hasta que prueben el listado).» «Colores por estado en el listado (pendiente de diseño).»

## Tasks

- [ ] T1 · S1 · delegado (writer por delegación por capas): extender la consulta y preservar las búsquedas existentes, incluyendo coincidencias familiares.
- [ ] T2 · S2–S3 · delegado (writer por delegación por capas): componer filtros sobre el padrón paginado y configurar filtros en ejecución usando el catálogo administrativo existente. Documentar el procedimiento de configuración.
- [ ] T3 · S4–S5 · delegado (writer por delegación por capas): guardar la vista por cuenta y financiador, respetar el orden elegido, comprobar aislamiento y mostrar la vista inicial solicitada.
- [ ] T4 · S1–S6 · coordinación: comprobar el recorrido completo, Atlas, capturas desktop/móvil y PR. RDD está desactivado globalmente.

## Log

- L1: «Revisa el issue 375. Analizalo, planifica su implementacion y orquesta su desarrollo. Utiliza $grilling si necesitas hacerme alguna consulta critica. Quiero que me entregues un PR a development con capturas.»
- L2: La búsqueda y la exportación comparten consulta; nombre/apellidos se filtran en SQL sin acentos. `NROAFI` es el número de afiliado (puede repetirse en una familia), `NUMERO` el individual y `CARNET` no entra en la búsqueda libre actual. No se cambian las reglas de identidad ni se elige un afiliado arbitrario cuando hay coincidencias múltiples.
- L3: No guardar búsqueda libre ni página. El enlace explícito y el historial del navegador siguen siendo navegables sin sobrescribir una vista guardada. Guardar sólo desde una acción explícita, con confirmación de éxito o error.
- L4: La documentación de OSTEL distingue `TIPO` A/P de `Afiliado.regimen`; no se debe tratar como activo todo lo que no sea pasivo. `TIPO` aún no integra la ficha administrativa de Afiliado.
- L5: Línea de base local igual a `origin/qa` y a la rama remota `qa` observada. El alcance de extremo a extremo supera un único commit de revisión (~400 líneas); mantener unidades con pruebas/documentación y registrar el tamaño antes de publicar.
- L6: Bloqueo de ejecución: el runtime no ofrece el modelo obligatorio `gpt-6.1-luna`; los intentos T1 y S5 fueron rechazados antes de editar. `gpt-6-luna` figura disponible pero no se sustituyó la asignación. Pruebas de base: Django consulta/exportación 27/27; Node tabla/presentación 17/17, RED reproducido para orden enviado al servidor y default. Orca autenticado con datos sintéticos: el carnet no devuelve resultados, `alvarez` encuentra tres fichas incluyendo Álvarez, y el default aún muestra N.º individual.
- L7: T3, backend de persistencia privada por excepción de planner de alto riesgo (ítems 1 y 2). Smoke en PostgreSQL desechable: la migración aditiva se aplicó; PUT 200 con `private, no-store` conservó columnas ordenadas y filtros, POST logout 204, un nuevo login de la cuenta A recuperó la vista y la cuenta B del mismo financiador recibió `null`. La interfaz aún no consume esta API.
- L8: El catálogo de columnas existe duplicado en backend y frontend; la prueba de contrato exige igualdad. Quitar sólo la marca default de N.º individual de ambos y mantener la posibilidad de mostrarlo. Mantener Afiliado fijada a la izquierda, preservar URLs existentes y enviar a XLSX el orden visible.
- L9: Atlas validado (HTML generado fuera del checkout, 4 pruebas). F1: sin impacto — la vista del padrón es una preferencia administrativa y no modifica elegibilidad, reserva, copago ni realización. F4: sin impacto — no cambia actores, decisiones ni pantallas de autorizaciones.
- L10: RED observado en la API (ruta inexistente, 3 tests). GREEN de la unidad con `manage.py test apps.financiadores.test_padron_vista apps.financiadores.test_padron_consulta apps.financiadores.test_padron_exportacion apps.simulacion.tests.ClasificacionDeCamposTests --noinput`: 31/31 en SQLite y PostgreSQL 16 aislados, incluida repetición de PostgreSQL por el coordinador sobre el candidato final. `makemigrations --check --dry-run` y OpenAPI estricto también pasaron. Riesgo 2: la vista es privada y no se accede en simulación; riesgo 1: migración sólo aditiva y creada sin tocar registros existentes.
- L11: Verificador independiente: 4/4 pruebas de API SQLite, 18 entradas inválidas rechazadas sin cambiar las preferencias, consultas heredadas comparadas con `ab4fc43` sin diferencias. El probe de revocación se agregó a la suite del endpoint y pasó 4/4 en SQLite: perder acceso a un financiador cierra GET y PUT sin cerrar el acceso a otro.
- L12: Temporales de navegador y Docker cerrados. El código y los tests de la unidad backend son el límite del commit `feat(padron): persist private registry views`. Sigue pendiente la interfaz, los filtros que faltan, capturas finales y publicación; no se hicieron push ni PR.
