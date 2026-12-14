"""Cierres explícitos: conservan identidades, decisiones y obligaciones anteriores."""
from datetime import datetime, time

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Case, CharField, F, Q, Value, When
from django.utils import timezone

from . import fin_cobertura
from .models import Afiliado, Convenio, Financiador, HistorialAfiliacion, Plan
from .permisos import superusuario, requerir_financiador, requerir_hospital
from .services import auditar


def convenios_vigentes(corte=None):
    corte = corte or timezone.now()
    # Los activos anteriores a esta entrega pueden no tener fecha de aceptación.
    # Un nuevo convenio siempre la registra; cerrar no borra su intervalo anterior.
    return Convenio.objects.filter(estado__in=["activo", "finalizado"]).filter(
        Q(aceptado_en__isnull=True) | Q(aceptado_en__lte=corte),
        Q(cerrado_en__isnull=True) | Q(cerrado_en__gt=corte),
    )


def convenio_aplicable(financiador_id, institucion_id, corte, bloquear=False):
    qs = convenios_vigentes(corte).filter(financiador_id=financiador_id, institucion_id=institucion_id)
    if bloquear:
        qs = qs.select_for_update()
    return qs.order_by("-aceptado_en", "-pk").first()


def _cortada_por_titular(afiliado, fecha):
    """A familiar whose titular is finalized with a computed end is covered only through it (#216).

    "Grupo familiar: mantiene la misma cobertura que el titular durante la extensión."
    Derived at read time: nothing is written to the familiar, so reactivating the
    titular restores it, and a titular finalized without rules (no computed end)
    leaves the familiar unchanged. Only a titular of the same financiador counts,
    as in the padrón (`nombre_titular_padron`).
    """
    if afiliado.titular_id is None:
        return False
    titular = afiliado.titular
    return (titular.financiador_id == afiliado.financiador_id and titular.finalizado_en is not None
            and titular.fin_prestacional is not None and fecha > titular.fin_prestacional)


def _finalizada(afiliado, fecha):
    """Finalized and past its end of coverage; the one place the python twins decide it."""
    propia = afiliado.finalizado_en is not None and (afiliado.fin_prestacional is None or fecha > afiliado.fin_prestacional)
    return propia or _cortada_por_titular(afiliado, fecha)


def _q_finalizada(fecha, prefijo=""):
    """ORM twin of `_finalizada`. The titular columns are only compared when set,
    so a missing titular (NULL join) never matches, also under negation."""
    propia = Q(**{f"{prefijo}finalizado_en__isnull": False}) & (Q(**{f"{prefijo}fin_prestacional__isnull": True}) | Q(**{f"{prefijo}fin_prestacional__lt": fecha}))
    t = f"{prefijo}titular__"
    por_titular = Q(**{f"{t}financiador_id": F(f"{prefijo}financiador_id"), f"{t}finalizado_en__isnull": False,
                       f"{t}fin_prestacional__isnull": False, f"{t}fin_prestacional__lt": fecha})
    return propia | por_titular


def tiene_cobertura(afiliado, fecha=None):
    """Single coverage decision for an affiliate on `fecha` (#216).

    Returns `(bool, motivo)`. `motivo` is a stable code; the first failing
    condition wins, in this order:
    "sin_cobertura" (administrative record only), "finalizada" (finalized and
    `fecha` after `fin_prestacional`, or no `fin_prestacional` at all; or a
    familiar after its titular's computed `fin_prestacional`), "futura"
    (`desde` after `fecha`), "financiador_inactivo"; otherwise "vigente".
    A finalized affiliate stays covered through its computed `fin_prestacional`
    (#321); a financiador without end-of-coverage rules has none (S9).
    The affiliate's own state goes first and the payer last, so the
    financiador is only loaded when the affiliate itself would be covered.
    Historical evaluation (`cobertura_historica`, cobros) does not use this.
    """
    fecha = fecha or timezone.localdate()
    if not afiliado.cobertura_habilitada:
        return False, "sin_cobertura"
    if _finalizada(afiliado, fecha):
        return False, "finalizada"
    if afiliado.desde > fecha:
        return False, "futura"
    if not afiliado.financiador.activo:
        return False, "financiador_inactivo"
    return True, "vigente"


