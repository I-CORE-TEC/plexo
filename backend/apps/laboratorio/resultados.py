"""
Quién carga, confirma y corrige un resultado de laboratorio (#515).

La política está toda acá para poder cambiarla en un solo lugar:

- cargar, corregir y anular: quien puede pedir estudios (médico o enfermería);
- confirmar: quien puede firmar una atención, con matrícula.

Un resultado automático entra «sin confirmar», igual que uno manual.
"""
from django.db import IntegrityError, transaction

from apps.registros import reglas
from apps.simulacion.contexto import usuario_real

from .models import ResultadoLaboratorio

Estado = ResultadoLaboratorio.Estado


def institucion_de(estudio):
    return estudio.historia.ciudadano.institucion


def cargar(request, datos):
    estudio = datos["estudio"]
    reglas.exigir_clinico(institucion_de(estudio), request.user)
    with transaction.atomic():
        resultado = ResultadoLaboratorio.objects.create(autor=usuario_real(request), **datos)
        if not estudio.realizado:
            estudio.realizado = True
            estudio.save(update_fields=["realizado"])
    return resultado


def _bloquear(resultado):
    actual = ResultadoLaboratorio.objects.select_for_update(of=("self",)).get(pk=resultado.pk)
    if ResultadoLaboratorio.objects.filter(corrige=actual).exists():
        raise reglas.RegistroInviolable("Este resultado ya fue corregido. Trabajá sobre el vigente.")
    if actual.estado == Estado.ANULADO:
        raise reglas.RegistroInviolable("Este resultado está anulado.")
    return actual


def confirmar(request, resultado):
    matricula = reglas.exigir_firmante(institucion_de(resultado.estudio), request.user)
    with transaction.atomic():
        return _confirmar(request, resultado, matricula)


def _confirmar(request, resultado, matricula):
    actual = _bloquear(resultado)
    if actual.estado == Estado.CONFIRMADO:
        raise reglas.RegistroInviolable(f"«{actual.analisis}» ya está confirmado. Actualizá la página.")
    actual.confirmar(usuario_real(request), matricula)
    actual.save(update_fields=["estado", "confirmado_por", "confirmado_at", "matricula"])
    return actual


def confirmar_varios(request, elegidos):
    """Todos los pedidos o ninguno: una confirmación a medias no se nota."""
    matricula = reglas.exigir_firmante(institucion_de(elegidos[0].estudio), request.user)
    with transaction.atomic():
        # Siempre en el mismo orden, para que dos confirmaciones no se traben.
        for resultado in sorted(elegidos, key=lambda r: r.pk):
            _confirmar(request, resultado, matricula)


def corregir(request, resultado, datos, motivo):
    """Un resultado nuevo que reemplaza a otro. El anterior queda como estaba."""
    reglas.exigir_clinico(institucion_de(resultado.estudio), request.user)
    datos = {k: v for k, v in datos.items() if k != "estudio"}
    try:
        with transaction.atomic():
            actual = _bloquear(resultado)
            return ResultadoLaboratorio.objects.create(
                estudio=actual.estudio, corrige=actual, autor=usuario_real(request), motivo=motivo,
                # Conserva la identidad del laboratorio: una corrección suya
                # posterior tiene que encontrar este resultado y no el viejo.
                codigo_origen=actual.codigo_origen, sistema_origen=actual.sistema_origen,
                clave_origen=actual.clave_origen, fecha_origen=actual.fecha_origen, **datos,
            )
    except IntegrityError:
        raise reglas.RegistroInviolable("Este resultado ya fue corregido. Trabajá sobre el vigente.") from None


def anular(request, resultado, motivo):
    """Sólo lo que nadie confirmó. Lo confirmado se corrige."""
    reglas.exigir_clinico(institucion_de(resultado.estudio), request.user)
    with transaction.atomic():
        actual = _bloquear(resultado)
        if actual.estado == Estado.CONFIRMADO:
            raise reglas.RegistroInviolable("Un resultado confirmado no se anula: se corrige con uno nuevo.")
        actual.estado, actual.motivo = Estado.ANULADO, motivo
        actual.save(update_fields=["estado", "motivo"])
    return actual


def evolucion(resultado):
    """
    Los valores vigentes del mismo código y la misma unidad, del mismo paciente.

    Sin LOINC no hay evolución: dos análisis con el mismo nombre pueden no ser
    el mismo. Nunca se convierten ni se mezclan unidades.
    """
    if resultado.loinc_id is None or resultado.valor_numerico is None:
        return ResultadoLaboratorio.objects.none()
    return (
        ResultadoLaboratorio.objects.filter(
            estudio__historia_id=resultado.estudio.historia_id, loinc_id=resultado.loinc_id,
            unidad=resultado.unidad, valor_numerico__isnull=False, corregido_por__isnull=True,
        ).exclude(estado=Estado.ANULADO)
        .select_related("estudio", "loinc")
    )
