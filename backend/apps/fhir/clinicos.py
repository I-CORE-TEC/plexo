"""
Lecturas FHIR de la historia clínica y del equipo profesional (#514 a #517).

Todos los recursos comparten el mismo recorrido, y por eso hay una sola función
para leer y otra para buscar: capacidad, alcance por institución, filtro,
página, registro de accesos. Uno nuevo no puede olvidarse de ninguno.
"""
import re
from dataclasses import dataclass
from typing import Callable

from django.db.models import Exists, OuterRef, Prefetch
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

from apps.accounts.models import Membresia, Usuario
from apps.auditoria.mixins import registrar_acceso
from apps.auditoria.models import AccesoClinico
from apps.imagenes.models import ReferenciaDicom
from apps.laboratorio.models import ResultadoLaboratorio
from apps.registros.models import Ciudadano, Estudio, HistoriaClinica

from . import recursos, recursos_clinicos
from .views import (
    _aviso_ignorados, _enlaces, _error, _falta_capacidad, _fhir, _id_sin_forma, _ignorados, _instituciones,
    _limitado, _paginacion, _solo_lectura, fuera_del_openapi,
)

# Textos que dicen que NO hay antecedentes: emitirlos sería informar la
# condición «Ninguna». Sólo la frase entera; ante la duda se emite.
_SIN_ANTECEDENTES = (
    r"^\s*(-+|no|s/d|n/a|ningun[oa]s?|niega|no refiere|no presenta|no tiene|no posee|sin datos|"
    r"(niega|no refiere|no presenta|no tiene|sin) (antecedentes|condiciones|enfermedades)"
    r"( patol[oó]gic[oa]s| personales| conocid[oa]s| previ[oa]s| de relevancia| relevantes)*)?\s*\.?\s*$"
)


@dataclass(frozen=True)
class Recurso:
    tipo: str
    modelo: str  # Nombre del modelo en el registro de accesos.
    capacidad: str
    consulta: Callable
    traducir: Callable
    historia: str = ""  # Camino hasta la historia clínica; vacío si no es de un paciente.
    filtros: tuple = ()

    @property
    def parametros(self):
        return (("patient",) if self.historia is not None else ()) + tuple(n for n, _ in self.filtros)


class ParametroInvalido(Exception):
    pass


# --------------------------------------------------------------------------- #
# Consultas. Cada una trae de una vez lo que usa su traducción.
# --------------------------------------------------------------------------- #
def _profesionales(instituciones):
    return Usuario.objects.filter(
        Exists(Membresia.objects.filter(usuario=OuterRef("pk"), activo=True, institucion__in=instituciones)),
        is_active=True,
    ).exclude(legajo__isnull=True).exclude(legajo__matricula__regex=r"^\s*$").select_related("legajo").order_by(
        "apellido", "nombre", "id")


def _antecedentes(instituciones):
    return (
        HistoriaClinica.objects.filter(ciudadano__institucion__in=instituciones)
        .exclude(condiciones__iregex=_SIN_ANTECEDENTES)
        .select_related("ciudadano", "antecedentes_por").order_by("-id")
    )


def _pedidos(instituciones):
    return (
        # Un informe que mandó un laboratorio no es un pedido hecho en PLEXO.
        Estudio.objects.filter(historia__ciudadano__institucion__in=instituciones, informe_laboratorio__isnull=True)
        .select_related("historia__ciudadano").order_by("-fecha", "-id")
    )


def _resultados(instituciones):
    return (
        ResultadoLaboratorio.objects.filter(estudio__historia__ciudadano__institucion__in=instituciones)
        .select_related("estudio__historia__ciudadano", "estudio__informe_laboratorio__prestador", "loinc", "autor",
                        "corregido_por").order_by("-id")
    )


def _informes(instituciones):
    return (
        Estudio.objects.filter(
            Exists(ResultadoLaboratorio.objects.filter(estudio=OuterRef("pk"))),
            historia__ciudadano__institucion__in=instituciones)
        .select_related("historia__ciudadano", "informe_laboratorio__prestador")
        .prefetch_related(Prefetch(
            "resultados", queryset=ResultadoLaboratorio.objects.select_related("corregido_por").order_by("id")))
        .order_by("-fecha", "-id")
    )


def _imagenes(instituciones):
    return (
        # Lo que está en revisión puede ser de otra persona: no sale.
        ReferenciaDicom.objects.filter(
            estado=ReferenciaDicom.Estado.CONFIRMADA, estudio__historia__ciudadano__institucion__in=instituciones)
        .select_related("estudio__historia__ciudadano", "estudio__informe_laboratorio").order_by("-id")
    )


# --------------------------------------------------------------------------- #
# Filtros
# --------------------------------------------------------------------------- #
def _por_matricula(qs, valor):
    sistema, marca, numero = valor.rpartition("|")
    if marca and sistema != f"{recursos.SISTEMA_LOCAL}:matricula":
        return qs.none()
    return qs.filter(legajo__matricula=numero.strip()) if numero.strip() else qs.none()


def _por_apellido(qs, valor):
    return qs.filter(apellido__icontains=valor.strip())


def _por_codigo(qs, valor):
    """`http://loinc.org|2345-7` o `2345-7`; la coma es «o»."""
    codigos = []
    for uno in valor.split(","):
        sistema, marca, codigo = uno.strip().rpartition("|")
        if codigo and (not marca or sistema == recursos_clinicos.LOINC):
            codigos.append(codigo)
    return qs.filter(loinc__codigo__in=codigos)


def _por_estado_pedido(qs, valor):
    pedidos = {e.strip() for e in valor.split(",")}
    return qs.filter(realizado__in=[hecho for hecho, estado in ((True, "completed"), (False, "active"))
                                    if estado in pedidos])


