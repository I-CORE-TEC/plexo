# Interoperabilidad FHIR

## Proposito

Exponer informacion sanitaria de PLEXO en formato FHIR R4 y permitir que un flujo consulte un padron FHIR externo para completar datos del paciente. El objetivo funcional es integrarse con ecosistemas estatales o interinstitucionales sin romper la trazabilidad interna del sistema.

## Actores

- Sistemas externos autorizados.
- Equipo de interoperabilidad.
- Gestion estatal.
- Configurador de flujos que conecta un padron.
- Auditor de accesos clinicos.

## Alcance implementado

- Fachada FHIR R4 de solo lectura fuera de `/api/`, bajo `/fhir/`.
- `GET /fhir/metadata` como CapabilityStatement.
- Recurso `Patient`: lectura por id y busqueda por identificador/apellido. Trae `telecom` con los contactos activos del paciente (ver [Canal con el paciente](../canal-paciente/README.md)); se omite si no tiene.
- Recurso `Encounter`: lectura por id y busqueda por paciente, estado y fecha.
- Recurso `Organization`: lectura y busqueda de instituciones.
- Recurso `Coverage`: cobertura vigente de un paciente hospitalario, buscada por `beneficiary=Patient/<id>`.
- Recurso `Practitioner`: profesionales activos con matricula cargada.
- Recursos de la historia clinica: `Condition`, `ServiceRequest`, `Observation`, `DiagnosticReport` e `ImagingStudy`.
- Contraste automatico de `Patient`, `Practitioner` y `Organization` con la guia argentina CORE-AR 0.5.0, y validacion de todos los recursos contra FHIR R4.
- Respuestas con `application/fhir+json`.
- Errores en formato FHIR `OperationOutcome`.
- Auditoria de accesos clinicos realizados por la fachada FHIR.
- Consulta a padron FHIR externo desde nodo de servicio/configuracion de flujo.

## Reglas de negocio

- La fachada FHIR es de solo lectura: no admite escritura directa de pacientes, episodios u observaciones.
- Los identificadores propios usan `urn:icore:id` y no siguen al nombre del producto (ver `docs/NOMBRE-DEL-SISTEMA.md`). `urn:icore-salud:id` (hasta el 13/10/2026) y `urn:cauce:id` están retirados: una consulta con ellos recibe un Bundle vacío y queda registrada en el log.
- La escritura sanitaria debe seguir pasando por el motor de Salud para conservar permisos, eventos y reglas.
- La fachada respeta los mismos permisos funcionales que la API interna.
- Las busquedas devuelven `Bundle`, aun cuando no haya resultados.
- Los resultados se limitan para evitar consultas masivas sin control.
- `Coverage` se busca por la referencia local del paciente, nunca por documento: no habilita descargar el padron de un financiador.
- `Coverage` exige `padron_admision` en la institucion de la ficha y que el circuito de cobertura este habilitado.
- El padron FHIR externo solo completa campos vacios del paciente; no pisa datos cargados por una persona.
- Si el padron externo no responde o responde mal, el flujo no debe caer de forma abrupta.

## Pantallas y rutas

- No tiene pantalla operativa propia.
- Se configura desde el editor de flujos cuando un nodo usa modo `Padron FHIR`.
- Base tecnica: `/fhir/`.

## Recursos y endpoints

- `/fhir/metadata`
- `/fhir/Patient`
- `/fhir/Patient/<id>`
- `/fhir/Encounter`
- `/fhir/Encounter/<id>`
- `/fhir/Organization`
- `/fhir/Organization/<id>`
- `/fhir/Coverage`
- `/fhir/Coverage/<id>`
- `/fhir/<recurso>` y `/fhir/<recurso>/<id>` para los seis recursos nuevos:

| Recurso | De donde sale | Capacidad | Parametros de busqueda |
|---|---|---|---|
| `Practitioner` | Usuarios activos con matricula | `config_institucional` | `identifier`, `family` |
| `Condition` | Condiciones de la historia clinica | `historia_clinica` | `patient` |
| `ServiceRequest` | Estudios pedidos en PLEXO | `historia_clinica` | `patient`, `status` |
| `Observation` | [Resultados de laboratorio](../laboratorio/README.md) | `historia_clinica` | `patient`, `code` |
| `DiagnosticReport` | Estudios con resultados cargados | `historia_clinica` | `patient` |
| `ImagingStudy` | [Imagenes asociadas](../imagenes-medicas/README.md) y confirmadas | `historia_clinica` | `patient` |

## Integraciones

