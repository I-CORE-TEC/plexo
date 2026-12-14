"""Legajo de recupero y seguimiento manual de SURGE por financiador."""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Max
from django.utils import timezone

from . import entrega_compra, factura_compra, models as m
from .ordenes_compra import perfil_compras, requerir_perfil
from .permisos import puede_consultar_prescripciones, requerir_financiador
from .proveedores import puede_tesoreria

E = m.LegajoSurge.Estado
ESTADOS_EDICION = (E.INCOMPLETO, E.LISTO)
DOCUMENTOS_FIJOS = {
    "prescripcion": "Prescripción firmada por médico y Auditoría",
    "factura": "Factura que identifica al afiliado",
    "constancia_pago": "Constancia de pago",
    "remito": "Remito firmado",
    "implante": "Certificado de implante",
    "trazabilidad": "Trazabilidad por unidad",
    "oficio": "Oficio de amparo judicial",
}
MEDICOS_INICIALES = [
    {"clave": "resumen_clinico", "titulo": "Resumen de historia clínica", "obligatorio": True},
    {"clave": "formulario_patologia", "titulo": "Formulario de la patología", "obligatorio": True},
    {"clave": "estudios", "titulo": "Estudios complementarios", "obligatorio": False},
]
PROTESIS_INICIALES = [
    {"clave": "parte_quirurgico", "titulo": "Parte quirúrgico", "obligatorio": True},
    {"clave": "protocolo_quirurgico", "titulo": "Protocolo quirúrgico", "obligatorio": True},
]
CONTABLES_INICIALES = [{"clave": "recibo", "titulo": "Recibo del proveedor", "obligatorio": True}]
CLAVES_RESERVADAS = frozenset(DOCUMENTOS_FIJOS) | {"matricula", "empadronamiento", "vigencia_medica"}


def sumar_meses(fecha, meses):
    year, month = divmod(fecha.year * 12 + fecha.month - 1 + meses, 12)
    return date(year, month + 1, min(fecha.day, monthrange(year, month + 1)[1]))


def vencimiento_presentacion(ultimo, plazo_meses):
    comienzo = sumar_meses(ultimo.replace(day=1), 1)
    return sumar_meses(comienzo, plazo_meses) - timedelta(days=1)


def configuracion(org):
    return m.ConfiguracionSurge.objects.filter(financiador=org).first() or m.ConfiguracionSurge(financiador=org)


def puede_armar(usuario, org):
    return perfil_compras(usuario, org) in (m.PerfilCompras.OPERADOR, m.PerfilCompras.JEFE) or puede_consultar_prescripciones(usuario, org.pk)


def requiere_armado(usuario, org):
    requerir_financiador(usuario, org.pk)
    if not puede_armar(usuario, org):
        raise PermissionDenied("El legajo médico se gestiona con un perfil de Compras o Auditoría Médica.")


def personalizacion(org, pedido):
    qs = m.ChecklistSurge.objects.filter(financiador=org, tipo_producto=pedido.tipo_producto)
    individual = None
    if pedido.diagnostico_sistema and pedido.diagnostico_codigo:
        individual = qs.filter(diagnostico_sistema=pedido.diagnostico_sistema,
                               diagnostico_codigo=pedido.diagnostico_codigo).first()
    general = qs.filter(diagnostico_sistema="", diagnostico_codigo="").first()
    if individual or general:
        return (individual or general).requisitos
    return [
        *MEDICOS_INICIALES,
        *(PROTESIS_INICIALES if pedido.tipo_producto == m.TipoProductoCompra.PROTESIS else []),
        *CONTABLES_INICIALES,
    ]


@dataclass(frozen=True)
class Requisito:
    clave: str
    titulo: str
    obligatorio: bool
    fuente: str = ""
    ruta: str = ""
    editable: bool = True
    generado: tuple = ()

    @property
    def completo(self):
        return bool(self.fuente)

    def mostrar(self):
        return {
            "clave": self.clave, "titulo": self.titulo, "obligatorio": self.obligatorio,
            "completo": self.completo, "fuente": self.fuente, "editable": self.editable,
        }


