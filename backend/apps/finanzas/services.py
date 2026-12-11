import hashlib
import json
import logging
from datetime import date, datetime, time
from decimal import Decimal

from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, UniqueConstraint
from django.utils import timezone

from apps.accounts.models import Membresia
from apps.instituciones.models import EstadiaCama
from apps.simulacion.contexto import autor_real

from .models import AjusteCosto, AjusteGasto, AtribucionReparto, CoberturaActividadCosteable, ComponenteEsperadoHecho, ConceptoGasto, ConcesionFinanciera, CorreccionSnapshotCosteo, DefinicionComponente, EstadoAprobacion, ExpectativaGasto, Gasto, HechoAtencionCosteable, ImputacionCosto, IndicacionCargaGasto, PendienteCosteo, Prestacion, ReglaRepartoActividad, RepartoGasto, ValorComponente
from .internacion import Intervalo, calcular_horas, limites_mes
from .permisos import concesiones_financieras_en_alcance, tiene_concesion_financiera
from .procesamiento import solicitar_en_area, solicitar_reparto


logger = logging.getLogger(__name__)


def registrar_atencion_completada(caso, nodo, evento, autor=None):
    """Crea una vez el hecho económico para el evento clínico ya confirmado."""
    from apps.financiadores.cobros import contexto_cobertura
    try:
        with transaction.atomic():
            contexto_financiero = contexto_cobertura(caso, nodo)
    except Exception as error:
        # El hecho conserva una tarea pendiente; jamás convertir un fallo de
        # cobertura en deuda legada ni deshacer el evento asistencial.
        contexto_financiero = {"pendiente": True}
        logger.error("No se pudo capturar contexto de cobertura del evento %s (%s).", evento.pk, type(error).__name__)
    hecho, creado = HechoAtencionCosteable.objects.get_or_create(
        evento_origen_id=evento.id,
        defaults={
            "institucion": caso.institucion,
            "caso": caso,
            "caso_origen_id": caso.id,
            "ciudadano": caso.ciudadano,
            "ciudadano_origen_id": caso.ciudadano_id,
            "evento": evento,
            "nodo": nodo,
            "nodo_origen_id": nodo.id,
            "area": caso.area_actual,
            "area_origen_id": caso.area_actual_id,
            "autor": autor,
              "ocurrida_en": timezone.now(),
              "cobertura_contexto": contexto_financiero,
        },
    )
    if creado:
        try:
            # La captura de catálogo es financiera; un error suyo no debe
            # deshacer la atención ni el hecho durable recién creado.
            with transaction.atomic():
                _congelar_componentes(hecho)
        except Exception:  # noqa: BLE001 - el worker detecta el snapshot incompleto.
            logger.exception("No se pudieron congelar los componentes del hecho %s", hecho.id)
            try:
                with transaction.atomic():
                    _marcar_snapshot_incompleto(hecho)
            except Exception:  # noqa: BLE001 - el hecho sigue durable aunque la base falle por completo.
                logger.exception("No se pudo marcar el snapshot incompleto del hecho %s", hecho.id)
    if creado:
        # El intento automático sólo acompaña atenciones nuevas; no recorre
        # históricos. Una captura fallida se recupera desde el hecho durable.
        try:
            from .models_cobros import SnapshotCobroAtencion
            from .cobros import capturar_cobros_atencion

            with transaction.atomic():
                SnapshotCobroAtencion.objects.get_or_create(hecho=hecho)
            with transaction.atomic():
                capturar_cobros_atencion(hecho.pk)
        except Exception as error:
            # El hecho permite recuperación aun si no llegó a nacer el ancla;
            # ni importes ni datos de pacientes se imprimen en el log.
            logger.error("No se pudo capturar el cobro del hecho %s (%s).", hecho.pk, type(error).__name__)
    if creado and hecho.area_origen_id is not None:
        try:
            with transaction.atomic():
                solicitar_en_area(
                    hecho.institucion_id, hecho.area_origen_id,
                    periodo=timezone.localtime(hecho.ocurrida_en).date().replace(day=1),
                )
        except Exception as error:
            # La conciliación del worker recupera este aviso. No se deshace una
            # atención clínica confirmada por un problema del cálculo financiero.
            logger.error("No se pudo solicitar el reparto de actividad (%s).", type(error).__name__)
    return hecho


def _pendiente(hecho, motivo, componente=None):
    pendiente, _ = PendienteCosteo.objects.get_or_create(hecho=hecho, componente=componente, motivo=motivo)
    if pendiente.resuelto:
        pendiente.resuelto, pendiente.resuelto_en = False, None
        pendiente.save(update_fields=["resuelto", "resuelto_en"])
    return pendiente


def _resolver(hecho, motivo, componente=None):
    PendienteCosteo.objects.filter(hecho=hecho, componente=componente, motivo=motivo, resuelto=False).update(resuelto=True, resuelto_en=timezone.now())


def _marcar_snapshot_incompleto(hecho):
    """Evita reutilizar en silencio un catálogo modificado después del hecho."""
    _pendiente(hecho, PendienteCosteo.Motivo.SNAPSHOT_INCOMPLETO)
    HechoAtencionCosteable.objects.filter(pk=hecho.pk).update(componentes_congelados=True)
    hecho.componentes_congelados = True


def _marcar_costeo_actualizado(hecho):
    """Anota la revisión del costo, incluso si quedó un faltante o error."""
    actualizado_en = timezone.now()
    HechoAtencionCosteable.objects.filter(pk=hecho.pk).update(
        ultimo_costeo_en=actualizado_en,
    )
    hecho.ultimo_costeo_en = actualizado_en


