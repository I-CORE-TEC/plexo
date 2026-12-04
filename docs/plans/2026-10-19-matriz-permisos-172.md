# Matriz de permisos y alcance institucional (#172, AUD-039)

Fecha: 19/10/2026. Base: `b6c0266` más los cambios de este corte (AUD-042). Estado: **evidencia parcial**. La matriz no se cierra con este documento: lo que no tiene prueba figura como hueco y no se dio por cubierto.

## Cómo se armó

- **Fuente:** `backend/config/api.py` (67 viewsets del router) y las rutas extra de `backend/config/urls.py`. Las columnas salen de los atributos de cada viewset (`permission_classes`, `capacidad_requerida`, `capacidad_por_accion`, `protege_lectura`, `institucion_path`) y de `get_extra_actions()`. No se agregaron reglas de negocio: donde el código no declara una regla, se anota como hueco.
- **Guardia estructural:** `apps.test_matriz_permisos_auditoria172` recorre todos los viewsets y falla si alguno no declara control de permiso y alcance institucional, o si no figura en una lista de exenciones justificada dentro de la prueba. También falla si una exención queda vencida. Es estructural: no prueba que el control en código sea correcto.
- **Evidencia HTTP A/B:** un actor de la institución A con todas las capacidades institucionales (rol `admin`) contra objetos de B. Así, el rechazo se debe al alcance y no al rol.

## Leyenda

- **Permiso:** clases además de `IsAuthenticated`. «solo IsAuthenticated» indica que la autorización está en el código del viewset (ver `PERMISO_EN_CODIGO` en la prueba).
- **Capacidad:** la que exige `CapacidadPermission` para escribir; con «protege lectura = sí», también para leer. Con «no», cualquier miembro activo de la institución lee.
- **Alcance:** `institucion_path` aplicado por `InstitucionScopedMixin`. «—» indica alcance propio en `get_queryset`/`list` (`ALCANCE_EN_CODIGO`) o sin queryset institucional (`SIN_ALCANCE_EN_QUERYSET`).
- **Cobertura A/B:** prueba que demuestra que A no lista, abre ni modifica objetos de B. «solo FK» indica que la prueba solo rechaza referencias a B en altas o ediciones, no que A lea o edite objetos de B.

## API: viewsets del router

