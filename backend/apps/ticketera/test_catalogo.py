"""Catálogo inicial y reglas de configuración de áreas y motivos (#347)."""
from django.test import TestCase

from apps.accounts.models import Usuario
from apps.financiadores.models import Financiador, MembresiaFinanciador

from . import catalogo, motor
from .models import AreaTicketera, IntegranteArea, MotivoTicket, Ticket, TipoSolicitante

TODOS = {"afiliado", "prestador", "otro", "personal_interno"}

# Tabla de la sección 5 del documento «Ticketera PLEXO», tal como la fija la spec S27.
MOTIVOS_ESPERADOS = [
    ("Reclamo de pago / retenciones", {"prestador"}, "Tesorería"),
    ("Enviar facturas o documentación para cobrar", {"prestador"}, "Liquidaciones"),
    ("Pedir una autorización", {"afiliado", "prestador"}, "Autorizaciones"),
    ("Paciente internado / novedades de internación", {"prestador"}, "Auditoría médica"),
    ("Medicamentos de alto costo e insumos", {"prestador", "afiliado"}, "Auditoría médica"),
    ("Consulta de cobertura", {"afiliado"}, "Atención al afiliado"),
    ("No figuro en el padrón / alta / datos personales", {"afiliado"}, "Beneficiarios / Padrón"),
    ("Quiero ser prestador / afiliado", {"otro"}, "Mesa de entradas"),
    ("No puedo entrar / me falta un acceso en PLEXO", {"personal_interno"}, "Informática"),
    ("Problema con el sistema PLEXO", TODOS, "Soporte PLEXO"),
    ("Otros", TODOS, "Mesa de entradas"),
]
AREAS_ESPERADAS = {
    "Mesa de entradas", "Tesorería", "Liquidaciones", "Autorizaciones", "Auditoría médica", "Compras",
    "Atención al afiliado", "Beneficiarios / Padrón", "Informática", "Soporte PLEXO",
}


def nueva_organizacion(nombre):
    return Financiador.objects.create(nombre=nombre, tipo="obra_social")


