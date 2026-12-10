# Padrón, alta y ficha: ajustes de UX (auditoría #325)

## Qué cambió
- **Alta de afiliación**: «Guardar borrador» está en todos los pasos hasta Revisión (el borrador ya guardaba todos los campos, por usuario y financiador); los pasos opcionales sin datos figuran «Omitido» y no «Pendiente»; el CUIL de ejemplo no lleva guiones (el campo igual se formatea solo); se quitó «El foco va al primer error»; el texto de consecuencia dice «En trámite», igual que el estado.
- **Facturas**: el título es «Facturas» (como el menú) y el aviso usa `NOMBRE_SISTEMA`.
- **Ficha**: el `h1` es el nombre del afiliado; «Ficha del afiliado» queda como texto chico encima. Plurales de «unidad/unidades» con `plural()`.
- **Padrón**: la vista inicial conserva las 11 columnas acordadas en #184, con Afiliado fija al desplazar en horizontal; barra de herramientas en una línea desde 1024 px (envuelve en pantallas angostas); encabezados en tipo oración. Las columnas restantes se suman desde «Columnas».
- **DataTable compartido** (`components/ui/tabla.jsx`): los encabezados dejan de ir en mayúsculas en todo el sistema, como pide la auditoría. Nuevas props de columna `fijaIzq` y de tabla `barraUnaLinea`.

## Por qué
La auditoría (H08) propone 6 columnas esenciales, pero la vista inicial de 11 columnas fue acordada en #184 («acordar columnas iniciales»). Reducirla queda como pregunta abierta (P7) para diseño y PM; mientras tanto se resuelve la lectura con la columna Afiliado fija y la barra en una línea.

## Cómo se verificó
- `node --test` (alta, padrón): estado de pasos y CUIL de ejemplo con RED previo; vista inicial de columnas.
- Playwright con API simulada: `alta-auditoria-ui.spec.js` (borrador en pasos 2+, «Omitido», h1 de la ficha, 11 columnas acordadas, sticky, encabezados sin mayúsculas, barra alineada).

## Limitaciones
- **Delegación** sigue siendo texto libre: no existe catálogo ni endpoint de valores distintos; derivarlas del listado del padrón (paginado) no es barato ni confiable. Requiere un endpoint o modelo nuevo, fuera de alcance.
- **H02** (estados en la cabecera de la ficha) bloqueado por la respuesta P2 de diseño: no se tocó.
- Las acciones de fila del padrón (menú «Más acciones») están en `PortalFinanciadores.jsx`, fuera de esta tarea.