def q_cobertura(fecha=None, prefijo=""):
    """ORM equivalent of `tiene_cobertura`; `prefijo` is e.g. "afiliado__".

    A finalized affiliate is covered iff `fin_prestacional` is set and `fecha <= fin_prestacional`;
    a familiar whose titular is finalized with a computed end is covered only through it.
    """
    fecha = fecha or timezone.localdate()
    return Q(**{f"{prefijo}cobertura_habilitada": True, f"{prefijo}desde__lte": fecha, f"{prefijo}financiador__activo": True}) & ~_q_finalizada(fecha, prefijo)


def derecho_padron(afiliado, fecha=None):
    """Padrón label for an affiliate; `"vigentes"` exactly when `tiene_cobertura` is true.

    The label order (finalizadas, administrativas, futuras, financiador_inactivo)
    predates the rule and differs from the `tiene_cobertura` motivo order only
    for which label wins; it never changes who is covered. Needs the
    financiador loaded (select_related) to avoid one query per row.
    """
    fecha = fecha or timezone.localdate()
    if _finalizada(afiliado, fecha):
        return "finalizadas"
    if not afiliado.cobertura_habilitada:
        return "administrativas"
    if afiliado.desde > fecha:
        return "futuras"
    if not afiliado.financiador.activo:
        return "financiador_inactivo"
    return "vigentes"


def expr_derecho_padron(fecha=None):
    """ORM equivalent of `derecho_padron`, for annotating and filtering the padrón."""
    fecha = fecha or timezone.localdate()
    return Case(
        When(_q_finalizada(fecha), then=Value("finalizadas")),
        When(cobertura_habilitada=False, then=Value("administrativas")),
        When(desde__gt=fecha, then=Value("futuras")),
        When(financiador__activo=False, then=Value("financiador_inactivo")),
        default=Value("vigentes"), output_field=CharField(),
    )


def fin_cobertura_visible(afiliado, fecha=None, descripciones=None):
    """End of coverage to show for an affiliate, or None (#216, S2/S4).

    Its own computed `fin_prestacional` when finalized (origen "regla", "defecto"
    or "titular" when inherited at its baja), and for a familiar the titular's
    computed end derived at read time (origen "grupo_familiar"); the earliest
    wins. The motivo shown is the one whose rule produced the date. The
    financiador-informed fields (`fin_prestacional_informado`, `motivo_baja`) are
    not used. `descripciones` maps tabla 02 codes to descriptions.
    """
    fecha = fecha or timezone.localdate()
    titular = afiliado.titular if afiliado.titular_id else None
    if titular is not None and titular.financiador_id != afiliado.financiador_id:
        titular = None
    candidatos = []
    if afiliado.finalizado_en is not None and afiliado.fin_prestacional is not None:
        origen = afiliado.fin_prestacional_origen or "regla"
        candidatos.append((afiliado.fin_prestacional, origen, titular if origen == "titular" and titular is not None else afiliado))
    if titular is not None and titular.finalizado_en is not None and titular.fin_prestacional is not None:
        candidatos.append((titular.fin_prestacional, "grupo_familiar", titular))
    if not candidatos:
        return None
    fin, origen, fuente = min(candidatos, key=lambda c: c[0])
    return {
        "fecha": fin.isoformat(), "origen": origen,
        "motivo_baja_codigo": fuente.motivo_baja_codigo, "motivo_notificado": fuente.motivo_notificado,
        "motivo_descripcion": (descripciones or {}).get(fuente.motivo_baja_codigo, ""),
        "cubierto_hoy": tiene_cobertura(afiliado, fecha)[0],
        "titular": {"id": titular.pk, "nombre": titular.nombre} if origen in ("titular", "grupo_familiar") and titular is not None else None,
    }


