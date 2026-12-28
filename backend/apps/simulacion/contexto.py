"""
Qué cuenta se simula en el pedido en curso y quién la está usando.

Durante una simulación, `request.user` es la cuenta de referencia: así cada
permiso, cada filtro por institución y cada servicio que recibe `usuario`
evalúan los límites reales del perfil sin que haya que tocarlos. El costo es que
esos mismos servicios guardan a `usuario` como autor. Acá se corrige eso.

**Autoría y estado operativo.** Al guardar, los campos de autoría (quién
registró, aprobó, firmó o consultó) que apunten a la cuenta simulada pasan al
superusuario que actuó. Los campos operativos (a quién está asignado un caso,
quién ocupa un box) conservan la cuenta: son el estado que el perfil necesita
para seguir el recorrido, no una firma.

Cada FK a `Usuario` tiene que figurar en una de las dos listas. Un test recorre
todos los modelos y falla si aparece una sin clasificar: un campo de autoría
nuevo no puede quedar a nombre de la cuenta por omisión.

`pre_save` no cubre `bulk_create` ni `QuerySet.update()`. Esos caminos llaman a
`autor_real()` de forma explícita.
"""
import contextvars
from dataclasses import dataclass

# (app_label.Modelo) → campos que registran quién hizo algo.
CAMPOS_AUTORIA = {
    "agenda.Turno": ("creado_por", "resuelto_por"),
    "auditoria.AccesoClinico": ("usuario",),
    "auditoria.FalloAuditoria": ("revisado_por",),
    "casos.EventoCaso": ("autor",),
    "farmacia.Movimiento": ("autor",),
    "farmacia.OperacionStock": ("autor",),
    "farmacia.Pedido": ("creado_por",),
    "financiadores.AutorizacionEntregaCompra": ("emitida_por",),
    "financiadores.CambioProveedor": ("usuario",),
    "financiadores.DocumentoLegajoSurge": ("subido_por",),
    "financiadores.EmpadronamientoSurge": ("actualizado_por",),
    "financiadores.EventoCasoCompra": ("usuario",),
    "financiadores.EventoLegajoSurge": ("usuario",),
    "financiadores.FacturaProveedorCompra": ("cargada_por", "enviada_por"),
    "financiadores.PagoFacturaProveedorCompra": ("registrado_por",),
    "financiadores.RemitoCompra": ("registrado_por",),
    "financiadores.RevisionFacturaProveedorCompra": ("usuario",),
    "financiadores.OrdenCompra": ("emitida_por", "anulada_por", "pago_anticipado_por"),
    "financiadores.PresupuestoCompra": ("cargado_por",),
    "financiadores.SeleccionCompra": ("elegida_por", "decidida_por", "preparada_por"),
    "financiadores.AfiliacionCaso": ("registrado_por",),
    "financiadores.Afiliado": ("finalizado_por",),
    "financiadores.ArancelConvenio": ("creado_por",),
    "financiadores.ConsumoExterno": ("registrado_por",),
    "financiadores.Convenio": ("creado_por", "aceptado_por", "cerrado_por"),
    "financiadores.EventoAutorizacion": ("usuario",),
    "financiadores.EventoCobertura": ("usuario",),
    "financiadores.HistorialAfiliacion": ("registrado_por",),
    "financiadores.HistorialPadronProtegido": ("registrado_por",),
    "financiadores.Importacion": ("creado_por",),
    "financiadores.AdjuntoPedidoAutorizacion": ("creado_por",),
    "financiadores.PedidoAutorizacion": ("creado_por",),
    "financiadores.ComprobanteAutorizacion": ("emitido_por",),
    "financiadores.PrescripcionAutorizacion": ("creado_por",),
    "financiadores.InternacionFinanciador": ("creado_por",),
    "financiadores.InformeTerreno": ("auditor",),
    "financiadores.RechazoInternacion": ("creado_por",),
    "financiadores.RegistroFactura": ("creado_por", "adjunto_subido_por"),
    "financiadores.ReglaCobertura": ("creado_por",),
    "financiadores.ParametrosAuditoria": ("actualizado_por",),
    "financiadores.ContratoCapitado": ("creado_por",),
    "financiadores.ImportacionNomenclador": ("creado_por",),
    "financiadores.ReglaFinCobertura": ("creado_por", "cerrado_por"),
    "financiadores.ReservaCobertura": ("creado_por", "cerrado_por"),
    "financiadores.ResolucionSaldo": ("registrado_por",),
    "financiadores.RevisionContexto": ("registrado_por",),
    "financiadores.TareaAvisoEntregaCompra": ("avisado_por",),
    "financiadores.SolicitudAutorizacion": ("creado_por", "resuelto_por", "derivo_gerencia_por"),
    "financiadores.DictamenAutorizacion": ("usuario",),
    "financiadores.VinculoCiudadano": ("verificado_por",),
    "finanzas.AccesoFinanciero": ("usuario",),
    "finanzas.AjusteCosto": ("registrado_por", "aprobado_por", "rechazado_por"),
    "finanzas.AjusteGasto": ("registrado_por", "aprobado_por", "rechazado_por"),
    "finanzas.AjusteObligacion": ("autor", "aprobado_por", "rechazado_por"),
    "finanzas.CoberturaActividadCosteable": ("registrado_por",),
    "finanzas.ConceptoGasto": ("registrado_por",),
    "finanzas.CorreccionSnapshotCosteo": ("registrado_por",),
    "finanzas.Donacion": ("registrado_por",),
    "finanzas.ExpectativaGasto": ("registrado_por",),
    "finanzas.Gasto": ("registrado_por", "aprobado_por", "rechazado_por"),
    "finanzas.HechoAtencionCosteable": ("autor",),
    "finanzas.IndicacionCargaGasto": ("registrado_por",),
    "finanzas.MovimientoDinero": ("autor", "aprobado_por", "rechazado_por"),
    "finanzas.MovimientoSaldo": ("autor",),
    "finanzas.ObligacionFinanciera": ("creado_por",),
    "finanzas.PendienteCobro": ("resuelto_por",),
    "finanzas.PoliticaCobro": ("registrado_por",),
    "finanzas.ReglaRepartoActividad": ("registrado_por",),
    "finanzas.ValorComponente": ("registrado_por",),
    "flujos.VersionFlujo": ("autor",),
    "imagenes.ReferenciaDicom": ("asociada_por", "revisada_por"),
    "instituciones.EstadiaCama": ("autor",),
    "laboratorio.EquivalenciaCodigo": ("aprobada_por",),
    "laboratorio.EventoMensajeHL7": ("usuario",),
    "laboratorio.ResultadoLaboratorio": ("autor", "confirmado_por"),
    "red.Traslado": ("solicitado_por", "resuelto_por"),
    "registros.ArchivoClinico": ("subido_por", "asociado_por"),
    "registros.ConsentimientoDatos": ("tomado_por",),
    "registros.ConsentimientoComunicaciones": ("tomado_por",),
    "registros.ContactoCiudadano": ("verificado_por",),
    "registros.EntradaHistoria": ("autor",),
    "registros.HistoriaClinica": ("antecedentes_por",),
    "registros.Receta": ("autor",),
    "reintegros.AdjuntoReintegro": ("controlado_por",),
    "reintegros.AutorizacionReintegro": ("autorizado_por",),
    "reintegros.EvaluacionMedica": ("medico",),
    "reintegros.EventoReintegro": ("usuario",),
    "surge.EventoSolicitudSurge": ("auditor",),
    "surge.VersionPrestacionSurge": ("publicada_por",),
    "ticketera.AdjuntoTicket": ("subido_por",),
    "ticketera.ComentarioTicket": ("autor",),
    "ticketera.EventoTicket": ("actor",),
    "ticketera.Ticket": ("creado_por",),
}

