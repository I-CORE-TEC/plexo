# Ticketera: mesa de entradas digital (core) — épica #345, issues #346 a #357

Objetivo: entregar el core productivo de la Ticketera PLEXO para el financiador (obra social): alta, ruteo por motivo, bandeja por área, comentarios, derivación, historial, adjuntos, seguimiento, carga por mesa de entradas, permisos y configuración de catálogos.
Rama: `juanikitro/feat-ticketing-module` desde `origin/qa` (`812678a9`). Entrega: un solo PR contra `qa` (estrategia `single-pr`, excepción de tamaño aprobada por la fecha); el merge lo hace el usuario.
Pruebas: backend `python manage.py test` (Django runner) con la imagen de la tarea; frontend `node --test` + `npm run build` + `npm run auditar`. Ver «Entorno de pruebas» en S31.

## Specs

Las specs S1 a S13 citan los issues tal cual. S14 a S22 son las decisiones del usuario (grilling del 10/12/2026). S23 a S31 son el diseño acordado: es el contrato entre backend y frontend y no se cambia sin avisar al coordinador.

### Issues (texto literal)

- S1 (#345, épica). “Recorrido completo: alta → área → pedir dato → derivar → solucionado”. “Cambiar áreas/motivos no requiere deploy”. Fuera de alcance: “Urgencias médicas, ejecutar la operación (pago, autorización, alta: siguen en su módulo) y mostrar historia clínica.” Pendiente de definición, no se desarrolla: “Validación del afiliado contra el **padrón**”, “Documentos pesados de Liquidaciones”, “Área que atiende "Quiero ser prestador / afiliado"”, “Notificaciones por mail”.
- S2 (#346). “Modelo `Ticket`: número legible (`T-00001`, secuencial y único), tipo de solicitante, solicitante, motivo, área asignada, estado, descripción, fechas de alta/actualización/cierre.” “El número se genera solo y no se repite, incluso con altas concurrentes.” “Tests de modelo y migración ida/vuelta.”
- S3 (#347). “Tablas `Area`, `Motivo`, `TipoSolicitante` (afiliado, prestador, otro, personal interno).” “Cada motivo define: tipos de solicitante que lo ven y área destino.” “Motivo **Otros** siempre presente → Mesa de entradas.” “Carga inicial con la tabla del doc (sección 5) como datos de ejemplo.” “Activar/desactivar sin borrar (para no romper tickets viejos).” “Agregar o cambiar un motivo/área no requiere deploy.” “Desactivar un motivo no afecta tickets existentes.” “Tests del ruteo motivo → área.”
- S4 (#348). “Estados: Recibido, En análisis, Esperando un dato tuyo, Solucionado.” “Transiciones permitidas y quién puede hacer cada una (área / solicitante).” “Cuando el solicitante responde en "Esperando un dato tuyo", vuelve a En análisis.” “Una sola función/servicio para cambiar estado (nada de updates sueltos).” “Una transición inválida se rechaza con error claro.” “Cada cambio queda registrado”. “Tests de todas las transiciones.”
- S5 (#349). “Endpoint + pantalla: elegir quién soy → motivo (filtrado por tipo de solicitante) → descripción.” “El sistema asigna el área según el motivo y deja el ticket en Recibido.” “Devuelve el número de seguimiento.” “El ticket llega al área correcta sin intervención manual.” “Solo se muestran motivos válidos para el tipo de solicitante.” “Tests de API y recorrido de UI.”
- S6 (#350). “Listado de tickets del área del usuario, con filtros por estado y fecha.” “Detalle del ticket con acciones según estado.” “Un usuario no ve tickets de áreas a las que no pertenece (probado).” “Filtros funcionando.”
- S7 (#351). “Agregar comentarios desde ambos lados.” “Acción "Pedir un dato" → comentario + estado Esperando un dato tuyo.” “Comentario interno del área (no visible para el solicitante).” “El solicitante no ve comentarios internos.” “Pedir un dato cambia el estado correctamente.”
- S8 (#352). “Acción derivar: área destino + motivo de la derivación.” “El ticket cambia de bandeja y conserva todo su historial.” “Queda registrado quién derivó, cuándo, desde/hacia qué área y por qué.” “El área original deja de verlo; la nueva lo ve.”
- S9 (#353). “Evento por: alta, cambio de estado, derivación, comentario, adjunto.” “Vista cronológica en el detalle del ticket.” “Todo cambio de estado y derivación genera evento (sin excepciones).” “El historial no se puede editar.”
- S10 (#354). “Adjuntar al crear y en comentarios.” “Límite de tamaño y tipos permitidos como configuración.” “Descarga solo para quien puede ver el ticket.” “Archivos fuera de límite o tipo se rechazan con mensaje claro.” “Un usuario sin acceso al ticket no puede descargar sus adjuntos.”
- S11 (#355). “Vista de "Mis tickets" y consulta por número.” “Muestra estado, comentarios visibles y fecha de última actualización.” “Solo el solicitante (o quien lo cargó) puede ver su ticket.” “No se exponen comentarios internos.” Fuera de alcance: “Consulta pública sin login.”
- S12 (#356). “Alta de ticket a nombre de un solicitante, indicando canal de origen (papel, mail, teléfono).” “Bandeja de "Otros" para la mesa de entradas, con acción derivar.” “Queda registrado quién cargó y por qué canal llegó.” “Los tickets de Otros se pueden derivar a cualquier área.”
- S13 (#357). “Roles: solicitante, agente de área, referente de área, mesa de entradas, soporte PLEXO.” “Referente: ve todo su área y puede marcar prioridad.” “Reutilizar el esquema de permisos existente de PLEXO.” “Matriz rol × acción cubierta con tests.” “Ningún rol accede a tickets fuera de su alcance.”

### Decisiones del usuario (literal)

- S14 (alcance). “El modulo debe ser global de la plataforma, pero la implementacion en cada organizacion debe adaptarse, asi mejoramos la UX del financiador y de las instituciones compartiendo una base. Igualmente mañana hay que presentar para el financiador asi que especial cuidado ahi”.
- S15 (pantallas). “financiador, como ultimo paso y opcional, despues de que todo este correctamente implementado para el financiador, ofreceme añadir para la institucion o dejarlo en un issue aparte”.
- S16 (solicitantes). “cuenta 'solicitante', pero manteniendolo simple. Crea un issue para una mejora futura para sumar al portal del paciente”. Precisado después: “Sin rol nuevo”: solicitante no es un rol, es quien carga el ticket. Cualquier usuario con membresía en la obra social (administración, operación o solo lectura) crea tickets y ve «Mis tickets». Afiliados, prestadores y terceros sin cuenta entran por mesa de entradas. No se toca el esquema de membresías.
- S17 (configuración). “Para el acceso, debe ser una membresia normal (en las otras opciones forzamos una nueva forma de gestionar usuarios, lo que añadiria complejidad) y el catalogo de una panalla de configuracion especifica”.
- S18 (estados). “Solucionado es final”: no se reabre ni admite comentarios. Reglas aprobadas: (1) Recibido → En análisis cuando un agente del área lo toma; (2) En análisis → Esperando un dato tuyo con «Pedir un dato» (comentario obligatorio); (3) Esperando un dato tuyo → En análisis solo, cuando el solicitante responde; (4) Recibido o En análisis → Solucionado, con comentario de cierre obligatorio; (5) derivar se permite en Recibido y En análisis, y el ticket llega al área nueva como Recibido.
- S19 (roles). “admin ve y opera todo”. Mapa aprobado: agente de área = admin u operador de la obra social asignado a un área en la pantalla de configuración, ve y trabaja solo los tickets de sus áreas. Referente = agente marcado como referente; además marca prioridad (Normal / Alta). Mesa de entradas = integrantes del área marcada como mesa de entradas; cargan a nombre de terceros y reciben «Otros». Soporte PLEXO = superusuario de plataforma, ve todo. El rol «Sólo lectura» (auditor) mira las bandejas de sus áreas sin actuar.
- S20 (entrega). “Un PR listo, mergeás vos”: PR contra `qa` con CI verde, evidencia y capturas; merge y despliegue quedan en manos del usuario.
- S21 (resumen aprobado). “apruebo el resumen”: número T-00001 por organización; adjuntos 10 MB, PDF/JPG/PNG/WEBP, por variables de entorno; sin notificaciones.
- S22 (calidad). “El MVP de ticketera debe ser completamente productivo, funcional, y definitivo […] sin aceptar funciones sin completar ni placeholders.” “No hagas sobreingenieria, el MVP es bastante simple”.

### Diseño acordado

- S23 (app y dueño). App Django nueva `apps.ticketera`. Cada área, motivo, contador y ticket pertenece a UNA organización: FK `financiador` o FK `institucion`, exactamente una (CheckConstraint). El MVP solo resuelve el financiador en la API; la institución es el punto de extensión de S15 (el modelo ya la admite, no hay código muerto ni pantallas vacías).
- S24 (modelo). Nombres de modelo fijos (evitan chocar con `instituciones.Area` y con componentes OpenAPI):
  - `TipoSolicitante`: catálogo global. `codigo` único (`afiliado`, `prestador`, `otro`, `personal_interno`), `nombre`, `activo`, `orden`. Las 4 filas se crean por migración de datos.
  - `AreaTicketera`: dueño, `nombre` (único por dueño), `activa`, `es_mesa_entradas` (a lo sumo una por dueño), `creado`, `actualizado`.
  - `IntegranteArea`: `area`, `usuario`, `referente`; único (`area`, `usuario`).
  - `MotivoTicket`: dueño, `nombre` (único por dueño), `area_destino` (PROTECT), `tipos` (M2M a `TipoSolicitante`), `activo`, `es_otros` (a lo sumo uno por dueño), `orden`.
  - `ContadorTicket`: dueño (único), `ultimo`. Se bloquea con `select_for_update` dentro de la transacción del alta.
  - `Ticket`: dueño, `numero` (entero, único por dueño; se muestra como `T-00001`, cinco dígitos con ceros y crece si hace falta), `tipo_solicitante`, `motivo`, `area` (actual), `estado` (`recibido`, `en_analisis`, `esperando_dato`, `solucionado`), `prioridad` (`normal`, `alta`), `descripcion`, `solicitante_nombre`, `solicitante_identificacion`, `solicitante_contacto`, `canal` (`web`, `papel`, `mail`, `telefono`), `creado_por`, `creado`, `actualizado`, `cerrado`.
  - `ComentarioTicket`: `ticket`, `autor`, `texto`, `interno`, `es_pedido_dato`, `creado`. Sin edición.
  - `AdjuntoTicket`: `ticket`, `comentario` (nulo si es del alta), `ruta`, `nombre`, `content_type`, `tamano`, `sha256`, `subido_por`, `creado`.
  - `EventoTicket`: `ticket`, `tipo` (`alta`, `cambio_estado`, `derivacion`, `comentario`, `adjunto`, `prioridad`), `actor`, `creado`, `estado_anterior`, `estado_nuevo`, `area_anterior`, `area_nueva`, `detalle`, `comentario`, `adjunto`, `interno`. Inmutable: no se actualiza ni se borra (modelo, admin solo lectura, API solo GET).
- S25 (reglas, un solo servicio `apps/ticketera/motor.py`). Ningún otro código cambia `estado`, `area` ni `prioridad`. Errores de regla con una excepción propia que la vista traduce a 400 con mensaje claro.
  - Alta: valida que el motivo esté activo, sea de la organización y admita el tipo de solicitante. Área = `motivo.area_destino`. Estado `recibido`. Número con el contador bloqueado. Evento `alta`.
  - Alta propia (`canal = web`): cualquier miembro. Solicitante = el usuario (nombre de la cuenta). Tipo `personal_interno`.
  - Alta a nombre de terceros: solo integrantes operativos de mesa de entradas y admin. Exige `solicitante_nombre` y `canal` en (`papel`, `mail`, `telefono`); cualquier tipo de solicitante.
  - Tomar: `recibido` → `en_analisis` (lado área).
  - Comentar: en cualquier estado salvo `solucionado`. Interno solo desde el lado área. Si comenta quien cargó el ticket, no es interno y el estado es `esperando_dato` → `en_analisis`.
  - Pedir un dato: `en_analisis` → `esperando_dato`, comentario obligatorio (lado área).
  - Solucionar: `recibido`, `en_analisis` o `esperando_dato` → `solucionado`, comentario obligatorio, fija `cerrado` (lado área). `esperando_dato` se suma a lo aprobado en S18 para que un ticket no quede trabado si el solicitante no responde; ver L4.
  - Derivar: desde `recibido` o `en_analisis`; área destino activa, de la misma organización y distinta de la actual; motivo de derivación obligatorio; el ticket queda `recibido` en el área nueva. Evento `derivacion` con quién, cuándo, desde, hacia y por qué.
  - Prioridad: `normal` / `alta`; la marca el referente del área del ticket o el admin; no en `solucionado`.
  - Todo cambio de estado genera además su evento `cambio_estado`.
- S26 (permisos, `apps/ticketera/permisos.py`, reutiliza `financiadores.permisos.rol_financiador`). Matriz rol × acción que deben cubrir los tests:

  | Acción | Miembro cualquiera | Auditor integrante | Operador integrante | Referente (operador) | Mesa de entradas (operador) | Admin / superusuario |
  |---|---|---|---|---|---|---|
  | Crear ticket propio, ver «Mis tickets» | sí | sí | sí | sí | sí | sí |
  | Ver ticket que cargó (sin internos si no es lado área) | sí | sí | sí | sí | sí | sí |
  | Ver bandeja y detalle de sus áreas | no | sí | sí | sí | sí | todas |
  | Tomar, comentar como área, comentario interno, pedir dato, solucionar, derivar | no | no | sus áreas | sus áreas | sus áreas | todas |
  | Marcar prioridad | no | no | no | sus áreas | no (salvo referente) | todas |
  | Cargar a nombre de terceros | no | no | no | no | sí | sí |
  | Configurar áreas, integrantes y motivos | no | no | no | no | no | sí |

  Sin acceso al financiador: 403. Ticket o adjunto que el usuario no puede ver: 404 (no se revela que existe). Nunca se cruzan organizaciones.
- S27 (catálogo inicial, `apps/ticketera/catalogo.py`). `asegurar_catalogo(organizacion)` es idempotente y corre al primer uso de la ticketera en esa organización (no requiere deploy ni comando). Crea las áreas y motivos del documento «Ticketera PLEXO», sección 5:

  | Motivo | Tipos | Área destino |
  |---|---|---|
  | Reclamo de pago / retenciones | prestador | Tesorería |
  | Enviar facturas o documentación para cobrar | prestador | Liquidaciones |
  | Pedir una autorización | afiliado, prestador | Autorizaciones |
  | Paciente internado / novedades de internación | prestador | Auditoría médica |
  | Medicamentos de alto costo e insumos | prestador, afiliado | Auditoría médica |
  | Consulta de cobertura | afiliado | Atención al afiliado |
  | No figuro en el padrón / alta / datos personales | afiliado | Beneficiarios / Padrón |
  | Quiero ser prestador / afiliado | otro | Mesa de entradas |
  | No puedo entrar / me falta un acceso en PLEXO | personal_interno | Informática |
  | Problema con el sistema PLEXO | los cuatro | Soporte PLEXO |
  | Otros (`es_otros`) | los cuatro | Mesa de entradas (`es_mesa_entradas`) |

  Áreas resultantes: Mesa de entradas, Tesorería, Liquidaciones, Autorizaciones, Auditoría médica, Compras, Atención al afiliado, Beneficiarios / Padrón, Informática, Soporte PLEXO. Donde el documento nombra dos áreas se eligió una (el motivo tiene un solo destino); «A definir» va a Mesa de entradas. Reglas de catálogo: no se borra, se desactiva; «Otros» y el área mesa de entradas no se desactivan y «Otros» siempre apunta a ella; no se desactiva un área que sea destino de motivos activos o tenga tickets sin solucionar. Desactivar un motivo o un área no toca tickets existentes.
- S28 (adjuntos). Settings por variable de entorno: `TICKETERA_ADJUNTO_MAX_BYTES` (por defecto 10 MB), `TICKETERA_ADJUNTO_TIPOS` (por defecto `pdf,jpg,jpeg,png,webp`), `TICKETERA_ADJUNTOS_POR_ENVIO` (por defecto 5). Reutiliza la validación de extensión y firma de bytes de `apps/common.py` y el almacenamiento privado de `config/almacenamiento.py`. No reutiliza `ArchivoClinico` ni sus vistas. La descarga pasa siempre por Django con el permiso del ticket; los adjuntos de comentarios internos siguen la visibilidad del comentario.
- S29 (API, prefijo `/api/ticketera/`, viewsets registrados en `backend/config/api.py`). Listados, alta y contexto reciben `financiador=<id>`; las rutas de detalle resuelven la organización desde el objeto.
  - `GET contexto/?financiador=ID` → `{organizacion:{tipo,id,nombre}, permisos:{configurar, cargar_por_terceros, ve_todas_las_areas, areas:[{id,nombre,referente,puede_operar}]}, tipos_solicitante:[{id,codigo,nombre}], motivos:[{id,nombre,tipos:[id],area:{id,nombre},es_otros}], areas:[{id,nombre,es_mesa_entradas}], canales:[{valor,etiqueta}], estados:[{valor,etiqueta}], prioridades:[{valor,etiqueta}], adjuntos:{max_bytes,extensiones:[..],max_por_envio}}`. Solo motivos y áreas activos. Dispara `asegurar_catalogo`.
  - `GET tickets/?financiador=ID&vista=mios|bandeja&estado=&area=&motivo=&prioridad=&desde=AAAA-MM-DD&hasta=AAAA-MM-DD&search=&page=&page_size=` → paginado estándar. Ítem: `{id, codigo, estado, estado_etiqueta, prioridad, motivo:{id,nombre}, area:{id,nombre}, tipo_solicitante:{id,codigo,nombre}, solicitante_nombre, canal, creado, actualizado, cerrado}`. `search` busca por código (`T-00012` o `12`), solicitante y descripción. `vista=mios`: los que cargó el usuario. `vista=bandeja`: los de sus áreas (admin: todas). Orden: prioridad alta primero, luego más recientes.
  - `POST tickets/` (multipart o JSON): `financiador, tipo_solicitante, motivo, descripcion` + para terceros `solicitante_nombre, solicitante_identificacion, solicitante_contacto, canal` + `archivos` (0..n) → 201 con el detalle.
  - `GET tickets/{id}/` → ítem de lista + `descripcion, creado_por:{id,nombre}, solicitante_identificacion, solicitante_contacto, comentarios:[{id,autor:{id,nombre},lado:"area"|"solicitante",texto,interno,es_pedido_dato,creado,adjuntos:[adj]}], adjuntos:[adj], historial:[{id,tipo,actor:{id,nombre},creado,estado_anterior,estado_nuevo,area_anterior:{id,nombre}|null,area_nueva:{id,nombre}|null,detalle}], acciones:{tomar,comentar,comentar_interno,pedir_dato,solucionar,derivar,marcar_prioridad}}` con `adj = {id,nombre,tamano,content_type,creado}`. `acciones` son booleanos ya calculados para el usuario y el estado.
  - `POST tickets/{id}/tomar/`; `POST tickets/{id}/comentarios/` `{texto, interno?, archivos?}`; `POST tickets/{id}/pedir-dato/` `{texto, archivos?}`; `POST tickets/{id}/solucionar/` `{texto}`; `POST tickets/{id}/derivar/` `{area, motivo}`; `POST tickets/{id}/prioridad/` `{prioridad}`. Todas devuelven el detalle actualizado. Regla violada: 400 `{detail}`.
  - `GET adjuntos/{id}/descargar/` → el archivo.
  - Configuración (solo admin): `GET|POST areas/?financiador=ID`, `GET|PATCH areas/{id}/` con `{id, nombre, activa, es_mesa_entradas, integrantes:[{usuario,nombre,email,rol,referente}]}` (se escribe `integrantes:[{usuario,referente}]`, reemplaza el conjunto; solo usuarios con membresía activa en la organización). `GET|POST motivos/?financiador=ID`, `GET|PATCH motivos/{id}/` con `{id, nombre, area_destino, tipos:[id], activo, es_otros}`. Sin DELETE. El selector de integrantes usa el endpoint existente `/api/financiadores/{id}/usuarios/`.
- S30 (pantallas, portal `/financiadores`). Sección nueva «Mesa de entradas» (clave `tickets`) visible para todo miembro. Vistas: «Mis tickets» (lista + búsqueda por número), «Bandeja» (si integra un área o es admin; filtros por estado, fecha, área y prioridad), «Nuevo ticket» (quién solicita → motivo filtrado → descripción → adjuntos; si puede cargar por terceros: datos del solicitante y canal; al guardar muestra el número), detalle (estado, área, prioridad, hilo de comentarios con internos marcados, acciones según `acciones`, adjuntos, historial cronológico) y «Configuración» (solo admin: áreas con integrantes y referente, motivos con tipos y área destino, activar/desactivar). Reutiliza `components/ui`, `api/client.js`, `api/queries.js` y los patrones del portal; sin dependencias nuevas. Escritorio, móvil y teclado.
- S31 (controles del repo y entorno de pruebas).
  - Registrar la app en `INSTALLED_APPS` y los viewsets en `config/api.py`.
  - Clasificar cada FK a `Usuario` en `apps/simulacion/contexto.py` (`CAMPOS_AUTORIA` / `CAMPOS_OPERATIVOS`).
  - Justificar los viewsets en `apps/test_matriz_permisos_auditoria172.py` y los modelos del admin en `apps/admin_alcance.py`.
  - Migraciones generadas y aditivas (`makemigrations --check`, `auditoria/migraciones_rolling.py`).
  - OpenAPI sin avisos (`spectacular --fail-on-warn`); `check --deploy --fail-level WARNING`.
  - Tests nuevos del frontend agregados a la lista de `.github/workflows/calidad.yml`.
  - Docker no puede montar este worktree (falla el bind de `C:\Users\Juanito\Repos`). El backend se prueba con la imagen de la tarea: `bash "C:/Users/Juanito/AppData/Local/Temp/claude/eef8100378718942/26de519b-eee7-4ad2-920b-7aa3ef6f551d/scratchpad/backend-run.sh" test apps.ticketera --noinput` (reconstruye la imagen `plexo-ticketera-backend` y corre contra la base `plexo-ticketera-db-1`). Una sola corrida de backend a la vez. `makemigrations` dentro del contenedor no escribe en el repo: las migraciones se escriben a mano o se copian de la salida de `makemigrations --dry-run -v 3`.
  - Frontend: Node 24 nativo en el host (`npm ci` en `frontend/`).

## Tasks

- [ ] T1 — S2, S3, S4, S9, S23–S27, S31. Base backend: modelos, migraciones, `motor.py`, `permisos.py`, `catalogo.py`, admin, registros estructurales, tests de modelo, reglas, concurrencia del número y migración ida/vuelta. Ruta: delegada (planner Backend). Riesgo: ítems 2 y 4.
- [ ] T2 — S5–S13, S26, S28, S29, S31. API: serializers, viewsets, adjuntos, tests de API, matriz rol × acción y aislamiento entre organizaciones. Ruta: delegada (planner Backend, después de T1). Riesgo: ítem 2.
- [ ] T3 — S5–S12, S30. Pantallas del recorrido: sección, Mis tickets, Bandeja, Nuevo ticket, detalle con acciones, adjuntos e historial; tests unitarios y e2e. Ruta: delegada (planner Frontend, en paralelo con T1/T2 contra el contrato S29).
- [ ] T4 — S3, S17, S30. Pantalla de configuración: áreas con integrantes y referente, motivos con ruteo. Ruta: delegada (planner Frontend).
- [ ] T5 — S1, S22. Integración: suite completa del backend, controles de CI en local, build y tests del frontend, recorrido real en navegador (alta → área → pedir dato → derivar → solucionado), capturas, verificador independiente y una ronda de corrección. Ruta: coordinador + verificador.
- [ ] T6 — Documentación: ficha `docs/funcionalidades/ticketera/`, `MODELO-DE-DATOS`, `ROLES-Y-PERMISOS`, `INDICE-FUNCIONAL`, `MANUAL-DE-USO`, `DESPLIEGUE` (variables) y `CONTEXT.md`. Ruta: delegada (un escritor).
- [ ] T7 — S15, S16, S20. Entrega: push, PR contra `qa` con CI verde, issue futuro «portal del paciente», y ofrecer al usuario la variante para instituciones o un issue aparte.

## Log

- L1 (10/12/2026, pedido original). “Quiero que actues como coordinador de la planificacion y creacion del modulo de ticketera. Estas encargado de un grupo de issues que agrupados son el mudulo completo analizado por el analista funcional y QA, del 345 al 357 siendo la primera la epica. El problema es que pidieron entregar este modulo mañana, asi que tu objetivo es orquestar todo lo necesario para implementar el modulo de ticketera, vos empezas ahora y cuando termines debe estar listo. El MVP de ticketera debe ser completamente productivo, funcional, y definitivo (aunque mas adelante nos vayan a modificar el requerimiento), sin aceptar funciones sin completar ni placeholders. Primero vas a planificar, es obligatorio que leas y entiendas todos los issues en grupo para ver el bosque entero y uses la skill /grilling para sacarte cualquier duda, aunque siempre dame una opcion recomendada. Luego vas a orquestar los agentes que orquestaran el desarrollo de cada modulo. Todo agente hijo o nieto debe ser cerrado cuando termine su trabajo, ademas de terminar su chat con "OBJETIVO FINALIZADO" y comunicarle a su padre o al coordinador el resultado o lo que necesite comunicar. Los hijos y los nietos tambien deben usar /grilling . Utiliza /modo-tdah para comunicarte conmigo. Documenta todo lo necesario para coordinar y entender en un futuro. No hagas sobreingenieria, el MVP es bastante simple”.
- L2 (10/12). Hechos del repo que condicionan el diseño: el personal de la obra social es `Usuario` + `MembresiaFinanciador` (roles admin, operador, auditor) y todo permiso pasa por `financiadores/permisos.py` (`rol_financiador`, `requerir_financiador`); el afiliado solo tiene el portal del paciente (`portal.CuentaPaciente`, otra sesión) y el prestador no tiene acceso; `instituciones.Area` ya existe y es del hospital; no hay patrón previo de número correlativo; el patrón de máquina de estados es `apps/red/motor.py`; el historial inmutable de referencia es `EventoAutorizacion`; los adjuntos clínicos (`ArchivoClinico`) exigen `historia_clinica` y no se reutilizan.
- L3 (10/12). El documento «Ticketera PLEXO» v1 (PDF de 6 páginas, lo pasó el usuario; no está en el repo) aporta la tabla de la sección 5 volcada en S27, los cuatro estados y las reglas «cada área ve solo lo suyo», «si alguien elige mal, el área lo pasa» y «lo que llega en papel o por correo también entra».
- L4 (10/12). Decisión del coordinador, pendiente de visto bueno del usuario: se permite Solucionar también desde «Esperando un dato tuyo». Motivo: con las reglas aprobadas en S18, un ticket cuyo solicitante nunca responde no tendría salida. Es una transición más en `motor.py`; si el usuario la rechaza se quita sin tocar el modelo.
- L5 (10/12). Entorno: CodeGraph no pudo inicializar en este worktree de Windows (`resolve CodeGraph root: The system cannot find the path specified`); se usa lectura dirigida. RDD está apagado globalmente (`gentle-ai review mode status`); no se inician revisiones nativas. Recurso temporal de la tarea: proyecto compose `plexo-ticketera` (contenedor `plexo-ticketera-db-1`, imagen `plexo-ticketera-backend`), dueño: esta sesión; se baja con `docker compose -p plexo-ticketera down -v` al cerrar T5.
- L6 (10/12). Topología: coordinador (profundidad 0) → planner Backend y planner Frontend en paralelo (profundidad 1, superficies disjuntas `backend/` y `frontend/`) → escritores (profundidad 2). El coordinador es dueño de git: los agentes no hacen commit ni stage. Pronóstico de tamaño: varios miles de líneas; un commit por unidad (T1, T2, T3, T4, T6).