| Recurso `/api/…` | Permiso | Capacidad | Protege lectura | Alcance | Acciones extra | Cobertura A/B |
|---|---|---|---|---|---|---|
| `financiadores` | solo IsAuthenticated | — | no | — | aceptar_convenio, activar (AllowAny), actividad, aranceles, catalogo, catalogo_comun, cerrar_convenio, confirmar_importacion, consumos, convenios, corregir_consumo, corregir_identidad, editar_plan, factura_adjunto, factura_detalle, facturas, ficha_afiliado, ficha_afiliado_autorizaciones, ficha_historia_casos, ficha_historia_evoluciones, finalizar_afiliacion, importaciones, instituciones, padron, padron_cobranza, padron_cobranza_historial, padron_detalle, padron_exportar, padron_familia, padron_historial, padron_legajo, padron_salud, padron_salud_historial, planes, plantilla, plazo_autorizacion, reactivar_afiliacion, rechazar_convenio, rechazos, reglas, resumen, usuarios | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `autorizaciones-cobertura` | solo IsAuthenticated | — | no | — | anular, contexto, manual, opciones_manual, reenviar, resolver | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `coberturas` | solo IsAuthenticated | — | no | — | aceptar_convenio, afiliacion, afiliados, arancel, cerrar_convenio, completar, configurar, convenio, evaluar, liberar, opciones, rechazar_convenio, recuperables, recuperar, reservar, resolver, revisar_contexto, vincular_prestacion | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `seguimiento-cobros` | solo IsAuthenticated | — | no | — | — | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `usuarios` | CapacidadPermission | config_institucional, gobierno_plataforma | no | — | iniciar_recuperacion, legajo, me | accounts.tests.PadronPorInstitucionTests, LegajoPorInstitucionTests |
| `membresias` | CapacidadPermission | config_institucional, gobierno_plataforma | no | `institucion` | — | test_aislamiento_ab_auditoria172 (lista, detalle, PATCH, DELETE); test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P2 PATCH/PUT/POST con membresías cruzadas, P3 por rol) |
| `legajos` | CapacidadPermission | config_institucional | sí | — | — | accounts.tests.LegajoAjenoTests (lista, PATCH, alta) |
| `instituciones` | CapacidadPermission | gobierno_plataforma | no | `id` | metricas, puesta_en_marcha, reset_escuela, tablero, tablero_plataforma | **hueco**; test_matriz_roles_aud039_auditoria172 (P3 PATCH/PUT/POST por rol, P4 lista, detalle y acciones de B) |
| `areas` | CapacidadPermission | config_institucional | no | `institucion` | tablero | test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `subareas` | CapacidadPermission | config_institucional | no | `area__institucion` | — | test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `grupos` | CapacidadPermission | config_institucional | no | `area__institucion` | — | **hueco**; test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `boxes` | CapacidadPermission | config_institucional | no | `area__institucion` | liberar, ocupar | test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `camas` | CapacidadPermission | config_institucional · por acción: estado: internacion | no | `area__institucion` | estado, tablero | instituciones.test_camas (solo FK); test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `estadias-cama` | CapacidadPermission | internacion | no | `cama__area__institucion` | — | **hueco** |
| `formularios` | CapacidadPermission | diseno_flujos | no | `institucion` | duplicar, reordenar, usos | formularios.tests (solo FK); test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `campos` | CapacidadPermission | diseno_flujos | no | `formulario__institucion` | — | test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `flujos` | CapacidadPermission | diseno_flujos | no | `institucion` | duplicar, mapa | flujos.tests (solo FK); test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `versiones-flujo` | CapacidadPermission | diseno_flujos | no | `flujo__institucion` | archivar, ensayo, nueva_version, publicar, validar | test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `nodos` | CapacidadPermission | diseno_flujos | no | `version__flujo__institucion` | pantalla | casos.test_permisos.CreateHijoScopeTests (alta); flujos.tests (FK); test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `conexiones` | CapacidadPermission | diseno_flujos | no | `version__flujo__institucion` | — | test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `casos` | CapacidadPermission | casos_operar | no | `institucion` | asignar, ausente, avanzar, cama, cancelar, cobertura, cobertura_afiliacion, cobertura_confirmar, cobertura_evaluar, continuar_autorizacion, devolver, egreso_cama, estudio, eventos, iniciar, interconsulta, llamar, pase, priorizar, receta, rellamar, tomar | casos.tests_api.ScopeInstitucionTest (lista, detalle); test_aislamiento_ab_auditoria172 (priorizar, cancelar); test_matriz_adversarial_aud039_auditoria172 (M3 todas las acciones de detalle); test_matriz_roles_aud039_auditoria172 (P2 lista: **fuga**, expectedFailure) |
| `valores-campo` | CapacidadPermission | casos_operar | no | `caso__institucion` | — | test_aislamiento_ab_auditoria172 (lista, ?caso, detalle); test_matriz_roles_aud039_auditoria172 (P2 lista: **fuga**, expectedFailure) |
| `items-fila` | CapacidadPermission | filas | no | `caso__institucion` | mover | test_aislamiento_ab_auditoria172 (lista, detalle, PATCH, DELETE, mover) |
| `eventos-caso` | CapacidadPermission | casos_operar | no | `caso__institucion` | — | test_aislamiento_ab_auditoria172 (lista, detalle, PATCH, DELETE); test_matriz_roles_aud039_auditoria172 (P2 lista: **fuga**, expectedFailure) |
| `notificaciones` | solo IsAuthenticated | — | no | — | leer, resumen | **hueco** |
| `ciudadanos` | CapacidadPermission | padron_admision | sí | `institucion` | cobertura, configuracion_cobertura, exportar | test_aislamiento_ab_auditoria172 (lista, detalle, PATCH, DELETE); registros.tests_api (revelación); test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P2 lista) |
| `historias-clinicas` | CapacidadPermission | historia_clinica | sí | `ciudadano__institucion` | verificar | test_aislamiento_ab_auditoria172 (lista, detalle, PATCH, DELETE); test_matriz_adversarial_aud039_auditoria172 (M1 FK; M2 alta); test_matriz_roles_aud039_auditoria172 (P2 lista: **fuga**, expectedFailure) |
| `entradas-historia` | CapacidadPermission | historia_clinica | sí | `historia__ciudadano__institucion` | — | test_aislamiento_ab_auditoria172 (lista, detalle, PATCH, DELETE); test_matriz_adversarial_aud039_auditoria172 (M1 FK; M2 alta); test_matriz_roles_aud039_auditoria172 (P2 lista: **fuga**, expectedFailure) |
| `estudios` | CapacidadPermission | historia_clinica · por acción: create: solicitud_estudios, update: solicitud_estudios, partial_update: solicitud_estudios, confirmar_archivo: config_institucional | sí | `historia__ciudadano__institucion` | confirmar_archivo | test_aislamiento_ab_auditoria172 (lista, detalle, PATCH, DELETE, confirmar-archivo); test_matriz_adversarial_aud039_auditoria172 (M1 FK; M2 alta); test_matriz_roles_aud039_auditoria172 (P2 lista: **fuga**, expectedFailure) |
| `recetas` | CapacidadPermission | historia_clinica · por acción: create: prescripcion, suspender: prescripcion | sí | `historia__ciudadano__institucion` | suspender | test_aislamiento_ab_auditoria172 (lista, detalle, PATCH, DELETE, suspender); test_matriz_adversarial_aud039_auditoria172 (M2 alta); test_matriz_roles_aud039_auditoria172 (P2 lista: **fuga**, expectedFailure) |
| `agendas` | CapacidadPermission | config_institucional | no | `institucion` | dia, proximos_libres, semana | agenda.tests_api (solo FK); test_matriz_adversarial_aud039_auditoria172 (M1 FK; M4 lista, detalle, dia, semana, proximos-libres); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2, P3) |
| `disponibilidades` | CapacidadPermission | config_institucional | no | `agenda__institucion` | — | test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `bloqueos-agenda` | CapacidadPermission | turnos | no | `agenda__institucion` | — | test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2, P3) |
| `turnos` | CapacidadPermission | turnos | no | `agenda__institucion` | ausente, cancelar, confirmar, llegada, modalidad, registrar_pasado, reprogramar | agenda.tests_api (solo FK de paciente); test_matriz_adversarial_aud039_auditoria172 (M2 alta; M4 lista, detalle, acciones, registrar-pasado) |
| `insumos` | CapacidadPermission | config_institucional | no | `institucion` | — | test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `depositos` | CapacidadPermission | config_institucional | no | `institucion` | — | test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `lotes` | CapacidadPermission | farmacia_stock | no | `insumo__institucion` | — | test_matriz_adversarial_aud039_auditoria172 (M1 FK); test_matriz_roles_aud039_auditoria172 (P1 PUT/DELETE de B, P2 membresías cruzadas, P3 roles, P4 lista y detalle) |
| `stock` | CapacidadPermission | farmacia_stock | no | `deposito__institucion` | — | test_matriz_roles_aud039_auditoria172 (P4 lista, detalle, escritura rechazada) |
| `movimientos-stock` | CapacidadPermission | farmacia_stock | no | `insumo__institucion` | ajuste, baja, consumo, ingreso, transferencia, trazar_lote | farmacia.tests_api.StockDeOtroHospitalTests (acciones de escritura); test_matriz_roles_aud039_auditoria172 (P2/P3/P4 todas las acciones entre instituciones y por rol) |
| `pedidos-stock` | CapacidadPermission | farmacia_stock | no | `origen__institucion` | alertas, entregar, preparar, rechazar | farmacia.test_pedidos_auditoria172, farmacia.tests_api (rechazar, DELETE, alta, alertas); test_matriz_roles_aud039_auditoria172 (P4 lista) |
| `redes` | CapacidadPermission | gobierno_plataforma | no | — | camas, tablero | **hueco**; test_matriz_roles_aud039_auditoria172 (P3 POST por rol, P4 lista y PUT/PATCH/DELETE) |
| `traslados` | CapacidadPermission | traslados_red | no | — | aceptar, cancelar, destinos, en_camino, no_llego, rechazar, recibido, solicitar | red.tests_api.TrasladosAPITests (no-llego, solicitar) |
| `accesos-clinicos` | PuedeAuditar | — | no | — | de_paciente | auditoria.tests (lista); test_aislamiento_ab_auditoria172 (de-paciente) |
| `consentimientos` | CapacidadPermission | padron_admision | sí | `ciudadano__institucion` | evidencia | test_aislamiento_ab_auditoria172 (lista, detalle, evidencia, PATCH, DELETE); test_matriz_adversarial_aud039_auditoria172 (M2 alta); test_matriz_roles_aud039_auditoria172 (P2 lista: **fuga**, expectedFailure) |
| `obligaciones-financieras` | solo IsAuthenticated | — | no | — | aprobar_ajuste, movimientos, rechazar_ajuste, reducir | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `movimientos-dinero` | solo IsAuthenticated | — | no | — | aprobar, previsualizar_reintegro, rechazar, reintegrar | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `politicas-cobro` | PermisoCobros | — | no | — | — | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `pendientes-cobro` | PermisoCobros | — | no | — | recuperables, recuperar, resolver | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `reportes-dinero` | solo IsAuthenticated | — | no | — | comparativa | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `accesos-financieros` | PuedeAuditarFinanzas | — | no | `institucion` | — | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `reportes-finanzas` | solo IsAuthenticated | — | no | — | comparativa, evolucion | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `procesamiento-finanzas` | solo IsAuthenticated | — | no | — | — | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `hechos-costo` | PuedeVerCostosPaciente | — | no | `institucion` | corregir_snapshot | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `reportes-costos` | solo IsAuthenticated | — | no | — | — | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `concesiones-financieras` | CapacidadPermission | config_institucional | sí | `membresia__institucion` | editar_membresia, mias (solo IsAuthenticated), otorgar_multiples | finanzas.tests (lista, detalle, DELETE, alta/PATCH) |
| `prestaciones-costo` | PuedeConfigurarCatalogoCostos | — | no | `institucion` | atenciones_disponibles | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `componentes-costo` | PuedeConfigurarCatalogoCostos | — | no | `prestacion__institucion` | — | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `conceptos-gasto` | PuedeGestionarConceptosGasto | — | no | `institucion` | — | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `valores-componentes` | PuedeGestionarValoresComponentes | — | no | `componente__prestacion__institucion` | — | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `ajustes-costo` | PuedeCorregirCosto | — | no | `imputacion__hecho__institucion` | aprobar, rechazar | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `gastos` | PuedeVerGastos | — | no | `institucion` | aprobar, rechazar | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `ajustes-gasto` | PuedeCorregirGastos | — | no | `gasto__institucion` | aprobar, rechazar | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `expectativas-gasto` | CapacidadPermission | — | no | `institucion` | calendario, indicaciones, indicar | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `coberturas-actividad` | PuedeConfigurarRepartos | — | no | `institucion` | verificacion | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `reglas-reparto` | PuedeConfigurarRepartos | — | no | `institucion` | — | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `repartos-gasto` | PuedeVerRepartos | — | no | `gasto__institucion` | atribuciones | no relevado en este corte (dominio financiero; ver `PERMISOS_FINANCIEROS` en `casos.test_permisos_barrida`) |
| `simulaciones` | SoloSuperusuario | — | no | — | catalogo, finalizar | simulacion.tests (solo superusuario; A/B no aplica) |

