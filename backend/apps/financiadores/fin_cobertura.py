"""Fin de cobertura tras una baja (#321): reglas versionadas por motivo y régimen.

El fin se calcula al registrar la baja y se guarda con la versión de la regla aplicada,
de modo que cambiar la tabla después no reescribe las bajas anteriores.
"""
import calendar
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import CodigoFinanciador, Financiador, ReglaFinCobertura
from .permisos import requerir_financiador
from .services import auditar

AVISO_SIN_REGLA = "motivo sin regla configurada"
TABLA_MOTIVOS = "02"
# (motivo, régimen, cálculo, meses) según la tabla de OSTEL del issue #321; 89 no tiene regla.
REGLAS_OSTEL = (
    *((m, "dependencia", "fin_de_mes_mas_n", 3) for m in ("03", "04", "05")),
    *((m, "", "fin_de_mes", 0) for m in ("09", "73", "38", "12")),
    ("02", "", "mismo_dia", 0),
    ("20", "dependencia", "segun_motivo_notificado", 0),
    ("", "monotributo", "fin_de_mes", 0),
    ("", "adherente", "fin_de_mes", 0),
)


def normalizar_codigo(valor):
    """Código de motivo tal como se compara con la tabla 02: sin espacios y los numéricos con dos dígitos."""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    texto = "" if valor is None else str(valor).strip()
    return texto.zfill(2)[:40] if texto.isdigit() else texto[:40]


def fin_de_mes(fecha, meses=0):
    indice = fecha.year * 12 + fecha.month - 1 + meses
    anio, mes = divmod(indice, 12)
    return date(anio, mes + 1, calendar.monthrange(anio, mes + 1)[1])


def tiene_reglas(financiador_id):
    return ReglaFinCobertura.objects.filter(financiador_id=financiador_id).exists()


def _vigente_el(fecha):
    return Q(vigente_desde__lte=fecha) & (Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gt=fecha))


def resolver_regla(financiador_id, motivo, regimen, fecha, excluir_segun_notificado=False):
    """Regla vigente en `fecha`: (motivo, régimen) > (motivo, cualquiera) > (cualquiera, régimen) > (cualquiera, cualquiera)."""
    reglas = ReglaFinCobertura.objects.filter(_vigente_el(fecha), financiador_id=financiador_id)
    if excluir_segun_notificado:
        reglas = reglas.exclude(calculo="segun_motivo_notificado")
    tabla = {(r.motivo, r.regimen): r for r in reglas.order_by("id")}
    for clave in ((motivo, regimen), (motivo, ""), ("", regimen), ("", "")):
        if clave in tabla:
            return tabla[clave]
    return None


def _aplicar(regla, fecha):
    if regla.calculo == "mismo_dia":
        return fecha
    return fin_de_mes(fecha, regla.meses if regla.calculo == "fin_de_mes_mas_n" else 0)


def calcular_fin(*, financiador_id, fecha, motivo, regimen, motivo_notificado=""):
    """Devuelve `(fin, regla, origen)`; `origen` es "regla" o "defecto" (fin de mes con aviso, S7)."""
    motivo, regimen, motivo_notificado = normalizar_codigo(motivo), regimen or "", normalizar_codigo(motivo_notificado)
    regla = resolver_regla(financiador_id, motivo, regimen, fecha)
    if regla and regla.calculo == "segun_motivo_notificado":
        if not motivo_notificado:
            raise ValidationError("Registrá el motivo notificado para aplicar la regla de la baja.")
        regla = resolver_regla(financiador_id, motivo_notificado, regimen, fecha, excluir_segun_notificado=True)
    if regla is None:
        return fin_de_mes(fecha), None, "defecto"
    return _aplicar(regla, fecha), regla, "regla"


def aviso(afiliado):
    return AVISO_SIN_REGLA if afiliado.fin_prestacional_origen == "defecto" else ""


def _texto(valor, mensaje):
    valor = (valor or "").strip()
    if not valor or len(valor) > 255:
        raise ValidationError(mensaje)
    return valor


def _validar(financiador, motivo, regimen, calculo, meses):
    motivo = normalizar_codigo(motivo)
    if calculo not in dict(ReglaFinCobertura.CALCULOS):
        raise ValidationError("Elegí un tipo de cálculo válido.")
    if regimen and regimen not in dict(ReglaFinCobertura._meta.get_field("regimen").choices):
        raise ValidationError("Elegí un régimen válido.")
    meses = meses or 0
    if calculo == "fin_de_mes_mas_n":
        if not 1 <= meses <= 120:
            raise ValidationError("Indicá de 1 a 120 meses para «fin de mes + N meses».")
    elif meses:
        raise ValidationError("Los meses sólo aplican a «fin de mes + N meses».")
    codigos = CodigoFinanciador.objects.filter(financiador=financiador, tabla=TABLA_MOTIVOS)
    if motivo and codigos.exists() and not codigos.filter(codigo=motivo, activo=True).exists():
        raise ValidationError("El motivo no figura entre los motivos de baja activos del financiador.")
    return motivo, meses


