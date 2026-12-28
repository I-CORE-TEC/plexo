# Reintegros al afiliado

El afiliado pagó una prestación y le pide a su obra social que le devuelva el dinero. El trámite termina cuando Tesorería lo recibe: **el sistema no registra ni ejecuta el pago**. No es el circuito de liquidaciones a prestadores.

Origen: #508. Pantallas de referencia: [mockup v1](mockups/ostel-reintegros-v1.html).

## Circuito

```mermaid
flowchart LR
  A[Afiliado] -->|presenta| M[Mesa de Entradas]
  M -->|pasar_auditoria| AD[Auditoría administrativa]
  AD -->|derivar| ME[Auditoría médica]
  AD -->|derivar| G[Gerencia]
  ME -->|dictaminar| AD
  G -->|devolver| AD
  AD -->|aprobar| AU[Para autorizar]
  AU -->|autorizar: genera el documento| L[Liquidación]
  L -->|cerrar_liquidacion| T[Tesorería]
```

Desde cualquier paso de la obra social, menos Tesorería:

- `pedir_documentacion` frena el trámite. La respuesta del afiliado vuelve **al paso que la pidió**, y sólo se aceptan los documentos pedidos.
- **Factura o CBU nuevos**: se borran los datos fiscales que salían del documento anterior y hay que cargarlos otra vez.
- **Factura o CBU nuevos después de auditar** (los pidió Autorización o Liquidación): el trámite vuelve a Auditoría administrativa, que corrige los datos fiscales. La autorización anterior deja de valer y hay que autorizar otra vez.
- Un documento nuevo sin controlar, o ilegible, frena pasar a auditoría, aprobar, autorizar y cerrar la liquidación.
- `rechazar` lo cierra. Queda en la bandeja con quién lo rechazó y por qué.

## Quién puede hacer qué

El administrador del financiador da las designaciones en **Usuarios**. Ser administrador o de plataforma no alcanza.

| Paso | Designación |
|---|---|
| Mesa de Entradas | `reintegros_mesa` |
| Auditoría administrativa, médica y Gerencia | las del circuito de autorizaciones, más «resuelve autorizaciones» |
| Autorización | `reintegros_autorizacion` |
| Liquidación | `reintegros_liquidacion` |

- El módulo se habilita en un financiador cuando alguien activo tiene **Mesa de reintegros**. Antes, el afiliado no puede presentar.
- Cualquier área designada ve la bandeja completa de su financiador. Sólo actúa el área que tiene el trámite. El rol `auditor` es de sólo lectura.
- La patología, la prestación evaluada y el fundamento los lee **sólo Auditoría médica**. El resto ve «favorable».
- Quien sólo tiene Liquidación descarga factura, CBU y lo que pidió; no la indicación médica.
- Cada ficha devuelta, también la respuesta de una acción, y cada descarga (adjuntos y autorización) quedan registradas en `AccesoClinico`. En simulación, el módulo no abre.

## Reglas provisorias

La obra social todavía no las definió. Están en `backend/apps/reintegros/reglas.py` o en el circuito, y se pueden cambiar.

| Tema | Qué hace hoy |
|---|---|
| D1 Adjuntos obligatorios | Factura, indicación médica y certificado de CBU |
| D2 Montos | Importe manual, mayor a cero y hasta el total de la factura. Sin topes |
| D3 Plazos | Ninguno |
| D4 Titular del CBU | Sin control automático |
| D5 Factura repetida | Avisa, no bloquea |
| D6 CAE | Manual, 14 dígitos. Sin QR ni ARCA |
| D7 Gerencia y autorización | Derivación manual; autoriza la designación propia |
| D8 Términos | Texto **provisorio**, con versión guardada en cada solicitud |
| D9 Estados | Los nombres del mockup |
| D10 Datos fiscales | Auditoría administrativa, junto con el CBU |
| D11 Después del rechazo | El trámite queda cerrado; se puede presentar otro |
| D12 Aviso | Correo con número y enlace, sin motivo ni datos de salud, más el portal |
| D13 Afiliación | Sólo la propia y vigente; sin familiares |
| D14 Documento ilegible | No avanza: el área rechaza o pide otro, y el nuevo reemplaza al ilegible |
| D15 Pago | No se informa |

## API

Fechas `AAAA-MM-DD`; importes como texto con dos decimales. Un 400 trae `{campo: [mensajes]}`.

### Portal: `/api/mi/reintegros/`