## Rutas fuera del router (`config/urls.py`)

| Ruta | Control | Alcance | Cobertura |
|---|---|---|---|
| `/admin/` | Staff con permisos de modelo de Django | AUD-042: instituciones con `config_institucional` activo; el superusuario no se limita | `apps.test_admin_alcance_auditoria172` |
| `/api/health/` | Pública | Sin datos (estado de la base) | — |
| `/api/estado/` | `IsAuthenticated` | Global: estado de procesos, sin datos clínicos | **hueco de regla:** cualquier usuario autenticado lo ve |
| `/api/esquema/`, `/api/docs/` | `PuedeVerElEsquema` (abierto con DEBUG; con sesión en producción) | Global, sin datos | No relevado en este corte |
| `/api/auth/token/`, `refresh/`, `recuperacion/`, `restablecer/`, `confirmar-email/` | Públicas por diseño (credenciales o token) | — | `accounts.test_identidad_administrativa_auditoria172`, `accounts.test_credenciales_auditoria172` (en SQLite fallan por la outbox; ver validación) |
| `/api/auth/logout/`, `cambiar-password/`, `cambio-email/` | JWT propio | Cuenta propia | Mismas pruebas |
| `/api/archivos/` (subida) | `IsAuthenticated` + `historia_clinica` en la institución indicada | Institución del cuerpo | `apps.test_aislamiento_ab_auditoria172` (subir a B: 403) |
| `/api/archivos/descargar/<ruta>` | `historia_clinica` en la institución del archivo | Institución del archivo | `casos.tests_api.SubirArchivoTest`, `registros.test_descarga_archivo_auditoria172` |
| `/media/uploads/<ruta>` | Siempre 404 | — | Existente |
| `/api/mis-tareas/` | `IsAuthenticated` | Grupos del usuario; `?institucion=` | **hueco:** sin prueba A/B |
| `/api/puestos/<nodo>/` | `casos_operar` en la institución del flujo, más grupos | Institución del flujo | `apps.test_aislamiento_ab_auditoria172` (paso de B: 403) |
| `/api/pantalla/<token>/` | Pública por token impredecible | El nodo del token | **hueco:** sin prueba de alcance del token |
| `/api/mi/…` (portal del paciente) | Identidad de paciente, separada de `Usuario` | Cuenta del paciente | No relevado en este corte |
| `/fhir/` | Capacidad efectiva por institución | Institución | `fhir.tests`, `fhir.test_capacidades_institucionales_auditoria172` |