# Campos que NO son autoría: pertenencia, asignación, destinatario, o los
# registros de la propia simulación. Durante una simulación quedan en la cuenta.
CAMPOS_OPERATIVOS = {
    "accounts.LegajoProfesional": ("usuario",),
    "accounts.Membresia": ("usuario",),
    # Titular real de credenciales; no es autoría clínica ni se sustituye.
    "accounts.SesionInstitucional": ("usuario",),
    # Titular de la pertenencia dada de baja: no es autoría.
    "accounts.BajaMembresia": ("usuario",),
    "surge.CircuitoApelacionSurge": ("integrantes",),
    "surge.SolicitudSurge": ("auditor_apelacion",),
    "admin.LogEntry": ("user",),
    "agenda.Agenda": ("profesional",),
    "casos.Caso": ("asignado_a",),
    "casos.Notificacion": ("usuario",),
    "financiadores.MembresiaFinanciador": ("usuario",),
    # Titular de la pertenencia de financiador dada de baja: no es autoría.
    "financiadores.BajaMembresiaFinanciador": ("usuario",),
    # Titular de la preferencia personal, no autoría.
    "financiadores.VistaPadron": ("usuario",),
    # Titular de un permiso temporal del visor; la apertura se audita en AccesoClinico.
    "imagenes.AccesoVisor": ("usuario",),
    "instituciones.Box": ("ocupado_por",),
    "instituciones.Grupo": ("miembros",),
    "simulacion.CuentaReferencia": ("usuario",),
    "simulacion.SesionSimulacion": ("superusuario", "cuenta"),
    # Asignación a un área de la ticketera: pertenencia, no autoría.
    "ticketera.IntegranteArea": ("usuario",),
    # Quién tiene el ticket asignado: estado operativo (la autoría vive en EventoTicket.actor).
    "ticketera.Ticket": ("tomado_por",),
}


@dataclass(frozen=True)
class Contexto:
    sesion: object
    cuenta: object
    superusuario: object


_actual = contextvars.ContextVar("simulacion_actual", default=None)


def actual():
    """El `Contexto` del pedido simulado en curso, o None."""
    return _actual.get()


def activar(sesion, superusuario):
    _actual.set(Contexto(sesion=sesion, cuenta=sesion.cuenta, superusuario=superusuario))


def limpiar():
    _actual.set(None)


def autor_real(usuario):
    """Quién hizo de verdad lo que el código atribuye a `usuario`.

    Es el mismo `usuario` salvo que sea la cuenta simulada en este pedido.
    """
    ctx = _actual.get()
    if ctx is None or usuario is None or getattr(usuario, "pk", usuario) != ctx.cuenta.pk:
        return usuario
    return ctx.superusuario


def usuario_real(request):
    """El usuario autenticado del pedido, simule o no un perfil."""
    return getattr(request, "usuario_real", None) or request.user


def atribuir_autoria(sender, instance, raw=False, update_fields=None, **kwargs):
    """`pre_save`: la autoría de un pedido simulado es del superusuario."""
    ctx = _actual.get()
    if ctx is None or raw:
        return
    campos = CAMPOS_AUTORIA.get(sender._meta.concrete_model._meta.label)
    if not campos:
        return
    for nombre in campos:
        if update_fields is not None and nombre not in update_fields:
            continue
        if getattr(instance, f"{nombre}_id", None) == ctx.cuenta.pk:
            setattr(instance, nombre, ctx.superusuario)
