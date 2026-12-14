# Canal con el paciente: contacto y consentimiento de comunicaciones

## Proposito

Guardar por qué medios se puede contactar a cada paciente (celular, correo) y para qué aceptó que lo contacten (turnos, llamados, resultados). Es la base de datos del canal: no envía mensajes. Origen: issue #22 (epica #21).

## Actores

- Administrativo de mesa de entradas (capacidad `padron_admision`): carga contactos, los verifica en mostrador y toma el consentimiento.
- Auditor: consulta quién leyó los contactos.
- Sistemas externos autorizados: leen `Patient.telecom` por FHIR.

## Alcance implementado

- Modelos `ContactoCiudadano` y `ConsentimientoComunicaciones` en `apps/registros`, junto a `ConsentimientoDatos`.
- API `contactos-ciudadano` y `consentimientos-comunicaciones`; el resumen del consentimiento vigente viaja en `GET /api/ciudadanos/<id>/` (`consentimiento_comunicaciones`).
- Normalizacion de celulares a E.164 con la libreria `phonenumbers` (fijada en `backend/requirements.txt`). Pais por defecto por institucion: `Institucion.pais_telefono` (ISO, `AR`).
- `Patient.telecom` en la fachada FHIR.
- Datos de ejemplo en `seed_volumen`.
- Registro en el Admin de Django, solo consulta.

## Reglas de negocio

- **RN1** El celular se guarda en E.164; el correo en minusculas y validado. Un valor invalido se rechaza con un mensaje claro sobre `valor`.
- **RN2** Un contacto nace `verificado = false`, sin importar lo que mande el cliente.
- **RN3** Un ciudadano puede tener varios contactos; hay un solo `preferido` por tipo. Marcar uno desplaza al anterior (en una transaccion).
- **RN4** No hay unicidad del valor entre ciudadanos: cada uno tiene su propia verificacion. Cambio de numero: se agrega el nuevo (sin verificar) y se desactiva el viejo. Nada se borra; un contacto desactivado no se reactiva.
- **RN5** El alcance es cerrado (`turnos`, `llamados`, `resultados`). Sin alcance no hay consentimiento valido.
- **RN6** Los consentimientos no se editan: cada cambio es un registro nuevo y el vigente es el ultimo.
- **RN7** Revocar es inmediato y total: `otorgado = false` con `alcance = []`.
- **RN8** Un paciente sin documento (NN: documento vacio o marcador `NN`, `SINDOCUMENTO`, etc.) no puede tener contacto verificado ni consentimiento.
- **RN9** Toda lectura de contactos y consentimientos queda en el registro de accesos clinicos, igual que la ficha administrativa.

## Normalizacion de numeros

La libreria interpreta «11 5555-1234» con pais AR como `+541155551234` (linea fija de Buenos Aires) y `011 15 5555-1234` como `+5491155551234` (movil). No se reescribe el numero: se guarda lo que la libreria considera valido, sin exigir que sea «movil», porque el administrativo suele dictar el celular sin el 15. Consecuencia: un mismo celular escrito de dos formas puede guardarse como `+54 11…` y `+54 9 11…`.

## Pantallas y rutas

Secciones «Contactos» y «Consentimiento de comunicaciones» (con historial) en la ficha del paciente (`/pacientes/:id`). El consentimiento de comunicaciones se ofrece en el mismo paso que el de datos, con los tres alcances marcados y el paciente desmarca.

## Endpoints

- `GET/POST /api/contactos-ciudadano/?ciudadano=<id>`: sin PUT ni DELETE.
- `PATCH /api/contactos-ciudadano/<id>/`: solo `preferido` y `activo` (`activo` solo pasa de true a false).
- `POST /api/contactos-ciudadano/<id>/verificar/` con `{"via": "mostrador"}`: registra quien, cuando y via. Rechaza contactos inactivos y ciudadanos NN.
- `GET/POST /api/consentimientos-comunicaciones/?ciudadano=<id>`: solo alta y lectura. Rechaza NN (`{"ciudadano": [...]}`) y alcances fuera del conjunto cerrado o vacios al otorgar.

Errores: `400 {"valor": [...]}`, `{"alcance": [...]}`, `{"ciudadano": [...]}` o `{"detail": "..."}`.

## Integraciones

- FHIR: `Patient.telecom` con los contactos activos (celular → `phone`/`mobile`, correo → `email`, `rank 1` al preferido). Sin contactos activos se omite. No se emite el estado de verificacion.
- Auditoria: recursos `contactociudadano` y `consentimientocomunicaciones` en `AccesoClinico`.

## Limitaciones y decisiones fuera de alcance

- No se envian mensajes. La verificacion por codigo (E9) no existe: `via = codigo` esta reservado y `verificar` solo acepta `mostrador`.
- El email de la cuenta del portal (`CuentaPaciente`) no se toca: son datos separados.
- Los telefonos y correos del padron de financiadores no se importan.
- Un consentimiento no se vincula todavia a ningun envio: nada consulta aun el alcance antes de contactar.
- Los numeros del seed son ficticios (`+54115555xxxx`, correos `@example.org`).