## Django Admin (AUD-042)

| Admin | Alcance | Notas |
|---|---|---|
| Instituciones, áreas, subáreas, grupos, boxes | Instituciones administradas | El staff no crea instituciones |
| Usuarios, membresías, legajos | Personas o membresías de esas instituciones; sin cuentas de referencia | Una cuenta que también pertenece a otra institución, o es estatal, queda en solo lectura; los roles estatales solo los asigna quien tiene gobierno de plataforma |
| Casos, eventos, filas, valores (inline) | `caso__institucion` | |
| Flujos, versiones, nodos | `…flujo__institucion` | Siguen en solo lectura |
| Formularios, campos | `…institucion` | La congelación no cambia |
| Ciudadanos, historias, estudios, recetas, archivos | `…ciudadano__institucion` / `institucion` | Firmas, autoría y readonly de archivos sin cambios |
| Fallos de auditoría | `institucion`; los fallos sin institución solo los ve el superusuario | La acción «Marcar como revisado» solo alcanza lo visible |
| Simulación (cuentas, sesiones, operaciones) | `institucion`; sin institución, solo el superusuario | Solo lectura |
| `auth.group` | **Sin alcance** | Los grupos de Django son globales |
| Portal (`CuentaPaciente`, `EventoPortal`) | Solo superusuario (operador excepcional) | Sin institución propia; lectura con motivo y registro (03/12/2026) |

Lo cubren `apps.test_admin_alcance_auditoria172` (lista, cambio, borrado, historial, acciones bulk, choices de FK y M2M, filtros laterales, POST forjado, cuenta compartida, cuentas de referencia, staff sin `config_institucional` y superusuario), más la guardia que exige el mixin en cada `ModelAdmin` e inline registrado.

## Nivel de campo

- **AUD-008, valores de formularios de caso:** `ValorCampo` no tiene clasificación por campo. `Campo.origen` está declarado y documentado como sin uso. `CasoDetalleSerializer.valores`, `/api/valores-campo/` y la exportación CSV entregan los valores a cualquier miembro activo de la institución del caso (`protege_lectura = False`), incluidos roles que, según `docs/roles`, no operan casos (configurador, reportes, auditor). No hay regla escrita sobre qué valor es clínico ni quién lo ve. **Hueco de regla:** se deja sin implementar. Las opciones están en el reporte de este corte.
- Los eventos de caso ya no copian el valor de integraciones (corte AUD-007/008 anterior). El resto de los eventos no se clasificó.