def descripciones_motivos(financiador_id):
    """Tabla 02 code → description for a financiador (one query)."""
    from .models import CodigoFinanciador
    return dict(CodigoFinanciador.objects.filter(financiador_id=financiador_id, tabla=fin_cobertura.TABLA_MOTIVOS).values_list("codigo", "descripcion"))


def afiliados_vigentes():
    return Afiliado.objects.filter(q_cobertura())


def _motivo(valor):
    valor = valor.strip()
    if not valor or len(valor) > 255:
        raise ValidationError("Registrá un motivo de hasta 255 caracteres.")
    return valor


def _permiso_convenio(usuario, convenio, origen):
    if origen == "financiador":
        requerir_financiador(usuario, convenio.financiador_id, admin=True)
    else:
        requerir_hospital(usuario, convenio.institucion_id, "configurar_cobros")


@transaction.atomic
def proponer_convenio(*, usuario, financiador, institucion, origen):
    # Serializa las propuestas del mismo par, incluso antes de que exista la fila.
    Financiador.objects.select_for_update().get(pk=financiador.pk, activo=True)
    obj = Convenio(financiador=financiador, institucion=institucion, creado_por=usuario, propuesto_por=origen)
    _permiso_convenio(usuario, obj, origen)
    if Convenio.objects.filter(financiador=financiador, institucion=institucion, estado__in=["activo", "propuesto"]).exists():
        raise ValidationError("Ya existe un convenio activo o una propuesta pendiente con este hospital.")
    if origen == "financiador" and superusuario(usuario):
        obj.propuesto_por, obj.estado = "plataforma", "activo"
        obj.aceptado_por, obj.aceptado_en = usuario, timezone.now()
    obj.save()
    auditar(usuario, "proponer_convenio", obj.pk, financiador=financiador, institucion=institucion)
    return obj


@transaction.atomic
def aceptar_convenio(*, usuario, convenio, origen):
    obj = Convenio.objects.select_for_update().get(pk=convenio.pk)
    _permiso_convenio(usuario, obj, origen)
    contraparte = "hospital" if origen == "financiador" else "financiador"
    if obj.propuesto_por != contraparte and not superusuario(usuario):
        raise ValidationError("La aceptación corresponde a la otra parte del convenio.")
    if obj.estado != "propuesto":
        raise ValidationError("Sólo se puede aceptar una propuesta pendiente. Un convenio cerrado no se reactiva.")
    obj.estado, obj.aceptado_por, obj.aceptado_en = "activo", usuario, timezone.now()
    obj.save(update_fields=["estado", "aceptado_por", "aceptado_en"])
    auditar(usuario, "aceptar_convenio", obj.pk, financiador=obj.financiador, institucion=obj.institucion)
    return obj


@transaction.atomic
def cerrar_convenio(*, usuario, convenio, origen, motivo, rechazar=False):
    obj = Convenio.objects.select_for_update().get(pk=convenio.pk)
    _permiso_convenio(usuario, obj, origen)
    motivo = _motivo(motivo)
    destino = "rechazado" if rechazar else "finalizado"
    if rechazar and obj.propuesto_por == origen and not superusuario(usuario):
        raise ValidationError("El rechazo corresponde a la otra parte de la propuesta.")
    if obj.estado == destino and obj.motivo_cierre == motivo:
        return obj
    if obj.estado != ("propuesto" if rechazar else "activo"):
        raise ValidationError("Sólo se rechazan propuestas pendientes o se cierran convenios activos.")
    obj.estado, obj.cerrado_en, obj.cerrado_por, obj.motivo_cierre = destino, timezone.now(), usuario, motivo
    obj.save(update_fields=["estado", "cerrado_en", "cerrado_por", "motivo_cierre"])
    auditar(usuario, "rechazar_convenio" if rechazar else "cerrar_convenio", obj.pk, financiador=obj.financiador, institucion=obj.institucion, motivo=motivo)
    return obj


