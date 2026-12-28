"""Costos conocidos de las atenciones del mes, agregados sin volver a sumar el gasto.

El costo directo proviene de las imputaciones congeladas y de sus ajustes
aprobados. El compartido es la parte de gastos aprobados ya atribuida a esas
atenciones: explica ese mismo gasto, no es un costo adicional y no se suma a
los totales de gastos ni a los movimientos de dinero del mes.
"""
from collections import defaultdict
from datetime import date, datetime, time
from decimal import Decimal

from django.db.models import Count, Exists, F, Max, Min, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.accounts.models import Usuario
from apps.flujos.models import Flujo
from apps.instituciones.models import Area, EstadiaCama

from .internacion import Intervalo, a_horas, calcular_horas, limites_mes
from .models import (
    AjusteCosto,
    AtribucionReparto,
    ComponenteEsperadoHecho,
    ConcesionFinanciera,
    CostoOperativo,
    EstadoAprobacion,
    HechoAtencionCosteable,
    HechoCosteableOperativo,
    ImputacionCosto,
    PendienteCosteo,
    Prestacion,
    RepartoGasto,
    TrabajoReparto,
)
from .permisos import alcance_financiero_q

CENTAVO = Decimal("0.01")
SIN_AREA = "Institucional — sin área asignada"
AREA_NO_DISPONIBLE = "Área no disponible"
SIN_PRESTACION = "Sin prestación configurada"
SIN_FLUJO = "Sin flujo registrado"
SIN_PROFESIONAL = "Sin profesional registrado"
FLUJO_NO_DISPONIBLE = "Flujo no disponible"
PROFESIONAL_NO_DISPONIBLE = "Profesional no disponible"
ALCANCE = (
    "Costos conocidos de las atenciones completadas en el mes, según tus permisos. "
    "El directo incluye sólo componentes configurados y ajustes aprobados; el compartido "
    "es gasto aprobado ya atribuido, no un costo adicional. No es el costo total del "
    "paciente ni del hospital, y no se suma a gastos ni a pagos y cobros."
)


def rango_mes_local(inicio):
    """Mes económico como intervalo local semiabierto, igual que el listado."""
    fin = date(inicio.year + (inicio.month == 12), inicio.month % 12 + 1, 1)
    return (
        timezone.make_aware(datetime.combine(inicio, time.min)),
        timezone.make_aware(datetime.combine(fin, time.min)),
    )


def _conteo(modelo, campo="hecho", **filtros):
    """Cuenta por hecho sin unir colecciones: nunca multiplica importes."""
    relacionados = (
        modelo.objects.filter(**{campo: OuterRef("pk")}, **filtros)
        .order_by()
        .values(campo)
        .annotate(cantidad=Count("pk"))
        .values("cantidad")[:1]
    )
    return Coalesce(Subquery(relacionados), 0)


def _prestacion(campo="pk"):
    """Prestación congelada del hecho; los componentes esperados son su origen."""
    return Subquery(
        ComponenteEsperadoHecho.objects.filter(hecho=OuterRef(campo))
        .order_by("componente__prestacion_id")
        .values("componente__prestacion_id")[:1]
    )


def _incompletos(base):
    """Sin componentes congelados, con imputaciones faltantes o con pendientes abiertos."""
    return base.annotate(
        esperados=_conteo(ComponenteEsperadoHecho),
        imputados=_conteo(ImputacionCosto),
        abiertos=_conteo(PendienteCosteo, resuelto=False),
    ).exclude(esperados__gt=0, esperados=F("imputados"), abiertos=0)


def _fila():
    return {"atenciones": 0, "incompletas": 0, "directo": Decimal("0.00"), "compartido": Decimal("0.00")}


def _sumar(destino, clave, campo, valor):
    destino.setdefault(clave, _fila())[campo] += valor


def _reparto_vigente(reparto="reparto"):
    """Reparto sin versión posterior, como NOT EXISTS y no `reemplazado_por__isnull`.

    Ese filtro genera un LEFT JOIN que PostgreSQL estima en una fila: elige bucles
    anidados y vuelve a recorrer las atenciones del mes por cada atribución (#39).
    """
    return ~Exists(RepartoGasto.objects.filter(reemplaza=OuterRef(reparto)))