def _congelar_componentes(hecho):
    """Sella los componentes aplicables al momento de la atención."""
    prestaciones = Prestacion.objects.filter(
        institucion=hecho.institucion,
        nodo_id=hecho.nodo_origen_id,
        activo=True,
    )
    if not prestaciones.exists():
        _pendiente(hecho, PendienteCosteo.Motivo.SIN_PRESTACION)
    else:
        _resolver(hecho, PendienteCosteo.Motivo.SIN_PRESTACION)
        componentes = list(
            DefinicionComponente.objects.filter(
                prestacion__in=prestaciones,
                activo=True,
                fuente=DefinicionComponente.Fuente.ATENCION_DIRECTA,
            )
        )
        if not componentes:
            _pendiente(hecho, PendienteCosteo.Motivo.SIN_COMPONENTES)
        else:
            ComponenteEsperadoHecho.objects.bulk_create(
                [
                    ComponenteEsperadoHecho(
                        hecho=hecho,
                        componente=componente,
                        sensible=componente.sensible,
                        unidad=componente.unidad,
                        base_calculo=componente.base_calculo,
                    )
                    for componente in componentes
                ],
                ignore_conflicts=True,
            )
            _resolver(hecho, PendienteCosteo.Motivo.SIN_COMPONENTES)
    HechoAtencionCosteable.objects.filter(pk=hecho.pk).update(componentes_congelados=True)
    hecho.componentes_congelados = True


def procesar_hecho_atencion(hecho_id):
    """Calcula sólo componentes directos disponibles; es seguro reintentarlo."""
    with transaction.atomic():
        hecho = HechoAtencionCosteable.objects.select_for_update().get(pk=hecho_id)
        # Si el reproceso llegó a ejecutar, el fallo técnico anterior dejó de
        # ser el faltante vigente: puede quedar otro pendiente de datos, pero
        # no corresponde mostrar ambos como si el error siguiera activo.
        _resolver(hecho, PendienteCosteo.Motivo.ERROR_RECUPERABLE)
        if not hecho.componentes_congelados:
            _congelar_componentes(hecho)
        componentes = list(
            ComponenteEsperadoHecho.objects.filter(hecho=hecho).select_related("componente")
        )
        if not componentes:
            _marcar_costeo_actualizado(hecho)
            return hecho
        for esperado in componentes:
            componente = esperado.componente
            valor = ValorComponente.objects.filter(componente=componente, vigente_desde__lte=hecho.ocurrida_en).filter(Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gt=hecho.ocurrida_en)).order_by("-vigente_desde", "-id").first()
            if valor is None:
                _pendiente(hecho, PendienteCosteo.Motivo.SIN_VALOR, componente)
                continue
            try:
                ImputacionCosto.objects.get_or_create(
                    hecho=hecho,
                    componente=componente,
                    defaults={
                        "valor": valor,
                        "importe": valor.importe,
                        "unidad": esperado.unidad,
                        "base_calculo": esperado.base_calculo,
                        "moneda": valor.moneda,
                    },
                )
            except IntegrityError:
                pass
            _resolver(hecho, PendienteCosteo.Motivo.SIN_VALOR, componente)
        _marcar_costeo_actualizado(hecho)
        return hecho


def intentar_costeo_directo(hecho_id):
    """Intenta el costo local sin convertir una falla económica en clínica.

    Las fuentes pesadas o fallidas quedan para recuperación; la atención ya
    completada no se revierte ni se bloquea por ese trabajo.
    """
    try:
        procesar_hecho_atencion(hecho_id)
    except Exception:  # noqa: BLE001 - la recuperación posterior es deliberada.
        logger.exception("No se pudo costear de inmediato el hecho %s", hecho_id)
        try:
            registrar_error_recuperable(hecho_id)
        except Exception:  # noqa: BLE001 - el hecho durable sigue siendo recuperable.
            logger.exception("No se pudo marcar el error recuperable del hecho %s", hecho_id)
        return False
    return True


def registrar_error_recuperable(hecho_id):
    """Marca un fallo técnico bajo el mismo bloqueo del cálculo recuperable."""
    with transaction.atomic():
        hecho = HechoAtencionCosteable.objects.select_for_update().get(pk=hecho_id)
        pendiente = _pendiente(hecho, PendienteCosteo.Motivo.ERROR_RECUPERABLE)
        _marcar_costeo_actualizado(hecho)
        return pendiente


def corregir_snapshot_componentes(hecho_id, motivo, registrado_por):
    """Aplica catálogo actual sólo después de una decisión financiera trazable."""
    with transaction.atomic():
        hecho = HechoAtencionCosteable.objects.select_for_update().get(pk=hecho_id)
        if not tiene_concesion_financiera(
            registrado_por,
            ConcesionFinanciera.Accion.CORREGIR_COSTOS,
            hecho.institucion_id,
            hecho.area_origen_id,
            sensible=True,
        ):
            raise PermissionDenied("No tenés autorización para corregir este snapshot de costos.")
        pendiente = PendienteCosteo.objects.filter(
            hecho=hecho,
            motivo=PendienteCosteo.Motivo.SNAPSHOT_INCOMPLETO,
            resuelto=False,
        )
        if not pendiente.exists():
            raise ValidationError("El hecho no tiene un snapshot de componentes pendiente de corrección.")
        correccion = CorreccionSnapshotCosteo(
            hecho=hecho,
            motivo=motivo,
            registrado_por=registrado_por,
        )
        correccion.save()
        _congelar_componentes(hecho)
        _resolver(hecho, PendienteCosteo.Motivo.SNAPSHOT_INCOMPLETO)
    intentar_costeo_directo(hecho.id)
    return correccion