@transaction.atomic
def editar_plan(*, usuario, plan, nombre, activo, motivo, tipo=None):
    plan = Plan.objects.select_for_update().get(pk=plan.pk)
    requerir_financiador(usuario, plan.financiador_id, admin=True)
    motivo = _motivo(motivo)
    if not nombre.strip():
        raise ValidationError("Indicá el nombre del plan.")
    plan.nombre, plan.activo = nombre.strip(), activo
    if tipo is not None:
        plan.tipo = tipo
    plan.full_clean()
    plan.save(update_fields=["nombre", "activo", "tipo"])
    auditar(usuario, "editar_plan", plan.pk, financiador=plan.financiador, motivo=motivo)
    return plan


def _historial(afiliado, usuario, tipo, motivo, desde=None, origen="manual", lote=None, cambios=None):
    HistorialAfiliacion.objects.create(
        afiliado=afiliado, numero=afiliado.numero, documento=afiliado.documento,
        plan=afiliado.plan, desde=desde or timezone.localdate(), registrado_por=usuario, tipo=tipo, motivo=motivo,
        origen=origen, lote=lote, cambios=cambios or {},
    )


def _cambios_baja(afiliado):
    """What a finalización set besides the close itself: tabla 02 code, motivo notificado and computed end (S3)."""
    cambios = {campo: {"anterior": "", "nuevo": getattr(afiliado, campo)} for campo in ("motivo_baja_codigo", "motivo_notificado") if getattr(afiliado, campo)}
    if afiliado.fin_prestacional is not None:
        cambios["fin_prestacional"] = {"anterior": None, "nuevo": afiliado.fin_prestacional.isoformat()}
    return cambios


def _fecha_pasada(valor, texto):
    if valor is not None and valor > timezone.localdate():
        raise ValidationError(texto)
    return valor


def _dia(instante):
    return timezone.localtime(instante).date()


def _fin_heredado(afiliado, baja):
    """Fin del titular cuando la baja del familiar cae dentro de la extensión del titular (S5/S16)."""
    t = afiliado.titular
    if t and t.finalizado_en and t.fin_prestacional and _dia(t.finalizado_en) <= baja <= t.fin_prestacional:
        return t
    return None


def _propagar_a_familiares(titular):
    """Los familiares ya dados de baja dentro de la extensión del titular heredan su fin (S5/S16)."""
    desde = _dia(titular.finalizado_en)
    for f in Afiliado.objects.select_for_update().filter(titular=titular, finalizado_en__isnull=False).exclude(fin_prestacional_origen=""):
        if desde <= _dia(f.finalizado_en) <= titular.fin_prestacional:
            f.fin_prestacional, f.fin_prestacional_regla_id, f.fin_prestacional_origen = titular.fin_prestacional, titular.fin_prestacional_regla_id, "titular"
            f.save(update_fields=["fin_prestacional", "fin_prestacional_regla", "fin_prestacional_origen"])