## Huecos explícitos

1. **Sin prueba A/B** (marcados como «hueco» en la tabla): instituciones, áreas, subáreas, grupos, boxes, camas (solo FK), estadías de cama, campos, versiones de flujo, conexiones, disponibilidades, bloqueos, insumos, depósitos, lotes, stock y redes. Todos declaran `institucion_path` o alcance propio. Falta la evidencia HTTP.
2. **Agenda:** turnos y agendas solo prueban FK. No hay prueba de lista, detalle ni acciones (`cancelar`, `reprogramar`) sobre objetos de B.
3. **Casos:** se probaron `priorizar` y `cancelar`; faltan `avanzar`, `devolver`, `ausente` y las demás acciones del motor sobre casos de B.
4. **Lectura abierta a miembros:** casos, valores, eventos y filas no exigen capacidad para leer. Según `docs/roles`, configurador y reportes «no ven casos». Si eso es una regla de datos y no solo de menú, falta implementarla. **Decisión pendiente** (ver AUD-008).
5. **Dominio financiero:** financiadores, coberturas, autorizaciones y los 22 recursos de finanzas declaran su barrera, y `test_permisos_barrida` comprueba el 403 sin concesión. La matriz A/B de este corte no los relevó.
6. **`/api/mis-tareas/`, `/api/pantalla/<token>/`, `/api/estado/` y el portal `/api/mi/`:** sin prueba A/B ni regla explícita de alcance.
7. **Admin sin alcance:** `auth.group`. El Admin del portal quedó solo para el superusuario (actualización 03/12/2026). La acción de recuperación del Admin no recibe la institución, así que un staff institucional siempre ve «no admite recuperación» (comportamiento previo, sin cambios).
8. **Membresías en el Admin:** las áreas de una membresía se acotan a las instituciones administradas, pero no se valida que pertenezcan a la misma institución de la membresía, como hace la API.

## Mantenimiento

Agregar un viewset sin capacidad ni alcance hace fallar `apps.test_matriz_permisos_auditoria172`. Agregar un `ModelAdmin` sin el mixin hace fallar `apps.test_admin_alcance_auditoria172`. Las exenciones se justifican en esas pruebas. Para regenerar la tabla: recorrer `config.api.router.registry` con los mismos atributos.

**Actualización 19/10 (decisión del dueño sobre AUD-008):** `CasoViewSet`, `ValorCampoViewSet` y `EventoCasoViewSet` pasan a `protege_lectura = True` con `casos_operar`: configurador, reportes, auditor y plataforma ya no leen casos, valores ni eventos; los roles operativos sí. Esto cierra el hueco 4 y la lectura de AUD-008. La clasificación por campo (administrativo/clínico) queda como evolución posible, no implementada.

## Actualización 30/11/2026 (AUD-039, matriz adversarial)

Nuevo módulo: `backend/apps/test_matriz_adversarial_aud039_auditoria172.py`. Mismo actor que el A/B anterior: `admin` solo en A, dueña de los objetos ajenos: B. Cada matriz usa `subTest`, una celda por caso. Datos sintéticos.

### Qué cubre

- **M1, re-apuntar FK por PATCH** (objeto de A, valor de B): `ciudadanos.institucion`, `historias-clinicas.ciudadano`, `entradas-historia.historia` y `.caso`, `estudios.historia`, `membresias.institucion` y `.areas`, `areas.institucion`, `subareas.area`, `boxes.area`, `camas.area`, `formularios.institucion`, `campos.formulario`, `flujos.institucion`, `versiones-flujo.flujo`, `nodos.version`, `.formulario` y `.grupos`, `conexiones.origen` y `.destino`, `agendas.institucion`, `disponibilidades.agenda`, `bloqueos-agenda.agenda`, `insumos.institucion`, `depositos.institucion`, `lotes.insumo`. La condición dura es que la fila (y los M2M) de A no cambie.
- **M2, alta en A con padre de B:** entradas, estudios, recetas, consentimientos, historias clínicas y turnos. Se espera 400/403/404 y que no se cree ninguna fila.
- **M3, acciones de detalle de `casos` sobre un caso de B:** avanzar, devolver, ausente, tomar, asignar, llamar, rellamar, pase, interconsulta, cama (GET y POST), egreso-cama, estudio, receta, cobertura, cobertura-afiliacion, cobertura-confirmar, cobertura-evaluar, continuar-autorizacion, iniciar y eventos. Todas dan 404; el caso y sus eventos quedan iguales.
- **M4, turnos y agendas de B:** turnos fuera de la lista, detalle 404, acciones (ausente, cancelar, confirmar, llegada, modalidad, reprogramar) 404 y `registrar-pasado` con agenda de B rechazado. Agendas fuera de la lista, detalle 404 y `dia`, `semana`, `proximos-libres` 404.

### Resultado