def _datos_aprobacion(usuario, accion, institucion_id, area_id, sensible, aprobado):
    if aprobado is not None and not isinstance(aprobado, bool):
        raise ValidationError({"aprobado": "Indicá verdadero o falso."})
    puede_aprobar = tiene_concesion_financiera(usuario, accion, institucion_id, area_id, sensible=sensible)
    if aprobado is True and not puede_aprobar:
        raise PermissionDenied("No tenés autorización para marcar este registro como aprobado.")
    aplicar = puede_aprobar if aprobado is None else aprobado
    return {
        "estado": EstadoAprobacion.APROBADO if aplicar else EstadoAprobacion.PENDIENTE,
        "aprobado_por": usuario if aplicar else None,
        "aprobado_en": timezone.now() if aplicar else None,
    }


def _hecho_sensible(hecho):
    return hecho.componentes_esperados.filter(sensible=True).exists() or hecho.atribuciones_reparto.filter(
        reparto__gasto__sensible=True, reparto__reemplazado_por__isnull=True,
    ).exists()


@transaction.atomic
def registrar_ajuste_costo(imputacion, importe, motivo, registrado_por, aprobado=None):
    """Corrige un importe histórico con un asiento nuevo y autorizado."""
    HechoAtencionCosteable.objects.select_for_update().get(pk=imputacion.hecho_id)
    imputacion = ImputacionCosto.objects.select_for_update().get(pk=imputacion.pk)
    if not tiene_concesion_financiera(
        registrado_por,
        ConcesionFinanciera.Accion.CORREGIR_COSTOS,
        imputacion.hecho.institucion_id,
        imputacion.hecho.area_origen_id,
        sensible=True,
    ):
        raise PermissionDenied("No tenés autorización para corregir este costo.")
    ajuste = AjusteCosto(
        imputacion=imputacion,
        importe=importe,
        motivo=motivo,
        registrado_por=registrado_por,
        **_datos_aprobacion(
            registrado_por, ConcesionFinanciera.Accion.APROBAR_COSTOS,
            imputacion.hecho.institucion_id, imputacion.hecho.area_origen_id,
            _hecho_sensible(imputacion.hecho), aprobado,
        ),
    )
    try:
        ajuste.save()
    except ValidationError:
        raise
    return ajuste


def _concesiones_para_gasto(usuario, accion, institucion_id, area_id, sensible):
    return concesiones_financieras_en_alcance(
        usuario,
        accion,
        institucion_id,
        area_id,
        sensible=sensible,
    )


class ConflictoClaveReintento(ValidationError):
    """La clave de reintento ya identifica un gasto con otra carga (HTTP 409)."""


def _misma_carga(gasto, concepto, institucion, area, importe, periodo, referencia, reemplaza):
    return (
        gasto.concepto_id == concepto.pk and gasto.institucion_id == institucion.pk
        and gasto.area_id == getattr(area, "pk", None) and gasto.importe == Decimal(str(importe))
        and gasto.periodo_economico == periodo and gasto.referencia_documento == referencia
        and gasto.reemplaza_id == getattr(reemplaza, "pk", None)
    )


def _reutilizar_o_conflicto(existente, *carga):
    if not _misma_carga(existente, *carga):
        raise ConflictoClaveReintento("Esta clave ya fue utilizada para otro gasto con datos distintos. No se registró ningún cambio.")
    existente.reutilizado = True
    existente.advertencias = []
    return existente


def _es_validacion_clave_reintento(error):
    errores = getattr(error, "error_dict", {})
    if len(errores) != 1 or len(errores.get(NON_FIELD_ERRORS, [])) != 1:
        return False
    constraints = [
        constraint for constraint in Gasto._meta.constraints
        if constraint.name == "gasto_clave_reintento_unica"
    ]
    if len(constraints) != 1:
        return False
    constraint = constraints[0]
    if not isinstance(constraint, UniqueConstraint) or constraint.fields != ("institucion", "clave_reintento"):
        return False
    validation_error = errores[NON_FIELD_ERRORS][0]
    return (
        validation_error.code == constraint.violation_error_code
        and validation_error.message == constraint.get_violation_error_message()
    )


def _advertencias_comprobante(gasto):
    if not gasto.referencia_documento:
        return []
    previo = (
        Gasto.objects.filter(institucion_id=gasto.institucion_id, referencia_documento__iexact=gasto.referencia_documento)
        .exclude(pk=gasto.pk).exclude(pk=gasto.reemplaza_id or 0).order_by("id").first()
    )
    if previo is None:
        return []
    return [f"Ya existe un gasto con el comprobante {gasto.referencia_documento} (#{previo.pk})."]