DIMENSIONES = ("area", "prestacion", "flujo", "profesional")


def _claves(hecho, prestacion):
    """Las cuatro dimensiones de una fuente; `hecho` es su camino hasta la atención.

    Flujo: el del nodo congelado en el hecho. Profesional: quien confirmó la
    atención (`autor`); no se infiere de otras fuentes ni se agrega paciente.
    """
    return {
        "por_area": F(f"{hecho}area_origen_id"),
        "por_prestacion": prestacion,
        "por_flujo": F(f"{hecho}nodo__version__flujo_id"),
        "por_profesional": F(f"{hecho}autor_id"),
    }


def _acumular(destinos, campo, filas):
    """Reparte cada fila en las cuatro dimensiones: la fuente se lee una sola vez."""
    for fila in filas:
        for dimension in DIMENSIONES:
            _sumar(destinos[dimension], fila[f"por_{dimension}"], campo, fila["valor"])


def _presentar(destino, nombres, campo, sin_asignar, no_disponible=AREA_NO_DISPONIBLE):
    filas = [
        {
            campo: clave,
            "nombre": nombres.get(clave, sin_asignar if clave is None else no_disponible),
            "atenciones": valores["atenciones"],
            "incompletas": valores["incompletas"],
            "directo_conocido": str(valores["directo"].quantize(CENTAVO)),
            "compartido_conocido": str(valores["compartido"].quantize(CENTAVO)),
        }
        for clave, valores in destino.items()
    ]
    return sorted(filas, key=lambda f: (f["nombre"], f[campo] or 0))


NOMBRES_FUENTE = {
    "atencion": "Atenciones completadas",
    HechoCosteableOperativo.Fuente.FARMACIA: "Consumo de farmacia (precio promedio ponderado)",
    HechoCosteableOperativo.Fuente.ESTUDIO: "Estudios",
    HechoCosteableOperativo.Fuente.TRASLADO: "Traslados",
}


def resumir_operativos(operativos, atenciones):
    """Costo conocido por fuente (#11) y detalle de farmacia con el costo unitario aplicado.

    `atenciones` es la fila ya calculada de las atenciones completadas, para
    que el usuario vea las cuatro fuentes juntas. Cada hecho operativo cuenta
    una vez; sin costo calculado es «sin valor» (nunca $0 implícito). Son
    totales aparte: no se suman a `directo_conocido` ni al compartido.
    """
    ids = operativos.values("pk")
    base = HechoCosteableOperativo.objects.filter(pk__in=ids)
    hechos = {f["fuente"]: f["n"] for f in base.order_by().values("fuente").annotate(n=Count("pk"))}
    costeados = {
        f["hecho__fuente"]: (f["n"], f["total"])
        for f in CostoOperativo.objects.filter(hecho__in=ids).order_by().values("hecho__fuente")
        .annotate(n=Count("pk"), total=Sum("importe"))
    }
    filas = [{
        "fuente": "atencion", "nombre": NOMBRES_FUENTE["atencion"],
        "hechos": atenciones["hechos"], "sin_valor": atenciones["sin_valor"],
        "costo_conocido": atenciones["costo_conocido"],
    }]
    total = Decimal("0.00")
    for fuente in HechoCosteableOperativo.Fuente.values:
        n, suma = costeados.get(fuente, (0, Decimal("0.00")))
        total += suma
        filas.append({
            "fuente": fuente, "nombre": NOMBRES_FUENTE[fuente], "hechos": hechos.get(fuente, 0),
            "sin_valor": hechos.get(fuente, 0) - n, "costo_conocido": str(suma.quantize(CENTAVO)),
        })
    insumos = {}
    for f in base.filter(fuente=HechoCosteableOperativo.Fuente.FARMACIA).order_by().values("referencia_id", "descripcion").annotate(
        consumos=Count("pk"), unidades=Sum("cantidad"),
    ):
        insumos[(f["referencia_id"], f["descripcion"])] = {
            "insumo": f["referencia_id"], "nombre": f["descripcion"], "consumos": f["consumos"],
            "unidades": f["unidades"], "unidades_valuadas": Decimal("0"), "costo_conocido": Decimal("0.00"),
        }
    for f in CostoOperativo.objects.filter(
        hecho__in=ids, hecho__fuente=HechoCosteableOperativo.Fuente.FARMACIA,
    ).order_by().values("hecho__referencia_id", "hecho__descripcion").annotate(
        unidades=Sum("hecho__cantidad"), total=Sum("importe"),
    ):
        fila = insumos[(f["hecho__referencia_id"], f["hecho__descripcion"])]
        fila["unidades_valuadas"], fila["costo_conocido"] = f["unidades"], f["total"]
    farmacia = []
    for fila in sorted(insumos.values(), key=lambda x: (x["nombre"], x["insumo"] or 0)):
        valuadas = fila["unidades_valuadas"]
        farmacia.append({
            "insumo": fila["insumo"], "nombre": fila["nombre"], "consumos": fila["consumos"],
            "unidades": str(fila["unidades"].quantize(Decimal("1"))),
            "unidades_sin_valor": str((fila["unidades"] - valuadas).quantize(Decimal("1"))),
            "costo_conocido": str(fila["costo_conocido"].quantize(CENTAVO)),
            # Costo unitario efectivo = importe / unidades valuadas: el promedio
            # ponderado aplicado en esos consumos, a 4 decimales.
            "costo_unitario_aplicado": (
                str((fila["costo_conocido"] / valuadas).quantize(Decimal("0.0001"))) if valuadas else None
            ),
        })
    return {
        "por_fuente": filas,
        "costo_operativo_conocido": str(total.quantize(CENTAVO)),
        "farmacia_por_insumo": farmacia,
    }