@transaction.atomic
def guardar_regla(*, usuario, financiador, motivo, regimen, calculo, meses, motivo_cambio, regla=None, vigente_desde=None):
    """Crea una regla o, con `regla`, una nueva versión que cierra la vigente (nunca edita el cálculo)."""
    requerir_financiador(usuario, financiador.pk, admin=True)
    Financiador.objects.select_for_update().get(pk=financiador.pk)
    motivo_cambio = _texto(motivo_cambio, "Registrá un motivo del cambio de hasta 255 caracteres.")
    motivo, meses = _validar(financiador, motivo, regimen, calculo, meses)
    desde = vigente_desde or timezone.localdate()
    anterior = None
    if regla is not None:
        anterior = ReglaFinCobertura.objects.select_for_update().get(pk=regla.pk, financiador=financiador)
        if anterior.vigente_hasta is not None:
            raise ValidationError("Sólo se puede versionar la regla vigente.")
        if desde <= anterior.vigente_desde:
            raise ValidationError("La nueva versión debe comenzar después de la anterior.")
        if (anterior.motivo, anterior.regimen) != (motivo, regimen or ""):
            raise ValidationError("Una versión conserva el motivo y el régimen de la regla. Para otra combinación, creá una regla nueva.")
    # Las vigencias de un mismo motivo y régimen no se superponen: la resolución por fecha debe ser única.
    if ReglaFinCobertura.objects.filter(financiador=financiador, motivo=motivo, regimen=regimen or "", vigente_hasta__gt=desde).exists():
        raise ValidationError("La regla se superpone con una versión anterior de ese motivo y régimen. Elegí una fecha desde posterior a su cierre.")
    abierta =ReglaFinCobertura.objects.filter(financiador=financiador, motivo=motivo, regimen=regimen or "", vigente_hasta__isnull=True)
    if anterior:
        abierta = abierta.exclude(pk=anterior.pk)
    if abierta.exists():
        raise ValidationError("Ya hay una regla vigente para ese motivo y régimen. Versionala en lugar de crear otra.")
    if anterior:
        anterior.vigente_hasta, anterior.cerrado_por, anterior.cerrado_en = desde, usuario, timezone.now()
        anterior.save(update_fields=["vigente_hasta", "cerrado_por", "cerrado_en"])
    nueva = ReglaFinCobertura.objects.create(financiador=financiador, motivo=motivo, regimen=regimen or "", calculo=calculo, meses=meses,
                                             vigente_desde=desde, motivo_cambio=motivo_cambio, creado_por=usuario, reemplaza=anterior)
    auditar(usuario, "guardar_regla_fin_cobertura", nueva.pk, financiador=financiador, motivo=motivo_cambio)
    return nueva


@transaction.atomic
def cerrar_regla(*, usuario, regla, motivo_cambio, vigente_hasta=None):
    requerir_financiador(usuario, regla.financiador_id, admin=True)
    motivo_cambio = _texto(motivo_cambio, "Registrá un motivo del cambio de hasta 255 caracteres.")
    regla = ReglaFinCobertura.objects.select_for_update().get(pk=regla.pk)
    hasta = vigente_hasta or timezone.localdate()
    if regla.vigente_hasta is not None:
        raise ValidationError("La regla ya está cerrada.")
    if hasta <= regla.vigente_desde:
        raise ValidationError("El cierre debe ser posterior al inicio de la regla.")
    regla.vigente_hasta, regla.cerrado_por, regla.cerrado_en = hasta, usuario, timezone.now()
    regla.save(update_fields=["vigente_hasta", "cerrado_por", "cerrado_en"])
    auditar(usuario, "cerrar_regla_fin_cobertura", regla.pk, financiador=regla.financiador, motivo=motivo_cambio)
    return regla


@transaction.atomic
def precargar_reglas_ostel(*, financiador, usuario, vigente_desde=date(2026, 1, 1)):
    """Carga las reglas de OSTEL (issue #321). No hace nada si el financiador ya tiene alguna regla."""
    requerir_financiador(usuario, financiador.pk, admin=True)
    Financiador.objects.select_for_update().get(pk=financiador.pk)
    if tiene_reglas(financiador.pk):
        return []
    motivo = "Precarga de reglas OSTEL"
    creadas = [ReglaFinCobertura.objects.create(financiador=financiador, motivo=mot, regimen=reg, calculo=calc, meses=n,
                                                vigente_desde=vigente_desde, motivo_cambio=motivo, creado_por=usuario)
               for mot, reg, calc, n in REGLAS_OSTEL]
    auditar(usuario, "precargar_reglas_fin_cobertura", financiador.pk, financiador=financiador, motivo=motivo)
    return creadas