- **Fuga encontrada:** ninguna. En ninguna celda cambió una fila ni se creó un objeto.
- **Campos ignorados, no rechazados:** en 15 celdas de M1 el PATCH responde 200 y la fila no cambia, porque el serializer trata el campo como solo lectura en edición: `membresias.institucion`, `areas.institucion`, `subareas.area`, `boxes.area`, `camas.area`, `formularios.institucion`, `campos.formulario`, `flujos.institucion`, `versiones-flujo.flujo`, `nodos.version`, `disponibilidades.agenda`, `bloqueos-agenda.agenda`, `insumos.institucion`, `depositos.institucion`, `lotes.insumo`. La prueba acepta 200 en M1 solo si la fila queda igual. Cambiar el padre de un objeto no es una función de la API.
- **Límite de M1:** prueba el PATCH. El PUT se cubre en la actualización del 03/12/2026 (abajo).

### Sigue abierto

- ~~Lista, detalle, PATCH y DELETE A/B de `instituciones`, `redes`, `estadias-cama` y `stock`, y de subáreas, grupos, boxes, campos, versiones, conexiones, disponibilidades, bloqueos, insumos, depósitos y lotes (M1 prueba solo la FK).~~ Cubierto el 03/12/2026 (P1, P4), salvo `estadias-cama`.
- Acciones de detalle sobre objetos de B de `versiones-flujo` (publicar, archivar…), `boxes` (ocupar, liberar), `camas` (estado) y `formularios` (duplicar…).
- Dominio financiero dentro de esta matriz (financiadores, coberturas, autorizaciones y los 22 recursos de finanzas). El cruce entre financiadores tiene pruebas propias del dominio, fuera de la matriz: `financiadores.test_ficha_afiliado` (otro financiador: 404, sin auditar acceso), `test_ficha_historia`, `test_consulta_derechos`, `test_facturas`, `test_api` (lote de otro financiador) y `test_autorizaciones`.
- `/api/mis-tareas/`, `/api/pantalla/<token>/` y `/api/estado/`.
- Portal `/api/mi/` dentro de esta matriz. El cruce entre pacientes tiene pruebas propias: `portal.tests_red` (turno ajeno: 404 al confirmar y cancelar; estudio de otra persona: 404 sin descarga; archivo de otra institución no se sirve).
- FHIR `Patient`/`Encounter`: fuera de esta matriz; los cubre `fhir.test_capacidades_institucionales_auditoria172` (AUD-046).
- Admin: `auth.group` y portal.
- ~~Actor con membresías en A y en B a la vez.~~ Cubierto el 03/12/2026 (P2), con una fuga en las listas.
- Roles distintos dentro de la misma institución (esta matriz usa siempre `admin`).
- Acciones de lista de `casos` y `ciudadanos`, y altas (POST) de las demás FK de M1.

## Actualización 03/12/2026 (AUD-039, PUT, membresías cruzadas y roles)

Nuevo módulo: `backend/apps/test_matriz_roles_aud039_auditoria172.py` (32 pruebas, 8 `expectedFailure`). Mismos datos sintéticos (`_mundo`). Cada celda asserta el código de estado **y** que la fila quede igual (o que no se cree ni mueva nada).

### Qué cubre

- **P1, PUT y DELETE:** PUT y DELETE de objetos de B con un admin de A (config, diseño, stock, turnos): 404 y fila igual. PUT de un objeto de A con la FK apuntada a B: la fila no cambia (campos de solo lectura al editar, o 400; `ciudadanos`, `historias-clinicas`, `entradas-historia` y `estudios` no admiten PUT: 405). Control: el PUT legítimo sigue funcionando.
- **P2, actor con membresía en A y en B:** admin en A y médico en B no configura B (PUT, PATCH, DELETE y altas: 403), no se promueve a admin en B (PATCH y PUT de su membresía), no crea ni edita membresías de B, y no mueve el stock de B (ingreso, ajuste, baja, consumo y transferencia: 403, sin movimientos ni cambio de existencias). Al revés (reportes en A, admin en B): 403 en A y 200 en B. El detalle valida contra la institución del objeto.
- **P3, roles dentro de una institución:** reportes, auditor, configurador, jefe de área, administrativo, enfermería y médico contra PATCH, PUT y DELETE de recursos de configuración, diseño, stock y turnos. La tabla de roles por capacidad está escrita a mano en la prueba, no leída de `ROL_CAPACIDADES`. Ningún rol de institución, admin incluido, escribe `instituciones` ni `redes`. Solo el admin gestiona membresías y roles; el admin no asigna roles estatales (400); `is_superuser`, `is_staff` e `is_active` no se escriben desde la API; el stock solo lo mueven `farmacia_stock`.
- **P4, configuración y stock de B desde A:** lista y detalle (404) de 18 recursos, incluidos `instituciones`, `stock`, `lotes`, `depositos`, `insumos`; filtros `?institucion=B` sin efecto; acciones de detalle de boxes, camas, versiones, formularios, flujos e instituciones sobre B; acciones de stock con mezclas insumo/depósito de A y B; `trazar-lote` de un lote de B; `stock` de solo lectura; `redes` solo las propias y sin escritura.

### Fuga encontrada (hallazgo, sin corregir)