RECURSOS = {r.tipo: r for r in (
    Recurso("Practitioner", "legajoprofesional", "config_institucional", _profesionales,
            recursos_clinicos.practitioner, None, (("identifier", _por_matricula), ("family", _por_apellido))),
    Recurso("Condition", "historiaclinica", "historia_clinica", _antecedentes, recursos_clinicos.condition),
    Recurso("ServiceRequest", "estudio", "historia_clinica", _pedidos, recursos_clinicos.service_request,
            "historia", (("status", _por_estado_pedido),)),
    Recurso("Observation", "resultadolaboratorio", "historia_clinica", _resultados, recursos_clinicos.observation,
            "estudio__historia", (("code", _por_codigo),)),
    Recurso("DiagnosticReport", "resultadolaboratorio", "historia_clinica", _informes,
            recursos_clinicos.diagnostic_report, "historia"),
    Recurso("ImagingStudy", "referenciadicom", "historia_clinica", _imagenes, recursos_clinicos.imaging_study,
            "estudio__historia"),
)}


def _ciudadano_de(definicion, fila):
    if definicion.historia is None:
        return None
    for paso in filter(None, definicion.historia.split("__")):
        fila = getattr(fila, paso)
    return fila.ciudadano


# --------------------------------------------------------------------------- #
# Leer y buscar
# --------------------------------------------------------------------------- #
def _leer(request, definicion, pk):
    if (negado := _falta_capacidad(request, definicion.capacidad)) is not None:
        return negado
    # `isdigit` acepta «²», que después no se puede convertir a número.
    if not re.fullmatch(r"[0-9]{1,18}", pk):
        return _id_sin_forma(definicion.tipo, pk)
    fila = definicion.consulta(_instituciones(request, definicion.capacidad)).filter(pk=pk).first()
    if fila is None:
        # Igual si no existe o si es de otra institución: decirlo ya es informar.
        return _error(404, "not-found", f"No hay un recurso {definicion.tipo} con ese id.")
    registrar_acceso(
        request, AccesoClinico.Tipo.DETALLE, definicion.modelo, ciudadano=_ciudadano_de(definicion, fila),
        objeto_id=fila.pk, detalle=f"fhir {definicion.tipo}/read",
    )
    return _fhir(definicion.traducir(fila))


def _paciente_pedido(request, instituciones):
    """El paciente de `?patient=`, o None si no está al alcance."""
    referencia = re.fullmatch(r"(?:(?:.*/)?Patient/)?([0-9]{1,18})", request.query_params["patient"].strip())
    if not referencia:
        raise ParametroInvalido(
            "El parámetro patient tiene que ser el id numérico del Patient, solo o como Patient/<id>.")
    return Ciudadano.objects.filter(pk=referencia[1], institucion__in=instituciones).first()


def _buscar(request, definicion):
    if (negado := _falta_capacidad(request, definicion.capacidad)) is not None:
        return negado
    if (limitado := _limitado(request)) is not None:
        return limitado
    instituciones = _instituciones(request, definicion.capacidad)
    qs, paciente = definicion.consulta(instituciones), None
    if definicion.historia is not None and request.query_params.get("patient", "").strip():
        try:
            paciente = _paciente_pedido(request, instituciones)
        except ParametroInvalido as error:
            return _error(400, "value", str(error))
        camino = f"{definicion.historia}__ciudadano" if definicion.historia else "ciudadano"
        qs = qs.filter(**{camino: paciente}) if paciente else qs.none()
    for nombre, filtrar in definicion.filtros:
        if valor := request.query_params.get(nombre, "").strip():
            qs = filtrar(qs, valor)

    offset, count = _paginacion(request)
    total, filas = qs.count(), list(qs[offset:offset + count])
    _anotar_busqueda(request, definicion, paciente, filas, total)
    return _fhir(recursos.bundle(
        [definicion.traducir(f) for f in filas], total=total,
        enlaces=_enlaces(request, offset, count, len(filas), total),
        avisos=_aviso_ignorados(_ignorados(request, set(definicion.parametros))),
    ))


def _anotar_busqueda(request, definicion, paciente, filas, total):
    detalle = f"fhir {definicion.tipo}/search " + " ".join(
        f"{k}={v}" for k, v in sorted(request.query_params.items()))
    comun = dict(detalle=detalle, resultados=total)
    if paciente:
        # A nombre del paciente aunque no haya resultados: «no tiene» también es un dato.
        registrar_acceso(request, AccesoClinico.Tipo.LISTADO, definicion.modelo, ciudadano=paciente, **comun)
        return
    # Una línea por institución alcanzada, para que cada una vea la suya.
    alcanzadas = sorted({_ciudadano_de(definicion, f).institucion_id for f in filas}) \
        if definicion.historia is not None else []
    for institucion in alcanzadas or [None]:
        registrar_acceso(
            request, AccesoClinico.Tipo.LISTADO, definicion.modelo, institucion_id=institucion, **comun)


# Las escrituras llegan acá para contestar el rechazo en FHIR y no en el JSON de Django.
_METODOS = ["GET", "POST", "PUT", "PATCH", "DELETE"]


def vista_lectura(tipo):
    @fuera_del_openapi
    @api_view(_METODOS)
    @permission_classes([IsAuthenticated])
    def leer(request, pk):
        if request.method != "GET":
            return _solo_lectura()
        return _leer(request, RECURSOS[tipo], pk)
    return leer


def vista_busqueda(tipo):
    @fuera_del_openapi
    @api_view(_METODOS)
    @permission_classes([IsAuthenticated])
    def buscar(request):
        if request.method != "GET":
            return _solo_lectura()
        return _buscar(request, RECURSOS[tipo])
    return buscar
