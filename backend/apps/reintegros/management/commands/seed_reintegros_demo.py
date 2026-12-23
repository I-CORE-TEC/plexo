"""Suma Reintegros a la demo OSTEL: una cuenta por área y un trámite en cada estado.

No forma parte de `seed_ostel_demo` porque ese comando no modifica un escenario ya
cargado. Usa el circuito real, así que los historiales y documentos son consistentes.
"""
from datetime import timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts.models import Usuario
from apps.demo.management.commands.seed_ostel_demo import DOMINIO, ORGANIZACION, clave_demo, exigir_destino
from apps.documentos_pdf import pdf_una_pagina
from apps.financiadores.models import Afiliado, Financiador, MembresiaFinanciador
from apps.portal.models import CuentaPaciente
from apps.reintegros import archivos, avisos, circuito, reglas
from apps.reintegros.models import Estado, Reintegro

CUENTAS = {
    "mesa": ("Mesa Reintegros", {"reintegros_mesa": True}),
    "administrativa": ("Auditoría Administrativa", {"auditoria_administrativa": True, "resuelve_autorizaciones": True}),
    "medica": ("Auditoría Médica", {"auditoria_medica": True, "resuelve_autorizaciones": True}),
    "gerencia": ("Gerencia", {"auditoria_gerencia": True, "resuelve_autorizaciones": True}),
    "autorizacion": ("Autorización", {"reintegros_autorizacion": True}),
    "liquidacion": ("Liquidación", {"reintegros_liquidacion": True}),
}
FISCAL = {"cuit_emisor": "20000000001", "punto_venta": "00001", "cae": "12345678901234", "cbu": "2850590940090418135201"}
# Prestador, importe y pasos (área, acción, datos) hasta el estado que se quiere mostrar.
MESA = ("mesa", "pasar_auditoria", {})
FISCALES = ("administrativa", "guardar_fiscal", None)
APROBAR = ("administrativa", "aprobar", {})
AUTORIZAR = ("autorizacion", "autorizar", {})
TRAMITES = [
    ("Farmacia de Prueba", "9800.00", Estado.RECHAZADO, [
        MESA, ("administrativa", "rechazar", {"motivo": "La factura no corresponde a la prestación de la indicación médica."})]),
    ("Óptica Modelo", "18750.00", Estado.TESORERIA, [
        MESA, FISCALES, APROBAR, AUTORIZAR,
        ("liquidacion", "cerrar_liquidacion", {"importe_reconocido": Decimal("18750.00"), "observacion": ""})]),
    ("Laboratorio Ficticio", "21000.00", Estado.LIQUIDACION, [MESA, FISCALES, APROBAR, AUTORIZAR]),
    ("Centro Médico Demo", "54000.00", Estado.AUTORIZAR, [
        MESA, FISCALES, ("administrativa", "derivar", {"destino": "medica", "motivo": "Evaluar si la indicación corresponde."}),
        ("medica", "dictaminar", {"patologia": "Ejemplo sin datos reales", "prestacion": "Prestación de ejemplo",
                                  "fundamento": "Texto de ejemplo del fundamento médico."}), APROBAR]),
    ("Traslados Muestra", "36200.00", Estado.GERENCIA, [
        MESA, ("administrativa", "derivar", {"destino": "gerencia", "motivo": "Prestador fuera de la zona habitual."})]),
    ("Clínica Ejemplo", "126300.00", Estado.MEDICA, [
        MESA, ("administrativa", "derivar", {"destino": "medica", "motivo": "Evaluar si la indicación corresponde al tratamiento."})]),
    ("Kinesiología Demo", "15400.00", Estado.ADMINISTRATIVA, [MESA]),
    ("Consultorio Norte", "32500.00", Estado.DOCUMENTACION, [
        ("mesa", "pedir_documentacion", {"documentos": ["indicacion"], "motivo": "La indicación médica no tiene fecha. Subí una que la incluya."})]),
    ("Consultorio Demo", "48000.00", Estado.MESA, []),
]


