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

Un familiar dado de baja entre la fecha de baja del titular y el fin prestacional
del titular hereda ese fin (origen «titular»), sin importar el orden en que se
registren las bajas. Un familiar dado de baja después de ese fin usa su propia
regla. Quien nunca se dio de baja conserva su vigencia.

## Alcance: financiadores sin reglas

Un financiador sin ninguna regla conserva el comportamiento anterior: finalizada
es sin cobertura y no se calcula fin prestacional. Cargar reglas después no
recalcula las bajas ya registradas.

## Cómo queda el derecho

Una persona finalizada tiene cobertura el día `fecha` si tiene fin prestacional
y `fecha` es igual o anterior a ese fin, además de las otras condiciones
de [derechos.md](derechos.md). Lo deciden de la misma forma `tiene_cobertura`,
`q_cobertura`, `derecho_padron` y `expr_derecho_padron`. Reactivar la afiliación
borra el fin calculado, el motivo y el motivo notificado.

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

## Pendiente con OSTEL

- **89 Afiliado no aportante:** sin regla definida; hoy aplica el valor por defecto.
- **05 Retiro voluntario:** se trató como 03/04; falta confirmarlo.
- **Ley 23.660 art. 10:** falta confirmar si afecta estas extensiones.
- Fallecimiento de un monotributista (ver «Qué regla se aplica»).

## Límites conocidos

- **Motivo 20 en el padrón mensual.** El archivo de OSTEL no trae el motivo
  notificado, así que esa baja queda en revisión. Se registra a mano con
  «Finalizar» indicando el motivo notificado.
- **Baja simultánea de titular y familiar.** Si las dos se confirman a la vez
  en transacciones distintas, el familiar puede quedar con su propio fin en vez
  del heredado. En una misma importación se procesan en orden y no pasa.
- **Reactivación del titular.** Los familiares que heredaron su extensión la
  conservan; no se recalculan.

## Dónde está en el código

`backend/apps/financiadores/fin_cobertura.py` (reglas, cálculo, versiones),
`vigencias.py` (`finalizar_afiliacion`, herencia familiar y las cuatro formas del
derecho) y las pruebas `test_fin_cobertura.py` y `test_fin_cobertura_api.py`.