| Pedido | Uso |
|---|---|
| `GET opciones/` | `afiliaciones[{id, financiador, nombre, numero}]`, `documentos[{clave, nombre, ayuda, obligatorio}]`, `max_otros`, `limite_mb`, `formatos[]`, `terminos{version, texto, provisorio}` |
| `GET` | Lista de `{id, numero, estado, estado_etiqueta, creado, prestador, importe}` |
| `POST` (multipart) | `afiliacion, motivo, prestador, fecha_factura, numero_factura, importe, acepta_terminos, terminos_version, clave_envio`; archivos `factura, indicacion, cbu` y `otro_1…otro_5` con `nombre_otro_N`. 201 nuevo, 200 si se reintenta el mismo envío, 409 si la clave ya se usó con otros datos |
| `GET <id>/` | Ficha: lo de la lista más `financiador, afiliado, numero_afiliado, motivo, fecha_factura, numero_factura, importe_reconocido, cbu_terminacion, pedido{motivo, area, creado, documentos[{clave, nombre, ayuda}]}, rechazo{motivo, creado}, adjuntos[{id, documento, nombre}]` |
| `POST <id>/` (multipart) | Responde un pedido: `clave`, `comentario` opcional y un archivo por documento pedido; «otro» va como `otro_1` + `nombre_otro_1` |
| `GET adjuntos/<id>/` | Archivo |

`estado` es uno de `mesa`, `documentacion`, `auditoria`, `autorizado` o `rechazado`.

### Financiador: `/api/reintegros/financiadores/<financiador>/solicitudes/`

| Pedido | Uso |
|---|---|
| `GET ?estado&desde&hasta&buscar&page` | `count, results[], contadores{estado: n}, total, areas[]`; 25 por página |
| `GET <id>/` | Ficha completa |
| `POST <id>/acciones/` | `accion, revision, clave` y los campos de la acción. Devuelve la ficha |
| `POST <id>/adjuntos/<adj>/control/` | `{legible: bool}`. Devuelve la ficha |
| `GET <id>/adjuntos/<adj>/` | Archivo |
| `GET <id>/autorizacion/` | PDF de la autorización vigente; 404 si no hay |

Estados: `mesa, documentacion, administrativa, medica, gerencia, autorizar, liquidacion, tesoreria, rechazado`.

| Acción | Campos |
|---|---|
| `pasar_auditoria`, `aprobar`, `autorizar` | — |
| `guardar_fiscal` | `cuit_emisor, punto_venta, numero_comprobante, cae, importe_fiscal, cbu` (todos) |
| `derivar` | `destino` (`medica` o `gerencia`), `motivo` |
| `dictaminar` | `patologia, prestacion, fundamento` |
| `devolver`, `rechazar` | `motivo` |
| `pedir_documentacion` | `documentos[]` (`factura, indicacion, cbu, otro`), `motivo` |
| `cerrar_liquidacion` | `importe_reconocido`, `observacion` opcional |

La ficha trae:

- `id, numero, estado, estado_etiqueta, creado, afiliado, numero_afiliado, documento, plan, prestador, fecha_factura, numero_factura, importe, motivo, terminos_version, terminos_aceptados_en`
- `revision`, `areas[]`, `acciones[]` (lo que esta persona puede hacer ahora) y `puede_controlar`
- `padron{vigente_hoy, vigente_en_factura}`, `fiscal{…, importe_fiscal}`, `posibles_duplicados[]`
- `adjuntos[{id, clave, documento, nombre, content_type, legible, reemplazado, controlado_por, controlado_en, puede_ver}]`; `legible` es `null` si nadie lo controló
- `evaluacion{resultado, creado, medico}` y, sólo para Auditoría médica, `patologia, prestacion, fundamento`
- `pedido`, `rechazo` e `historial[]`: `{id, accion, area, area_etiqueta, autor, estado_resultante, motivo, documentos, creado}`
- `autorizacion{numero, creado, datos}`, `importe_reconocido`, `observacion_liquidacion`, `avisos[{id, accion, estado, fecha}]`

`clave` es un UUID por intento: repetirlo no duplica la acción. Un 409 indica que otra persona cambió el trámite: hay que recargar. `GET /api/financiadores/` informa `areas_reintegros[]` para el menú.

## Datos de demostración

Con la demo OSTEL ya cargada (`seed_ostel_demo`) y `SEED_DEMO_OSTEL=True`:

```sh
python manage.py seed_reintegros_demo
```

Agrega un trámite ficticio por estado para `paciente@ostel.demo.test` y una cuenta por área: `reintegros-{mesa,administrativa,medica,gerencia,autorizacion,liquidacion}@ostel.demo.test`, con la misma clave que el resto de la demo. No envía correos, no repite lo ya cargado y se niega a correr en producción.

## Límites conocidos

- El correo sale después de guardar y no se reintenta. Si falla, el trámite muestra «Error de envío».
- Con «Volver a la bandeja» se pierden los datos fiscales sin guardar.
- El PDF recorta los renglones de más de 95 caracteres, por ejemplo un prestador muy largo.
- Gerencia no tenía pantalla en la propuesta: usa la misma ficha, con «devolver».
