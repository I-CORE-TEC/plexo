# Fin de cobertura tras una baja (#321)

Cuando se da de baja a una persona afiliada, la cobertura no siempre termina ese
día. El **fin prestacional** es el último día con cobertura. Se calcula al
registrar la baja a partir de una tabla de reglas por motivo y régimen, y lo usa
la regla de derechos ([derechos.md](derechos.md), #216).

No es lo mismo que la baja administrativa efectiva ni que el fin prestacional
informado por el financiador (`fin_prestacional_informado`): esos se conservan
tal como se cargaron y no se pisan.

## Reglas precargadas de OSTEL

| Motivo (tabla 02) | Régimen | Cálculo |
|---|---|---|
| 03 Despido, 04 Renuncia, 05 Retiro voluntario | Relación de dependencia | Último día del mes de la baja + 3 meses |
| 09, 73, 38 (cambio de obra social) | Todos | Último día del mes de la baja |
| 02 Fallecimiento | Todos | El mismo día |
| 12 A pedido del titular | Todos | Último día del mes en que se pidió |
| 20 Notificación de la empresa | Relación de dependencia | Según el motivo notificado |
| Cualquier motivo | Monotributo y adherentes | Último día del mes de la baja, sin extensión |
| 89 Afiliado no aportante | | Sin regla (aplica el valor por defecto) |

El administrador la carga con **Precargar reglas OSTEL** cuando la tabla está
vacía (`precargar_reglas_ostel`). Es idempotente: si el financiador ya tiene
alguna regla, no hace nada. Las reglas arrancan el 01/01/2026 y no hay migración
de datos que adivine cuál financiador es OSTEL. Los seeds de demostración la usan.

## Tipos de cálculo

- **Mismo día:** el fin es la fecha de la baja.
- **Fin de mes:** el último día del mes de la baja.
- **Fin de mes + N meses:** el último día del mes de la baja más N meses (1 a 120).
- **Según el motivo notificado:** ver «Motivo 20».

## Qué regla se aplica

Se toma la versión vigente en la fecha de la baja. Si hay más de una candidata,
gana la más específica:

1. motivo y régimen
2. motivo, cualquier régimen
3. cualquier motivo, régimen
4. valor por defecto

Supuesto a confirmar con OSTEL: un monotributista fallecido (02) termina ese
mismo día, porque la regla del motivo gana a la del régimen. OSTEL no lo dijo.

**Motivo sin regla:** el fin es el último día del mes de la baja y la ficha
muestra el aviso «motivo sin regla configurada».

El régimen es el de la persona; si no lo tiene cargado, el de su titular.

## Motivo 20: notificación de la empresa

Al registrar la baja se pide el **motivo notificado** (un código de la tabla 02)
y se aplica su regla: despido o renuncia, la regla 03/04; fallecimiento, la 02.
Sin motivo notificado la baja se rechaza («Registrá el motivo notificado...»).
La ficha conserva el 20 y el motivo notificado; la regla guardada es la del
motivo notificado. En la importación OSTEL, una fila con motivo 20 queda en
revisión con ese error, sin frenar el resto del lote.

## Grupo familiar

«Grupo familiar: mantiene la misma cobertura que el titular durante la extensión»
(OSTEL, 09/12). Hay dos casos:

- **Familiar que nunca se dio de baja.** Si el titular está finalizado con un fin
  prestacional calculado, el familiar tiene cobertura hasta ese mismo día y no
  después. Se deriva al consultar el derecho (#216): no se escribe nada en el
  familiar. Por eso reactivar al titular le devuelve la cobertura al familiar sin
  otro paso, y un titular de un financiador sin reglas (finalizado sin fin
  calculado) no cambia nada en su grupo.
- **Familiar dado de baja entre la baja del titular y su fin prestacional.** Hereda
  ese fin y lo guarda (origen «titular»), sin importar el orden en que se
  registren las bajas. Un familiar dado de baja después de ese fin usa su propia
  regla, pero su cobertura igual termina con la del titular.

Supuesto a confirmar: no se replica la baja del titular en los familiares. Una
baja escrita en cada familiar rompería la importación de OSTEL, que finaliza fila
por fila y rechaza una afiliación ya finalizada, y no se desharía al reactivar al
titular.

## Alcance: financiadores sin reglas

Un financiador sin ninguna regla conserva el comportamiento anterior: finalizada
es sin cobertura y no se calcula fin prestacional. Cargar reglas después no
recalcula las bajas ya registradas.

## Cómo queda el derecho

Una persona finalizada tiene cobertura el día `fecha` si tiene fin prestacional
y `fecha` es igual o anterior a ese fin, además de las otras condiciones
de [derechos.md](derechos.md). Un familiar, además, pierde la cobertura después
del fin prestacional calculado de su titular (sólo si el titular es del mismo
financiador). Lo deciden de la misma forma `tiene_cobertura`, `q_cobertura`,
`derecho_padron` y `expr_derecho_padron`; una matriz de pruebas comprueba que las
cuatro coinciden, también con el titular finalizado con y sin fin. Reactivar la
afiliación borra el fin calculado, el motivo y el motivo notificado.

## Versiones e historial

Una regla no se edita: cambiarla cierra la versión vigente (`vigente_hasta`, con
quién y cuándo) y crea otra que la reemplaza. Las bajas anteriores conservan
la versión que se les aplicó; las posteriores usan la nueva. También se puede
cerrar una regla sin reemplazarla; ese motivo cae en el valor por defecto.
Cada cambio exige un motivo y queda auditado.

Dos límites mantienen única la regla de cada fecha:

- Una versión conserva el motivo y el régimen de la regla que reemplaza. Para
  otra combinación se crea una regla nueva.
- Las vigencias de un mismo motivo y régimen no se superponen. Una regla nueva
  no puede empezar antes del cierre de una versión anterior.

## Pantalla del administrador

Está en el portal del financiador. Todos los miembros ven la tabla y su historial
de versiones; sólo el administrador crea, versiona, cierra y precarga.

| Acción | Endpoint (bajo `/api/financiadores/<id>/`) | Quién |
|---|---|---|
| Ver reglas, motivos, regímenes y tipos de cálculo | `GET reglas-fin-cobertura/` | Miembros |
| Crear o versionar una regla | `POST reglas-fin-cobertura/` | Administrador |
| Cerrar una regla | `POST cerrar-regla-fin-cobertura/` | Administrador |
| Precargar OSTEL | `POST precargar-reglas-fin-cobertura/` | Administrador |

`finalizar-afiliacion/` acepta además `fecha`, `motivo_baja_codigo` y
`motivo_notificado`. La ficha muestra, sólo lectura, el fin prestacional, su
origen, el aviso y la regla aplicada.

## Qué se ve en el portal

- **Finalizar.** El diálogo ofrece una lista con los motivos activos de la tabla 02
  del financiador («04 · Renuncia»). «Motivo notificado» aparece sólo con el
  motivo 20. Si el financiador no tiene la tabla 02 cargada, los dos campos son
  de texto libre.
- **Encabezado de la ficha, pestaña Derechos y estado del padrón.** Muestran la baja
  («Baja 15/03/2026»), «Cobertura hasta 30/06/2026» y el motivo aplicado. Mientras
  la persona sigue cubierta, los derechos figuran vigentes. Un familiar sin baja
  propia dice que hereda el fin del titular.
- **Estado administrativo.** Muestra el fin de cobertura calculado separado de la
  tarjeta «Baja administrativa», cuyos campos («Fin prestacional informado»,
  «Motivo de baja administrativa») son los que informa el financiador y Finalizar
  no completa.
- **Historial.** La finalización figura como baja con su fecha, el motivo de la
  tabla 02 (y el notificado con el 20) y el fin calculado. Se guardan en los
  cambios del registro (`motivo_baja_codigo`, `motivo_notificado`,
  `fin_prestacional`).
- **Tabla de reglas vacía.** Un solo texto: sin reglas, una baja termina la
  cobertura de inmediato. Con reglas, un motivo sin regla termina el último día
  del mes, con el aviso «motivo sin regla configurada».

La API expone `fin_cobertura` en el padrón, su detalle y `ficha-afiliado`:
`fecha`, `origen` (`regla`, `defecto`, `titular` o `grupo_familiar`),
`motivo_baja_codigo`, `motivo_notificado`, `motivo_descripcion`, `cubierto_hoy` y
`titular`. Si aplican el fin propio y el del titular, gana el más temprano.

## Pendiente con OSTEL

- **Monotributista que fallece:** hoy termina el mismo día (ver «Qué regla se aplica»).
- **Motivo 89 (afiliado no aportante), motivo 05 (retiro voluntario, hoy tratado
  como 03/04) y Ley 23.660 art. 10:** falta que OSTEL los confirme. El 89 no tiene
  regla y aplica el valor por defecto.
- **Motivo 20 en el padrón mensual:** el archivo no trae el motivo notificado. Esas
  bajas quedan en revisión y se dan de baja a mano.

## Límites conocidos

- **Motivo 20 en el padrón mensual.** El archivo de OSTEL no trae el motivo
  notificado, así que esa baja queda en revisión. Se registra a mano con
  «Finalizar» indicando el motivo notificado.
- **Baja simultánea de titular y familiar.** Si las dos se confirman a la vez
  en transacciones distintas, el familiar puede quedar con su propio fin en vez
  del heredado. En una misma importación se procesan en orden y no pasa.
- **Reactivación del titular.** Los familiares sin baja propia recuperan la
  cobertura solos. Los que se dieron de baja y heredaron su extensión la
  conservan; no se recalculan.
- **Alta posterior a la baja.** Si la fecha «Desde» es posterior a la fecha de
  baja (como pasó con la persona de prueba de QA), la persona nunca estuvo
  cubierta en esa ventana y la extensión no se ve como vigente.

## Dónde está en el código

`backend/apps/financiadores/fin_cobertura.py` (reglas, cálculo, versiones),
`vigencias.py` (`finalizar_afiliacion`, herencia familiar, `fin_cobertura_visible` y
las cuatro formas del derecho) y las pruebas `test_fin_cobertura.py` y `test_fin_cobertura_api.py`.
