"""Vencimiento por edad según PARIENTE.VENCE del diccionario del financiador.

Sólo informa: nunca finaliza una afiliación ni escribe nada. La baja sigue
saliendo del archivo del financiador. El CODPAR sale de SaludPadron.codpar_ostel
y VENCE/MOTIVO de CodigoFinanciador(tabla="parentescos"). Quien estudia es el
CODPAR cuya fila PARIENTE trae VENCE 26 / MOTIVO 16; no hay otro indicador.
"""
from datetime import timedelta

from django.utils import timezone

from . import models as m

DIAS_PROXIMO = 60


def _anios(valor):
    if isinstance(valor, bool):
        return None
    try:
        anios = int(float(valor))
    except (TypeError, ValueError):
        return None
    return anios if 0 < anios < 150 else None


def _sumar_anios(fecha, anios):
    try:
        return fecha.replace(year=fecha.year + anios)
    except ValueError:  # 29 de febrero hacia un año no bisiesto
        return fecha.replace(year=fecha.year + anios, day=28)


def calcular_vencimiento_edad(fecha_nacimiento, vence, motivo, *, hoy=None):
    hoy = hoy or timezone.localdate()
    anios = _anios(vence)
    if fecha_nacimiento is None or anios is None:
        return {"estado": "sin_dato", "vence": None, "edad_limite": None, "motivo": None}
    limite = _sumar_anios(fecha_nacimiento, anios)
    if hoy >= limite:
        estado = "vencido"
    elif limite - hoy <= timedelta(days=DIAS_PROXIMO):
        estado = "proximo"
    else:
        estado = "vigente"
    return {"estado": estado, "vence": limite, "edad_limite": anios, "motivo": str(motivo) if motivo not in (None, "") else None}


def parentescos_del_financiador(financiador_id):
    """Una consulta: {CODPAR: (VENCE, MOTIVO)} para reutilizar en listados."""
    filas = m.CodigoFinanciador.objects.filter(financiador_id=financiador_id, tabla="parentescos").values_list("codigo", "atributos")
    return {codigo: ((attrs or {}).get("VENCE"), (attrs or {}).get("MOTIVO")) for codigo, attrs in filas}


def _codpar(afiliado):
    try:
        return (afiliado.salud_padron.codpar_ostel or "").strip()
    except m.SaludPadron.DoesNotExist:
        return ""


def vencimiento_edad(afiliado, *, hoy=None, parentescos=None):
    """Veredicto de lectura; `parentescos` evita una consulta por afiliado."""
    codpar = _codpar(afiliado)
    if not codpar:
        return calcular_vencimiento_edad(None, None, None, hoy=hoy)
    if parentescos is None:
        parentescos = parentescos_del_financiador(afiliado.financiador_id)
    vence, motivo = parentescos.get(codpar, (None, None))
    return calcular_vencimiento_edad(afiliado.fecha_nacimiento, vence, motivo, hoy=hoy)