def _archivo(clave, titulo, prestador, importe):
    contenido = pdf_una_pagina([(17, f"{titulo} (ejemplo)"), (11, prestador), (11, f"Importe: $ {importe}"),
                                (11, "Documento ficticio para demostración, sin validez.")])
    return SimpleUploadedFile(f"{clave}-ejemplo.pdf", contenido, content_type="application/pdf")


class Command(BaseCommand):
    help = "Agrega Reintegros a la demo OSTEL ya cargada. Requiere SEED_DEMO_OSTEL=True y no admite producción."

    def handle(self, *args, **options):
        exigir_destino()
        with avisos.silenciados(), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [50820261223])
            org = Financiador.objects.filter(nombre=ORGANIZACION).first()
            cuenta = CuentaPaciente.objects.filter(email=f"paciente@{DOMINIO}").first()
            if org is None or cuenta is None:
                raise CommandError("Primero cargá la demo con seed_ostel_demo. No se modificó ningún dato.")
            afiliado = Afiliado.objects.filter(financiador=org, documento=cuenta.documento).first()
            if afiliado is None:
                raise CommandError("La cuenta de demostración no tiene afiliación en OSTEL. No se modificó ningún dato.")
            self.usuarios = {area: self._cuenta(org, area) for area in CUENTAS}
            creados = sum(self._tramite(org, cuenta, afiliado, n, *fila) for n, fila in enumerate(TRAMITES, 1))
        self.stdout.write(f"Reintegros demo: {creados} trámites nuevos. Cuentas: "
                          + ", ".join(sorted(u.email for u in self.usuarios.values())))

    def _cuenta(self, org, area):
        nombre, designaciones = CUENTAS[area]
        email = f"reintegros-{area}@{DOMINIO}"
        usuario = Usuario.objects.filter(email=email).first()
        if usuario is None:
            usuario = Usuario.objects.create_user(email, clave_demo(), nombre=nombre, apellido="Demo OSTEL")
            MembresiaFinanciador.objects.create(financiador=org, usuario=usuario, rol="operador", **designaciones)
        return usuario

    def _tramite(self, org, cuenta, afiliado, n, prestador, importe, destino, pasos):
        clave = uuid5(NAMESPACE_URL, f"plexo-demo-reintegro-{n}")
        if Reintegro.objects.filter(cuenta=cuenta, clave_envio=clave).exists():
            return False
        adjuntos = []
        for documento, (titulo, _, _) in reglas.DOCUMENTOS.items():
            archivo = _archivo(documento, titulo, prestador, importe)
            adjuntos.append((documento, titulo, archivo, archivos.validar(documento, archivo)))
        reintegro, _ = circuito.presentar(
            cuenta=cuenta, afiliacion=afiliado, clave_envio=clave, adjuntos=adjuntos,
            datos={"motivo": "Pagué la prestación de forma particular porque no encontré turno en la cartilla.",
                   "prestador": prestador, "fecha_factura": timezone.localdate() - timedelta(days=n + 3),
                   "numero_factura": f"{n:08d}", "importe": Decimal(importe)})
        if pasos and pasos[0] is MESA:
            for adjunto in reintegro.adjuntos.all():
                circuito.controlar(usuario=self.usuarios["mesa"], financiador_id=org.pk, reintegro_id=reintegro.pk,
                                   adjunto_id=adjunto.pk, legible=True, puede_ver=lambda _: True)
        for orden, (area, accion, datos) in enumerate(pasos):
            if datos is None:
                datos = {**FISCAL, "numero_comprobante": f"{n:08d}", "importe_fiscal": Decimal(importe)}
            reintegro.refresh_from_db()
            circuito.ejecutar(
                usuario=self.usuarios[area], financiador_id=org.pk, reintegro_id=reintegro.pk, accion=accion,
                revision=reintegro.revision, clave=uuid5(clave, str(orden)), datos=datos)
        reintegro.refresh_from_db()
        if reintegro.estado != destino:
            raise CommandError(f"El trámite {n} de la demo quedó en un estado inesperado.")
        return True