def registrar_gasto(concepto, institucion, area, importe, periodo_economico, registrado_por, reemplaza=None, aprobado=None, clave_reintento=None, referencia_documento=""):
    """El permiso de aprobación, no el origen o rol, determina el estado inicial.

    Con `clave_reintento` el alta es idempotente por institución: la misma clave y la
    misma carga devuelven el gasto existente (`gasto.reutilizado`); otra carga con esa
    clave levanta `ConflictoClaveReintento`. `referencia_documento` no se valida
    fiscalmente: un comprobante repetido sólo agrega `gasto.advertencias`.
    """
    referencia_documento = (referencia_documento or "").strip()
    es_superusuario = getattr(registrado_por, "is_superuser", False)
    with transaction.atomic():
        concepto = ConceptoGasto.objects.select_for_update().get(pk=concepto.pk)
        concesiones = _concesiones_para_gasto(
            registrado_por,
            ConcesionFinanciera.Accion.REGISTRAR_GASTOS,
            institucion.id,
            getattr(area, "id", None),
            concepto.sensible,
        )
        if not es_superusuario and not concesiones.exists():
            raise PermissionDenied("No tenés autorización para registrar este gasto.")
        if reemplaza is not None:
            reemplaza = Gasto.objects.select_for_update().get(pk=reemplaza.pk)
            if not es_superusuario and not _concesiones_para_gasto(
                registrado_por,
                ConcesionFinanciera.Accion.REGISTRAR_GASTOS,
                reemplaza.institucion_id,
                reemplaza.area_id,
                reemplaza.sensible,
            ).exists():
                raise PermissionDenied("No tenés autorización sobre el gasto que querés reemplazar.")
            if reemplaza.estado == Gasto.Estado.APROBADO:
                raise ValidationError("Un gasto aprobado se corrige mediante un ajuste, no se reemplaza.")
        if clave_reintento is not None:
            existente = Gasto.objects.filter(institucion=institucion, clave_reintento=clave_reintento).first()
            if existente is not None:
                return _reutilizar_o_conflicto(existente, concepto, institucion, area, importe, periodo_economico, referencia_documento, reemplaza)
        if reemplaza is not None and Gasto.objects.filter(reemplaza=reemplaza).exists():
            raise ValidationError("El gasto ya tiene un reemplazo registrado.")

        es_central = es_superusuario or concesiones.filter(
            membresia__rol=Membresia.Rol.ADMIN_INSTITUCION,
        ).exists()
        datos = {
            "concepto": concepto,
            "institucion": institucion,
            "area": area,
            "importe": importe,
            "periodo_economico": periodo_economico,
            "origen": Gasto.Origen.CENTRAL if es_central else Gasto.Origen.AREA,
            "registrado_por": registrado_por,
            "reemplaza": reemplaza,
            "clave_reintento": clave_reintento,
            "referencia_documento": referencia_documento,
        }
        datos.update(_datos_aprobacion(
            registrado_por, ConcesionFinanciera.Accion.APROBAR_GASTOS,
            institucion.id, getattr(area, "id", None), concepto.sensible, aprobado,
        ))
        try:
            with transaction.atomic():
                gasto = Gasto.objects.create(**datos)
        except (IntegrityError, ValidationError) as error:
            if isinstance(error, ValidationError) and not _es_validacion_clave_reintento(error):
                raise
            # Carrera por la misma clave con otro concepto (el lock del concepto no la serializa):
            # full_clean o la base detectan el ganador y esta llamada aplica la regla de reintento.
            ganador = (
                Gasto.objects.filter(institucion=institucion, clave_reintento=clave_reintento).first()
                if clave_reintento is not None else None
            )
            if ganador is None:
                raise
            return _reutilizar_o_conflicto(ganador, concepto, institucion, area, importe, periodo_economico, referencia_documento, reemplaza)
        gasto.reutilizado = False
        gasto.advertencias = _advertencias_comprobante(gasto)
        solicitar_reparto(gasto.pk)
        if reemplaza is not None:
            solicitar_reparto(reemplaza.pk)
        return gasto


def aprobar_gasto(gasto_id, aprobado_por):
    """Aprueba una sola vez un gasto pendiente, cualquiera sea su origen."""
    with transaction.atomic():
        gasto = Gasto.objects.select_for_update().get(pk=gasto_id)
        if not tiene_concesion_financiera(
            aprobado_por,
            ConcesionFinanciera.Accion.APROBAR_GASTOS,
            gasto.institucion_id,
            gasto.area_id,
            sensible=gasto.sensible,
        ):
            raise PermissionDenied("No tenés autorización para aprobar este gasto.")
        if gasto.estado == Gasto.Estado.APROBADO:
            return gasto
        if gasto.estado == Gasto.Estado.RECHAZADO:
            raise ValidationError("Un gasto rechazado no puede aprobarse.")
        if Gasto.objects.filter(reemplaza=gasto).exists():
            raise ValidationError("Un gasto reemplazado no puede aprobarse.")
        gasto.estado = Gasto.Estado.APROBADO
        gasto.aprobado_por = aprobado_por
        gasto.aprobado_en = timezone.now()
        gasto.save(update_fields=["estado", "aprobado_por", "aprobado_en"])
        solicitar_reparto(gasto.pk)
        return gasto


def rechazar_gasto(gasto_id, motivo, rechazado_por):
    """Rechaza una carga pendiente sin perder su importe ni autor originales."""
    with transaction.atomic():
        gasto = Gasto.objects.select_for_update().get(pk=gasto_id)
        if not tiene_concesion_financiera(
            rechazado_por,
            ConcesionFinanciera.Accion.APROBAR_GASTOS,
            gasto.institucion_id,
            gasto.area_id,
            sensible=gasto.sensible,
        ):
            raise PermissionDenied("No tenés autorización para rechazar este gasto.")
        if gasto.estado == Gasto.Estado.RECHAZADO:
            return gasto
        if gasto.estado == Gasto.Estado.APROBADO:
            raise ValidationError("Un gasto aprobado no puede rechazarse.")
        if Gasto.objects.filter(reemplaza=gasto).exists():
            raise ValidationError("Un gasto reemplazado no puede rechazarse.")
        gasto.estado = Gasto.Estado.RECHAZADO
        gasto.rechazado_por = rechazado_por
        gasto.rechazado_en = timezone.now()
        gasto.motivo_rechazo = motivo
        gasto.save(update_fields=["estado", "rechazado_por", "rechazado_en", "motivo_rechazo"])
        solicitar_reparto(gasto.pk)
        return gasto


def registrar_ajuste_gasto(gasto_id, importe, motivo, registrado_por, aprobado=None):
    """Agrega una corrección histórica a un gasto aprobado y autorizado."""
    with transaction.atomic():
        gasto = Gasto.objects.select_for_update().get(pk=gasto_id)
        if not tiene_concesion_financiera(
            registrado_por,
            ConcesionFinanciera.Accion.CORREGIR_GASTOS,
            gasto.institucion_id,
            gasto.area_id,
            sensible=gasto.sensible,
        ):
            raise PermissionDenied("No tenés autorización para corregir este gasto.")
        ajuste = AjusteGasto(
            gasto=gasto,
            importe=importe,
            motivo=motivo,
            registrado_por=registrado_por,
            **_datos_aprobacion(
                registrado_por, ConcesionFinanciera.Accion.APROBAR_GASTOS,
                gasto.institucion_id, gasto.area_id, gasto.sensible, aprobado,
            ),
        )
        ajuste.save()
        if ajuste.estado == EstadoAprobacion.APROBADO:
            solicitar_reparto(gasto.pk)
        return ajuste