class EstadoLegajo:
    def __init__(self, legajo, org, *, config=None, reglas=None, topes=None):
        self.legajo = legajo
        self.caso = legajo.caso
        self.pedido = self.caso.pedido
        self.solicitud = self.pedido.solicitud
        self.org = org
        self.config = config or configuracion(org)
        self.reglas = reglas
        self.topes = topes
        self.hoy = timezone.localdate()
        if hasattr(self.caso, "_surge_ordenes"):
            self.orden = next(iter(self.caso._surge_ordenes), None)
            self.factura = next(iter(self.orden._surge_facturas), None) if self.orden else None
        else:
            self.orden = entrega_compra.orden_vigente(self.caso)
            self.factura = factura_compra.factura_vigente(self.orden)
        self.remito = getattr(self.orden, "remito", None)
        self.pago = getattr(self.factura, "pago", None)
        self.pagado = self.factura.importe if self.pago else None
        if hasattr(legajo, "_ultimo_periodo"):
            self.ultimo = legajo._ultimo_periodo or self.caso.fecha_retiro
            ultimo_remito = legajo._ultimo_remito
        else:
            self.ultimo = self.pedido.casos_compra.exclude(estado=m.CasoCompra.Estado.ANULADO).aggregate(fecha=Max("fecha_retiro"))["fecha"] or self.caso.fecha_retiro
            ultimo_remito = m.RemitoCompra.objects.filter(
                orden__caso__pedido=self.pedido, orden__anulada_en__isnull=True,
            ).aggregate(fecha=Max("fecha"))["fecha"]
        if ultimo_remito:
            self.ultimo = max(self.ultimo, ultimo_remito)
        self.vence = vencimiento_presentacion(legajo.ultimo_mes_tratamiento or self.ultimo, self.config.plazo_meses)
        self.empadronamiento = self.buscar_empadronamiento()
        self.renovar_medico = (
            sumar_meses(self.empadronamiento.ultimo_legajo_medico, self.config.renovacion_meses)
            if self.empadronamiento and self.empadronamiento.ultimo_legajo_medico else None
        )
        self.checklist = self.armar_checklist()

    def buscar_empadronamiento(self):
        if not self.legajo.cronico or not self.pedido.diagnostico_sistema or not self.pedido.diagnostico_codigo:
            return None
        afiliado = self.solicitud.afiliado
        if hasattr(afiliado, "_surge_empadronamientos"):
            return next((r for r in afiliado._surge_empadronamientos
                         if r.diagnostico_sistema == self.pedido.diagnostico_sistema
                         and r.diagnostico_codigo == self.pedido.diagnostico_codigo), None)
        return m.EmpadronamientoSurge.objects.filter(
            afiliado=afiliado, diagnostico_sistema=self.pedido.diagnostico_sistema,
            diagnostico_codigo=self.pedido.diagnostico_codigo,
        ).first()

    def armar_checklist(self):
        adjuntos = {}
        for documento in self.legajo.documentos.all():
            adjuntos.setdefault(documento.clave, documento.ruta)
        prescripcion = getattr(self.solicitud, "prescripcion", None)
        receta = self.pedido.receta_papel_ruta or (
            prescripcion.ruta if prescripcion and prescripcion.content_type == "application/pdf" else ""
        )
        factura_identificada = ""
        traza = ()
        trazable = False
        if self.factura:
            control = factura_compra.control_factura(self.factura, self.remito)
            if not any("no identifica al afiliado" in motivo for motivo in control["advertencias"]):
                factura_identificada = self.factura.pdf_ruta
            trazable = self.factura.trazable
            traza = tuple(self.factura.trazabilidad)
        if self.remito:
            trazable = trazable or self.remito.trazable
            traza = tuple(self.remito.trazabilidad) or traza

        def documento(clave, titulo, obligatorio=True, ruta="", editable=True, generado=()):
            manual = adjuntos.get(clave, "") if editable else ""
            fuente = "Adjunto del legajo" if manual else "Caso de compra" if ruta or generado else ""
            return Requisito(clave, titulo, obligatorio, fuente, manual or ruta, editable, generado)

        clave = (self.pedido.tipo_producto, self.pedido.diagnostico_sistema, self.pedido.diagnostico_codigo)
        if self.reglas is None:
            requisitos = personalizacion(self.org, self.pedido)
        else:
            if clave not in self.reglas:
                self.reglas[clave] = personalizacion(self.org, self.pedido)
            requisitos = self.reglas[clave]
        extras = [documento(d["clave"], d["titulo"], d["obligatorio"]) for d in requisitos]
        checklist = [
            Requisito("matricula", "Matrícula del médico prescriptor", True,
                      "Autorización" if self.pedido.matricula_numero else "", editable=False),
            documento("prescripcion", DOCUMENTOS_FIJOS["prescripcion"], ruta=receta),
            *extras,
            documento("factura", DOCUMENTOS_FIJOS["factura"], ruta=factura_identificada),
            documento("constancia_pago", DOCUMENTOS_FIJOS["constancia_pago"],
                      ruta=self.pago.comprobante_ruta if self.pago else "", editable=False),
            documento("remito", DOCUMENTOS_FIJOS["remito"], ruta=self.remito.pdf_ruta if self.remito else "", editable=False),
        ]
        if self.pedido.tipo_producto == m.TipoProductoCompra.PROTESIS:
            checklist.append(documento("implante", DOCUMENTOS_FIJOS["implante"], bool(self.remito and self.remito.implantable),
                                       ruta=self.remito.certificado_ruta if self.remito else ""))
        if trazable:
            checklist.append(documento("trazabilidad", DOCUMENTOS_FIJOS["trazabilidad"], editable=False, generado=traza))
        if self.pedido.amparo_limite:
            checklist.append(documento("oficio", DOCUMENTOS_FIJOS["oficio"], ruta=self.pedido.oficio_ruta, editable=False))
        if self.legajo.cronico:
            aceptado = self.empadronamiento and self.empadronamiento.estado == m.EmpadronamientoSurge.Estado.ACEPTADO
            vigente = self.renovar_medico and self.hoy < self.renovar_medico
            checklist.extend([
                Requisito("empadronamiento", "Empadronamiento SURGE aceptado", True,
                          "Empadronamiento" if aceptado else "", editable=False),
                Requisito("vigencia_medica", "Legajo médico actualizado", True,
                          "Empadronamiento" if vigente else "", editable=False),
            ])
        return checklist

    @property
    def listo(self):
        return bool(self.caso.estado == m.CasoCompra.Estado.PAGADO and self.pago and self.pago.comprobante_ruta
                    and not self.legajo.requiere_subsanar and all(r.completo or not r.obligatorio for r in self.checklist))

    @property
    def estado(self):
        if self.legajo.estado not in ESTADOS_EDICION:
            return self.legajo.estado
        if self.hoy > self.vence:
            return E.VENCIDO
        return E.LISTO if self.listo else E.INCOMPLETO

    @property
    def avisos(self):
        dias = (self.vence - self.hoy).days
        avisos = []
        if self.estado in ESTADOS_EDICION:
            ventanas = sorted(n for n in self.config.avisos_dias if dias <= n)
            if ventanas:
                avisos.append({"tipo": "vencimiento", "dias": dias, "umbral": ventanas[0]})
        if self.legajo.estado == E.PRESENTADO and self.legajo.presentado_en:
            sin_novedad = (self.hoy - self.legajo.presentado_en).days
            if sin_novedad >= self.config.sin_novedad_dias:
                avisos.append({"tipo": "sin_novedad", "dias": sin_novedad})
        if self.renovar_medico and self.hoy >= self.renovar_medico:
            avisos.append({"tipo": "renovacion_medica", "dias": (self.hoy - self.renovar_medico).days})
        return avisos

    @property
    def monto_esperado(self):
        if self.pagado is None:
            return None
        fecha_base = self.remito.fecha if self.remito else self.caso.fecha_retiro
        if self.topes is None:
            tope = m.TopeSurge.objects.filter(
                financiador=self.org, prestacion_id=self.solicitud.comun_id, vigente_desde__lte=fecha_base,
            ).values_list("importe", flat=True).first()
        else:
            tope = next((importe for vigente, importe in self.topes.get(self.solicitud.comun_id, ())
                         if vigente <= fecha_base), None)
        return min(self.pagado, tope) if tope is not None else self.pagado

    @property
    def no_recuperado(self):
        if self.pagado is None:
            return None
        return max(Decimal("0.00"), self.pagado - (self.legajo.importe_otorgado or Decimal("0.00")))


