"""Saldo a favor: contraparte, bloqueo y asientos del libro.

Reglas que este módulo hace cumplir (la operatoria de alto nivel vive en
`dinero.py`, que decide permisos, aprobación e idempotencia):

* La contraparte sale únicamente de vínculos estructurados de la obligación
  (financiador o ciudadano del cobro de cobertura). Nunca se interpreta el
  texto libre `contraparte_nombre` / `contraparte_referencia`: dos escrituras
  distintas de un mismo nombre no deben compartir saldo, ni un tipeo ajeno
  apropiarse del de otro. Sin vínculo estructurado no hay saldo a favor.
* Todo asiento se agrega bajo `select_for_update` de la fila `SaldoContraparte`.
  El orden de bloqueo es siempre obligación y luego saldo.
* El saldo es la suma de los asientos y nunca queda negativo.
"""
from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.db.models import F, Q, Sum
from rest_framework.exceptions import ValidationError

from .models_saldo import MovimientoSaldo, SaldoContraparte
from .permisos import alcance_financiero_q

CERO = Decimal("0.00")


def importe_ars(valor):
    """«$ 1.234,56»: el formato del resto de la interfaz."""
    texto = f"{Decimal(valor):,.2f}"
    return "$ " + texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _nombre_persona(persona):
    return f"{persona.nombre} {getattr(persona, 'apellido', '')}".strip()


def _relacion(objeto, nombre):
    try:
        return getattr(objeto, nombre)
    except ObjectDoesNotExist:
        return None


def _financiador(reserva):
    afiliado = reserva.afiliado if reserva.afiliado_id else None
    if afiliado is None:
        return None
    return {"tipo": SaldoContraparte.TipoContraparte.FINANCIADOR, "id": afiliado.financiador_id, "nombre": afiliado.financiador.nombre}


def _ciudadano(reserva, institucion_id):
    hecho = reserva.hecho if reserva.hecho_id else None
    ciudadano = hecho.ciudadano if hecho is not None and hecho.ciudadano_id else None
    if ciudadano is None or ciudadano.institucion_id != institucion_id:
        return None
    return {"tipo": SaldoContraparte.TipoContraparte.CIUDADANO, "id": ciudadano.pk, "nombre": _nombre_persona(ciudadano)}


def contraparte_de(obligacion):
    """Contraparte estructurada de una obligación a cobrar, o `None`.

    Una obligación a pagar (un gasto) sólo conoce a su proveedor como texto
    libre, por eso hoy no genera saldo a favor.
    """
    if obligacion.tipo != "cobrar":
        return None
    distribucion = _relacion(obligacion, "distribucion_financiador")
    if distribucion is not None:
        return _financiador(distribucion.reserva)
    distribucion = _relacion(obligacion, "distribucion_paciente")
    if distribucion is not None:
        return _ciudadano(distribucion.reserva, obligacion.institucion_id)
    resolucion = _relacion(obligacion, "resolucionsaldo")
    if resolucion is not None:
        reserva = resolucion.distribucion.reserva
        if resolucion.decision == "financiador":
            return _financiador(reserva)
        if resolucion.decision == "paciente":
            return _ciudadano(reserva, obligacion.institucion_id)
    return None


def _filtros(institucion_id, direccion, contraparte):
    return {"institucion_id": institucion_id, "direccion": direccion, "tipo_contraparte": contraparte["tipo"], "contraparte_id": contraparte["id"]}


def consultar_saldo(institucion_id, direccion, contraparte):
    """Saldo vigente sin bloquear: sólo para mostrar."""
    fila = SaldoContraparte.objects.filter(**_filtros(institucion_id, direccion, contraparte)).first()
    return fila.saldo if fila else CERO


def saldo_bloqueado(*, institucion_id, direccion, contraparte, crear=False):
    """Fila de saldo bloqueada hasta el final de la transacción.

    Debe llamarse con la obligación ya bloqueada: ese orden evita bloqueos
    cruzados entre dos operaciones de una misma contraparte.
    """
    filtros = _filtros(institucion_id, direccion, contraparte)
    if crear:
        SaldoContraparte.objects.get_or_create(**filtros, defaults={"contraparte_nombre": contraparte["nombre"]})
    return SaldoContraparte.objects.select_for_update().filter(**filtros).first()


