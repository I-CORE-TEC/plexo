# Imágenes médicas (DICOM)

Desde un estudio de la historia clínica se abren sus imágenes en un visor, sin que el servidor que las guarda (PACS) quede accesible.

**Estado:** probado en local con estudios sintéticos. Encendido por defecto con Docker Compose. En Railway, los servicios de QA ya existen y la función aparece al mergear el PR: ver [Imágenes en Railway](../../entornos/imagenes-railway.md).

## Uso

1. En `/pacientes/:id`, pestaña **Estudios**, elegir **Asociar imágenes**. PLEXO busca en el PACS por documento del paciente, o por identificador del estudio.
2. Si los datos del paciente coinciden, quedan asociadas. El estudio deja de figurar como pendiente. Si no, un administrador compara los datos de las imágenes con los de la ficha y decide, con un motivo; hasta entonces no se abren.
3. **Ver imágenes** abre el visor en otra ventana.

| Acción | Capacidad |
|---|---|
| Ver | `historia_clinica` |
| Asociar | `solicitud_estudios` |
| Revisar una diferencia | `config_institucional` |

Al revisar, los datos de las imágenes se leen del PACS en el momento, no se guardan en PLEXO, y la lectura queda auditada. Sin PACS no se puede confirmar, pero sí rechazar.

Si el PACS no responde, aparece un aviso y el resto de la historia clínica sigue funcionando.

## Cómo se protege

```mermaid
sequenceDiagram
  actor M as Profesional
  participant P as PLEXO
  participant G as Pasarela
  participant O as PACS (red interna)
  M->>P: Ver imágenes
  P->>P: Valida permiso y registra el acceso
  P-->>M: Enlace de un solo uso (60 s)
  M->>G: Abre el enlace
  G->>P: Lo canjea por una cookie de ese estudio
  loop Cada imagen
    M->>G: Pide la imagen
    G->>P: ¿Sigue autorizado para este estudio?
    G->>O: La busca
    O-->>M: Imagen (no pasa por PLEXO)
  end
```

- El enlace copiado no sirve: se usa una vez y vence en un minuto.
- El acceso dura 30 minutos y vale para un solo estudio.
- Cerrar sesión o perder el permiso corta el visor. Puede demorar hasta unos 10 segundos, porque la pasarela recuerda la respuesta ese tiempo.
- Ni el PACS ni el visor publican puertos.
- Cada apertura queda en la auditoría de accesos clínicos.

## Evaluación de herramientas

| | Orthanc (PACS) | OHIF (visor) |
|---|---|---|
| Versión probada | `orthancteam/orthanc:26.12.0` | `ohif/app:v3.14.0` |
| Licencia | GPLv3 o posterior; algunos complementos, AGPLv3 | MIT |
| Integración | DICOMweb y REST | DICOMweb |
| Imagen Docker | ~409 MB | ~134 MB |
| Memoria | ~64 MB con dos estudios mínimos; su documentación menciona desde ~256 MB a más de 4 GB según el uso | Trabaja en el navegador |
| Base de datos | SQLite incluida; PostgreSQL para cientos de miles de imágenes | No usa |
| Requisitos | Disco y respaldo propios | HTTPS fuera de `localhost` |

**Recomendación:** Orthanc y OHIF. Orthanc corre como servicio separado y sin modificar; [su documentación](https://orthanc.uclouvain.be/book/faq/licensing.html) admite ese uso desde otro sistema. Asesoría legal debería confirmarlo antes de distribuirlo a un cliente. Mantenerlos implica actualizar dos imágenes y respaldar un volumen más.

El visor muestra solo las series del estudio abierto: la pasarela rechaza la búsqueda de estudios anteriores del paciente. En local abrió una tomografía sintética de 300 cortes de 256 × 256.

OHIF muestra un recorrido de ayuda en inglés la primera vez que se abre en cada navegador. No está habilitado como dispositivo de diagnóstico: su uso para informar estudios lo tiene que evaluar la institución.

### Almacenamiento

Es una estimación con supuestos, no una medición. Hay que reemplazarlos por los volúmenes reales del hospital.

| Supuesto | Por día | Tamaño |
|---|---|---|
| 10 tomografías de 300 cortes de 512 × 512 a 16 bits (~0,5 MB por corte) | 10 × 150 MB | 1,5 GB |
| 40 radiografías de ~15 MB | 40 × 15 MB | 0,6 GB |
| **Total** | | **2,1 GB** |

Con 300 días al año son unos **630 GB por año** sin comprimir, más otro tanto por cada copia de respaldo. El costo mensual es ese volumen acumulado por el precio por GB del proveedor elegido: crece todos los años mientras no se defina una retención.

## Probarlo en local

```sh
# 1. Levanta PLEXO con el PACS, el visor (http://localhost:8090) y la pasarela.
docker compose up -d

# 2. Generar un estudio sintético con los datos de un paciente ficticio.
mkdir -p salida
docker run --rm -v "$PWD/infra/imagenes:/s" -v "$PWD/salida:/salida" python:3.12-slim \
  sh -c 'pip install -q pydicom==3.0.2 numpy==2.3.5 && python /s/generar_estudios.py /salida --documento 30111222 --apellido Prueba --nombre Ana --nacimiento 19800501'
```

Los archivos se cargan al PACS por su API REST (`POST /instances`) desde un contenedor conectado a la red `imagenes`.

## Configuración

En local no hace falta definir nada. En una instalación real, sí: la dirección del visor, la clave y la institución. `check --deploy` avisa (`plexo.W004`) si quedaron los valores de fábrica.

| Variable | Para qué | Por defecto en Compose |
|---|---|---|
| `IMAGENES_INSTITUCION_ID` | Institución dueña del PACS. **Un PACS sirve a una sola** | La primera que se creó |
| `IMAGENES_PACS_URL` | Raíz DICOMweb, solo alcanzable por el backend y la pasarela. **Vacía, apaga la función** | El Orthanc incluido |
| `IMAGENES_PACS_USUARIO`, `IMAGENES_PACS_CLAVE` | Credencial del PACS | `plexo` / `plexo-local` |
| `IMAGENES_PACS_TIMEOUT` | Segundos de espera | 4 |
| `IMAGENES_VISOR_URL` | Dirección pública de la pasarela | `http://localhost:8090` |
| `IMAGENES_SESION_MINUTOS` | Duración del acceso | 30 |

Las demás instituciones no ven la función: compartir el PACS les mostraría estudios ajenos. Orthanc puede usar hasta 2 GB de memoria (`IMAGENES_PACS_MEMORIA`). Con `IMAGENES_PACS_URL=` los tres servicios siguen levantados, pero PLEXO no los usa.

## Decisiones pendientes

- Aprobar dónde se instala, el disco, el respaldo y la retención. El volumen `imagenes` no entra en los respaldos de PLEXO.
- Cómo envían los equipos: el puerto DICOM de Orthanc tampoco se publica. Hay que definir la red entre los equipos y el PACS.
- Si el hospital ya tiene un PACS, comprobar que ofrezca DICOMweb.

## Para desarrollo

Código en `backend/apps/imagenes/` e `infra/imagenes/`. Por FHIR se informa como `ImagingStudy`, sin dirección: ver [Interoperabilidad FHIR](../interoperabilidad-fhir/README.md).
