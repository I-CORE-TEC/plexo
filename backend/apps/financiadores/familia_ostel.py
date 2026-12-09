"""Vinculación explícita desde evidencia OSTEL aplicada.

Decisión interna en nombre de OSTEL (DI-4): CUILTIT identifica al titular y
NROREF lo corrobora contra NUMERO de las filas del mismo lote. Si ambos señalan
filas distintas, o NROREF es ambiguo, no se propone nada y se pide revisión
humana; nunca se elige uno automáticamente. NROREF vacío o sin NUMERO en el
lote (excepción histórica o titular fuera del lote) deja gobernar a CUILTIT y
se informa como observación. La propuesta incluye además la clase genérica de
parentesco derivada de CODPAR y del sexo ya informado (equivalencias_ostel);
CODPAR, CUIL y NROREF no se devuelven. Un parentesco ya clasificado se conserva.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404

from . import equivalencias_ostel as equivalencias, models as m, padron
from .ostel_importacion import VERSION, _texto
from .permisos import requerir_financiador


def _cuil_fuente(fila):
    try:
        return _texto(fila.get("original", {}).get("CUIL"))
    except ValidationError:
        return ""


def _identidad(lote, fila):
    if fila.get("estado") != "aplicada" or fila.get("bloqueo_fuente"):
        raise ValidationError("La fila debe estar aplicada sin bloqueo de fuente; requiere revisión.")
    obj = get_object_or_404(m.Afiliado, pk=fila.get("afiliado"), financiador=lote.financiador)
    cuil = _cuil_fuente(fila)
    if not cuil:
        raise ValidationError("Falta el CUIL original; requiere revisión.")
    padron.validar_cuit(cuil)
    if obj.cuil != cuil or any(getattr(obj, k) != fila["datos"].get(k) for k in ("cuil", "documento", "numero_interno")):
        raise ValidationError("La identidad actual no coincide con la fila aplicada; requiere revisión.")
    if obj.finalizado_en or obj.baja_efectiva:
        raise ValidationError("La afiliación tiene una baja informada; requiere revisión expresa.")
    return obj


def _numero_fuente(fila):
    try:
        return _texto(fila.get("original", {}).get("NUMERO"))
    except ValidationError:
        return ""


def _nroref_fuente(fila):
    try:
        return _texto(fila.get("original", {}).get("NROREF"))
    except ValidationError:
        raise ValidationError("NROREF tiene un tipo no admitido; requiere revisión.") from None


def _resolver(lote, afiliado, fila):
    if lote.version != VERSION or lote.tipo != "padron":
        raise ValidationError("Se requiere un lote de padrón OSTEL.")
    fuentes = [f for f in lote.filas if f.get("fila") == fila]
    if len(fuentes) != 1:
        raise ValidationError("La fila de origen no es única o no existe.")
    fuente = fuentes[0]
    obj = _identidad(lote, fuente)
    if obj.pk != afiliado.pk:
        raise ValidationError("La fila no corresponde al afiliado solicitado.")
    referencia = _texto(fuente["original"].get("CUILTIT"))
    if not referencia:
        raise ValidationError("Falta CUILTIT; requiere revisión.")
    padron.validar_cuit(referencia, "CUILTIT")
    if referencia == obj.cuil:
        raise ValidationError("La fila se identifica como titular; no requiere vinculación.")
    nroref = _nroref_fuente(fuente)
    propias = [f for f in lote.filas if _cuil_fuente(f) == obj.cuil]
    candidatas = [f for f in lote.filas if _cuil_fuente(f) == referencia]
    if len(propias) != 1 or len(candidatas) != 1:
        raise ValidationError("La referencia familiar está ausente o es ambigua en el lote; requiere revisión.")
    fuente_titular = candidatas[0]
    observaciones = []
    if not nroref:
        observaciones.append("NROREF sin informar: se usa CUILTIT.")
    else:
        coincidencias = [f for f in lote.filas if _numero_fuente(f) == nroref]
        if len(coincidencias) > 1:
            raise ValidationError("NROREF es ambiguo en el lote; requiere revisión.")
        if not coincidencias:
            observaciones.append("NROREF no coincide con ningún NUMERO del lote (excepción histórica o titular "
                                 "fuera del lote): se usa CUILTIT.")
        elif coincidencias[0] is not fuente_titular:
            raise ValidationError("NROREF y CUILTIT identifican titulares distintos; requiere revisión. "
                                  "No se elige uno automáticamente.")
    titular = _identidad(lote, fuente_titular)
    nroref_titular = _nroref_fuente(fuente_titular)
    if (_texto(fuente_titular["original"].get("CUILTIT")) != titular.cuil
            or nroref_titular not in ("", _numero_fuente(fuente_titular))
            or titular.titular_id or obj.familiares.exists()):
        raise ValidationError("La referencia no identifica una raíz familiar de un nivel; requiere revisión.")
    if obj.titular_id not in (None, titular.pk):
        raise ValidationError("Existe otro titular registrado; no se reemplaza desde el lote.")
    clase = obj.parentesco or equivalencias.parentesco(
        fuente["original"].get("CODPAR"), obj.sexo, equivalencias.catalogo(lote.financiador_id))
    return obj, titular, fuente_titular, clase, observaciones


def proponer(*, afiliado, usuario, importacion_id, fila):
    requerir_financiador(usuario, afiliado.financiador_id)
    lote = get_object_or_404(m.Importacion, pk=importacion_id, financiador_id=afiliado.financiador_id)
    obj, titular, _, clase, observaciones = _resolver(lote, afiliado, fila)
    return {"titular": titular.pk, "revision": obj.revision, "revision_titular": titular.revision,
            "parentesco": clase, "observaciones": observaciones}


@transaction.atomic
def confirmar(*, afiliado, usuario, importacion_id, fila, titular, revision, revision_titular):
    requerir_financiador(usuario, afiliado.financiador_id, escritura=True)
    lote = get_object_or_404(m.Importacion.objects.select_for_update(), pk=importacion_id,
                            financiador_id=afiliado.financiador_id)
    m.Financiador.objects.select_for_update(no_key=True).get(pk=lote.financiador_id)
    obj, raiz, *_ = _resolver(lote, afiliado, fila)
    list(m.Afiliado.objects.select_for_update().filter(pk__in=[obj.pk, raiz.pk]).order_by("pk"))
    # Una edición de identidad puede preceder a estos locks: releer, no confiar
    # en la propuesta ni en la consulta previa a bloquear ambas personas.
    obj, raiz, fuente_raiz, clase, _ = _resolver(lote, afiliado, fila)
    if raiz.pk != titular:
        raise ValidationError("El titular esperado no coincide; consulte nuevamente la propuesta.")
    padron.comprobar_revision(obj, revision)
    padron.comprobar_revision(raiz, revision_titular)
    motivo = f"Vínculo OSTEL: lote {lote.pk}, fila {fila}, titular en fila {fuente_raiz['fila']}."
    entrada = {"revision": revision, "titular": raiz.pk}
    if not obj.parentesco and clase:
        entrada["parentesco"] = clase
        motivo += f" Parentesco por catálogo PARIENTE de OSTEL v{equivalencias.VERSION_EQUIVALENCIAS}."
    return padron.editar_ficha(afiliado=obj, usuario=usuario, origen="importacion", lote=lote,
                               entrada={**entrada, "motivo": motivo})