def operativos_en_alcance(usuario, institucion, periodo, area=None, area_sin_asignar=False):
    """Hechos operativos del mes visibles para el usuario (mismo alcance que las atenciones)."""
    desde, hasta = rango_mes_local(periodo)
    consulta = HechoCosteableOperativo.objects.filter(
        institucion_id=institucion, ocurrida_en__gte=desde, ocurrida_en__lt=hasta,
    ).filter(alcance_financiero_q(
        usuario, ConcesionFinanciera.Accion.VER_COSTOS, institucion_path="institucion_id",
        area_path="area_origen_id", sensible_path=None,
    ))
    if area is not None:
        consulta = consulta.filter(area_origen_id=area)
    elif area_sin_asignar:
        consulta = consulta.filter(area_origen_id__isnull=True)
    return consulta


def resumir_costos(hechos, institucion, periodo, area=None, operativos=None):
    """Totales y desgloses del mes; devuelve también los grupos de auditoría."""
    ids = hechos.values("pk")
    base = HechoAtencionCosteable.objects.filter(pk__in=ids)
    destinos = {dimension: {} for dimension in DIMENSIONES}
    por_area, por_prestacion, por_flujo, por_profesional = (destinos[d] for d in DIMENSIONES)
    grupos = defaultdict(int)
    # Una sola consulta resuelve las atenciones y la evidencia de auditoría.
    conteos = list(
        base.order_by().values(
            **_claves("", _prestacion()),
            sensible_componente=Exists(ComponenteEsperadoHecho.objects.filter(hecho=OuterRef("pk"), sensible=True)),
            sensible_reparto=Exists(AtribucionReparto.objects.filter(
                _reparto_vigente(), hecho=OuterRef("pk"), reparto__gasto__sensible=True,
            )),
        ).annotate(valor=Count("pk"))
    )
    for fila in conteos:
        sensible = fila["sensible_componente"] or fila["sensible_reparto"]
        grupos[(institucion, fila["por_area"], sensible, periodo)] += fila["valor"]
    _acumular(destinos, "atenciones", conteos)
    _acumular(destinos, "incompletas", (
        _incompletos(base).order_by().values(**_claves("", _prestacion())).annotate(valor=Count("pk"))
    ))
    _acumular(destinos, "directo", (
        ImputacionCosto.objects.filter(hecho__in=ids).order_by()
        .values(**_claves("hecho__", F("componente__prestacion_id"))).annotate(valor=Sum("importe"))
    ))
    _acumular(destinos, "directo", (
        AjusteCosto.objects.filter(imputacion__hecho__in=ids, estado=EstadoAprobacion.APROBADO).order_by()
        .values(**_claves("imputacion__hecho__", F("imputacion__componente__prestacion_id"))).annotate(valor=Sum("importe"))
    ))
    compartido = (
        AtribucionReparto.objects.filter(_reparto_vigente(), hecho__in=ids).order_by()
        .values(**_claves("hecho__", _prestacion("hecho"))).annotate(centavos=Sum("importe_centavos"))
    )
    _acumular(destinos, "compartido", ({**fila, "valor": Decimal(fila["centavos"]) / 100} for fila in compartido))
    flujos = dict(Flujo.objects.filter(pk__in=[c for c in por_flujo if c is not None]).values_list("pk", "titulo"))
    profesionales = {
        u.pk: u.nombre_completo or u.email
        for u in Usuario.objects.filter(pk__in=[c for c in por_profesional if c is not None])
    }
    areas = dict(Area.objects.filter(pk__in=[c for c in por_area if c is not None]).values_list("pk", "nombre"))
    prestaciones = dict(Prestacion.objects.filter(pk__in=[c for c in por_prestacion if c is not None]).values_list("pk", "nombre"))
    trabajos = TrabajoReparto.objects.filter(
        gasto__institucion_id=institucion, gasto__periodo_economico=periodo,
        gasto__reemplazado_por__isnull=True, revision__gt=F("revision_procesada"),
    )
    if area is not None:
        trabajos = trabajos.filter(gasto__area_id=area)
    totales = {
        campo: sum((valores[campo] for valores in por_area.values()), inicial)
        for campo, inicial in (("atenciones", 0), ("incompletas", 0), ("directo", Decimal("0.00")), ("compartido", Decimal("0.00")))
    }
    por_fuente = None
    if operativos is not None:
        por_fuente = resumir_operativos(operativos, {
            "hechos": totales["atenciones"], "sin_valor": totales["incompletas"],
            "costo_conocido": str(totales["directo"].quantize(CENTAVO)),
        })
        for fila in operativos.order_by().values("area_origen_id").annotate(n=Count("pk")):
            grupos[(institucion, fila["area_origen_id"], False, periodo)] += fila["n"]
    datos = {
        **(por_fuente or {}),
        "atenciones": totales["atenciones"],
        "atenciones_incompletas": totales["incompletas"],
        "directo_conocido": str(totales["directo"].quantize(CENTAVO)),
        "compartido_conocido": str(totales["compartido"].quantize(CENTAVO)),
        "ajustes_pendientes": AjusteCosto.objects.filter(
            imputacion__hecho__in=ids, estado=EstadoAprobacion.PENDIENTE,
        ).count(),
        "reparto_actualizando": trabajos.exists(),
        "agrupaciones": {
            "area": _presentar(por_area, areas, "area", SIN_AREA),
            "prestacion": _presentar(por_prestacion, prestaciones, "prestacion", SIN_PRESTACION),
            "flujo": _presentar(por_flujo, flujos, "flujo", SIN_FLUJO, FLUJO_NO_DISPONIBLE),
            "profesional": _presentar(por_profesional, profesionales, "profesional", SIN_PROFESIONAL, PROFESIONAL_NO_DISPONIBLE),
        },
        "moneda": "ARS",
        "alcance": ALCANCE,
    }
    return datos, dict(grupos)