**Lista de recursos con lectura protegida, con permiso evaluado contra la unión de membresías.** `CapacidadPermission.has_permission` exige la capacidad en *alguna* membresía activa y `InstitucionScopedMixin` acota el queryset a *todas* las instituciones del usuario. Un actor que es **admin en B y `reportes` en A** (sin `casos_operar` ni `historia_clinica` en A) recibe en `GET /api/<recurso>/` los registros de **A**, donde su rol no tiene esa capacidad. El detalle (`GET /api/<recurso>/<id>/`) sí rechaza (403/404), porque valida contra la institución del objeto. Afecta a: `casos`, `historias-clinicas`, `entradas-historia`, `estudios`, `recetas`, `consentimientos`, `valores-campo` y `eventos-caso`. `ciudadanos` no la tiene. No se tocó el código de permisos: las 8 pruebas están como `expectedFailure` con el contraejemplo. Cuando se corrija el queryset (acotar la lista a las instituciones donde el rol tiene la capacidad), hay que quitar el `expectedFailure`.

### Sigue abierto

- Dominio financiero dentro de esta matriz (ver arriba) y `/api/mis-tareas/`, `/api/pantalla/<token>/`, `/api/estado/`, portal `/api/mi/`.
- Lista y detalle A/B de `estadias-cama` (sin prueba) y acciones de detalle sobre B de `traslados` con membresías cruzadas.
- Edición de un usuario compartido entre A y B por el admin de A (`/api/usuarios/<id>/`): sin prueba.

## Actualización 03/12/2026 (AUD-039, cobertura de las áreas restantes)

Nuevo módulo: `backend/apps/test_matriz_cobertura_aud039_auditoria172.py` (54 pruebas, una celda por `subTest`). Reusa `_mundo` e `_instantanea` y la base `_Base` del módulo de roles. Se suma una institución C y los actores `admin_c`, admin en B + reportes en A, admin en A + médico en B, admin en A + configurador en B, reportes solo en A, sin membresía y sin sesión. Cada celda asserta el código de estado y, si el pedido se rechaza, que la base quede igual. Datos sintéticos.

### Qué cubre

- **E, `estadias-cama`:** lista y detalle por actor (A, B, C, cruzados, reportes, sin membresía, sin sesión), detalle ajeno 404, filtros por cama/caso de B y escrituras (POST, PUT, PATCH, DELETE: 403/404/405 con la fila igual).
- **T, `traslados`:** lista y detalle con un par A -> B y otro B -> C; las seis acciones de detalle (aceptar, rechazar, cancelar, en-camino, recibido, no-llego) contra el lado equivocado, contra un par ajeno y con membresías cruzadas (la capacidad se evalúa en el lado de la acción); `solicitar` con casos ajenos o sin capacidad; `destinos` de una institución ajena; alta y edición genéricas (405). Controles positivos: cancelar desde el origen y rechazar desde el destino con reportes en el otro lado.
- **U, `/api/usuarios/<id>/`:** persona compartida entre A y B editada por el admin de A (nombre y apellido: 403; email, `is_staff`, `is_superuser`, `is_active` y password: 400; PUT y DELETE sin efecto), persona solo de B invisible (404 en todas las acciones), membresías de B de la persona compartida (PATCH, PUT, DELETE: 404; alta de admin en B rechazada), cambio de rol en A sin tocar la membresía de B, y legajo.
- **O, operativos:** `/api/mis-tareas/` (la capacidad `casos_operar` se evalúa en la institución pedida), `/api/puestos/<id>/` (403 fuera del paso) y `/api/pantalla/<token>/` (el token de A no muestra B con o sin sesión, claves fijas de la respuesta, tokens malos 404, llamados vencidos fuera, sin escrituras).
- **S, `/api/estado/`:** 401 sin sesión; con sesión responde cualquier rol, con solo nombres de procesos y tiempos (sin instituciones ni pacientes); solo lectura.
- **F, finanzas:** `gastos`, `obligaciones-financieras`, `conceptos-gasto` y `hechos-costo` (listas, detalle, PATCH, PUT, DELETE y acciones de la otra institución), alta de gasto y de concepto en la institución ajena, `prestaciones-costo` por concesión acotada a B, `financiadores` sin membresía de financiador, y `coberturas` y `autorizaciones-cobertura` pedidas para una institución sin alcance. Límite: no se arman reservas ni solicitudes de autorización; el dominio tiene pruebas propias (ver «Sigue abierto» de la actualización anterior).
- **P, portal `/api/mi/`:** una cuenta con su paciente en A contra el registro de un paciente de B y contra un homónimo de B con otra fecha de nacimiento: turnos, confirmar y cancelar (404, fila igual), resultados, descarga de archivo, llamado, perfil y cobertura; sin sesión o sin identidad validada; la sesión institucional no abre el portal y el token del portal no abre la API institucional.

### Hallazgos (sin corregir: ninguna fuga entre instituciones)