@transaction.atomic
def finalizar_afiliacion(*, usuario, afiliado, motivo, fecha=None, origen="manual", lote=None, motivo_codigo="", motivo_notificado=""):
    """Sin `fecha` cierra ahora. Con `fecha` (fin administrativo informado por el
    financiador, p. ej. FECBAJ) la cobertura termina al cierre local de ese día.

    Si el financiador tiene reglas de fin de cobertura (#321) calcula y guarda el
    fin prestacional con la regla aplicada a partir del código de motivo (tabla 02);
    el motivo 20 exige `motivo_notificado`. Sin reglas conserva el comportamiento
    anterior: finalizada = sin cobertura. Un familiar hereda la extensión del titular."""
    afiliado = Afiliado.objects.select_for_update().get(pk=afiliado.pk)
    requerir_financiador(usuario, afiliado.financiador_id, escritura=True)
    motivo = _motivo(motivo)
    fecha = _fecha_pasada(fecha, "La fecha de baja no puede ser futura.")
    if afiliado.finalizado_en:
        if afiliado.motivo_finalizacion == motivo:
            return afiliado
        raise ValidationError("La afiliación ya está finalizada. Su cierre anterior se conserva.")
    cierre = timezone.now() if fecha is None else timezone.make_aware(datetime.combine(fecha, time(23, 59, 59)))
    baja = fecha or timezone.localdate()
    afiliado.motivo_baja_codigo, afiliado.motivo_notificado = fin_cobertura.normalizar_codigo(motivo_codigo), fin_cobertura.normalizar_codigo(motivo_notificado)
    campos = ["finalizado_en", "finalizado_por", "motivo_finalizacion", "revision", "motivo_baja_codigo", "motivo_notificado"]
    con_reglas = fin_cobertura.tiene_reglas(afiliado.financiador_id)
    if con_reglas:
        regimen = afiliado.regimen or (afiliado.titular.regimen if afiliado.titular_id else "")
        fin, regla, origen_fin = fin_cobertura.calcular_fin(financiador_id=afiliado.financiador_id, fecha=baja, motivo=afiliado.motivo_baja_codigo,
                                                           regimen=regimen, motivo_notificado=afiliado.motivo_notificado)
        titular = _fin_heredado(afiliado, baja)
        if titular:
            fin, regla, origen_fin = titular.fin_prestacional, titular.fin_prestacional_regla, "titular"
        afiliado.fin_prestacional, afiliado.fin_prestacional_regla, afiliado.fin_prestacional_origen = fin, regla, origen_fin
        campos += ["fin_prestacional", "fin_prestacional_regla", "fin_prestacional_origen"]
    afiliado.finalizado_en, afiliado.finalizado_por, afiliado.motivo_finalizacion = cierre, usuario, motivo
    afiliado.revision += 1
    afiliado.save(update_fields=campos)
    if con_reglas:
        _propagar_a_familiares(afiliado)
    _historial(afiliado, usuario, "finalizacion", motivo, fecha, origen, lote, cambios=_cambios_baja(afiliado))
    auditar(usuario, "finalizar_afiliacion", afiliado.pk, financiador=afiliado.financiador, motivo=motivo)
    return afiliado


@transaction.atomic
def reactivar_afiliacion(*, usuario, afiliado, plan, motivo, desde=None, origen="manual", lote=None):
    """Sin `desde` la vigencia nueva empieza hoy; con `desde` (FECING del reingreso), en esa fecha."""
    afiliado = Afiliado.objects.select_for_update().get(pk=afiliado.pk)
    requerir_financiador(usuario, afiliado.financiador_id, escritura=True)
    motivo = _motivo(motivo)
    desde = _fecha_pasada(desde, "La fecha de reingreso no puede ser futura.")
    if not afiliado.finalizado_en:
        raise ValidationError("La afiliación ya está vigente.")
    if plan:
        plan = Plan.objects.select_for_update().get(pk=plan.pk)
        if plan.financiador_id != afiliado.financiador_id or not plan.activo:
            raise ValidationError("Elegí un plan activo del financiador.")
    afiliado.plan, afiliado.desde = plan, desde or timezone.localdate()
    afiliado.finalizado_en, afiliado.finalizado_por, afiliado.motivo_finalizacion = None, None, ""
    afiliado.fin_prestacional, afiliado.fin_prestacional_regla, afiliado.fin_prestacional_origen = None, None, ""
    afiliado.motivo_baja_codigo = afiliado.motivo_notificado = ""
    afiliado.revision += 1
    afiliado.save(update_fields=["plan", "desde", "finalizado_en", "finalizado_por", "motivo_finalizacion", "revision",
                                 "fin_prestacional", "fin_prestacional_regla", "fin_prestacional_origen", "motivo_baja_codigo", "motivo_notificado"])
    _historial(afiliado, usuario, "reactivacion", motivo, afiliado.desde, origen, lote)
    auditar(usuario, "reactivar_afiliacion", afiliado.pk, financiador=afiliado.financiador, motivo=motivo)
    return afiliado