def legajo_de(caso):
    if not caso.pedido.tiene_recupero:
        raise ValidationError("Auditoría no indicó recupero para este caso.")
    legajo = m.LegajoSurge.objects.filter(caso=caso).first()
    if legajo is None:
        raise ValidationError("El caso todavía no tiene un legajo de recupero.")
    return legajo


def evento(legajo, usuario, accion, **datos):
    m.EventoLegajoSurge.objects.create(legajo=legajo, usuario=usuario, accion=accion, datos=datos)


def adjuntar(org, caso, usuario, clave, carga):
    requiere_armado(usuario, org)
    legajo = legajo_de(caso)
    contexto = EstadoLegajo(legajo, org)
    if contexto.estado not in ESTADOS_EDICION:
        raise ValidationError("Solo se pueden adjuntar documentos a un legajo abierto y en plazo.")
    campo = next((item for item in contexto.checklist if item.clave == clave), None)
    if not campo or not campo.editable:
        raise ValidationError("Este requisito se completa desde el caso original o no pertenece al checklist.")
    m.DocumentoLegajoSurge.objects.create(legajo=legajo, clave=clave, subido_por=usuario, **carga.guardar())
    evento(legajo, usuario, "adjuntar", clave=clave)
    return legajo


def actualizar_cronico(org, caso, usuario, cronico, estado=None, estado_fecha=None, ultimo_legajo_medico=None, **opciones):
    requiere_armado(usuario, org)
    legajo = legajo_de(caso)
    if legajo.estado not in ESTADOS_EDICION:
        raise ValidationError("El trámite ya está presentado o cerrado.")
    if cronico and not (caso.pedido.diagnostico_sistema and caso.pedido.diagnostico_codigo):
        raise ValidationError("El empadronamiento crónico requiere un diagnóstico codificado por Auditoría.")
    legajo.cronico = cronico
    if "ultimo_mes_tratamiento" in opciones:
        mes = opciones["ultimo_mes_tratamiento"]
        legajo.ultimo_mes_tratamiento = mes.replace(day=1) if mes else None
    legajo.save(update_fields=["cronico", "ultimo_mes_tratamiento"])
    if cronico and estado:
        if not estado_fecha or estado_fecha > timezone.localdate() or (ultimo_legajo_medico and ultimo_legajo_medico > timezone.localdate()):
            raise ValidationError("Ingresá fechas registradas hasta hoy.")
        m.EmpadronamientoSurge.objects.update_or_create(
            afiliado_id=caso.pedido.solicitud.afiliado_id, diagnostico_sistema=caso.pedido.diagnostico_sistema,
            diagnostico_codigo=caso.pedido.diagnostico_codigo,
            defaults={"estado": estado, "estado_fecha": estado_fecha, "ultimo_legajo_medico": ultimo_legajo_medico,
                      "actualizado_por": usuario},
        )
    evento(legajo, usuario, "empadronamiento", cronico=cronico, estado=estado,
           fecha=str(estado_fecha) if estado_fecha else None, ultimo_legajo_medico=str(ultimo_legajo_medico) if ultimo_legajo_medico else None,
           ultimo_mes_tratamiento=str(legajo.ultimo_mes_tratamiento) if legajo.ultimo_mes_tratamiento else None)
    return legajo