def decidir_ajuste(ajuste_id, *, modelo, usuario, aprobar, motivo=""):
    """Decide una vez sin editar importe/origen; bloquea padre antes que ajuste."""
    with transaction.atomic():
        anterior = modelo.objects.get(pk=ajuste_id)
        es_gasto = modelo is AjusteGasto
        if es_gasto:
            padre = Gasto.objects.select_for_update().get(pk=anterior.gasto_id)
            institucion_id, area_id, sensible = padre.institucion_id, padre.area_id, padre.sensible
            accion = ConcesionFinanciera.Accion.APROBAR_GASTOS
        else:
            HechoAtencionCosteable.objects.select_for_update().get(pk=anterior.imputacion.hecho_id)
            padre = ImputacionCosto.objects.select_for_update().get(pk=anterior.imputacion_id)
            hecho = padre.hecho
            institucion_id, area_id, sensible = hecho.institucion_id, hecho.area_origen_id, _hecho_sensible(hecho)
            accion = ConcesionFinanciera.Accion.APROBAR_COSTOS
        ajuste = modelo.objects.select_for_update().get(pk=ajuste_id)
        if not tiene_concesion_financiera(usuario, accion, institucion_id, area_id, sensible=sensible):
            raise PermissionDenied("No tenés autorización para decidir este ajuste.")
        estado = EstadoAprobacion.APROBADO if aprobar else EstadoAprobacion.RECHAZADO
        if ajuste.estado == estado:
            if not aprobar and ajuste.motivo_rechazo != motivo.strip():
                raise ValidationError("El ajuste ya fue rechazado con otro motivo.")
            return ajuste
        if ajuste.estado != EstadoAprobacion.PENDIENTE:
            raise ValidationError("El ajuste ya fue decidido. No se modifica su historia.")
        # `update()` no pasa por `pre_save`: simulando un perfil, decide el superusuario.
        autor = autor_real(usuario)
        if aprobar:
            datos = {"estado": estado, "aprobado_por": autor, "aprobado_en": timezone.now()}
        else:
            motivo = motivo.strip()
            if not motivo or len(motivo) > 255:
                raise ValidationError("Indicá un motivo de rechazo de hasta 255 caracteres.")
            datos = {"estado": estado, "rechazado_por": autor, "rechazado_en": timezone.now(), "motivo_rechazo": motivo}
        # El modelo es inmutable para sus datos económicos. Sólo se actualiza
        # metadata de decisión bajo el bloqueo del registro y su padre.
        modelo.objects.filter(pk=ajuste.pk).update(**datos)
        ajuste.refresh_from_db()
        if es_gasto and aprobar:
            solicitar_reparto(padre.pk)
        return ajuste


def indicar_carga_esperada(expectativa_id, periodo_economico, estado, registrado_por):
    """Agrega una indicación mensual, conservando las anteriores como historia."""
    with transaction.atomic():
        expectativa = ExpectativaGasto.objects.get(pk=expectativa_id)
        # El reemplazo de expectativas toma este mismo bloqueo: la validación
        # de vigencia y la inserción de la indicación forman una sola operación.
        ConceptoGasto.objects.select_for_update().get(pk=expectativa.concepto_id)
        if not tiene_concesion_financiera(
            registrado_por,
            ConcesionFinanciera.Accion.CONFIGURAR_GASTOS_ESPERADOS,
            expectativa.institucion_id,
            expectativa.area_id,
            sensible=expectativa.sensible,
        ):
            raise PermissionDenied("No tenés autorización para indicar la carga esperada.")
        indicacion = IndicacionCargaGasto(
            expectativa=expectativa,
            periodo_economico=periodo_economico,
            estado=estado,
            registrado_por=registrado_por,
        )
        indicacion.save()
        return indicacion


def registrar_expectativa_gasto(*, registrado_por, **datos):
    with transaction.atomic():
        concepto = ConceptoGasto.objects.select_for_update().get(pk=datos["concepto"].pk)
        datos["concepto"] = concepto
        area = datos.get("area")
        if not tiene_concesion_financiera(
            registrado_por, ConcesionFinanciera.Accion.CONFIGURAR_GASTOS_ESPERADOS,
            datos["institucion"].pk, area.pk if area else None, sensible=concepto.sensible,
        ):
            raise PermissionDenied("No tenés autorización para configurar esta expectativa.")
        anterior = datos.get("reemplaza")
        if anterior and not tiene_concesion_financiera(
            registrado_por, ConcesionFinanciera.Accion.CONFIGURAR_GASTOS_ESPERADOS,
            anterior.institucion_id, anterior.area_id, sensible=anterior.sensible,
        ):
            raise PermissionDenied("No tenés autorización sobre la expectativa anterior.")
        return ExpectativaGasto.objects.create(registrado_por=registrado_por, **datos)


def _inicio_mes(fecha):
    return fecha.replace(day=1)


def _mes_siguiente(fecha):
    return date(fecha.year + (fecha.month == 12), 1 if fecha.month == 12 else fecha.month + 1, 1)


def _vigente_en(queryset, periodo):
    return queryset.filter(
        vigente_desde__lte=periodo,
    ).filter(
        Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gt=periodo),
    ).exclude(
        reemplazada_por__vigente_desde__lte=periodo,
    )