- Registros clinicos: `Patient`, incluido `telecom` desde `ContactoCiudadano` (canal con el paciente).
- Casos: `Encounter`.
- Instituciones: `Organization`.
- Financiadores: `Coverage` a partir de las afiliaciones vigentes del paciente.
- Auditoria: registro de accesos clinicos por FHIR.
- Flujos: consulta a padron FHIR externo para completar datos del paciente.

## Que significa cada recurso clinico

| Recurso | Lectura correcta |
|---|---|
| `Condition` | Una por historia, con el texto tal como se escribio. No se parte en diagnosticos ni se codifica, y no informa si siguen activos. Los textos que solo dicen que no hay antecedentes no se emiten |
| `ServiceRequest` | `active` con `authoredOn` si esta pendiente; `completed` con `occurrenceDateTime` si se realizo. PLEXO guarda una sola fecha por estudio. No incluye los estudios creados por el informe de un laboratorio externo |
| `Observation` | `preliminary` sin confirmar, `final` confirmado, `corrected` si corrige a otro. Un resultado anulado o reemplazado responde `entered-in-error`: quien ya lo copio tiene que poder enterarse. La unidad va como texto, sin declarar UCUM |
| `DiagnosticReport` | `partial` mientras quede algo sin confirmar; despues `final` o `corrected`. No expone el archivo adjunto |
| `ImagingStudy` | Informa que las imagenes existen y su identificador. No trae la direccion del servidor: se abren desde la historia clinica |

## Comparacion con la guia argentina CORE-AR

Se comparo con [`ar.fhir.core` 0.5.0](https://guias.hl7.org.ar/), de HL7 Argentina: FHIR 4.0.1, publicada el 18/07/2021 en estado de borrador. La guia perfila `Patient`, `Practitioner` y `Organization` entre los recursos que PLEXO emite. **No tiene perfil** para `Encounter`, `Coverage`, `Condition`, `ServiceRequest`, `Observation`, `DiagnosticReport` ni `ImagingStudy`: esos se validan contra FHIR R4 base.

| Recurso y campo | Que pide CORE-AR | Estado | Detalle |
|---|---|---|---|
| `Patient.identifier` (DNI) | `use: official`, sistema `http://www.renaper.gob.ar/dni` | Cumple | Si el paciente no tiene documento, no se emite |
| `Patient.identifier` (propio) | `use: usual` | Cumple | Se agrego `use` al identificador `urn:icore:id:ciudadano` |
| `Patient.identifier` (codigo interno) | Solo admite los dos tipos anteriores | Desvio aceptado | `urn:icore:id:ciu` se conserva porque ya hay consultas que pueden usarlo |
| `Patient.name.family` | Extension con el primer apellido del padre | Falta dato | PLEXO guarda el apellido completo y no lo separa |
| `Patient.name.given`, `birthDate`, `telecom`, `address` | Formato R4 | Cumple | El domicilio va como texto |
| `Patient.gender` | Opcional | Falta dato | PLEXO no registra el sexo. No se emite `unknown`: afirmaria que se pregunto |
| `Practitioner.identifier` (DNI) | Obligatorio | Falta dato | PLEXO no guarda el documento del profesional |
| `Practitioner.identifier` (REFEPS) | Obligatorio | Falta dato | No hay integracion con REFEPS |
| `Practitioner.qualification` | Formato R4 | Cumple | Matricula y especialidad como texto |
| `Organization.identifier` (REFES) | Obligatorio y unico | Falta dato | PLEXO no guarda el codigo REFES. Emite su identificador y el CUIT, que la guia no contempla |
| `Organization.name`, `type`, `address` | Formato R4 | Cumple | El tipo va como texto |
| CUIT | La guia no define sistema | No aplica | Se mantiene `http://www.afip.gob.ar/cuit` |
| `Encounter`, `Coverage` | Sin perfil | No aplica | Cumplen R4 base |

Los desvios estan escritos uno por uno en `backend/apps/fhir/test_perfil_ar.py`. La prueba falla si aparece uno nuevo **y tambien si uno se resuelve**, para que esta tabla no quede vieja. El perfil que se usa esta copiado en `backend/apps/fhir/perfiles/` (licencia CC0) y no se descarga al probar.

Para cumplir por completo hay que decidir si PLEXO empieza a pedir: sexo, primer apellido del padre, codigo REFES, y documento y REFEPS del profesional.

## Puntos a validar

- Si la jurisdiccion exige CORE-AR u otro perfil, y quien carga los datos que faltan.
- Autenticacion requerida por clientes externos en produccion.
- Mapeo futuro de recetas como `MedicationRequest`.
- `/fhir/` no se publica por el puerto de la aplicacion: el nginx del frontend no lo proxea. Se consulta contra el backend directo.