def completar_diagnostico(org, caso, usuario, sistema, codigo, descripcion=""):
    requerir_financiador(usuario, org.pk)
    if not puede_consultar_prescripciones(usuario, org.pk):
        raise PermissionDenied("Solo Auditoría Médica puede completar el diagnóstico de origen.")
    legajo = legajo_de(caso)
    if legajo.estado not in ESTADOS_EDICION:
        raise ValidationError("El trámite ya está presentado o cerrado.")
    pedido = m.PedidoCompraAutorizado.objects.select_for_update().get(pk=caso.pedido_id)
    if pedido.diagnostico_codigo:
        raise ValidationError("La autorización ya tiene un diagnóstico codificado.")
    pedido.diagnostico_sistema = sistema
    pedido.diagnostico_codigo = codigo
    pedido.diagnostico_descripcion = descripcion or pedido.diagnostico_descripcion
    pedido.save(update_fields=["diagnostico_sistema", "diagnostico_codigo", "diagnostico_descripcion"])
    evento(legajo, usuario, "diagnostico_completado")
    return legajo


def transicionar(org, caso, usuario, accion, *, motivo="", numero="", fecha=None, importe=None):
    legajo = legajo_de(caso)
    estado = EstadoLegajo(legajo, org)
    if accion == "otorgar":
        requerir_financiador(usuario, org.pk, escritura=True)
        if not puede_tesoreria(usuario, org.pk):
            raise PermissionDenied("Solo Tesorería puede registrar el recupero otorgado.")
    else:
        requerir_perfil(usuario, org, m.PerfilCompras.JEFE)
    if accion == "presentar":
        if estado.estado != E.LISTO or not numero or not fecha:
            raise ValidationError("Completá el legajo y el pago, e ingresá el número y la fecha de presentación.")
        if not timezone.localdate(caso.creado) <= fecha <= min(estado.hoy, estado.vence):
            raise ValidationError("La fecha de presentación debe estar dentro del plazo y no puede ser futura.")
        legajo.estado, legajo.numero_surge, legajo.presentado_en = E.PRESENTADO, numero, fecha
        legajo.motivo = ""
    elif accion == "subsanar":
        if estado.estado != E.INCOMPLETO or not legajo.requiere_subsanar or not motivo:
            raise ValidationError("Registrá la corrección del rechazo parcial dentro del plazo.")
        legajo.requiere_subsanar = False
        legajo.motivo = ""
    elif accion in ("aceptar", "rechazar_parcial", "rechazar_total"):
        if estado.estado != E.PRESENTADO:
            raise ValidationError("La respuesta de SURGE requiere una presentación registrada.")
        if accion != "aceptar" and not motivo:
            raise ValidationError("Indicá el motivo del rechazo.")
        legajo.estado = {"aceptar": E.ACEPTADO, "rechazar_parcial": E.INCOMPLETO, "rechazar_total": E.RECHAZADO_TOTAL}[accion]
        legajo.requiere_subsanar = accion == "rechazar_parcial"
        legajo.motivo = motivo
    elif accion == "otorgar":
        if estado.estado != E.ACEPTADO or not fecha or not importe or not legajo.presentado_en or not legajo.presentado_en <= fecha <= estado.hoy:
            raise ValidationError("Registrá fecha e importe del ingreso de un recupero aceptado.")
        if estado.pagado is None or importe > estado.pagado:
            raise ValidationError("El importe otorgado no puede superar el pago registrado.")
        if importe < estado.pagado and not motivo:
            raise ValidationError("Indicá el motivo por el que quedó un importe sin recuperar.")
        legajo.estado, legajo.fecha_otorgado, legajo.importe_otorgado = E.OTORGADO, fecha, importe
        legajo.motivo = motivo
    else:
        raise ValidationError("Elegí una acción válida.")
    legajo.save()
    evento(legajo, usuario, accion, motivo=motivo, numero=numero,
           fecha=str(fecha) if fecha else None, importe=str(importe) if importe is not None else None)
    return legajo