def verificar_integridad_actividad(*, institucion_id, area_id, periodo):
    """Contrasta atenciones confirmadas con su hecho durable, sin usar narrativa clínica."""
    from apps.casos.models import EventoCaso
    from apps.flujos.models import Nodo

    inicio = timezone.make_aware(datetime.combine(periodo, time.min))
    fin = timezone.make_aware(datetime.combine(_mes_siguiente(periodo), time.min))
    # El motor genera este prefijo sólo al completar una atención. Se usa para
    # conciliación; el hecho durable continúa siendo la fuente financiera.
    eventos = EventoCaso.objects.filter(
        caso__institucion_id=institucion_id,
        nodo__tipo=Nodo.Tipo.ATENCION,
        fecha__gte=inicio,
        fecha__lt=fin,
        titulo__startswith="Atención «",
    )
    hechos = HechoAtencionCosteable.objects.filter(
        institucion_id=institucion_id,
        ocurrida_en__gte=inicio,
        ocurrida_en__lt=fin,
    )
    if area_id is not None:
        eventos = eventos.filter(nodo__version__flujo__area_id=area_id)
        hechos = hechos.filter(area_origen_id=area_id)
    eventos_sin_hecho = eventos.exclude(
        pk__in=HechoAtencionCosteable.objects.values("evento_origen_id")
    ).count()
    hechos_fuera_de_ambito = hechos.filter(evento__isnull=False).exclude(
        evento_id__in=eventos.values("id")
    ).count()
    diferencias = eventos_sin_hecho + hechos_fuera_de_ambito
    return {
        "integridad_tecnica": diferencias == 0,
        "atenciones_contrastables": eventos.count(),
        "atenciones_registradas": hechos.count(),
        "eventos_sin_hecho": eventos_sin_hecho,
        "hechos_fuera_de_ambito": hechos_fuera_de_ambito,
        "diferencias": diferencias,
    }


def registrar_cobertura_actividad(
    *, institucion, area, vigente_desde, registrado_por, confirmacion_operativa=False, **datos
):
    """Habilita prospectivamente la fuente atómica de hechos de atención."""
    reemplaza = datos.get("reemplaza")
    corrige_misma_vigencia = bool(
        reemplaza and vigente_desde == reemplaza.vigente_desde
    )
    if vigente_desde < _inicio_mes(timezone.localdate()) and not corrige_misma_vigencia:
        raise ValidationError("La cobertura prospectiva no puede habilitar meses anteriores.")
    if not confirmacion_operativa:
        raise ValidationError(
            "Confirmá que, desde ese mes, el área registra todas sus atenciones en el sistema."
        )
    with transaction.atomic():
        if area is not None:
            area_model = area._meta.model
            area = area_model.objects.select_for_update().get(pk=area.pk)
        if not tiene_concesion_financiera(
            registrado_por,
            ConcesionFinanciera.Accion.CONFIGURAR_REPARTOS,
            institucion.pk,
            area.pk if area else None,
        ):
            raise PermissionDenied("No tenés autorización para configurar repartos.")
        verificacion = verificar_integridad_actividad(
            institucion_id=institucion.pk, area_id=area.pk if area else None, periodo=vigente_desde,
        )
        if not verificacion["integridad_tecnica"]:
            raise ValidationError(
                "La actividad está incompleta: corregí las diferencias técnicas antes de habilitar el reparto."
            )
        cobertura = CoberturaActividadCosteable.objects.create(
            institucion=institucion,
            area=area,
            vigente_desde=vigente_desde,
            registrado_por=registrado_por,
            **datos,
        )
        if area:
            solicitar_en_area(institucion.pk, area.pk, desde=vigente_desde)
        return cobertura


def registrar_regla_reparto(*, concepto, institucion, area, vigente_desde, registrado_por, **datos):
    """Registra una versión de regla de reparto (por atenciones o por horas de internación)."""
    with transaction.atomic():
        concepto = ConceptoGasto.objects.select_for_update().get(pk=concepto.pk)
        if not tiene_concesion_financiera(
            registrado_por,
            ConcesionFinanciera.Accion.CONFIGURAR_REPARTOS,
            institucion.pk,
            area.pk if area else None,
            sensible=concepto.sensible,
        ):
            raise PermissionDenied("No tenés autorización para configurar esta regla de reparto.")
        regla = ReglaRepartoActividad.objects.create(
            concepto=concepto,
            institucion=institucion,
            area=area,
            vigente_desde=vigente_desde,
            registrado_por=registrado_por,
            **datos,
        )
        if area:
            solicitar_en_area(institucion.pk, area.pk, desde=vigente_desde, concepto_id=concepto.pk)
        return regla


def _centavos(importe):
    return int(importe * 100)


def resumen_actividad_reparto(
    *, institucion_id, area_id, periodo, concepto_id=None, incluir_sensibles=False, incluir_importes=True
):
    verificacion = verificar_integridad_actividad(
        institucion_id=institucion_id, area_id=area_id, periodo=periodo,
    )
    gastos = Gasto.objects.filter(
        institucion_id=institucion_id,
        area_id=area_id,
        periodo_economico=periodo,
        estado=Gasto.Estado.APROBADO,
        reemplazado_por__isnull=True,
    ).prefetch_related("ajustes")
    if concepto_id is not None:
        gastos = gastos.filter(concepto_id=concepto_id)
    if not incluir_sensibles:
        gastos = gastos.filter(sensible=False)
    importe_total = sum(
        _centavos(gasto.importe) + sum(_centavos(ajuste.importe) for ajuste in gasto.ajustes.all() if ajuste.estado == EstadoAprobacion.APROBADO)
        for gasto in gastos
    ) if incluir_importes else None
    cobertura_confirmada = _vigente_en(
        CoberturaActividadCosteable.objects.filter(
            institucion_id=institucion_id, area_id=area_id,
        ),
        periodo,
    ).exists()
    if not verificacion["integridad_tecnica"]:
        estado = "incompleta"
    elif cobertura_confirmada:
        estado = "verificada"
    else:
        estado = "lista_para_confirmar"
    cantidad = verificacion["atenciones_registradas"]
    return {
        **verificacion,
        "estado": estado,
        "cobertura_operativa_confirmada": cobertura_confirmada,
        "incluye_importes": incluir_importes,
        "importe_total_centavos": importe_total,
        "importe_pendiente_centavos": (importe_total if estado != "verificada" else 0) if incluir_importes else None,
        "importe_estimado_por_atencion_centavos": (
            int(Decimal(importe_total) / Decimal(cantidad)) if cantidad and incluir_importes else None
        ),
    }


