# Laboratorio: resultados y recepción automática

Los resultados de laboratorio se guardan como datos (análisis, valor, unidad y rango), no solo como un archivo adjunto. Entran de dos formas: los carga una persona o los envía el laboratorio por HL7 v2.

**Estado:** la carga manual funciona sin configurar nada. La recepción automática está apagada hasta que se habilite un laboratorio; todavía no se probó con uno real.

## Quién hace qué

| Acción | Quién |
|---|---|
| Ver resultados y evolución | Quien tiene `historia_clinica` en la institución |
| Cargar, corregir o anular | Además, un rol clínico |
| Confirmar | Un profesional que puede firmar y tiene matrícula |
| Resolver la bandeja «Resultados recibidos» | Un rol clínico de la institución |
| Habilitar laboratorios y aprobar equivalencias | Superusuario, desde el Admin |

## Cargar y leer un resultado

1. En `/pacientes/:id`, pestaña **Estudios**, elegir **Cargar resultado**.
2. Buscar el análisis por nombre o código LOINC. Sin código también se guarda, pero no tiene gráfico de evolución.
3. Copiar valor, unidad y rango **tal como están en el informe**. PLEXO no convierte unidades.
4. Un profesional lo confirma.

Reglas:

- Fuera de rango se marca con flecha y palabra («↑ Alto»), no solo con color. Sin rango no se marca nada.
- Un número como `126.500` se rechaza: puede ser 126,5 o 126500.
- Un resultado confirmado no se edita, anula ni borra: se corrige con otro que lo reemplaza y quedan los dos. Uno sin confirmar se puede anular, con motivo.
- Con un resultado confirmado, tampoco se cambian la fecha ni el tipo de su estudio.
- La evolución junta solo resultados con **el mismo código LOINC y la misma unidad**.
- El archivo adjunto del estudio sigue funcionando igual.
- El paciente todavía no ve estos resultados en su portal.

## Catálogo LOINC

PLEXO trae 32 códigos frecuentes de la versión 2.83, con su nombre oficial en inglés y palabras de búsqueda en español. Falta que un profesional valide esa lista.

```sh
# Carga o actualiza los códigos frecuentes. Se puede repetir.
python manage.py importar_loinc

# Catálogo completo, con el archivo descargado de loinc.org por la organización.
python manage.py importar_loinc --archivo Loinc.csv --catalogo-version 2.83 --nombres-es variante-es.csv
```

Un código que ya se usó nunca se borra: si LOINC lo da de baja, deja de ofrecerse.

> This material contains content from LOINC (http://loinc.org). LOINC is copyright © Regenstrief Institute, Inc. and the LOINC Committee and is available at no cost under the license at http://loinc.org/license. LOINC® is a registered United States trademark of Regenstrief Institute, Inc.

Antes de importar el catálogo completo, una persona tiene que leer y aceptar esa licencia. El sitio no permitió leerla de forma automática al preparar este trabajo.

## Recepción por HL7 v2

```mermaid
flowchart LR
  L[Laboratorio] -->|ORU^R01 por HTTPS| R[Recepción]
  R -->|guarda y responde ACK| L
  R --> C[(Mensaje)]
  C --> P[Proceso aparte]
  P -->|coincide todo| H[Resultado sin confirmar]
  P -->|hay una duda| B[Bandeja]
  B -->|una persona decide| H
```

### Enviar un mensaje

`POST /api/hl7v2/mensajes/` con `Authorization: Bearer <credencial>` y el mensaje como cuerpo. No usa sesión de usuario.

| Respuesta | Significa |
|---|---|
| 200 con `AA` | Quedó guardado. Todavía no se procesó |
| 400 con `AE` o `AR` | No se acepta; `ERR` dice por qué. El intento queda registrado |
| 401 | Credencial inválida o laboratorio inactivo |
| 413 | Supera `HL7_MENSAJE_MAX_BYTES` (2 MB por defecto) |

Reenviar el mismo mensaje responde `AA` y no lo duplica. El mismo identificador con otro contenido se rechaza.

### Qué pasa con cada mensaje

El proceso `procesar_integraciones` los toma en orden. Carga los resultados solo si el documento identifica a **un** paciente de esa institución y sus otros datos coinciden. Nunca crea pacientes. Los resultados entran **sin confirmar**.

Va a la bandeja cuando:

- no se encuentra el paciente, o su nombre o fecha de nacimiento no coinciden;
- el número de informe ya está cargado a otro paciente;
- llega un valor distinto sin estar marcado como corrección, o sobre un resultado que corrigió una persona;
- el laboratorio pide retirar un resultado: hay que anularlo o corregirlo en la historia;
- no hay ningún resultado que se pueda leer.

En **Resultados recibidos** (`/resultados-recibidos`) se compara el mensaje con la ficha y se elige: asignar a un paciente, volver a intentar o descartar. Todo queda registrado; asignar, descartar y aceptar un valor distinto exigen un motivo.

Una corrección del laboratorio (`OBX-11 = C`) crea un resultado nuevo que reemplaza al anterior; se conservan los dos. Un mensaje más viejo que el último recibido no cambia nada.

El código propio de un laboratorio se convierte a LOINC solo con una equivalencia aprobada en el Admin. Sin ella, el resultado se guarda sin código.

### Habilitar un laboratorio

1. En el Admin, crear el **prestador de laboratorio**. La credencial se muestra una sola vez.
2. Agregar la **habilitación** de cada institución, con el código que el laboratorio envía en `MSH-6`.
3. Cargar y aprobar las **equivalencias** de códigos.
4. Enviar mensajes de prueba en QA. En producción se rechazan los marcados como prueba (`MSH-11` distinto de `P`).

## Límites

- Solo `ORU^R01`. Los PDF incluidos en el mensaje no se incorporan; queda anotado en su historial.
- La entrada es HTTPS. Un laboratorio que solo hable MLLP necesita un puente o una VPN, que no están construidos.
- El resultado recibido crea su propio estudio: no se vincula con el pedido hecho en PLEXO.
- Los mensajes originales se conservan sin plazo. Tienen datos de salud: la retención está por definir y el cifrado en disco depende de la infraestructura.
- Los registros técnicos guardan identificadores y códigos de motivo, nunca datos del paciente.

## Decisiones pendientes

| Decisión | Valor adoptado mientras tanto |
|---|---|
| Lista de análisis frecuentes | 32 códigos propuestos, sin validar por un profesional |
| Laboratorio piloto | Ninguno; probado con mensajes sintéticos |
| Quién atiende la bandeja | Roles clínicos de la institución |
| Si un resultado automático necesita confirmación | Sí |
| Cuánto se guardan los mensajes | Sin borrado automático |

## Para desarrollo

Código en `backend/apps/laboratorio/`. La lectura del formato usa la librería [`hl7`](https://pypi.org/project/hl7/) (BSD). `fabrica.py` arma mensajes sintéticos para probar.

Por FHIR se leen como `Observation` y `DiagnosticReport`: ver [Interoperabilidad FHIR](../interoperabilidad-fhir/README.md).