- **Padrón de usuarios: no es fuga, es la lectura abierta a miembros.** `GET /api/usuarios/` no declara `protege_lectura`: un médico solo de B ya lista al personal de B. Un actor cruzado (admin en A + médico en B, admin en B + reportes en A) ve la unión de lo que vería con cada membresía por separado, nunca más, y nada de una institución donde no está (`test_u2`). Decisión del dueño pendiente: si el padrón de personas debe leerse sólo con `config_institucional` en esa institución.
- **Decisión del dueño pendiente: lectura de `traslados` y `estadias-cama` sin capacidad.** Ninguno de los dos viewsets declara `protege_lectura`, así que cualquier miembro (incluido reportes) lee de todas sus instituciones. En traslados el detalle trae paciente, documento y resumen clínico; en estadías, caso, cama y motivo de egreso. Las pruebas documentan el comportamiento actual (`backend/apps/red/views.py` y `backend/apps/red/motor.py` `visibles_para`; `backend/apps/instituciones/views.py` `EstadiaCamaViewSet`). Si se protege la lectura, hay que invertir esas celdas.
- **Decisión del dueño pendiente: legajo profesional de una persona compartida.** El admin de A edita matrícula y especialidad de alguien que también es de B, mientras que nombre y apellido sí son del titular.
- **Decisión del dueño pendiente: `/api/estado/`** lo lee cualquier persona con sesión, incluso sin membresía.

## Actualización 04/12/2026 (tramo 4b, decisiones del dueño P1-P5)

Pruebas: `apps.test_matriz_cobertura_aud039_auditoria172` (u2, u10-u10d, s2, comentarios de e1, e2, t1, t2) y `apps.test_reportes_sin_paciente_tramo4b`.

- **P1, traslados y estadías:** «Ocultar datos del paciente a reportes, como en turnos». Se mantiene la lectura para cualquier miembro, pero donde el rol es solo `reportes` la fila sale sin identificar al paciente (`identifica_paciente: false`); la búsqueda por paciente no la devuelve. Lo mismo para la lista de camas y su CSV. Helper compartido: `apps.common.instituciones_sin_identificar` (lo usan turnos, traslados, camas y estadías).
- **P2, `/api/usuarios/`:** «Solo administradores ven la lista completa». Lista y detalle: quien no es superusuario ni gobierno de plataforma ve las personas de las instituciones donde tiene `config_institucional`, y siempre su propia ficha. Un médico, reportes o configurador solo se ve a sí mismo. Los selectores de personas del frontend (áreas, legajos, directorio, usuarios) son pantallas de administración y siguen andando.
- **P3, legajo compartido:** «Solo puede editarlo un superusuario o ambas instituciones». Alta, edición y baja del legajo (matrícula, especialidad) de una persona con membresía activa en una institución que quien edita no administra: 403. Pueden el superusuario, el gobierno de plataforma y quien administra todas las instituciones de la persona («ambas»). Una membresía global de la persona cuenta como otra institución.
- **P4, `/api/estado/`:** «Limitarlo a administradores y operación». Administradores: `config_institucional` en alguna institución. Operación: superusuario o gobierno de plataforma. El resto recibe 403. El tablero solo lo consulta si quien mira puede verlo. El monitor `vigilar_estado` lee `latidos.estado()` directo y no cambia.
- **P5, turnos para el auditor:** «Dejarlo». Sin cambios.
- **Observaciones menores:** `estadias-cama` no aplica `filter_fields` (los filtros `?cama=` y `?caso=` se ignoran); `traslados/no-llego` resuelve primero el lado de origen, así que un admin del destino con solo reportes en el origen recibe 403.

## Actualización 03/12/2026 (AUD-042, lecturas del Admin y operador excepcional)

Decisión del dueño: «Sí, registrarlas». Código: `backend/apps/admin_lecturas.py`. Pruebas: `apps.test_admin_lecturas_auditoria172`.

- **Motivo previo.** Listado, detalle, alta, historial y confirmaciones de borrado (también la de una acción masiva) de los modelos con datos de pacientes (ciudadanos, historias, estudios, recetas, archivos, casos, filas, eventos, entregas de integración y portal) piden un motivo de 10 a 500 caracteres. Vale `ADMIN_ACCESO_EXCEPCIONAL_MINUTOS` (30 por defecto) en la sesión del Admin.
- **Registro.** Cada lectura queda en `AccesoClinico` con `variante="admin"` y el motivo: detalle con paciente y objeto; listado con una fila por institución, la cantidad de la página y el filtro. El paciente lo ve como cualquier otro acceso.
- **Sin evidencia no hay datos.** Si el registro falla: 503, la página no se muestra y queda un `FalloAuditoria`.
- **Operador excepcional.** Es quien entra al Admin con motivo: un staff con `config_institucional` dentro de sus instituciones o el superusuario sin límite. El Admin del portal (sin institución) es solo del superusuario.
- **Escrituras.** Guardar o borrar mantiene las reglas de cada Admin y su `LogEntry`; un POST que vuelve a mostrar el formulario es una lectura y pide motivo.
- **Guardia.** Un Admin registrado para un modelo de paciente (o con FK a ciudadano, historia, caso o cuenta del portal) sin `LecturaAuditadaAdmin` hace fallar la prueba.
- **Sin listas de pacientes en formularios.** Toda FK hacia ciudadano, historia, entrada, estudio, receta, caso o cuenta del portal se edita como raw id; la lupa abre el listado auditado. La confirmación de una acción masiva registra una lectura por objeto.
- **Límites.** El motivo es declarativo: no lo valida una segunda persona. Una alta precargada por URL queda registrada sin paciente identificado.
