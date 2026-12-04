"""Ayuda de pruebas para el Admin con lecturas auditadas (#172, AUD-042).

Las pruebas que no tratan sobre el motivo del acceso excepcional lo declaran
al entrar, como haría el operador antes de mirar. No es un TestCase para que
el runner no lo descubra.
"""
from apps.admin_lecturas import declarar_motivo_en_sesion

MOTIVO_PRUEBA = "Prueba automatizada del Admin con motivo declarado"


def declarar_motivo(client, motivo=MOTIVO_PRUEBA):
    sesion = client.session
    declarar_motivo_en_sesion(sesion, motivo)
    sesion.save()


def entrar_con_motivo(client, usuario):
    client.force_login(usuario)
    declarar_motivo(client)


class MotivoDeclaradoAlEntrar:
    """Mixin de TestCase: cada `self.client.force_login` deja el motivo declarado."""

    @classmethod
    def _pre_setup(cls):
        # En `_pre_setup` (classmethod en Django 6) y no en `setUp`: corre aunque la
        # prueba defina su propio `setUp` sin llamar a super, justo después de crear
        # el cliente.
        super()._pre_setup()
        cliente = cls.client
        original = cliente.force_login

        def force_login(usuario, backend=None):
            original(usuario, backend)
            declarar_motivo(cliente)

        cliente.force_login = force_login