ALCANCE_CASO = (
    "Costos conocidos de las atenciones completadas y de los consumos registrados, de todos los meses y "
    "según tus permisos: puede haber otros fuera de tu acceso. El directo, el compartido y el operativo se "
    "leen por separado. El compartido explica gasto ya aprobado, no es un costo adicional. No es el costo "
    "total del caso ni del paciente y no incluye cobros ni pagos."
)


def resumir_costo_conocido(hechos, operativos):
    """Costo conocido de un caso o paciente, ya recortado al alcance del usuario.

    Sin importe conocido devuelve nulo, nunca cero. No publica un total común:
    faltan fuentes por integrar y el compartido no es un costo adicional.
    """
    ids = hechos.values("pk")
    base = HechoAtencionCosteable.objects.filter(pk__in=ids)
    totales = base.aggregate(n=Count("pk"), primera=Min("ocurrida_en"), ultima=Max("ocurrida_en"))
    directo = ImputacionCosto.objects.filter(hecho__in=ids).aggregate(t=Sum("importe"))["t"]
    ajustes = AjusteCosto.objects.filter(imputacion__hecho__in=ids)
    if directo is not None:
        directo += ajustes.filter(estado=EstadoAprobacion.APROBADO).aggregate(t=Sum("importe"))["t"] or 0
    actualizando = hechos.filter(reparto_actualizando=True).exists()
    centavos = None if actualizando else (
        AtribucionReparto.objects.filter(_reparto_vigente(), hecho__in=ids).aggregate(t=Sum("importe_centavos"))["t"]
    )
    importe = lambda valor: None if valor is None else str(valor.quantize(CENTAVO))
    fuentes = {
        f["fuente"]: f for f in operativos.order_by().values("fuente")
        .annotate(n=Count("pk"), valuados=Count("costo"), total=Sum("costo__importe"))
    }
    casos = set(base.exclude(caso=None).values_list("caso_id", flat=True))
    casos.update(operativos.exclude(caso=None).values_list("caso_id", flat=True))
    return {
        "casos": len(casos), "atenciones": totales["n"], "atenciones_incompletas": _incompletos(base).count(),
        "primera_atencion": totales["primera"], "ultima_atencion": totales["ultima"],
        "directo_conocido": importe(directo),
        "ajustes_pendientes": ajustes.filter(estado=EstadoAprobacion.PENDIENTE).count(),
        "compartido_conocido": None if centavos is None else importe(Decimal(centavos) / 100),
        "reparto_actualizando": actualizando,
        "operativos": [{
            "fuente": fuente, "nombre": NOMBRES_FUENTE[fuente], "hechos": fila["n"],
            "sin_valor": fila["n"] - fila["valuados"], "costo_conocido": importe(fila["total"]),
        } for fuente in HechoCosteableOperativo.Fuente.values if (fila := fuentes.get(fuente))],
        "total_es_completo": False, "moneda": "ARS", "alcance": ALCANCE_CASO,
    }