class AsegurarCatalogoTests(TestCase):
    def setUp(self):
        self.fin = nueva_organizacion("Obra social catálogo")

    def test_sin_tipos_de_solicitante_los_recrea_y_completa_el_catalogo(self):
        TipoSolicitante.objects.all().delete()
        self.assertTrue(catalogo.asegurar_catalogo(self.fin))
        self.assertEqual(
            list(TipoSolicitante.objects.values_list("codigo", "nombre", "orden", "activo")),
            [("afiliado", "Afiliado", 1, True), ("prestador", "Prestador", 2, True), ("otro", "Otro", 3, True),
             ("personal_interno", "Personal interno", 4, True)])
        self.assertEqual(MotivoTicket.objects.filter(financiador=self.fin).count(), len(MOTIVOS_ESPERADOS))

    def test_los_tipos_se_recrean_aunque_la_organizacion_ya_tenga_areas(self):
        catalogo.asegurar_catalogo(self.fin)
        TipoSolicitante.objects.filter(codigo="prestador").delete()
        self.assertFalse(catalogo.asegurar_catalogo(self.fin))
        self.assertTrue(TipoSolicitante.objects.filter(codigo="prestador").exists())

    def test_asegurar_tipos_no_pisa_lo_que_el_admin_edito_y_no_repite(self):
        TipoSolicitante.objects.filter(codigo="otro").update(nombre="Visitante", orden=9, activo=False)
        TipoSolicitante.objects.filter(codigo="afiliado").delete()
        catalogo.asegurar_tipos()
        self.assertEqual(TipoSolicitante.objects.count(), 4)
        otro = TipoSolicitante.objects.get(codigo="otro")
        self.assertEqual((otro.nombre, otro.orden, otro.activo), ("Visitante", 9, False))
        with self.assertNumQueries(1):
            catalogo.asegurar_tipos()
        self.assertEqual(TipoSolicitante.objects.count(), 4)

    def test_crea_exactamente_las_areas_de_la_spec(self):
        self.assertTrue(catalogo.asegurar_catalogo(self.fin))
        areas = AreaTicketera.objects.filter(financiador=self.fin)
        self.assertEqual({a.nombre for a in areas}, AREAS_ESPERADAS)
        self.assertEqual(areas.count(), 10)
        self.assertTrue(all(a.activa for a in areas))
        self.assertEqual(list(areas.filter(es_mesa_entradas=True).values_list("nombre", flat=True)),
                         ["Mesa de entradas"])
        self.assertFalse(MotivoTicket.objects.filter(financiador=self.fin, area_destino__nombre="Compras").exists())

    def test_crea_exactamente_los_motivos_de_la_spec(self):
        catalogo.asegurar_catalogo(self.fin)
        motivos = list(MotivoTicket.objects.filter(financiador=self.fin).order_by("orden"))
        self.assertEqual([m.orden for m in motivos], list(range(1, 12)))
        obtenidos = [(m.nombre, set(m.tipos.values_list("codigo", flat=True)), m.area_destino.nombre)
                     for m in motivos]
        self.assertEqual(obtenidos, MOTIVOS_ESPERADOS)
        self.assertTrue(all(m.activo for m in motivos))
        self.assertEqual([m.nombre for m in motivos if m.es_otros], ["Otros"])

    def test_es_idempotente(self):
        catalogo.asegurar_catalogo(self.fin)
        self.assertFalse(catalogo.asegurar_catalogo(self.fin))
        self.assertEqual(AreaTicketera.objects.filter(financiador=self.fin).count(), 10)
        self.assertEqual(MotivoTicket.objects.filter(financiador=self.fin).count(), 11)

    def test_no_deshace_lo_que_el_administrador_cambio(self):
        catalogo.asegurar_catalogo(self.fin)
        compras = AreaTicketera.objects.get(financiador=self.fin, nombre="Compras")
        catalogo.actualizar_area(compras, nombre="Compras y contrataciones", activa=False)
        catalogo.actualizar_motivo(MotivoTicket.objects.get(financiador=self.fin, nombre="Consulta de cobertura"),
                                   activo=False)

        catalogo.asegurar_catalogo(self.fin)

        compras.refresh_from_db()
        self.assertEqual((compras.nombre, compras.activa), ("Compras y contrataciones", False))
        self.assertFalse(MotivoTicket.objects.get(financiador=self.fin, nombre="Consulta de cobertura").activo)
        self.assertEqual(AreaTicketera.objects.filter(financiador=self.fin).count(), 10)

    def test_no_pisa_un_catalogo_armado_a_mano(self):
        catalogo.crear_area(self.fin, nombre="Solo mía")
        self.assertFalse(catalogo.asegurar_catalogo(self.fin))
        self.assertEqual(list(AreaTicketera.objects.filter(financiador=self.fin).values_list("nombre", flat=True)),
                         ["Solo mía"])

    def test_cada_organizacion_tiene_el_suyo(self):
        otra = nueva_organizacion("Otra obra social catálogo")
        catalogo.asegurar_catalogo(self.fin)
        self.assertEqual(AreaTicketera.objects.filter(financiador=otra).count(), 0)
        catalogo.asegurar_catalogo(otra)
        self.assertEqual(AreaTicketera.objects.filter(financiador=otra).count(), 10)
        self.assertEqual(AreaTicketera.objects.filter(financiador=self.fin).count(), 10)
        self.assertEqual(MotivoTicket.objects.filter(financiador=otra, es_otros=True).count(), 1)


class ConfiguracionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.fin = nueva_organizacion("Obra social configuración")
        cls.otra = nueva_organizacion("Otra obra social configuración")
        catalogo.asegurar_catalogo(cls.fin)
        catalogo.asegurar_catalogo(cls.otra)
        cls.admin = Usuario.objects.create_user("admin-config@example.test", "x", nombre="Admin")
        MembresiaFinanciador.objects.create(financiador=cls.fin, usuario=cls.admin, rol="admin")

    def area(self, nombre, fin=None):
        return AreaTicketera.objects.get(financiador=fin or self.fin, nombre=nombre)

    def motivo(self, nombre, fin=None):
        return MotivoTicket.objects.get(financiador=fin or self.fin, nombre=nombre)

    def tipos(self, *codigos):
        return list(TipoSolicitante.objects.filter(codigo__in=codigos).values_list("pk", flat=True))

    def usuario(self, correo, rol="operador", activo=True, fin=None):
        usuario = Usuario.objects.create_user(f"{correo}@example.test", "x", nombre=correo)
        MembresiaFinanciador.objects.create(financiador=fin or self.fin, usuario=usuario, rol=rol, activo=activo)
        return usuario

    # --- Áreas ---

    def test_crear_area(self):
        area = catalogo.crear_area(self.fin, nombre="  Recursos   humanos ")
        self.assertEqual((area.nombre, area.activa, area.es_mesa_entradas, area.financiador), (
            "Recursos humanos", True, False, self.fin))
        self.assertFalse(catalogo.crear_area(self.fin, nombre="Archivo", activa=False).activa)

    def test_crear_area_rechaza_nombre_vacio_repetido_o_largo(self):
        for nombre in ("", "   ", None, "x" * 121, "Tesorería", "tesorería"):
            with self.subTest(nombre=nombre), self.assertRaises(motor.ErrorTicket):
                catalogo.crear_area(self.fin, nombre=nombre)
        # El mismo nombre en otra organización es válido.
        self.assertEqual(AreaTicketera.objects.filter(nombre="Tesorería").count(), 2)

    def test_el_flag_de_mesa_de_entradas_no_se_configura(self):
        with self.assertRaises(TypeError):
            catalogo.crear_area(self.fin, nombre="Otra mesa", es_mesa_entradas=True)
        with self.assertRaises(TypeError):
            catalogo.actualizar_area(self.area("Compras"), es_mesa_entradas=True)

    def test_renombrar_area(self):
        area = catalogo.actualizar_area(self.area("Compras"), nombre="Compras y contrataciones")
        self.assertEqual(AreaTicketera.objects.get(pk=area.pk).nombre, "Compras y contrataciones")
        # Conservar el propio nombre no choca consigo mismo.
        catalogo.actualizar_area(area, nombre="Compras y contrataciones")
        with self.assertRaises(motor.ErrorTicket):
            catalogo.actualizar_area(area, nombre="Tesorería")

    def test_desactivar_y_reactivar_area_libre(self):
        compras = self.area("Compras")
        self.assertFalse(catalogo.actualizar_area(compras, activa=False).activa)
        self.assertTrue(catalogo.actualizar_area(compras, activa=True).activa)

    def test_la_mesa_de_entradas_no_se_desactiva(self):
        with self.assertRaisesMessage(motor.ErrorTicket, "mesa de entradas"):
            catalogo.actualizar_area(self.area("Mesa de entradas"), activa=False)
        self.assertTrue(self.area("Mesa de entradas").activa)

    def test_no_se_desactiva_un_area_destino_de_motivos_activos(self):
        with self.assertRaisesMessage(motor.ErrorTicket, "motivos activos"):
            catalogo.actualizar_area(self.area("Tesorería"), activa=False)
        catalogo.actualizar_motivo(self.motivo("Reclamo de pago / retenciones"), activo=False)
        self.assertFalse(catalogo.actualizar_area(self.area("Tesorería"), activa=False).activa)

    def test_no_se_desactiva_un_area_con_tickets_sin_solucionar(self):
        nueva = catalogo.crear_area(self.fin, nombre="Archivo")
        ticket = motor.crear(
            financiador=self.fin, usuario=self.admin, motivo=self.motivo("Otros"), tipo_solicitante=TipoSolicitante.objects.get(codigo="otro"),
            descripcion="Consulta", canal="papel", solicitante_nombre="Tercero")
        motor.derivar(ticket, self.admin, nueva, "Corresponde a archivo")

        with self.assertRaisesMessage(motor.ErrorTicket, "tickets sin solucionar"):
            catalogo.actualizar_area(nueva, activa=False)

        motor.solucionar(ticket, self.admin, "Resuelto")
        self.assertFalse(catalogo.actualizar_area(nueva, activa=False).activa)
        ticket.refresh_from_db()
        self.assertEqual(ticket.area_id, nueva.pk)

    def test_integrantes_reemplazan_el_conjunto(self):
        ana, beto, carla = self.usuario("ana"), self.usuario("beto", rol="auditor"), self.usuario("carla", rol="admin")
        compras = self.area("Compras")
        catalogo.actualizar_area(compras, integrantes=[
            {"usuario": ana.pk, "referente": True}, {"usuario": beto.pk, "referente": False}])
        self.assertEqual(
            sorted(IntegranteArea.objects.filter(area=compras).values_list("usuario_id", "referente")),
            sorted([(ana.pk, True), (beto.pk, False)]))

        catalogo.actualizar_area(compras, integrantes=[
            {"usuario": ana.pk, "referente": False}, {"usuario": carla.pk}])
        self.assertEqual(
            sorted(IntegranteArea.objects.filter(area=compras).values_list("usuario_id", "referente")),
            sorted([(ana.pk, False), (carla.pk, False)]))

        catalogo.actualizar_area(compras, integrantes=[])
        self.assertFalse(IntegranteArea.objects.filter(area=compras).exists())

    def test_integrantes_sin_cambios_no_se_tocan(self):
        ana = self.usuario("ana")
        compras = self.area("Compras")
        catalogo.actualizar_area(compras, integrantes=[{"usuario": ana.pk, "referente": True}])
        catalogo.actualizar_area(compras, nombre="Compras 2")
        self.assertTrue(IntegranteArea.objects.get(area=compras, usuario=ana).referente)

    def test_integrantes_invalidos_se_rechazan_sin_cambiar_nada(self):
        ana = self.usuario("ana")
        baja = self.usuario("baja", activo=False)
        ajena = self.usuario("ajena", fin=self.otra)
        desactivada = self.usuario("desactivada")
        Usuario.objects.filter(pk=desactivada.pk).update(is_active=False)
        sin_cuenta = Usuario.objects.create_user("sincuenta@example.test", "x", nombre="Sin cuenta")
        compras = self.area("Compras")
        catalogo.actualizar_area(compras, integrantes=[{"usuario": ana.pk, "referente": True}])
        casos = {
            "membresía inactiva": [{"usuario": baja.pk}],
            "cuenta desactivada": [{"usuario": desactivada.pk}],
            "otra organización": [{"usuario": ajena.pk}],
            "sin membresía": [{"usuario": sin_cuenta.pk}],
            "duplicado": [{"usuario": ana.pk}, {"usuario": ana.pk, "referente": True}],
            "sin usuario": [{"referente": True}],
            "usuario no numérico": [{"usuario": "abc"}],
        }
        for nombre, integrantes in casos.items():
            with self.subTest(nombre), self.assertRaisesMessage(
                    motor.ErrorTicket,
                    "Solo pueden integrar el área personas con acceso activo a la organización." if nombre in (
                        "membresía inactiva", "cuenta desactivada", "otra organización", "sin membresía") else ""):
                catalogo.actualizar_area(compras, nombre="No debe guardarse", integrantes=integrantes)
        compras.refresh_from_db()
        self.assertEqual(compras.nombre, "Compras")
        self.assertEqual(list(IntegranteArea.objects.filter(area=compras).values_list("usuario_id", flat=True)),
                         [ana.pk])

    # --- Motivos ---

    def test_crear_motivo(self):
        compras = self.area("Compras")
        motivo = catalogo.crear_motivo(self.fin, nombre="Pedido de compra", area_destino=compras,
                                       tipos=self.tipos("personal_interno"))
        self.assertEqual((motivo.nombre, motivo.area_destino, motivo.activo, motivo.es_otros, motivo.orden),
                         ("Pedido de compra", compras, True, False, 12))
        self.assertEqual(list(motivo.tipos.values_list("codigo", flat=True)), ["personal_interno"])
        otro = catalogo.crear_motivo(self.fin, nombre="Otro pedido", area_destino=compras,
                                     tipos=self.tipos("afiliado", "otro"), activo=False)
        self.assertEqual((otro.orden, otro.activo), (13, False))

    def test_crear_motivo_rechaza_datos_invalidos(self):
        compras = self.area("Compras")
        inactiva = catalogo.crear_area(self.fin, nombre="Inactiva", activa=False)
        inactivo = TipoSolicitante.objects.get(codigo="otro")
        inactivo.activo = False
        inactivo.save()
        validos = self.tipos("afiliado")
        casos = {
            "nombre vacío": dict(nombre="", area_destino=compras, tipos=validos),
            "nombre repetido": dict(nombre="otros", area_destino=compras, tipos=validos),
            "área inactiva": dict(nombre="Nuevo", area_destino=inactiva, tipos=validos),
            "área de otra organización": dict(nombre="Nuevo", area_destino=self.area("Compras", self.otra),
                                              tipos=validos),
            "sin área": dict(nombre="Nuevo", area_destino=None, tipos=validos),
            "sin tipos": dict(nombre="Nuevo", area_destino=compras, tipos=[]),
            "tipo inexistente": dict(nombre="Nuevo", area_destino=compras, tipos=[999999]),
            "tipo inactivo": dict(nombre="Nuevo", area_destino=compras, tipos=[inactivo.pk]),
            "tipo no numérico": dict(nombre="Nuevo", area_destino=compras, tipos=["x"]),
        }
        for nombre, datos in casos.items():
            with self.subTest(nombre), self.assertRaises(motor.ErrorTicket):
                catalogo.crear_motivo(self.fin, **datos)
        self.assertEqual(MotivoTicket.objects.filter(financiador=self.fin).count(), 11)

    def test_el_flag_otros_no_se_configura(self):
        with self.assertRaises(TypeError):
            catalogo.crear_motivo(self.fin, nombre="Falso otros", area_destino=self.area("Compras"),
                                  tipos=self.tipos("otro"), es_otros=True)
        with self.assertRaises(TypeError):
            catalogo.actualizar_motivo(self.motivo("Consulta de cobertura"), es_otros=True)

    def test_actualizar_motivo(self):
        motivo = self.motivo("Consulta de cobertura")
        compras = self.area("Compras")
        actualizado = catalogo.actualizar_motivo(
            motivo, nombre="Cobertura y planes", area_destino=compras, tipos=self.tipos("afiliado", "otro"))
        motivo = MotivoTicket.objects.get(pk=actualizado.pk)
        self.assertEqual((motivo.nombre, motivo.area_destino), ("Cobertura y planes", compras))
        self.assertEqual(set(motivo.tipos.values_list("codigo", flat=True)), {"afiliado", "otro"})
        with self.assertRaises(motor.ErrorTicket):
            catalogo.actualizar_motivo(motivo, nombre="Otros")

    def test_actualizar_motivo_rechaza_datos_invalidos_sin_guardar_nada(self):
        motivo = self.motivo("Consulta de cobertura")
        inactiva = catalogo.crear_area(self.fin, nombre="Inactiva", activa=False)
        casos = {
            "área inactiva": dict(area_destino=inactiva),
            "área de otra organización": dict(area_destino=self.area("Compras", self.otra)),
            "sin tipos": dict(tipos=[]),
            "tipo inexistente": dict(tipos=[999999]),
        }
        for nombre, datos in casos.items():
            with self.subTest(nombre), self.assertRaises(motor.ErrorTicket):
                catalogo.actualizar_motivo(motivo, nombre="No debe guardarse", **datos)
        motivo.refresh_from_db()
        self.assertEqual(motivo.nombre, "Consulta de cobertura")
        self.assertEqual(motivo.area_destino.nombre, "Atención al afiliado")
        self.assertEqual(list(motivo.tipos.values_list("codigo", flat=True)), ["afiliado"])

    def test_otros_no_se_desactiva_ni_se_redirige(self):
        otros = self.motivo("Otros")
        with self.assertRaisesMessage(motor.ErrorTicket, "no se puede desactivar"):
            catalogo.actualizar_motivo(otros, activo=False)
        with self.assertRaisesMessage(motor.ErrorTicket, "mesa de entradas"):
            catalogo.actualizar_motivo(otros, area_destino=self.area("Compras"))
        otros.refresh_from_db()
        self.assertEqual((otros.activo, otros.area_destino.nombre), (True, "Mesa de entradas"))
        # Mantener la mesa como destino y cambiar los tipos sí es válido.
        catalogo.actualizar_motivo(otros, area_destino=self.area("Mesa de entradas"), tipos=self.tipos("otro"))

    def test_activar_un_motivo_exige_area_activa(self):
        compras = self.area("Compras")
        motivo = catalogo.crear_motivo(self.fin, nombre="Pedido", area_destino=compras, tipos=self.tipos("otro"))
        catalogo.actualizar_motivo(motivo, activo=False)
        catalogo.actualizar_area(compras, activa=False)
        with self.assertRaisesMessage(motor.ErrorTicket, "área de destino debe estar activa"):
            catalogo.actualizar_motivo(motivo, activo=True)
        # Cambiando a un área activa en la misma operación sí se activa.
        activo = catalogo.actualizar_motivo(motivo, area_destino=self.area("Informática"), activo=True)
        self.assertTrue(activo.activo)

    def test_desactivar_un_motivo_no_toca_tickets_existentes(self):
        motivo = self.motivo("Reclamo de pago / retenciones")
        ticket = motor.crear(
            financiador=self.fin, usuario=self.admin, motivo=motivo, canal="papel", solicitante_nombre="Prestador",
            tipo_solicitante=TipoSolicitante.objects.get(codigo="prestador"), descripcion="Retención")
        catalogo.actualizar_motivo(motivo, activo=False)
        ticket.refresh_from_db()
        self.assertEqual((ticket.motivo_id, ticket.area.nombre, ticket.estado), (motivo.pk, "Tesorería", "recibido"))
