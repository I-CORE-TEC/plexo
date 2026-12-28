# Parámetros de auditoría (#385, pantalla P6)

El administrador del financiador configura el circuito de autorizaciones sin cambiar código. Puede definir qué requiere autorización y qué área dictamina, además de los plazos y vigencias, los motivos, las zonas de prestadores y los contratos capitados. También puede importar el Nomenclador. Los valores iniciales son la propuesta ICORE (D2–D9, D12 de la épica #382) y se confirman con OSTEL. Si cambian, se cambia el parámetro.

## Recorrido rápido

1. Entrá a **Financiadores → Parámetros de auditoría**. El ítem sólo aparece en el menú para el administrador.
2. Usá las pestañas: **Plazos y vigencias**, **Motivos**, **Contratos capitados**, **Zonas de prestadores** y **Nomenclador**.
3. Para marcar qué dictamina cada prestación, entrá a **Reglas de cobertura → Nueva regla**. Ahí tildá «Requiere autorización previa» y después «Sin dictamen profesional» o un «Área de dictamen».

| Quién | Lee | Edita |
|---|---|---|
| Administrador del financiador | Sí | Sí |
| Operador o auditor del financiador | Sí, vía API (las bandejas usan motivos y plazos) | No (403) |
| Otro financiador o plataforma sin membresía | No | No |

## Qué guarda cada parámetro

| Parámetro | Inicial | Regla | Cómo se usa hoy |
|---|---|---|---|
| Vigencia de la indicación médica | 30 días desde la emisión | R8, D4 | Helper `vence_indicacion` para #386 |
| Vigencia de la autorización | 30 días desde la fecha de solicitud | R15, D5 | Al aprobar sin fechas se aplica el parámetro. La pantalla de aprobación lo precarga (`vigencia_sugerida`) |
| Plazo a posteriori | 1 día hábil | R20, D8 | Helper `limite_posteriori` para #390 |
| Plazo de respuesta por área | 2 días hábiles por área | D12 | Helper `plazo_area` para #383 |
| Motivos | Listas iniciales por tipo | D9 | Lista editable por tipo: observación, rechazo, derivación a Gerencia, anulación y elección de prestador |
| Zonas | Vacía | D6, D7 | Zonas propias del financiador, asignables a prestadores y contratos |

Los días hábiles van de lunes a viernes. Todavía no hay calendario de feriados.

**Vigencia de la autorización.** Al aprobar se copian las fechas a la solicitud. Si después se cambia el parámetro (por ejemplo, a 45 días), sólo cambian las aprobaciones nuevas; las emitidas conservan sus fechas. Si la solicitud viene de un ticket, se cuenta desde la fecha de solicitud del pedido (#387). Si la solicitud es manual, la vigencia no empieza antes de hoy. Si el auditor carga fechas a mano, se usan esas.

## Reglas de cobertura: dictamen

`ReglaCobertura` suma dos campos. Las reglas se siguen versionando con una regla nueva; ninguna se edita en su lugar.

| `requiere_autorizacion` | `sin_dictamen` | `area_dictamen` | Quién dictamina (`area_dictamen(regla)`) |
|---|---|---|---|
| No | No | vacío | Nadie (`None`) |
| Sí | Sí | vacío | Auditoría Administrativa (`"administrativa"`) |
| Sí | No | vacío | Auditoría Médica (valor por defecto) |
| Sí | No | `medica` / `odontologica` / `servicio_social` | Esa área |

La API rechaza cualquier otra combinación con 400.

## Contratos capitados y zonas

- El **prestador** tiene que ser una institución con convenio activo con el financiador.
- La **zona** de un prestador la asigna cada financiador, porque la institución es compartida. Se guarda en `ZonaPrestador`.
- Un **contrato** tiene prestador, zona, prestaciones del catálogo, vigencia (el `vigente_hasta` es inclusivo y puede quedar vacío) y la marca activo.
- `contratos_capitados_vigentes(financiador, comun, fecha, zona=None)` descarta los contratos **vencidos e inactivos** a la fecha indicada. #386 lo evalúa a la fecha de la solicitud.
- No se puede quitar de la lista una zona que usa algún prestador o contrato.

## Nomenclador

1. Subí un `.xlsx`. La primera fila lleva los encabezados **Código** y **Descripción**, que son obligatorios, y opcionalmente **Capítulo** y **Equivalente**. Se aceptan con o sin tilde y en minúsculas.
2. **Ver vista previa** clasifica cada fila sin escribir nada:

   | Resultado | Cuándo | Qué hace al importar |
   |---|---|---|
   | `nueva` | Código desconocido | Crea la `PrestacionComun` y la vincula a la importación |
   | `equivalencia` | El código no existe y `Equivalente` apunta a un código cargado | Registra una `EquivalenciaNomenclador` y no duplica la prestación |
   | `existente` | El código ya está en el catálogo o como equivalencia | Nada: **no duplica ni modifica** |
   | `error` | Falta código o descripción, el código está repetido en el archivo o el equivalente no existe | Bloquea la importación |

3. **Importar** pide nombre y versión, vuelve a validar bajo bloqueo y deja el registro en `ImportacionNomenclador`, con auditoría `importar_nomenclador`.

El catálogo es común a todos los financiadores, porque el Nomenclador es nacional. La importación sólo agrega códigos y nunca cambia los existentes. El límite es de 20 000 filas (`FINANCIADORES_NOMENCLADOR_MAX_FILAS`) y se aplican los mismos controles de seguridad que en las demás planillas.

## API para #386–#391

Todas las rutas cuelgan de `/api/financiadores/{id}/`.

| Método y ruta | Uso |
|---|---|
| `GET/PUT auditoria/parametros/` | Parámetros. El PUT es parcial y devuelve `puede_editar`, `areas`, `areas_dictamen` y `tipos_motivo` |
| `GET/PUT auditoria/prestadores/` | Prestadores con convenio activo y su zona (`{institucion, zona}`) |
| `GET/POST auditoria/contratos-capitados/`, `PATCH .../{cid}/` | Contratos, con el campo calculado `vigente` |
| `GET auditoria/nomenclador/` | Historial de importaciones y total del catálogo |
| `POST auditoria/nomenclador/previsualizar/`, `POST .../importar/` | Importación en dos pasos (multipart `archivo`, más `nombre` y `version` al importar) |
| `POST reglas/` | Acepta `sin_dictamen` y `area_dictamen` |
| Detalle de solicitud | `vigencia_sugerida: {desde, hasta, dias}` mientras está abierta, y `validaciones` (#386, ver [`validaciones-auditoria.md`](validaciones-auditoria.md)) |

Los helpers de Python viven en `backend/apps/financiadores/auditoria_parametros.py`. Su docstring lista la API pública. Los modelos están en `models_auditoria.py`, separados para no chocar con las ramas hermanas del M3. Las claves de área coinciden con la `etapa` de #383.

## Verificación

- Backend: `apps.financiadores.test_auditoria_parametros`, con 23 casos. Cubre los criterios de aceptación: la vista previa no duplica, la vigencia de 45 días sólo afecta a las nuevas y un contrato vencido no cuenta. También cubre permisos y validaciones.
- Frontend: `node --test src/pages/financiadores/parametrosAuditoria.test.mjs menuFinanciador.test.js`.

## Limitaciones

- Faltan los datos de OSTEL: el archivo del nomenclador, las prestaciones con autorización, los contratos, las zonas y los motivos. Mientras tanto se usan los valores iniciales.
- Los motivos todavía no se exigen en `resolver`/`anular`, que siguen con texto libre. Los usarán #383, #387 y #390.
- Los días hábiles no descuentan feriados.
- El selector de prestaciones del formulario de reglas, que existía antes de este cambio, carga todo el catálogo. Con el Nomenclador completo conviene pasarlo a búsqueda en el servidor, como ya hace el modal de contratos.

## Capturas

Recorrido local con datos ficticios, el 18/12/2026, en [`capturas/issue-385/`](capturas/issue-385/):

| Archivo | Muestra |
|---|---|
| `385-01-plazos-desktop.png` / `385-02-plazos-guardados-desktop.png` | Plazos iniciales y vigencia guardada en 45 días |
| `385-03-zonas-desktop.png` | Zonas creadas y asignadas a un prestador |
| `385-04-nomenclador-vista-previa-desktop.png` / `385-05-nomenclador-importado-desktop.png` | Vista previa e importación sin duplicados |
| `385-06-contrato-modal-desktop.png` / `385-07-contratos-desktop.png` | Alta de contrato capitado y listado «Vigente» |
| `385-08-motivos-desktop.png` | Listas de motivos |
| `385-09-aprobacion-vigencia-sugerida-desktop.png` | Aprobación precargada a 45 días desde la solicitud |
| `385-10-regla-dictamen-desktop.png` / `385-11-reglas-listado-desktop.png` | Dictamen en la regla y en el listado |
| `385-12` a `385-14` `-mobile.png` | Plazos, contratos y nomenclador a 390 px |
