# Imágenes médicas en Railway

Servidor de imágenes, visor y pasarela del entorno QA (#516). Se crearon el 29/12/2026 desde [`.railway/imagenes.ts`](../../.railway/imagenes.ts). Qué hace la función y cómo se protege: [Imágenes médicas](../funcionalidades/imagenes-medicas/README.md).

| Servicio | Qué es | Dirección |
|---|---|---|
| `plexo-qa-orthanc` | PACS, con el volumen `plexo-qa-orthanc-volumen` (5 GB) | solo red privada |
| `plexo-qa-visor` | OHIF, sin datos | solo red privada |
| `plexo-qa-pasarela-imagenes` | Controla el permiso de cada imagen | <https://plexo-qa-pasarela-imagenes-qa.up.railway.app> |

## Estado

- Los tres servicios están activos. El visor abre y la pasarela rechaza los pedidos sin permiso.
- **La función aparece en QA cuando el PR #518 se mergee a `qa`.** Hasta entonces la API no conoce las imágenes.
- **El PACS está vacío.** No hay estudios para asociar hasta que se carguen.

Al mergear, la API y la pasarela se despliegan solas. La pasarela se construye desde la carpeta `infra/imagenes` de `qa`: antes del merge esa carpeta no existe, así que su último despliegue figura como fallido y sigue activo el anterior.

## Verificar después del merge

1. `plexo-qa-api` y `plexo-qa-pasarela-imagenes`: último despliegue en `SUCCESS`.
2. Un pedido sin permiso responde `403` (antes del merge, `503`):

   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' https://plexo-qa-pasarela-imagenes-qa.up.railway.app/dicom-web/studies/1.2/series
   ```
3. Con un estudio sintético cargado: asociarlo, abrirlo y ver las series.

## Configuración

| Tema | Decisión |
|---|---|
| Alcance | Partial `imagenes`: solo puede tocar estos tres servicios y su volumen. |
| Clave del PACS | Generada en Railway como `IMAGENES_PACS_CLAVE` de `plexo-qa-orthanc`. La API y la pasarela la leen por referencia. |
| Variables de la API | Declaradas en `.railway/app.ts` y cargadas con la CLI. No se aplicó ese archivo porque el plan incluía otro cambio pendiente: quitar `--workers 3` del comando de arranque. |
| Institución | Sin `IMAGENES_INSTITUCION_ID`: es la primera creada. Así sobrevive a un resembrado, que cambia los identificadores. |
| Memoria | Tope de 2 GB para Orthanc y 256 MB para cada uno de los otros dos. |
| Red | La red privada es compartida: los demás servicios de QA llegan a Orthanc, pero necesitan la clave. |
| Otros entornos | AGC y `municipio-pruebas` no tienen imágenes. |

```bash
cd .railway && npm ci && cd ..
railway link --project 5c9e06ca-364f-423f-9ef1-cd41c815b35b --environment QA
railway config plan --file .railway/imagenes.ts    # solo debe tocar estos tres servicios
railway config apply --file .railway/imagenes.ts
```

## Límites

- `IMAGENES_INSTITUCION_ID`, `IMAGENES_SESION_MINUTOS` e `IMAGENES_PACS_TIMEOUT` no están en `.railway/app.ts`. Si se cargan a mano, hay que agregarlas ahí: el próximo `apply` borraría las que falten.
- Un resembrado de la base no vacía el PACS: la nueva primera institución podría encontrar los estudios anteriores.
- El volumen no entra en los respaldos de PLEXO. No cargar estudios reales: QA es un entorno de prueba.
- Orthanc no publica el puerto DICOM: los equipos no pueden enviar estudios todavía.

## Apagar

Poner `IMAGENES_PACS_URL` vacía en `plexo-qa-api`: PLEXO deja de ofrecer imágenes y los estudios se conservan. Hay que vaciarla también en `.railway/app.ts`: si no, el próximo `apply` de ese archivo la vuelve a cargar. Para no pagar los servicios hay que borrarlos; borrar el volumen elimina los estudios sin vuelta atrás.
