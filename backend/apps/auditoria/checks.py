"""
Checks de despliegue propios (#188, AUD-017 y AUD-026).

`manage.py check --deploy` es la compuerta documentada de producción
(docs/DESPLIEGUE.md). Estos avisos se registran con `deploy=True`: sólo corren
con `--deploy`, nunca al arrancar. El stack local (docker-compose.vacio.yml)
usa ENTORNO=produccion sobre http a propósito y no tiene que romperse.
Fuera de ENTORNO=produccion no emiten nada.
"""
from urllib.parse import urlparse

from django.conf import settings
from django.core.checks import Tags, Warning, register

from apps.auditoria.latidos import respaldo_continuo_habilitado

_LOCALES = {"localhost", "127.0.0.1", "::1", "[::1]", "backend"}

# La que trae docker-compose.yml, publicada en el repositorio.
CLAVE_PACS_DE_FABRICA = "plexo-local"


def _es_local(host: str) -> bool:
    return (host or "").strip().lower() in _LOCALES


@register(Tags.security, deploy=True)
def checks_de_produccion(app_configs, **kwargs):
    if getattr(settings, "ENTORNO", "") != "produccion":
        return []
    avisos = []
    if not respaldo_continuo_habilitado():
        avisos.append(Warning(
            "/api/estado/ no vigila wal_archivado, respaldo_base ni respaldo_archivos: "
            "el respaldo continuo no está habilitado.",
            hint=(
                "Levantá con docker-compose.respaldo.yml (runbook "
                "docs/plans/2026-10-20-runbook-restauracion-172.md) o, si el dueño eligió "
                "otro mecanismo de respaldo fuera del dominio de falla, registrá la decisión "
                "y silenciá plexo.W001 con DJANGO_CHECKS_SILENCIADOS (#188)."
            ),
            id="plexo.W001",
        ))
    if all(_es_local(h) for h in settings.ALLOWED_HOSTS):
        avisos.append(Warning(
            "ALLOWED_HOSTS sólo tiene hosts locales.",
            hint="Definí DJANGO_ALLOWED_HOSTS con el dominio real.",
            id="plexo.W002",
        ))
    if all(_es_local(urlparse(o).hostname or "") for o in settings.CORS_ALLOWED_ORIGINS):
        avisos.append(Warning(
            "CORS_ALLOWED_ORIGINS está vacío o sólo tiene orígenes locales.",
            hint="Definí CORS_ALLOWED_ORIGINS con el origen real del frontend.",
            id="plexo.W003",
        ))
    if settings.IMAGENES_PACS_URL and (
            _es_local(urlparse(settings.IMAGENES_VISOR_URL).hostname or "")
            or settings.IMAGENES_PACS_CLAVE == CLAVE_PACS_DE_FABRICA or not settings.IMAGENES_INSTITUCION_ID):
        avisos.append(Warning(
            "Las imágenes médicas están encendidas con valores de fábrica: dirección del visor, "
            "clave del PACS o institución dueña.",
            hint="Definí IMAGENES_VISOR_URL, IMAGENES_PACS_CLAVE e IMAGENES_INSTITUCION_ID, o apagalas con IMAGENES_PACS_URL vacía.",
            id="plexo.W004",
        ))
    return avisos