def horas_internacion(usuario, institucion, periodo, area=None, desde=None, ahora=None):
    """
    Base temporal del mes por área: horas de internación, sin importes ni pacientes.

    Se calcula sobre todas las estadías de la institución (así un caso que pasa por
    áreas con permisos distintos no se cuenta dos veces) y recién después se
    recorta a las áreas que el usuario puede ver. No son costos ni asignaciones.
    """
    inicio, fin = limites_mes(periodo)
    ahora = ahora or timezone.now()
    corte = min(ahora, fin)
    estadias = EstadiaCama.objects.filter(
        cama__area__institucion_id=institucion, desde__lt=corte,
    ).filter(Q(hasta__isnull=True) | Q(hasta__gt=max(inicio, desde) if desde else inicio)).values_list(
        "cama__area_id", "caso_id", "desde", "hasta",
    )
    resultado = calcular_horas([Intervalo(*fila) for fila in estadias], inicio, fin, ahora, desde=desde)
    visibles = Area.objects.filter(institucion_id=institucion).filter(
        alcance_financiero_q(usuario, ConcesionFinanciera.Accion.VER_COSTOS, institucion_path="institucion_id",
                             area_path="id", sensible_path=None),
    )
    if area is not None:
        visibles = visibles.filter(pk=area)
    nombres = dict(visibles.values_list("pk", "nombre"))
    filas = [
        {
            "area": pk, "nombre": nombres[pk], "horas": str(a_horas(minutos)),
            "estadias_abiertas": resultado.abiertas.get(pk, 0),
        }
        for pk, minutos in resultado.por_clave.items() if pk in nombres
    ]
    filas.sort(key=lambda fila: (fila["nombre"], fila["area"]))
    return {
        "periodo_economico": periodo,
        "corte": corte,
        "desde": desde,
        "total_horas": str(a_horas(sum(minutos for pk, minutos in resultado.por_clave.items() if pk in nombres))),
        "estadias_abiertas": sum(fila["estadias_abiertas"] for fila in filas),
        "por_area": filas,
        "alcance": "Tiempo de internación por área; es una base temporal, no un costo ni un reparto.",
    }