def _huella_reparto(*, gasto, regla, cobertura, hechos, importe_ajustes, estado, motivo="", minutos_por_caso=None):
    insumos = {
        "gasto": gasto.id,
        "importe": str(gasto.importe),
        "ajustes": [(ajuste.id, str(ajuste.importe)) for ajuste in gasto.ajustes.filter(estado=EstadoAprobacion.APROBADO).order_by("id")],
        "regla": regla.id if regla else None,
        "cobertura": cobertura.id if cobertura else None,
        "hechos": [hecho.id for hecho in hechos],
        "importe_ajustes": importe_ajustes,
        "estado": estado,
        "motivo": motivo,
    }
    if regla is not None and regla.base != ReglaRepartoActividad.Base.ACTIVIDAD:
        # Las reglas por actividad conservan su huella histórica sin estos campos.
        insumos["base"] = regla.base
        insumos["minutos"] = sorted((minutos_por_caso or {}).items())
    return hashlib.sha256(json.dumps(insumos, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def _repartir_proporcional(saldo, pesos):
    """Mayor resto en centavos enteros: la suma da exactamente el saldo.

    `pesos` es {clave: peso}; los empates se resuelven por clave ascendente.
    """
    total = sum(pesos.values())
    magnitud = abs(saldo)
    signo = -1 if saldo < 0 else 1
    base = {clave: magnitud * peso // total for clave, peso in pesos.items()}
    sobrante = magnitud - sum(base.values())
    orden = sorted(pesos, key=lambda clave: (-(magnitud * pesos[clave] % total), clave))
    for clave in orden[:sobrante]:
        base[clave] += 1
    return {clave: signo * valor for clave, valor in base.items()}


def _plan_horas_internacion(*, gasto, hechos_area, saldo):
    """Distribución por horas: minutos por caso del área en el mes, sin inventar atenciones.

    Devuelve (distribucion, minutos_por_caso, motivo_no_atribuido) donde
    distribucion es una lista de (hecho, centavos, minutos del caso).
    """
    periodo = gasto.periodo_economico
    inicio, fin = limites_mes(periodo)
    ahora = timezone.now()
    estadias = EstadiaCama.objects.filter(
        cama__area_id=gasto.area_id, desde__lt=min(ahora, fin),
    ).filter(Q(hasta__isnull=True) | Q(hasta__gt=inicio)).values_list("cama__area_id", "caso_id", "desde", "hasta")
    minutos_por_caso = calcular_horas([Intervalo(*fila) for fila in estadias], inicio, fin, ahora).por_caso
    if not minutos_por_caso:
        return [], {}, RepartoGasto.MotivoNoAtribuido.SIN_HORAS
    por_caso = {}
    for hecho in hechos_area:
        if hecho.caso_origen_id in minutos_por_caso:
            por_caso.setdefault(hecho.caso_origen_id, []).append(hecho)
    partes = _repartir_proporcional(saldo, minutos_por_caso)
    distribucion = []
    for caso_id in sorted(por_caso):
        hechos_caso = por_caso[caso_id]
        magnitud, residual = divmod(abs(partes[caso_id]), len(hechos_caso))
        signo = -1 if partes[caso_id] < 0 else 1
        for indice, hecho in enumerate(hechos_caso):
            distribucion.append((hecho, signo * (magnitud + (indice < residual)), minutos_por_caso[caso_id]))
    sin_atencion = set(minutos_por_caso) - set(por_caso)
    motivo = RepartoGasto.MotivoNoAtribuido.CASO_SIN_ATENCION if sin_atencion else ""
    return distribucion, minutos_por_caso, motivo


def _crear_reparto(*, gasto, regla, cobertura, hechos, estado, motivo="", distribucion=None,
                   minutos_por_caso=None, motivo_no_atribuido=""):
    importe_fuente = _centavos(gasto.importe)
    importe_ajustes = sum(_centavos(ajuste.importe) for ajuste in gasto.ajustes.all() if ajuste.estado == EstadoAprobacion.APROBADO)
    saldo = importe_fuente + importe_ajustes
    huella = _huella_reparto(
        gasto=gasto, regla=regla, cobertura=cobertura, hechos=hechos,
        importe_ajustes=importe_ajustes, estado=estado, motivo=motivo, minutos_por_caso=minutos_por_caso,
    )
    anterior = RepartoGasto.objects.filter(gasto=gasto).order_by("-version").first()
    if anterior:
        # Sólo el último resultado puede resolver un reintento. Las huellas
        # antiguas (sin predecesor) siguen siendo válidas si aún son vigentes.
        huella_reintento = hashlib.sha256(f"{huella}:{anterior.reemplaza_id}".encode()).hexdigest()
        if anterior.huella_insumos in {huella, huella_reintento}:
            return anterior
        # A -> B -> A es una nueva versión, no la reactivación de la primera.
        # El predecesor distingue esa transición sin cambiar el esquema ni
        # borrar historia; el bloqueo del gasto serializa estas decisiones.
        huella = hashlib.sha256(f"{huella}:{anterior.pk}".encode()).hexdigest()
    reparto = RepartoGasto.objects.create(
        gasto=gasto,
        regla=regla,
        cobertura=cobertura,
        version=(anterior.version + 1) if anterior else 1,
        huella_insumos=huella,
        importe_fuente_centavos=importe_fuente,
        importe_ajustes_centavos=importe_ajustes,
        saldo_centavos=saldo,
        saldo_no_atribuido_centavos=(
            saldo if estado == RepartoGasto.Estado.SIN_ACTIVIDAD
            else saldo - sum(importe for _, importe, _ in distribucion) if distribucion is not None else 0
        ),
        estado=estado,
        motivo=motivo,
        motivo_no_atribuido=motivo_no_atribuido,
        minutos_base_total=sum(minutos_por_caso.values()) if minutos_por_caso is not None else None,
        reemplaza=anterior,
    )
    if estado != RepartoGasto.Estado.DISTRIBUIDO:
        return reparto
    if distribucion is not None:
        AtribucionReparto.objects.bulk_create([
            AtribucionReparto(reparto=reparto, hecho=hecho, importe_centavos=importe, minutos_base=minutos)
            for hecho, importe, minutos in distribucion
        ])
        return reparto
    divisor = len(hechos)
    magnitud, residual = divmod(abs(saldo), divisor)
    signo = -1 if saldo < 0 else 1
    AtribucionReparto.objects.bulk_create([
        AtribucionReparto(
            reparto=reparto,
            hecho=hecho,
            importe_centavos=signo * (magnitud + (indice < residual)),
        )
        for indice, hecho in enumerate(hechos)
    ])
    return reparto


def procesar_reparto_gasto(gasto_id):
    """Calcula una versión idempotente sin bloquear ni alterar la atención."""
    with transaction.atomic():
        gasto = Gasto.objects.select_for_update(of=("self",)).select_related("concepto", "area").get(pk=gasto_id)
        gasto_ajustes = gasto.ajustes.filter(estado=EstadoAprobacion.APROBADO).select_related("registrado_por")
        list(gasto_ajustes)
        if gasto.estado != Gasto.Estado.APROBADO:
            return _crear_reparto(
                gasto=gasto, regla=None, cobertura=None, hechos=[],
                estado=RepartoGasto.Estado.PENDIENTE,
                motivo=RepartoGasto.Motivo.FUENTE_NO_ELEGIBLE,
            )
        periodo = gasto.periodo_economico
        regla_qs = ReglaRepartoActividad.objects.filter(
            concepto_id=gasto.concepto_id, institucion_id=gasto.institucion_id,
        )
        regla = _vigente_en(regla_qs.filter(area_id=gasto.area_id) if gasto.area_id else regla_qs.filter(area__isnull=True), periodo).first()
        if regla is None:
            return _crear_reparto(
                gasto=gasto, regla=None, cobertura=None, hechos=[],
                estado=RepartoGasto.Estado.PENDIENTE, motivo=RepartoGasto.Motivo.SIN_REGLA,
            )
        cobertura_qs = CoberturaActividadCosteable.objects.filter(institucion_id=gasto.institucion_id)
        cobertura = _vigente_en(cobertura_qs.filter(area_id=gasto.area_id) if gasto.area_id else cobertura_qs.filter(area__isnull=True), periodo).first()
        if cobertura is not None and not cobertura.habilitada:
            return _crear_reparto(
                gasto=gasto, regla=regla, cobertura=None, hechos=[],
                estado=RepartoGasto.Estado.PENDIENTE, motivo=RepartoGasto.Motivo.SIN_COBERTURA,
            )
        verificacion = verificar_integridad_actividad(
            institucion_id=gasto.institucion_id,
            area_id=gasto.area_id,
            periodo=periodo,
        )
        if not verificacion["integridad_tecnica"]:
            return _crear_reparto(
                gasto=gasto, regla=regla, cobertura=cobertura, hechos=[],
                estado=RepartoGasto.Estado.PENDIENTE,
                motivo=RepartoGasto.Motivo.ACTIVIDAD_INCOMPLETA,
            )
        inicio = timezone.make_aware(datetime.combine(periodo, time.min))
        fin = timezone.make_aware(datetime.combine(_mes_siguiente(periodo), time.min))
        hechos_qs = HechoAtencionCosteable.objects.filter(
            institucion_id=gasto.institucion_id,
            ocurrida_en__gte=inicio,
            ocurrida_en__lt=fin,
        )
        if gasto.area_id is not None:
            hechos_qs = hechos_qs.filter(area_origen_id=gasto.area_id)
        hechos = list(hechos_qs.order_by("id"))
        if regla.base == ReglaRepartoActividad.Base.HORAS_INTERNACION:
            saldo = _centavos(gasto.importe) + sum(
                _centavos(ajuste.importe) for ajuste in gasto.ajustes.all() if ajuste.estado == EstadoAprobacion.APROBADO
            )
            distribucion, minutos, motivo_no_atribuido = _plan_horas_internacion(
                gasto=gasto, hechos_area=hechos, saldo=saldo,
            )
            atribuidos = [hecho for hecho, _, _ in distribucion]
            if not minutos:
                estado, motivo = RepartoGasto.Estado.SIN_ACTIVIDAD, ""
            elif not distribucion:
                estado, motivo, motivo_no_atribuido = (
                    RepartoGasto.Estado.PENDIENTE, RepartoGasto.Motivo.SIN_ATENCIONES_PARA_ATRIBUIR, "",
                )
            else:
                estado, motivo = RepartoGasto.Estado.DISTRIBUIDO, ""
            return _crear_reparto(
                gasto=gasto, regla=regla, cobertura=cobertura, hechos=atribuidos, estado=estado, motivo=motivo,
                distribucion=distribucion if estado == RepartoGasto.Estado.DISTRIBUIDO else None,
                minutos_por_caso=minutos, motivo_no_atribuido=motivo_no_atribuido,
            )
        estado = RepartoGasto.Estado.DISTRIBUIDO if hechos else RepartoGasto.Estado.SIN_ACTIVIDAD
        return _crear_reparto(
            gasto=gasto, regla=regla, cobertura=cobertura, hechos=hechos, estado=estado,
        )
