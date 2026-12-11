"""Base común de las pruebas de la API de la ticketera (sin pruebas propias)."""
import os
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APIClient

from apps.accounts.models import Usuario
from apps.financiadores.models import Financiador, MembresiaFinanciador

from . import catalogo, motor
from .models import AreaTicketera, IntegranteArea, MotivoTicket, TipoSolicitante

BASE = "/api/ticketera"
SOPORTE = "Problema con el sistema PLEXO"
OTROS = "Otros"
PDF = b"%PDF-1.4 sintetico"
ROLES = ["miembro", "auditor", "operador", "referente", "mesa", "admin", "superusuario"]


def pdf(nombre="constancia.pdf", contenido=PDF, content_type="application/pdf"):
    return SimpleUploadedFile(nombre, contenido, content_type=content_type)


class ApiBase:
    """Dos obras sociales con catálogo y una persona por cada rol de la matriz S26.

    Se usa como mixin: `class Pruebas(ApiBase, TestCase)`.
    """

    @classmethod
    def usuario(cls, correo, rol=None, area=None, referente=False, fin=None, **extra):
        usuario = Usuario.objects.create_user(f"{correo}@example.test", "x", nombre=correo.capitalize(), **extra)
        if rol:
            MembresiaFinanciador.objects.create(financiador=fin or cls.fin, usuario=usuario, rol=rol)
        if area:
            IntegranteArea.objects.create(area=cls.areas[area], usuario=usuario, referente=referente)
        return usuario

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.fin = Financiador.objects.create(nombre="Obra social API", tipo="obra_social")
        cls.otra = Financiador.objects.create(nombre="Otra obra social API", tipo="obra_social")
        catalogo.asegurar_catalogo(cls.fin)
        catalogo.asegurar_catalogo(cls.otra)
        cls.areas = {a.nombre: a for a in AreaTicketera.objects.filter(financiador=cls.fin)}
        cls.motivos = {m.nombre: m for m in MotivoTicket.objects.filter(financiador=cls.fin)}
        cls.tipos = {t.codigo: t for t in TipoSolicitante.objects.all()}
        cls.usuarios = {
            "miembro": cls.usuario("miembro", "operador"),
            "auditor": cls.usuario("auditor", "auditor", area="Soporte PLEXO"),
            "operador": cls.usuario("operador", "operador", area="Soporte PLEXO"),
            "referente": cls.usuario("referente", "operador", area="Soporte PLEXO", referente=True),
            "mesa": cls.usuario("mesa", "operador", area="Mesa de entradas"),
            "admin": cls.usuario("admin", "admin"),
            "superusuario": cls.usuario("super", is_superuser=True, is_staff=True),
        }
        cls.solicitante = cls.usuario("solicitante", "auditor")
        cls.informatica = cls.usuario("informatica", "operador", area="Informática")
        cls.ajeno = cls.usuario("ajeno", "admin", fin=cls.otra)

    def setUp(self):
        # Los adjuntos van a un directorio temporal fuera del repositorio.
        self.media = tempfile.mkdtemp(prefix="ticketera-api-")
        ajuste = override_settings(MEDIA_ROOT=self.media)
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)

    def cliente(self, usuario):
        if isinstance(usuario, str):
            usuario = self.usuarios[usuario]
        cliente = APIClient()
        cliente.force_authenticate(usuario)
        return cliente

    @classmethod
    def ticket(cls, creador=None, motivo=SOPORTE, estado="recibido", **extra):
        """Ticket propio creado por el motor; `estado` lo lleva por las transiciones válidas."""
        ticket = motor.crear(financiador=cls.fin, usuario=creador or cls.solicitante,
                             motivo=cls.motivos[motivo], descripcion="Pantalla trabada", **extra)
        admin = cls.usuarios["admin"]
        if estado in ("en_analisis", "esperando_dato", "solucionado"):
            ticket = motor.tomar(ticket, admin)
        if estado == "esperando_dato":
            ticket = motor.pedir_dato(ticket, admin, "¿Qué pantalla?")
        if estado == "solucionado":
            ticket = motor.solucionar(ticket, admin, "Resuelto")
        return ticket

    def archivos_guardados(self):
        return [os.path.join(raiz, nombre) for raiz, _, nombres in os.walk(self.media) for nombre in nombres]
