# Ticketera (mesa de entradas digital)

## Proposito

Que cada pedido o consulta que llega a una obra social o a un hospital tenga un numero de seguimiento, llegue solo al area que corresponde, y deje un historial que nadie puede editar. Cubre el recorrido completo: alta, ruteo por motivo, trabajo del area, pedido de un dato, derivacion y cierre.

El modulo es de la plataforma y sirve a dos tipos de organizacion con la misma base: el **financiador** (obra social, #345) y la **institucion** (hospital, #367). Las reglas, los estados, la matriz de permisos y las pantallas son las mismas; cambian el origen de los permisos, el catalogo inicial y la ruta de la seccion. Cada organizacion tiene sus propios tickets, areas, motivos y numeracion, y nunca se cruzan.

## Actores

No hay roles nuevos ni capacidades nuevas: se reutiliza la membresia de la organizacion y se suma la pertenencia a un area, que se asigna en la pantalla de configuracion. La membresia se traduce a un **nivel** de la ticketera (`admin`, `operador`, `auditor`) y la matriz de abajo se aplica sobre ese nivel.

| Organizacion | Membresia | Nivel en la ticketera |
|---|---|---|
| Financiador | `MembresiaFinanciador` activa | El mismo rol: `admin`, `operador` o `auditor` |
| Institucion | `Membresia` activa en esa institucion, rol `admin` | `admin` |
| Institucion | rol `auditor` o `reportes` | `auditor` (solo mira) |
| Institucion | rol `configurador`, `jefe_area`, `administrativo`, `enfermeria` o `medico` | `operador` |
| Cualquiera | Superusuario de plataforma | `admin` en cualquier organizacion activa |

En la institucion, quien tiene varias membresias recibe el nivel mas alto (admin > operador > auditor). Los roles globales sin institucion (`plataforma`, auditor estatal) no dan acceso. Una institucion inactiva o dada de baja no tiene ticketera (403); una «En configuracion» si. Esta traduccion es una decision inicial de #367, a validar con cada hospital: cambiarla es tocar `NIVEL_INSTITUCION` en `apps/ticketera/organizacion.py`.

En la tabla de actores, «miembro», «operador», «auditor» y «admin» se refieren a ese nivel.

| Actor | Quien es |
|---|---|
| Solicitante | No es un rol: es la persona que cargo el ticket (`creado_por`). Si el pedido es de un tercero, el solicitante en el sistema es quien lo cargo |
| Afiliado del portal | Cuenta del portal del paciente (`/mi`) con identidad validada y cobertura vigente en la obra social. Carga y sigue sus propios tickets (#358). No es un usuario del sistema ni tiene membresia |
| Miembro | Cualquier usuario con membresia activa en la organizacion |
| Integrante de area | Miembro asignado a un area. Con rol `operador` o `admin` trabaja los tickets del area; con rol `auditor` solo los mira |
| Referente | Integrante marcado como referente. Si ademas es operador, marca la prioridad en su area |
| Mesa de entradas | Integrantes del area «Mesa de entradas» (la que crea la carga inicial). Si son operadores, cargan tickets a nombre de terceros y reciben «Otros» |
| Administracion | Nivel `admin` de la organizacion. Ve y opera todas las areas y configura el catalogo |
| Soporte PLEXO | Superusuario de plataforma: se lo trata como `admin` en cualquier organizacion activa |

Prestadores y terceros **no entran al sistema**: llegan por papel, mail o telefono y los carga la mesa de entradas. Los afiliados pueden hacer lo mismo o cargar el ticket ellos desde el portal del paciente (ver «Portal del paciente»).

## Alcance implementado

- Alta propia («Para mi») y alta a nombre de otra persona, con canal de origen (papel, mail, telefono).
- Ruteo automatico motivo → area, con numero de seguimiento por organizacion (`T-00001`).
- «Mis tickets» con busqueda por numero, y bandeja por area con filtros (estado, area, prioridad, fechas, texto).
- Detalle con hilo de comentarios (con comentarios internos del area), adjuntos e historial cronologico.
- Acciones: tomar, comentar, pedir un dato, solucionar, derivar y marcar prioridad.
- Adjuntos al crear y al comentar, con limite de tamaño, tipos y cantidad configurables por variable de entorno.
- Configuracion de areas, integrantes, referentes y motivos sin deploy.
- Tickets del afiliado desde el portal del paciente: alta, «Mis consultas y reclamos», detalle y respuesta al pedido de un dato (#358).

## Fuera de alcance

| Tema | Situacion |
|---|---|
| Validacion del afiliado contra el padron | En el core no se valida: el nombre y la identificacion del solicitante son texto libre. Desde el portal se usa la cobertura vigente del documento validado (ver «Portal del paciente»); la definicion de #345 sigue pendiente |
| Notificaciones por mail | No hay avisos de ningun tipo. Quien espera una respuesta tiene que entrar a mirar su ticket |
| Acceso propio para prestadores y terceros | No existe; siguen entrando por la mesa de entradas |
| Tickets entre organizaciones | Un hospital no carga tickets a una obra social ni al reves: cada organizacion atiende los suyos |
| Reabrir un ticket | «Solucionado» es final: no se reabre ni admite comentarios |
| Consulta publica sin login | No existe |
| Ejecutar la operacion pedida (pago, autorizacion, alta) | Sigue en su modulo; la ticketera solo registra el pedido |
| Historia clinica y urgencias medicas | No se muestran ni se atienden aca |
| Documentos pesados de Liquidaciones | Pendiente de definicion |

## Reglas de negocio

### Alta

- **Alta propia**: cualquier miembro. El solicitante es el usuario (nombre de la cuenta, su correo como contacto) y el tipo es siempre «Personal interno». Se pide motivo y descripcion.
- **Alta a nombre de terceros**: solo operadores de la mesa de entradas y `admin`. Exige nombre del solicitante, tipo de solicitante y canal (`papel`, `mail`, `telefono`). Identificacion y contacto son opcionales.
- El motivo debe estar activo, ser de la organizacion y admitir el tipo de solicitante. La descripcion es obligatoria.
- El ticket nace **Recibido** en el area destino del motivo y genera el evento `alta`.

### Ruteo motivo → area

Cada motivo define a que tipos de solicitante se ofrece y a que area llega. «Otros» existe siempre, esta disponible para los cuatro tipos y llega a la mesa de entradas.

Catalogo inicial del **financiador** (se crea solo la primera vez que se usa la ticketera en una organizacion):

| Motivo | Tipos de solicitante | Area destino |
|---|---|---|
| Reclamo de pago / retenciones | prestador | Tesoreria |
| Enviar facturas o documentacion para cobrar | prestador | Liquidaciones |
| Pedir una autorizacion | afiliado, prestador | Autorizaciones |
| Paciente internado / novedades de internacion | prestador | Auditoria medica |
| Medicamentos de alto costo e insumos | prestador, afiliado | Auditoria medica |
| Consulta de cobertura | afiliado | Atencion al afiliado |
| No figuro en el padron / alta / datos personales | afiliado | Beneficiarios / Padron |
| Quiero ser prestador / afiliado | otro | Mesa de entradas |
| No puedo entrar / me falta un acceso en PLEXO | personal interno | Informatica |
| Problema con el sistema PLEXO | los cuatro | Soporte PLEXO |
| Otros | los cuatro | Mesa de entradas |

Areas creadas: Mesa de entradas (la marcada como tal), Tesoreria, Liquidaciones, Autorizaciones, Auditoria medica, Compras, Atencion al afiliado, Beneficiarios / Padron, Informatica y Soporte PLEXO. «Compras» no es destino de ningun motivo inicial. Donde el documento de origen nombra dos areas para un motivo se eligio una, porque un motivo tiene un solo destino.

Catalogo inicial de la **institucion** (#367). Es tentativo: el documento de origen describe una obra social, asi que se armo uno de hospital para que la seccion no arranque vacia. La administracion del hospital lo ajusta desde Configuracion, sin deploy.

| Motivo | Tipos de solicitante | Area destino |
|---|---|---|
| Pedido de mantenimiento o reparacion | personal interno | Mantenimiento |
| Pedido de insumos o compras | personal interno | Compras |
| Faltante de medicamentos en farmacia | personal interno | Farmacia |
| Facturacion a obras sociales | personal interno, prestador | Facturacion |
| Certificados y constancias | afiliado, otro | Administracion |
| Licencias y tramites del personal | personal interno | Recursos humanos |
| Problema con equipos o la red | personal interno | Informatica |
| No puedo entrar / me falta un acceso en PLEXO | personal interno | Informatica |
| Problema con el sistema PLEXO | los cuatro | Soporte PLEXO |
| Otros | los cuatro | Mesa de entradas |

Areas creadas en la institucion: Mesa de entradas, Administracion, Facturacion, Compras, Farmacia, Mantenimiento, Recursos humanos, Informatica y Soporte PLEXO.

Las areas de la ticketera **no se vinculan** con las areas del hospital (`instituciones.Area`). Esas ordenan el trabajo asistencial y el alcance clinico de cada membresia; si dieran acceso a la mesa de entradas, cualquier cambio en la estructura asistencial cambiaria quien ve los tickets. Las areas de la ticketera se configuran aparte y sus integrantes son personas, no areas clinicas.

Los tipos de solicitante son cuatro y globales: afiliado, prestador, otro y personal interno. Los crea la migracion `0002`; si alguno falta (por ejemplo, despues de recargar el entorno demo, que vacia todas las tablas), el sistema lo repone al entrar a la seccion, sin tocar los que ya existen.

La carga inicial corre **una sola vez por organizacion**: solo si la organizacion no tiene ninguna area. Despues, lo que la administracion renombre o desactive no se deshace.

### Numero de seguimiento

- Formato `T-00001`: cinco digitos con ceros; si hace falta crece (`T-100000`).
- Es **por organizacion**: cada financiador y cada institucion empieza en `T-00001`.
- Secuencial y unico. Se asigna con el contador de la organizacion bloqueado dentro de la transaccion del alta, asi que altas simultaneas no repiten numero.
- Un numero no se reutiliza: los tickets no se borran.
- Se busca por `T-00012` o `12` (con o sin ceros).

### Estados y transiciones

```mermaid
stateDiagram-v2
    [*] --> Recibido: alta
    Recibido --> EnAnalisis: tomar (area)
    EnAnalisis --> EsperandoDato: pedir un dato (area)
    EsperandoDato --> EnAnalisis: comenta quien cargo el ticket
    Recibido --> Solucionado: solucionar (area)
    EnAnalisis --> Solucionado: solucionar (area)
    EsperandoDato --> Solucionado: solucionar (area)
    Recibido --> Recibido: derivar (area nueva)
    EnAnalisis --> Recibido: derivar (area nueva)
    Solucionado --> [*]
```

| Transicion | Desde | Hacia | Quien | Condicion |
|---|---|---|---|---|
| Tomar | Recibido | En analisis | Operador integrante del area, o `admin` | — |
| Pedir un dato | En analisis | Esperando un dato tuyo | Operador integrante del area, o `admin` | Comentario obligatorio (visible para el solicitante) |
| Responder | Esperando un dato tuyo | En analisis | Quien cargo el ticket, al comentar | Automatica con su comentario |
| Solucionar | Recibido, En analisis o Esperando un dato tuyo | Solucionado | Operador integrante del area, o `admin` | Comentario de cierre obligatorio; fija la fecha de cierre |
| Derivar | Recibido o En analisis | Recibido, en el area nueva | Operador integrante del area, o `admin` | Area destino activa, de la organizacion y distinta de la actual; motivo de la derivacion obligatorio |

Cualquier otra transicion se rechaza con un mensaje claro (400). Solo `motor.py` cambia estado, area y prioridad; cada cambio de estado deja un evento `cambio_estado` y cada derivacion un evento `derivacion` con quien, cuando, desde que area, hacia cual y por que.

Se puede solucionar desde «Esperando un dato tuyo» para que un ticket no quede trabado si el solicitante nunca responde.

### Asignacion al area y toma (#380)

El ticket se asigna a un **area**, nunca a una persona. Hasta que alguien lo toma, no tiene responsable y aparece en la bandeja de todos los integrantes del area.

- **Tomar** registra quien lo tomo (`tomado_por`) y cuando (`tomado_en`), ademas del evento `cambio_estado`. El resto del area lo ve como «Tomado por X» y no puede volver a tomarlo.
- **Derivar** deja el ticket **sin tomar** en el area nueva y reinicia `en_area_desde` (la fecha de llegada al area). Quien lo tomo antes sigue en el historial.
- **Roles genericos** (`RolArea`): cada area nace con **Coordinacion** (coordinador), **NN1** y **NN2**, tanto en el catalogo inicial como en las areas nuevas. La migracion `0004_roles_genericos` se los agrega a las areas existentes que no tenian ningun rol. Son datos: se renombran, se agregan o se quitan en Configuracion, sin deploy, cuando la organizacion defina los suyos. Cada integrante puede tener un rol. Los roles **no dan permisos**: los permisos siguen saliendo de la membresia y del area.
- **Coordinador**: es un rol del area marcado como coordinador, con un maximo de uno por area. La alerta llega a quien tenga ese rol en ese momento. Los tickets y eventos guardan personas, no roles: cambiar los integrantes de un rol no altera el historial.
- **Delegaciones del interior**: se dan de alta como un area mas, desde Configuracion y sin deploy.

#### Alerta por ticket sin tomar

| Pieza | Detalle |
|---|---|
| Parametro | `dias_alerta_sin_tomar` por organizacion (`ConfiguracionTicketera`). Valor inicial: 5. Rango: 0 a 365. Se edita en Configuracion → Parametros (solo `admin`) |
| Cuando avisa | El ticket sigue en Recibido, sin tomar, y pasaron N dias desde `en_area_desde`. Con 0, avisa en la proxima revision |
| A quien | A los integrantes activos del area con el rol coordinador. Si nadie lo tiene, a los miembros activos con nivel `admin` de la organizacion |
| Como | Notificacion in-app (campana, `apps.casos.Notificacion`): «Ticket T-00012 sin tomar». El enlace abre el ticket: `/financiadores/tickets/<id>` o `/mesa-de-entradas/<id>?institucion=<id>` |
| Cuantas veces | Una sola vez por llegada al area (`alerta_sin_tomar_en`). Una derivacion nueva habilita otra alerta |
| Quien lo corre | El reloj `correr_tiempos`, que el worker ya corre cada 120 s: no hace falta sumar un proceso ni tocar la infraestructura. El comando `alertar_tickets_sin_tomar` sigue disponible para correrlo a mano. La revision usa dias corridos |

Prueba manual en QA:

1. Poner el parametro en 0.
2. Crear un ticket.
3. Esperar la proxima pasada de `correr_tiempos` (unos 2 minutos), o correr `python manage.py alertar_tickets_sin_tomar`.
4. Revisar la campana del coordinador.

### Comentarios

- Se comenta en cualquier estado salvo Solucionado.
- Comentan quien cargo el ticket y quienes operan su area.
- Si quien cargo el ticket deja un comentario no interno mientras el ticket espera un dato, el ticket vuelve a «En analisis». Un comentario interno nunca cambia el estado.
- **Comentario interno**: lo deja quien opera el area del ticket y no lo ve quien solo cargo el ticket. Quien opera el area puede dejarlo aunque haya cargado el ticket el mismo (por ejemplo, la mesa de entradas cargando a nombre de un tercero). Los adjuntos de un comentario interno siguen su visibilidad, igual que sus eventos del historial.
- «Pedir un dato» y «Solucionar» crean su comentario junto con el cambio de estado.
- Los comentarios no se editan ni se borran.

### Prioridad

`Normal` o `Alta`. La marca el referente del area del ticket (si es operador) o `admin`, y no se puede cambiar en un ticket solucionado. Cada cambio deja un evento. La bandeja muestra primero los de prioridad alta y despues los mas recientes.

### Visibilidad

- Quien cargo un ticket lo ve siempre, sin comentarios, adjuntos ni eventos internos.
- Los integrantes de un area ven la bandeja y el detalle de esa area (con lo interno). El `auditor` integrante mira sin actuar.
- `admin` y superusuario ven todas las areas de la organizacion.
- Un ticket que el usuario no puede ver responde **404**, igual que uno inexistente. Sin membresia en la organizacion, **403**.
- Al derivar, el area original deja de verlo y la nueva lo ve; el historial viaja con el ticket. Quien lo cargo sigue viendolo, incluido el motivo de la derivacion.
- Nunca se cruzan organizaciones.

### Matriz rol × accion

| Accion | Miembro cualquiera | Auditor integrante | Operador integrante | Referente (operador) | Mesa de entradas (operador) | Admin / superusuario |
|---|---|---|---|---|---|---|
| Crear ticket propio y ver «Mis tickets» | si | si | si | si | si | si |
| Ver el ticket que cargo (sin lo interno) y comentar en el | si | si | si | si | si | si |
| Ver bandeja y detalle de sus areas | no | si | si | si | si | todas |
| Tomar, pedir un dato, solucionar, derivar | no | no | sus areas | sus areas | sus areas | todas |
| Comentar como area y dejar comentario interno | no | no | sus areas | sus areas | sus areas | todas |
| Marcar prioridad | no | no | no | sus areas | no (salvo que sea referente) | todas |
| Cargar a nombre de terceros | no | no | no | no | si | si |
| Configurar areas, integrantes y motivos | no | no | no | no | no | si |

Cada comentario lleva la etiqueta «Solicitante» o «Area». Es «Solicitante» solo cuando lo escribe quien cargo un ticket propio (canal web). En los tickets cargados a nombre de un tercero todos los comentarios son de personal de la organizacion y figuran como «Area».

### Adjuntos

- Se adjuntan al crear el ticket, al comentar y al pedir un dato. «Solucionar» y «Derivar» no reciben archivos.
- Limites por defecto: **10 MB** por archivo, **5 archivos** por envio, tipos **PDF, JPG/JPEG, PNG y WEBP**.
- Se validan la extension y los primeros bytes del contenido (firma); un archivo vacio, fuera de tamaño, de otro tipo o cuya extension no coincide con su contenido se rechaza con un mensaje claro. Se validan todos antes de guardar el primero.
- Se guardan en almacenamiento privado, bajo `uploads/ticketera/<id del financiador>/` o `uploads/ticketera/institucion-<id>/`, con un nombre generado; el nombre original queda en la base.
- La descarga siempre pasa por la API (`GET /api/ticketera/adjuntos/{id}/descargar/`) con el permiso del ticket; sin acceso responde 404. Sin cache.
- Variables de entorno (ver [configuracion](#configuracion)).

### Catalogo (configuracion)

- Solo `admin`. Nada se borra: se desactiva, y desactivar no toca los tickets existentes.
- Una persona integra un area solo si tiene membresia activa en la organizacion y su cuenta esta activa. La lista de integrantes que se envia **reemplaza** la anterior.
- Hay a lo sumo una mesa de entradas y un motivo «Otros» por organizacion. La mesa de entradas es el area que crea la carga inicial: la configuracion no permite marcar otra ni quitar la marca, y sus integrantes se asignan como en cualquier area. «Otros» siempre apunta a la mesa de entradas y no se desactiva; la mesa de entradas tampoco.
- No se desactiva un area que sea destino de motivos activos o que tenga tickets sin solucionar.
- Un motivo solo se activa si su area destino esta activa, y solo se asigna a un area activa de la organizacion. Los nombres de area y de motivo son unicos por organizacion (sin distinguir mayusculas).
- Todo motivo tiene al menos un tipo de solicitante.
- Un area o motivo desactivado deja de ofrecerse en el alta; los integrantes de un area desactivada siguen viendo los tickets cerrados de esa area.

### Portal del paciente (#358)

El afiliado carga y sigue sus tickets desde `/mi` con la sesion del portal (`CuentaPaciente`), nunca con un usuario del sistema.

- **Quien**: cuenta con email verificado e identidad validada.
- **En que obra social**: solo donde hoy tiene una cobertura vigente por su documento validado. Es la misma regla de «Mi cobertura» (`portal.views_datos.afiliaciones_de`): afiliado vigente (`afiliados_vigentes`), plan activo o sin plan, y sin vinculo a un registro descartado por fecha de nacimiento. Si la cobertura termina, sigue viendo y respondiendo sus tickets, pero no carga nuevos.
- **Alta**: tipo de solicitante «afiliado», canal «Portal del paciente», solo motivos que admiten afiliado. El area sale del motivo y el numero del mismo contador que el core: llega a la bandeja igual que cualquier ticket. El solicitante queda con nombre y apellido validados, `DNI <documento>` y el email de la cuenta.
- **Que ve**: solo sus tickets; estado, area, motivo, descripcion, comentarios no internos y adjuntos no internos. No ve el historial ni nombres del personal: los comentarios del area firman con el nombre de la obra social.
- **Que hace**: responder (texto y adjuntos) mientras el ticket no este solucionado. Si el area habia pedido un dato, el ticket vuelve a «En analisis». Nunca deja comentarios internos.
- **Lado area**: el ticket se opera igual que los del core. El detalle muestra «Cargado por: el afiliado, desde el portal del paciente» y en comentarios e historial el afiliado figura como `<nombre> (afiliado)`, lado «Solicitante». El canal «portal» no se puede elegir al cargar desde el core.
- **Autoria en datos**: ticket, comentario, adjunto y evento guardan exactamente uno de los dos: el usuario del sistema o la cuenta del portal (`CheckConstraint`).

Ningun id ajeno se revela: un ticket o adjunto que no es del afiliado responde 404, igual que uno inexistente.

## Pantallas y rutas

Seccion **Mesa de entradas**, visible para todo miembro de la organizacion. En el portal del financiador usa el mismo menu y las mismas organizaciones que el resto del portal. En la institucion es un item del grupo OPERACION del menu lateral y trabaja sobre la institucion elegida en el selector; las rutas son `/mesa-de-entradas` y `/mesa-de-entradas/:id`, con las mismas vistas (`?vista=mios|bandeja|configuracion`). Un enlace de aviso trae `?institucion=<id>`: si la persona pertenece a esa institucion y no es la actual, la pantalla cambia a ella antes de abrir el ticket.

Las rutas de la tabla son las del financiador; en la institucion, `/financiadores/tickets` se lee `/mesa-de-entradas`.

| Ruta | Pantalla | Quien la ve |
|---|---|---|
| `/financiadores/tickets?vista=mios` | Mis tickets: lista y busqueda por numero | Todo miembro |
| `/financiadores/tickets?vista=bandeja` | Bandeja: una barra con busqueda (numero, solicitante o descripcion), estado y tomado; el boton «Filtros» (con contador) abre el panel plegable con area, prioridad y fechas. El panel arranca abierto si ya hay uno de esos filtros aplicado | Integrantes de un area y `admin` |
| `/financiadores/tickets` (boton «Nuevo ticket» del encabezado) | Abre un modal: «Para mi» o «A nombre de otra persona» → motivo (filtrado por tipo) → descripcion → adjuntos; al guardar muestra el numero | Todo miembro (la opcion de terceros, solo mesa de entradas y `admin`) |
| `/financiadores/tickets/:id` | Detalle: las acciones (Tomar, Pedir un dato, Derivar, Solucionar y Prioridad) van en la cabecera del ticket, junto al numero; despues los datos, el hilo, los adjuntos y el historial | Quien puede ver el ticket |
| `/financiadores/tickets?vista=configuracion` | Configuracion: areas con integrantes y referente, y motivos con tipos y area destino | `admin` |

Las acciones que muestra el detalle las calcula el servidor (`acciones`); el frontend no decide permisos.

Portal del paciente (identidad validada; se entra desde la fila «Mis consultas y reclamos» de `/mi/inicio`):

| Ruta | Pantalla |
|---|---|
| `/mi/tickets` | Mis consultas y reclamos: numero, motivo, obra social, estado y ultima actualizacion; resalta las que esperan una respuesta |
| `/mi/tickets/nuevo` | Obra social (solo si tiene mas de una) → motivo → descripcion → adjuntos; al enviar muestra el numero. Sin cobertura vigente explica por que no puede cargar |
| `/mi/tickets/:id` | Detalle: aviso destacado cuando la obra social pidio un dato, datos, conversacion, adjuntos y formulario de respuesta |

Capturas del portal del paciente (#358), tomadas con datos sinteticos en `capturas/issue-358/`:

| Archivo | Que muestra |
|---|---|
| `01-lista-vacia-escritorio.png` | «Mis consultas y reclamos» sin tickets |
| `02-nueva-consulta-escritorio.png`, `08-nueva-consulta-movil.png` | Alta: motivo, descripcion y adjunto |
| `03-consulta-enviada-escritorio.png` | Confirmacion con el numero del ticket |
| `04-lista-esperando-dato-escritorio.png`, `07-lista-movil.png` | Lista con el ticket que espera una respuesta |
| `05-detalle-pedido-dato-escritorio.png`, `09-detalle-movil.png` | Detalle con el aviso del dato pedido; sin notas internas ni nombres del personal |
| `06-detalle-respondido-escritorio.png` | Respuesta del afiliado con adjunto; el ticket vuelve a «En analisis» |
| `10-core-detalle-ticket-portal-escritorio.png` | El mismo ticket en el core: canal «Portal del paciente» y «Cargado por» |

Capturas de la variante para instituciones (#367), tomadas con datos sinteticos en `capturas/issue-367/`:

| Archivo | Que muestra |
|---|---|
| `02-configuracion-hospital-desktop.png` | Configuracion con el catalogo inicial del hospital |
| `03-editar-area-integrante-desktop.png` | Alta de una integrante en un area |
| `04-nuevo-ticket-medico-desktop.png` | Alta de ticket de un medico: solo motivos de personal interno |
| `05-ticket-creado-desktop.png` | Ticket T-00001 creado |
| `06-bandeja-enfermeria-desktop.png` | Bandeja de la integrante del area |
| `07-detalle-tomado-desktop.png` | Detalle del ticket tomado |
| `08-bandeja-mobile.png`, `09-detalle-mobile.png` | Bandeja y detalle en movil |
| `10-financiador-mismo-id-desktop.png` | Financiador con el mismo id que la institucion: bandeja vacia |

## Entidades y endpoints

Modelos (app `apps.ticketera`, detalle en [`MODELO-DE-DATOS.md`](../../MODELO-DE-DATOS.md#ticketera--9-modelos)): `TipoSolicitante`, `AreaTicketera`, `IntegranteArea`, `MotivoTicket`, `ContadorTicket`, `Ticket`, `ComentarioTicket`, `AdjuntoTicket`, `EventoTicket`.

Los nombres llevan `Ticketera`/`Ticket` para no chocar con `instituciones.Area`, que es el area del hospital y no tiene relacion con estas.

API bajo `/api/ticketera/`. Listados, alta, contexto y configuracion reciben `financiador=<id>` o `institucion=<id>`, exactamente uno: sin ninguno, 400 «Indicá el financiador o la institución.»; con los dos, 400 «Indicá una sola organización.»; con un valor que no es un numero, 400 «Indicá el financiador.» o «Indicá la institución.». Las rutas de detalle resuelven la organizacion desde el objeto. `contexto.organizacion.tipo` dice cual es (`financiador` o `institucion`).

| Endpoint | Metodo | Uso |
|---|---|---|
| `contexto/` | GET | Permisos del usuario, tipos, motivos y areas activos, canales, estados, prioridades y limites de adjuntos. Dispara la carga inicial del catalogo |
| `tickets/` | GET | Lista: `vista=mios\|bandeja`, `estado`, `area`, `motivo`, `prioridad`, `desde`, `hasta`, `search`, paginada |
| `tickets/` | POST | Alta (multipart o JSON) con `archivos` opcionales |
| `tickets/{id}/` | GET | Detalle con comentarios, adjuntos, historial y `acciones` |
| `tickets/{id}/tomar/` | POST | Recibido → En analisis |
| `tickets/{id}/comentarios/` | POST | `texto`, `interno`, `archivos` |
| `tickets/{id}/pedir-dato/` | POST | `texto`, `archivos` |
| `tickets/{id}/solucionar/` | POST | `texto` |
| `tickets/{id}/derivar/` | POST | `area`, `motivo` |
| `tickets/{id}/prioridad/` | POST | `prioridad` |
| `adjuntos/{id}/descargar/` | GET | El archivo |
| `areas/`, `areas/{id}/` | GET, POST, PATCH | Configuracion de areas e integrantes (solo `admin`). Incluye inactivas |
| `motivos/`, `motivos/{id}/` | GET, POST, PATCH | Configuracion de motivos (solo `admin`). Incluye inactivos |
| `usuarios/` | GET | Miembros activos de la organizacion con su nivel en `rol`, para elegir integrantes (solo `admin`) |
| `parametros/` | GET, POST | `dias_alerta_sin_tomar` de la organizacion (solo `admin`; recibe la organizacion en la URL) |

Portal del paciente, bajo `/api/mi/tickets/` (token del portal; errores `{detail, codigo}`):

| Endpoint | Metodo | Uso |
|---|---|---|
| `contexto/` | GET | Obras sociales con cobertura vigente, cada una con sus motivos para afiliado, y limites de adjuntos |
| `/` | GET | `{tickets: [...]}` con los tickets propios |
| `/` | POST | Alta multipart: `financiador`, `motivo`, `descripcion`, `archivos` |
| `{id}/` | GET | Detalle sin internos y `acciones.comentar` |
| `{id}/comentarios/` | POST | `texto`, `archivos` |
| `adjuntos/{id}/` | GET | El archivo, si es propio y no interno |

No hay `DELETE` en ningun recurso. Una regla violada responde 400 con `{detail}`. El historial es solo lectura: no hay endpoint que lo modifique, el modelo rechaza `update` y `delete`, y el admin de Django muestra areas, motivos, tickets y eventos solo para lectura.

## Configuracion

Variables de entorno del backend (tambien en [`DESPLIEGUE.md`](../../DESPLIEGUE.md)):

| Variable | Por defecto | Que controla |
|---|---|---|
| `TICKETERA_ADJUNTO_MAX_BYTES` | `10485760` (10 MB) | Tamaño maximo por archivo, en bytes |
| `TICKETERA_ADJUNTO_TIPOS` | `pdf,jpg,jpeg,png,webp` | Extensiones permitidas, separadas por coma. Solo rigen las que el sistema sabe validar por contenido: `pdf`, `jpg`, `jpeg`, `png`, `webp` y `txt` |
| `TICKETERA_ADJUNTOS_POR_ENVIO` | `5` | Cantidad maxima de archivos en un mismo envio |

El catalogo (areas, integrantes, motivos) no usa variables: se cambia desde la pantalla de configuracion y no requiere deploy.

## Integraciones

- **Financiadores e instituciones**: la membresia (`MembresiaFinanciador` y `rol_financiador`; `accounts.Membresia` en la institucion, respetando el corte de sesion de una baja) es el unico control de acceso; la ticketera no toca el esquema de membresias. Todo lo que cambia entre los dos tipos de organizacion esta en `apps/ticketera/organizacion.py`.
- **Admin de Django**: las filas de un hospital las ve en solo lectura quien tiene `config_institucional` en esa institucion (`apps/admin_alcance.py`); las de un financiador, solo el superusuario.
- **Almacenamiento privado** (`config/almacenamiento.py`) y validacion de archivos (`apps/common.py`): los mismos que usan otros adjuntos, sin reutilizar `ArchivoClinico` ni sus vistas.
- **Casos**: `ItemFila.ticket` es el turno de la fila de espera y no tiene relacion con la ticketera.
- **Simulacion «Ver como»**: las claves a `Usuario` del modulo estan clasificadas en `apps/simulacion/contexto.py`.
- **Portal del paciente**: rutas propias bajo `/api/mi/tickets/` (`apps/ticketera/views_portal.py`, registradas en `apps/portal/urls.py`) y la regla de cobertura compartida con «Mi cobertura».
- **Admin de Django**: tickets y eventos pueden apuntar a una cuenta del portal, asi que su lectura pide motivo y queda en el registro de accesos (`LecturaAuditadaAdmin`, #172).
- No integra padron ni correo.

## Limitaciones conocidas

- Notificaciones minimas: solo avisa al coordinador cuando un ticket queda sin tomar (#380). El area no se entera de un ticket nuevo y el solicitante no se entera de un pedido de dato, salvo que entren a mirar.
- La alerta de ticket sin tomar corre dentro de `correr_tiempos`: si ese reloj se detiene, tampoco avisa (ver [workers](../../entornos/workers-railway.md)). La primera pasada despues del deploy avisa de una vez los tickets viejos que siguen sin tomar.
- El solicitante de un ticket de un tercero es quien lo cargo: la respuesta al pedido de un dato la escribe esa persona de la mesa de entradas, no el tercero.
- El motivo de una derivacion queda en el historial y lo ve tambien quien cargo el ticket.
- Un ticket no se reabre; si el problema vuelve, se carga uno nuevo.
- No hay edicion de la descripcion, del motivo ni del solicitante despues del alta.
- Portal del paciente: el afiliado no recibe aviso cuando el area pide un dato o soluciona; tiene que entrar a mirar. Tampoco ve el historial ni la derivacion entre areas, solo el area actual.
- La pertenencia del afiliado a la obra social es la cobertura vigente por documento; si #345 define otra validacion contra el padron, cambia en `afiliaciones_de`.
- La carga inicial del catalogo no se vuelve a ejecutar si la organizacion ya tiene areas: un motivo nuevo del catalogo de referencia se agrega a mano.
- Tipo de adjunto limitado a lo que se valida por contenido (ver variables).
- Simulacion «Ver como»: un ticket cargado mientras un superusuario simula una cuenta queda a nombre del superusuario, porque `Ticket.creado_por` es un dato de autoria.

## Puntos a validar

- Si «Compras» debe ser destino de algun motivo inicial (hoy existe como area sin motivos).
- Si la derivacion debe ocultar su motivo al solicitante.
- Si el area de la mesa de entradas necesita tiempos de respuesta o vencimientos (no hay en esta entrega).
- Si la regla de cobertura vigente alcanza como validacion del afiliado (#345) o hace falta otra.
- Variante para instituciones (#367): si la traduccion de roles institucionales a niveles es la correcta (por ejemplo, si `configurador` debe configurar la ticketera o si `reportes` debe poder cargar), y el catalogo inicial del hospital.
- En el hospital, el tipo de solicitante «Afiliado» se usa para pacientes; el nombre es global y no se cambio.
- Las areas y coordinadores definitivos de OSTEL (#380 es tentativo; roles NN1/NN2 y delegaciones como areas).
