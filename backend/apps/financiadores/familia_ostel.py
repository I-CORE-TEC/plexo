"""Vinculación explícita desde evidencia OSTEL aplicada.

Definición de OSTEL del 04/12/2026 (issue #320), que reemplaza la decisión
interna DI-4: el titular es NROAFI + CODEMP + CODPAR «AAA»; el grupo se arma por
NROAFI + CODEMP. CUILTIT (CUIL del titular) y NROREF (referencia al titular) no
son intercambiables y sólo corroboran cuando vienen: si alguno señala a otra
persona, o el grupo no tiene exactamente un titular «AAA», no se propone nada y
se pide revisión humana; nunca se elige uno automáticamente. Un CUILTIT vacío ya
no impide armar el grupo. NIV (titular = 00) no define parentesco: sólo se
exige que no contradiga a CODPAR. NROREF vacío o sin NUMERO en el lote
(excepción histórica o titular fuera del lote) se informa como observación. La
propuesta incluye además la clase genérica de parentesco derivada de CODPAR y
del sexo ya informado (equivalencias_ostel); CODPAR, CUIL y NROREF no se
devuelven. Un parentesco ya clasificado se conserva.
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


def _columna(fila, columna):
    try:
        return _texto(fila.get("original", {}).get(columna))
    except ValidationError:
        return ""


def _nivel_cero(fila):
    niv = _columna(fila, "NIV")
    return niv.isdigit() and int(niv) == 0


def _es_titular(fila):
    return _columna(fila, "CODPAR").upper() == "AAA"


def _grupo(lote, fuente):
    nroafi, codemp = _columna(fuente, "NROAFI"), _columna(fuente, "CODEMP")
    if not nroafi:
        raise ValidationError("Falta NROAFI; requiere revisión.")
    return [f for f in lote.filas if f.get("estado") != "omitida"
            and (_columna(f, "NROAFI"), _columna(f, "CODEMP")) == (nroafi, codemp)]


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
    if _es_titular(fuente):
        raise ValidationError("La fila se identifica como titular; no requiere vinculación.")
    if _nivel_cero(fuente):
        raise ValidationError("NIV 00 es del titular y CODPAR no es AAA; requiere revisión.")
    grupo = _grupo(lote, fuente)
    titulares = [f for f in grupo if _es_titular(f)]
    if len(titulares) != 1:
        raise ValidationError("El grupo NROAFI + CODEMP no tiene exactamente un titular AAA; requiere revisión.")
    fuente_titular = titulares[0]
    if len([f for f in lote.filas if _cuil_fuente(f) == obj.cuil]) != 1:
        raise ValidationError("La referencia familiar está ausente o es ambigua en el lote; requiere revisión.")
    observaciones = []
    referencia = _texto(fuente["original"].get("CUILTIT"))
    if not referencia:
        observaciones.append("CUILTIT sin informar: el grupo se arma por NROAFI + CODEMP.")
    else:
        padron.validar_cuit(referencia, "CUILTIT")
        if referencia != _cuil_fuente(fuente_titular):
            raise ValidationError("CUILTIT y NROAFI + CODEMP identifican titulares distintos; requiere revisión. "
                                  "No se elige uno automáticamente.")
    nroref = _nroref_fuente(fuente)
    if nroref:
        coincidencias = [f for f in lote.filas if _numero_fuente(f) == nroref]
        if len(coincidencias) > 1:
            raise ValidationError("NROREF es ambiguo en el lote; requiere revisión.")
        if not coincidencias:
            observaciones.append("NROREF no coincide con ningún NUMERO del lote (excepción histórica o titular "
                                 "fuera del lote): se usa NROAFI + CODEMP.")
        elif coincidencias[0] is not fuente_titular:
            raise ValidationError("NROREF y NROAFI + CODEMP identifican titulares distintos; requiere revisión. "
                                  "No se elige uno automáticamente.")
    titular = _identidad(lote, fuente_titular)
    nroref_titular = _nroref_fuente(fuente_titular)
    cuiltit_titular = _texto(fuente_titular["original"].get("CUILTIT"))
    niv_titular = _columna(fuente_titular, "NIV")
    if niv_titular and not _nivel_cero(fuente_titular):
        raise ValidationError("El titular AAA informa un NIV distinto de 00; requiere revisión.")
    if (cuiltit_titular not in ("", titular.cuil)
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
