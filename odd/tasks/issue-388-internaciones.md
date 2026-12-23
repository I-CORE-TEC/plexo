# #388 · Internaciones y auditoría de terreno
Rama `juanikitro/issue-388-internaciones` · base `qa` · entrega `single-pr` (excepción de tamaño aprobada).
Verificación: Django API con datos sintéticos; frontend y recorrido local en Orca; atlas.

## Specs

- S1. «Ficha de internación: fecha de ingreso, afiliado (nombre, número, sexo, edad), institución pública o privada, médico solicitante, diagnóstico CIE-10, modalidad de ingreso (digital o manual), capitada sí o no con rechazo conformado.»
- S2. «Solicitudes enlazadas: ingreso y prórrogas.» «Una prórroga queda enlazada a la internación y a su autorización de ingreso.»
- S3. «Auditoría Médica marca «requiere auditoría de terreno»; queda la tarea en su bandeja.» «Una internación con auditoría de terreno queda pendiente en la bandeja médica hasta cargar el informe.»
- S4. «Informe: fecha de la visita, observaciones (reservadas a Auditoría Médica), auditor y conclusión administrativa (por ejemplo, días reconocidos).» «Un usuario de Liquidaciones ve la conclusión pero no las observaciones.»
- S5. «Liquidaciones ve que el informe existe, la fecha, el auditor y la conclusión, sin las observaciones clínicas.» Reutilizar el acceso compartido de «Autorizaciones emitidas» dentro del financiador; no añadir rol.
- S6. «Registro del alta.»

## Tasks

- [x] T1 · S1–S6 · API y datos · inline · `e01cae1`, `2e7506f`; RED 404 → GREEN 5/5 SQLite; riesgo 1, 2 y 4: migraciones aditivas, aislamiento clínico y transiciones con bloqueo; verificación independiente observada.
- [x] T2 · S1–S6 · ficha, bandeja médica y consulta administrativa · inline, consume T1; Docker build y recorrido Orca.
- [ ] T3 · S1–S6 · atlas, recorrido y cierre · inline para atlas; verificación independiente del límite clínico.

## Log

- L1: `$issue-solver [#388](https://github.com/I-CORE-TEC/plexo/issues/388)`
- L2: `reutilizar` — acceso compartido de «Autorizaciones emitidas».
- Base verificada: `31b5290`. #383 y #384 integrados. F4/P5/R17 funcionales en [documento M3](https://i-core-tec.github.io/plexo/propuestas/ostel-m3-auditoria-autorizaciones-v2.html). El capítulo F4 del atlas PLEXO documenta autorizaciones y es distinto de F4 del documento M3.
- Diseño: extender solicitudes existentes sin reemplazar el circuito; conclusión administrativa estructurada (días reconocidos); las observaciones nunca forman parte del DTO de Liquidaciones. No se integra un proveedor digital directo.
- RED inicial: los dos escenarios de API dieron 404; GREEN focal SQLite: 32 ejecutadas, 5 omitidas por requerir PostgreSQL. Build Docker y atlas pasan. Prueba independiente: un segundo informe devuelve 400; una persona de Liquidaciones no recibe observaciones y otro financiador no ve los registros.
- En Orca con cuenta sintética: registrar desde una solicitud existente, marcar, consultar la bandeja, cargar el informe; desaparece de Pendientes. Vista móvil 390 px sin desplazamiento horizontal en ficha y cierre por Escape. La verificación independiente detectó falta de adjunto para ingreso manual; sigue abierta hasta corregir y comprobar.
- Corrección S1: constancia manual en almacenamiento privado, sin reemplazos ni exposición a Liquidaciones. RED 404; candidato focal 5/5 SQLite. Verificación independiente: no capitada y duplicado 400, designación odontológica 403. Orca: se adjuntó un PDF sintético y apareció «Descargar rechazo conformado».
- Orca, cuenta de solo lectura dentro del financiador: fecha, auditora sintética y 4 días visibles; observación clínica ausente en escritorio y móvil. Se cerraron los tabs de prueba y no se usaron datos operativos.
- Atlas F4: diagrama de ficha → decisión médica → bandeja pendiente → conclusión para Liquidaciones; validación 4/4. F1 sin impacto: las tablas y rutas nuevas no cambian la evaluación de cobertura, reserva ni copago.
- Build frontend Docker, 14 pruebas Node de menú/emitidas, `makemigrations --dry-run --check` y OpenAPI pasan.
- PostgreSQL distinguió un defecto que SQLite no validaba: la consulta de solicitudes visibles une relaciones opcionales; `select_for_update()` intentaba bloquear el lado nullable. Se acotó el bloqueo a la fila propia (`of=("self",)`) tanto al registrar el ingreso como al vincular prórrogas. La prueba e2e de API sigue siendo la misma, sin sustituir el motor PostgreSQL por SQLite.
- PostgreSQL 16 dedicado: RED inicial, 5 errores `FOR UPDATE cannot be applied to the nullable side of an outer join`; GREEN posterior, 23/23 (internaciones y prestador/comprobante). El ensayo enfocado conserva tanto el alta como el vínculo de prórroga y el límite clínico.
- Slices locales: API `e01cae1`, adjuntos `2e7506f`, interfaz/atlas `80ba27d`. No hay PR ni CI de la rama; el issue no devolvió tarjeta del proyecto en la sesión autorizada.
- L3 (2026-12-22): `un solo pr` — se publica la rama completa en un único PR a `qa`; excepción de tamaño acordada. Se conservan los commits separados para revisar API, adjuntos, interfaz/atlas y bloqueo.
- Tras el reinicio no estaban disponibles el log ni el estado de salida de la suite PostgreSQL amplia que se había lanzado sobre el candidato fijo. Se conserva el resultado de las 23 pruebas focalizadas; la suite amplia no se reporta como aprobada.
- L4 (2026-12-23): `arregla el merge conflict y mergea el pr. despues decime si queda algo mas que hacer antes de cerrar esta sesion`
- Se incorporó `qa` en `535d47a` conservando tanto el acceso a Informes de terreno como el import con extensión `.js` en Autorizaciones emitidas. El recorrido no cambia; F4 ya refleja el comportamiento de este PR.
- El CI del PR detectó cuatro omisiones de integración: registro de controles de acceso y alcance, orden declarado de consulta y clasificación de las tres FK de autoría. Se corrigieron sin ampliar permisos. PostgreSQL 16: 27/27, incluidos los cuatro casos del CI anterior; verificación independiente estática sin bloqueantes. También pasaron el build, 15 pruebas Node, 4 pruebas del atlas y el chequeo de migraciones.
