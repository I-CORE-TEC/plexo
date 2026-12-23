# SURGE · Relevamiento de la presentación a Superintendencia

## Canal respaldado por la documentación pública consultada

El instructivo de SURGE para obras sociales describe la presentación
desde el portal con credenciales de la entidad. En el caso crónico
describe el empadronamiento y su aprobación como condición para cargar
reintegros. La Resolución 665/2024, Anexo I, también remite al portal.

- [Instructivo de SURGE para obras sociales](https://www.argentina.gob.ar/sites/default/files/2023/08/surge_manual_del_usuario.pdf)
- [Resolución 665/2024, Anexo I](https://www.argentina.gob.ar/normativa/nacional/resoluci%C3%B3n-665-2024-399763/texto)
- [Canal oficial de consultas de SURGE](https://www.argentina.gob.ar/node/384133)

El issue #417 menciona TXT y SFTP como hipótesis. La documentación
consultada todavía deja pendiente la confirmación de un canal
automatizado para crear solicitudes y adjuntar comprobantes. El FTP
del Mecanismo Integración de discapacidad corresponde a otro circuito.
Hay que confirmar con la Superintendencia si el pago por integración
mencionado en el issue aplica al mismo trámite.

## Consulta para que OSTEL gestione el acceso

**Destinatario publicado por la Superintendencia:** surge@sssalud.gob.ar

**Asunto:** Canal habilitado para presentación de reintegros SURGE

> Buen día. Queremos confirmar qué canal oficial puede utilizar nuestra
> obra social para integrar su sistema de gestión con SURGE. ¿Existe
> un servicio web, importación de archivos o un canal de envío
> automatizado para crear solicitudes de reintegro, adjuntar
> comprobantes y consultar su estado?
>
> Si existe, solicitamos la documentación de formato, los tipos de
> trámite admitidos, el proceso de autorización de acceso y la forma
> de probarlo. También necesitamos conocer los requisitos de firma,
> los acuses de recepción, los códigos de rechazo y cómo se vincula
> cada envío con el expediente y pago en GDE. En particular, ¿el
> mecanismo de pago por integración aplica a estas presentaciones o
> se gestiona por separado?
>
> Si la presentación se hace por el portal, ¿hay alguna modalidad de
> carga masiva autorizada para obras sociales? Gracias.

OSTEL debe identificar la entidad y a la persona autorizada al enviar
la consulta. La solicitud de acceso queda pendiente del envío y de
la respuesta oficial.

## Implementación condicionada a la respuesta

Usar el legajo de Recuperos SURGE existente como fuente del expediente
y conservar sus comprobantes y eventos. Con la especificación oficial,
definir la exportación y las firmas por tipo de trámite, el identificador
para evitar presentaciones duplicadas y los comprobantes de envío,
rechazo, subsanación y pago. Confirmar con el organismo dónde informan
los resultados de padrón, ANMAT, AFIP y RENAPER y cómo se concilian con
la referencia GDE.

Para crónicos, confirmar el identificador de empadronamiento, su
vigencia y el evento oficial que habilita cada reintegro mensual.
Ese seguimiento alimentará los avisos de renovación. El automatismo
de envío y el seguimiento externo dependen del canal confirmado.

## Trabajo local para renovaciones

Auditoría puede asociar una solicitud crónica autorizada a un
empadronamiento aprobado registrado en Recuperos SURGE para el mismo
afiliado. El módulo calcula el vencimiento con la duración configurada
y permite avisar por correo sin repetir el mismo vencimiento. Al
desplegar, la tarea periódica `avisar_renovaciones_surge` se debe
incorporar al planificador del entorno. El aviso depende de que esté
activado en la configuración de SURGE.