def _asentar(saldo, tipo, importe, autor, **vinculos):
    """Agrega el asiento y mueve el saldo. Exige el bloqueo de `saldo`."""
    delta = importe if tipo in MovimientoSaldo.SUMAN else -importe
    if saldo.saldo + delta < 0:
        raise ValidationError({"importe": f"El importe supera el saldo a favor disponible ({importe_ars(saldo.saldo)})."})
    asiento = MovimientoSaldo.objects.create(saldo=saldo, tipo=tipo, importe=importe, autor=autor, **vinculos)
    SaldoContraparte.objects.filter(pk=saldo.pk).update(saldo=F("saldo") + delta)
    saldo.refresh_from_db()
    return asiento


@transaction.atomic
def acreditar_excedente(movimiento, autor):
    """ORIGEN: el excedente de un cobro aprobado pasa a ser saldo utilizable."""
    if movimiento.estado != "aprobado" or movimiento.excedente <= 0:
        return None
    existente = MovimientoSaldo.objects.filter(tipo="origen", movimiento_origen=movimiento).first()
    if existente:
        return existente
    obligacion = movimiento.obligacion
    contraparte = contraparte_de(obligacion)
    if contraparte is None:
        raise ValidationError({"importe": "La obligación no tiene una contraparte identificada: no se puede acreditar el excedente como saldo a favor."})
    saldo = saldo_bloqueado(institucion_id=obligacion.institucion_id, direccion=obligacion.tipo, contraparte=contraparte, crear=True)
    SaldoContraparte.objects.filter(pk=saldo.pk).update(contraparte_nombre=contraparte["nombre"])
    return _asentar(saldo, "origen", movimiento.excedente, autor, movimiento_origen=movimiento)


@transaction.atomic
def reservar_aplicacion(movimiento, saldo, autor):
    """APLICACION: descuenta del saldo ya bloqueado en el momento de pedirla.

    Reservar al pedir (no al aprobar) impide gastar dos veces un mismo saldo
    mientras la aplicación espera su aprobación.
    """
    return _asentar(saldo, "aplicacion", movimiento.importe, autor, movimiento_aplicacion=movimiento)


@transaction.atomic
def revertir_aplicacion(movimiento, autor):
    """REVERSION: la aplicación rechazada devuelve su importe con un asiento compensatorio."""
    aplicacion = MovimientoSaldo.objects.select_related("saldo").filter(tipo="aplicacion", movimiento_aplicacion=movimiento).first()
    if aplicacion is None or MovimientoSaldo.objects.filter(revierte=aplicacion).exists():
        return None
    saldo = SaldoContraparte.objects.select_for_update().get(pk=aplicacion.saldo_id)
    return _asentar(saldo, "reversion", aplicacion.importe, autor, movimiento_aplicacion=movimiento, revierte=aplicacion)


def _asiento_en_alcance_q(usuario, accion):
    """Asientos cuya obligación (de origen o de aplicación) está en el alcance."""
    partes = []
    for movimiento in ("movimiento_origen", "movimiento_aplicacion"):
        ruta = f"{movimiento}__obligacion__"
        partes.append(Q(**{f"{movimiento}__isnull": False}) & alcance_financiero_q(
            usuario, accion, institucion_path=ruta + "institucion_id", area_path=ruta + "area_id",
            sensible_path=ruta + "sensible"))
    return partes[0] | partes[1]


def alcance_de_saldos(usuario, accion, saldo_ids):
    """(asientos visibles, saldos completos) para `usuario` y `accion`.

    El saldo de una contraparte es uno por institución, pero cada asiento nace o
    se usa en una obligación con área y sensibilidad. Quien no alcanza alguna de
    esas obligaciones ve sólo sus asientos y no ve el saldo: el total revelaría
    lo cobrado o aplicado fuera de su alcance. Mismo criterio que el resto de
    finanzas (`alcance_financiero_q`).
    """
    saldo_ids = list(saldo_ids)
    if not saldo_ids:
        return set(), set()
    asientos = MovimientoSaldo.objects.filter(saldo_id__in=saldo_ids)
    visibles = set(asientos.filter(_asiento_en_alcance_q(usuario, accion)).values_list("pk", flat=True))
    parciales = {saldo for pk, saldo in asientos.values_list("pk", "saldo_id") if pk not in visibles}
    return visibles, set(saldo_ids) - parciales


def ve_saldo_completo(usuario, accion, saldo):
    return saldo is None or saldo.pk in alcance_de_saldos(usuario, accion, [saldo.pk])[1]


def saldo_calculado(saldo):
    """Suma de asientos: debe coincidir siempre con `saldo.saldo`."""
    filas = saldo.asientos.values_list("tipo").annotate(total=Sum("importe"))
    return sum((total if tipo in MovimientoSaldo.SUMAN else -total for tipo, total in filas), CERO)
