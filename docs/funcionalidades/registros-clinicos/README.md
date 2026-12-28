# Registros clinicos, padron e historia clinica

## Proposito

Mantener el registro longitudinal del ciudadano dentro de la institucion. La pantalla Pacientes reúne la **ficha administrativa** (identificacion, domicilio, cobertura, consentimiento) y, con permiso clinico, la **historia clinica** (antecedentes, evolucion, estudios, recetas).

## Actores

- Administrativo de admision, sobre el padron.
- Medico.
- Enfermeria.
- Auditor clinico.
- Paciente como titular de los datos.

## Alcance implementado

- Ciudadanos por institucion con documento normalizado.
- Padron de pacientes: listado, busqueda por nombre o documento, alta y ficha administrativa.
- Afiliaciones vigentes del ciudadano, separadas de la cobertura declarada como texto libre.
- Consentimiento de tratamiento de datos: otorgar y revocar desde la ficha.
- Historia clinica por ciudadano.
- Antecedentes, alergias y condiciones.
- Entradas de historia con firma, matricula y sello encadenado.
- Estudios, con [resultados de laboratorio](../laboratorio/README.md) estructurados e [imagenes medicas](../imagenes-medicas/README.md) asociadas.
- Recetas.
- Listado unico de pacientes y pestañas clinicas en su ficha.

## Reglas de negocio

- El ingreso de un caso asegura la existencia de historia clinica.
- El documento no vacio debe ser unico por institucion.
- Ver el padron no habilita leer la historia clinica: son dos capacidades distintas (`padron_admision` y `historia_clinica`). El rol administrativo tiene la primera y no la segunda.
- La firma de una entrada preserva autor, matricula y sello.
- La cadena de sellos aporta integridad y evidencia de no alteracion.
- La cadena no depende de la hora: cada firma se encadena con la cabeza real (la entrada sellada sin sucesora) y `verificar_historia` la recorre por sus eslabones. Un reloj del servidor que retrocede o dos firmas con la misma `firmada_at` no rompen la cadena ni la firma siguiente (#70, #172; tests en `backend/apps/registros/test_sellado_reloj_70.py`).
- Estudios y recetas pueden originarse desde el caso.
- La lectura clinica debe auditarse cuando aplica.
- La cobertura del paciente sale solo de la afiliacion verificada en el padron del financiador. El texto libre de obra social se elimino (#13, tramo 4b): el alta y la edicion del padron ya no lo piden ni lo guardan.

## Pantallas y rutas

- `/pacientes` — listado de pacientes: identificacion enmascarada, cobertura, domicilio y estado del consentimiento; alergias sólo con `historia_clinica`. El alta abre `/pacientes?nuevo=1`.
- `/pacientes/:id` — ficha con pestaña Datos (documento, codigo, nacimiento, domicilio, cobertura y consentimiento). Con `historia_clinica` agrega Evolucion, Estudios, Recetas, Cobertura y Quién la miró.
- `/padron` y `/historia`, con sus detalles, redirigen a las rutas de Pacientes para conservar enlaces anteriores.
- `/laboratorio` — resultados sin confirmar y mensajes de laboratorios externos que necesitan una decision (`historia_clinica`).
- Acciones clinicas dentro de `/casos/:id`.

## Entidades y endpoints

- `ciudadanos`, `historias-clinicas`, `entradas-historia`, `estudios`, `recetas`, `consentimientos`
- Acciones funcionales: verificacion de historia, firma de entrada, recetas y estudios desde caso.

## Integraciones

- Casos: origen de registros durante atencion.
- Auditoria: acceso a datos clinicos.
- Consentimiento: base legal de tratamiento de datos.
- Farmacia: trazabilidad de consumo por caso/paciente.
- Financiadores: afiliaciones vigentes y cobertura del paciente sobre la ficha administrativa.

## Referencias

- [Financiadores, cobertura y copagos](../financiadores-cobertura/README.md)
- `docs/ROLES-Y-PERMISOS.md`

## Puntos a validar

- Politica de intercambio interinstitucional de historia clinica.
- Datos que pide la guia argentina CORE-AR y PLEXO no registra (sexo, primer apellido del padre): ver [Interoperabilidad FHIR](../interoperabilidad-fhir/README.md).
