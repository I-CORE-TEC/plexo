# Guion de demo: portal del financiador

Recorrido corto (unos 10 minutos) del portal de una obra social con la carga
`seed_entorno_demo` (que ejecuta `seed_financiadores` sobre Hospital Central).
Para el recorrido largo con importes y casos del hospital, ver
[`entornos/guia-demo-financiadores.md`](../../entornos/guia-demo-financiadores.md).

Contraseña de todos los usuarios: `demo1234` (salvo que el entorno defina
`DEMO_PASSWORD`). Usá una ventana privada por usuario: dos pestañas normales
comparten sesión.

## Usuarios

Los crea `seed_financiadores` (`_financiador`), con el dominio de cada organización:

| Para | Usuario | Rol en el portal |
|---|---|---|
| Reglas, planes, padrón, convenios | `admin@mutualdelvalle.test` | `admin` |
| Resolver autorizaciones | `operador@mutualdelvalle.test` | `operador`, con designación para resolver |
| Sólo lectura | `auditor@mutualdelvalle.test` | `auditor` |
| Otra organización (sin autorizaciones) | `admin@osprovincial.test` · `auditor@osprovincial.test` | `admin` · `auditor` |
| Hospital: admisión | `guardia.adm@hospital.gob.ar` | administrativo de Hospital Central |
| Hospital: registro de accesos | `admin.central@hospital.gob.ar` | administración de Hospital Central |

## 1. Planes y reglas (`admin@mutualdelvalle.test`)

1. Entrá: caés directo en el portal (`/financiadores`).
2. Menú lateral **Planes**: *Plan Integral* (`MV-INTEGRAL`).
3. Menú lateral **Reglas de cobertura**: consulta ambulatoria 80 %, cupo 6 por año, sin
   autorización; radiografía 70 %, cupo 2 por año, **autorización requerida**.
4. Menú lateral **Aranceles**: el arancel general lo carga el hospital; el acordado
   del convenio se ve aparte.

## 2. Bandeja de autorizaciones (`operador@mutualdelvalle.test`)

1. Menú lateral **Autorizaciones**. Hay solicitudes pendientes, una observada y,
   desde #18, una de un **turno programado** cuyo paso espera la respuesta
   (radiografía programada con autorización previa).
2. Abrí la solicitud del turno programado y **resolvela** (aprobar exige cantidad,
   vigencia y evidencia; rechazar y observar, un motivo).
3. Cambiá a `guardia.adm@hospital.gob.ar`: **Casos**, área *Consultorios externos*, el
   caso de la radiografía programada. Mientras la solicitud no se resuelve, el paso
   no avanza; al aprobar queda habilitado, pero la atención sigue sin registrarse:
   aprobar no es atender ni facturar.
4. Mostrá que el `auditor` ve la bandeja y el historial sin poder resolver.

## 3. Exportar el consumo (CSV)

1. Con `admin@mutualdelvalle.test`, menú lateral **Actividad en hospitales**.
2. Elegí el período (Mes actual, Mes anterior o Personalizado) y el botón
   **Exportar CSV**: baja `actividad-financiador-<id>.csv` con los filtros
   aplicados y todas las páginas.
3. El CSV trae actividad administrativa y los importes de la propia cobertura, no
   historia clínica. Cada exportación queda auditada.

## 4. Qué consultó cada usuario del financiador (lado hospital)

1. Con `admin@mutualdelvalle.test`, abrí **Padrón de afiliados** y la ficha de un afiliado.
2. En otra ventana, entrá como `admin.central@hospital.gob.ar`; menú lateral
   **Registro de accesos** (sección Configuración).
3. Filtrá el tipo **Consulta de un financiador**: se ve qué usuario del financiador
   consultó la actividad de qué persona y cuándo. Consultar esa actividad no abre la
   historia clínica.

## Si algo no coincide

- Los ids y fechas cambian en cada carga; buscá por nombre.
- Las etiquetas del menú salen de `frontend/src/pages/financiadores/menuFinanciador.js`.
- El turno programado lo crea `seed_financiadores._flujo_programado`; el caso queda
  esperando mientras nadie resuelva la solicitud.
