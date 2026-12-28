"""Quién ve y quién resuelve cada paso de un reintegro.

Ni la administración ni la plataforma sustituyen una designación explícita.
"""
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound

from apps.financiadores.models import MembresiaFinanciador
from apps.financiadores.permisos import areas_designadas, plataforma, puede_actuar_area
from apps.simulacion.contexto import autor_real

from .models import Area

DESIGNACION_PROPIA = {
    Area.MESA: "reintegros_mesa",
    Area.AUTORIZACION: "reintegros_autorizacion",
    Area.LIQUIDACION: "reintegros_liquidacion",
}
DE_AUDITORIA = (Area.ADMINISTRATIVA, Area.MEDICA, Area.GERENCIA)


def obtener(origen, mensaje="No encontramos este trámite.", **filtros):
    """Lo ajeno y lo inexistente responden igual; el texto lo lee el afiliado."""
    try:
        return get_object_or_404(origen, **filtros)
    except Http404 as error:
        raise NotFound(mensaje) from error


def habilitado(financiador_id):
    """El financiador recibe reintegros desde que alguien activo atiende la Mesa."""
    return MembresiaFinanciador.objects.filter(
        financiador_id=financiador_id, financiador__activo=True, activo=True, reintegros_mesa=True,
        usuario__is_active=True, rol__in=["admin", "operador"],
    ).exists()


def _propias(usuario, financiador_id, **filtros):
    if not usuario.is_authenticated or not usuario.is_active or plataforma(usuario) or plataforma(autor_real(usuario)):
        return set()
    fila = MembresiaFinanciador.objects.filter(
        usuario=usuario, financiador_id=financiador_id, financiador__activo=True, activo=True, **filtros,
    ).values(*DESIGNACION_PROPIA.values()).first()
    return {area.value for area, campo in DESIGNACION_PROPIA.items() if fila and fila[campo]}


def areas_lectura(usuario, financiador_id):
    from .models import Reintegro

    designadas = areas_designadas(usuario, financiador_id) & {area.value for area in DE_AUDITORIA}
    designadas |= _propias(usuario, financiador_id)
    # Sin Mesa designada el módulo no se usa: Auditoría no ve una bandeja que nadie alimenta.
    if designadas and not (habilitado(financiador_id) or Reintegro.objects.filter(financiador_id=financiador_id).exists()):
        return []
    return [area for area in Area.values if area in designadas]


def areas_accion(usuario, financiador_id):
    propias = _propias(usuario, financiador_id, rol__in=["admin", "operador"])
    return propias | {area.value for area in DE_AUDITORIA if puede_actuar_area(usuario, financiador_id, area.value)}
