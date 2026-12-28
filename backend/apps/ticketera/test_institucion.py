"""Ticketera de una institución (#367): permisos por `Membresia`, API y aislamiento."""
import datetime

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from apps.accounts.models import Membresia, Usuario
from apps.casos.models import Notificacion
from apps.financiadores.models import Financiador, MembresiaFinanciador
from apps.instituciones.models import Institucion

from . import alertas, catalogo, motor, permisos
from . import organizacion as org
from .models import AdjuntoTicket, AreaTicketera, IntegranteArea, MotivoTicket, Ticket, TipoSolicitante
from .test_api_base import BASE, ApiBase

CONTEXTO = f"{BASE}/contexto/"
TICKETS = f"{BASE}/tickets/"
AREAS = f"{BASE}/areas/"
MOTIVOS = f"{BASE}/motivos/"
USUARIOS = f"{BASE}/usuarios/"
PARAMETROS = f"{BASE}/parametros/"
SOPORTE = "Problema con el sistema PLEXO"
MANTENIMIENTO = "Pedido de mantenimiento o reparación"
# Mismo id para el financiador y la institución: deben seguir siendo organizaciones distintas.
MISMO_ID = 9367


class InstitucionBase(ApiBase):
    """Un hospital con su catálogo, una persona por rol institucional y, de fondo,
    las obras sociales de `ApiBase` (una con el mismo id que el hospital)."""

    @classmethod
    def miembro(cls, correo, *roles, area=None, referente=False, inst=None):
        usuario = Usuario.objects.create_user(f"{correo}@example.test", "x", nombre=correo.capitalize())
        for rol in roles:
            Membresia.objects.create(usuario=usuario, institucion=inst or cls.inst, rol=rol)
        if area:
            IntegranteArea.objects.create(area=cls.areas_inst[area], usuario=usuario, referente=referente)
        return usuario

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.inst = Institucion.objects.create(pk=MISMO_ID, nombre="Hospital API")
        cls.fin_gemelo = Financiador.objects.create(pk=MISMO_ID, nombre="Obra social gemela", tipo="obra_social")
        cls.otra_inst = Institucion.objects.create(nombre="Otro hospital API")
        catalogo.asegurar_catalogo(cls.inst)
        cls.areas_inst = {a.nombre: a for a in AreaTicketera.objects.filter(institucion=cls.inst)}
        cls.motivos_inst = {m.nombre: m for m in MotivoTicket.objects.filter(institucion=cls.inst)}
        cls.del_hospital = {
            "medico": cls.miembro("medico-h", "medico"),
            "auditor": cls.miembro("reportes-h", "reportes", area="Soporte PLEXO"),
            "operador": cls.miembro("enfermera-h", "enfermeria", area="Soporte PLEXO"),
            "referente": cls.miembro("jefa-h", "jefe_area", area="Soporte PLEXO", referente=True),
            "mesa": cls.miembro("mesa-h", "administrativo", area="Mesa de entradas"),
            "admin": cls.miembro("admin-h", "admin"),
            "superusuario": cls.usuarios["superusuario"],
        }
        # Admin del financiador con el mismo id que el hospital: no es miembro del hospital.
        cls.admin_gemelo = cls.usuario("admin-gemelo", "admin", fin=cls.fin_gemelo)
        cls.de_otro_hospital = cls.miembro("admin-otro", "admin", inst=cls.otra_inst)

    def h(self, rol):
        return self.cliente(self.del_hospital[rol])

    def alta_hospital(self, creador="medico", motivo=SOPORTE, **extra):
        return motor.crear(institucion=self.inst, usuario=self.del_hospital[creador],
                           motivo=self.motivos_inst[motivo], descripcion="No anda el sistema", **extra)


class NivelesTests(InstitucionBase, TestCase):
    def nivel(self, usuario, inst=None):
        return org.nivel(usuario, org.de(inst or self.inst))

    def test_cada_rol_institucional_se_traduce_a_un_nivel_de_la_ticketera(self):
        esperados = {
            "admin": "admin", "auditor": "auditor", "reportes": "auditor", "configurador": "operador",
            "jefe_area": "operador", "administrativo": "operador", "enfermeria": "operador", "medico": "operador",
        }
        for rol, nivel in esperados.items():
            with self.subTest(rol=rol):
                self.assertEqual(self.nivel(self.miembro(f"rol-{rol}", rol)), nivel)

    def test_con_varias_membresias_gana_el_nivel_mas_alto(self):
        self.assertEqual(self.nivel(self.miembro("doble", "reportes", "medico")), "operador")
        self.assertEqual(self.nivel(self.miembro("triple", "medico", "admin", "auditor")), "admin")

    def test_sin_acceso(self):
        baja = self.miembro("baja", "admin")
        Membresia.objects.filter(usuario=baja).update(activo=False)
        cuenta_inactiva = self.miembro("inactiva", "admin")
        cuenta_inactiva.is_active = False
        cuenta_inactiva.save()
        global_ = Usuario.objects.create_user("plataforma@example.test", "x")
        Membresia.objects.create(usuario=global_, institucion=None, rol="plataforma")
        for nombre, usuario in (("membresia dada de baja", baja), ("cuenta inactiva", cuenta_inactiva),
                                ("rol global sin institucion", global_), ("miembro de otra institucion", self.de_otro_hospital),
                                ("admin del financiador con el mismo id", self.admin_gemelo)):
            with self.subTest(nombre):
                self.assertIsNone(self.nivel(usuario))

    def test_superusuario_es_admin_salvo_en_una_institucion_inactiva_o_dada_de_baja(self):
        superusuario = self.del_hospital["superusuario"]
        self.assertEqual(self.nivel(superusuario), "admin")
        for cambio in ({"estado": Institucion.Estado.INACTIVA}, {"activa": False}):
            with self.subTest(cambio=cambio):
                Institucion.objects.filter(pk=self.otra_inst.pk).update(estado=Institucion.Estado.ACTIVA, activa=True)
                Institucion.objects.filter(pk=self.otra_inst.pk).update(**cambio)
                self.assertIsNone(self.nivel(superusuario, self.otra_inst))
                self.assertIsNone(self.nivel(self.de_otro_hospital, self.otra_inst))

    def test_una_institucion_en_configuracion_usa_la_ticketera(self):
        Institucion.objects.filter(pk=self.otra_inst.pk).update(estado=Institucion.Estado.EN_ALTA)
        self.assertEqual(self.nivel(self.de_otro_hospital, self.otra_inst), "admin")


class ApiInstitucionTests(InstitucionBase, TestCase):
    def test_contexto_de_la_institucion_con_su_catalogo_inicial(self):
        r = self.h("medico").get(CONTEXTO, {"institucion": self.inst.pk})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["organizacion"], {"tipo": "institucion", "id": self.inst.pk, "nombre": "Hospital API"})
        self.assertEqual({a["nombre"] for a in r.data["areas"]}, set(catalogo.AREAS_INSTITUCION))
        self.assertEqual([m["nombre"] for m in r.data["motivos"]], [m[0] for m in catalogo.MOTIVOS_INSTITUCION])
        self.assertFalse(r.data["permisos"]["configurar"])
        # El catálogo del financiador no se mezcla con el del hospital.
        self.assertFalse(AreaTicketera.objects.filter(institucion=self.inst, nombre="Tesorería").exists())

    def test_cada_institucion_recibe_su_catalogo_una_sola_vez(self):
        admin = self.cliente(self.de_otro_hospital)
        self.assertEqual(admin.get(CONTEXTO, {"institucion": self.otra_inst.pk}).status_code, 200)
        self.assertEqual(admin.get(CONTEXTO, {"institucion": self.otra_inst.pk}).status_code, 200)
        self.assertEqual(AreaTicketera.objects.filter(institucion=self.otra_inst).count(),
                         len(catalogo.AREAS_INSTITUCION))
        mesa = AreaTicketera.objects.get(institucion=self.otra_inst, es_mesa_entradas=True)
        self.assertEqual(mesa.nombre, "Mesa de entradas")
        otros = MotivoTicket.objects.get(institucion=self.otra_inst, es_otros=True)
        self.assertEqual(otros.area_destino, mesa)

    def test_organizacion_mal_indicada_responde_400(self):
        cliente = self.h("admin")
        casos = (
            ({}, "Indicá el financiador o la institución."),
            ({"institucion": ""}, "Indicá el financiador o la institución."),
            ({"institucion": "abc"}, "Indicá la institución."),
            ({"institucion": self.inst.pk, "financiador": self.fin.pk}, "Indicá una sola organización."),
        )
        for url in (CONTEXTO, TICKETS, AREAS, MOTIVOS, USUARIOS, PARAMETROS):
            for parametros, mensaje in casos:
                with self.subTest(url=url, parametros=parametros):
                    r = cliente.get(url, parametros)
                    self.assertEqual((r.status_code, r.data), (400, {"detail": mensaje}))
        r = cliente.post(TICKETS, {"institucion": self.inst.pk, "financiador": self.fin.pk, "motivo": 1}, format="json")
        self.assertEqual((r.status_code, r.data), (400, {"detail": "Indicá una sola organización."}))

    def test_sin_membresia_o_institucion_inexistente_o_inactiva_responde_403(self):
        self.assertEqual(self.cliente(self.de_otro_hospital).get(CONTEXTO, {"institucion": self.inst.pk}).status_code, 403)
        self.assertEqual(self.cliente(self.admin_gemelo).get(CONTEXTO, {"institucion": self.inst.pk}).status_code, 403)
        self.assertEqual(self.h("superusuario").get(CONTEXTO, {"institucion": 999999}).status_code, 403)
        Institucion.objects.filter(pk=self.otra_inst.pk).update(estado=Institucion.Estado.INACTIVA)
        for usuario in (self.de_otro_hospital, self.del_hospital["superusuario"]):
            self.assertEqual(self.cliente(usuario).get(CONTEXTO, {"institucion": self.otra_inst.pk}).status_code, 403)

    def test_recorrido_completo_con_la_matriz_del_financiador(self):
        alta = self.h("medico").post(TICKETS, {
            "institucion": self.inst.pk, "motivo": self.motivos_inst[SOPORTE].pk, "descripcion": "No imprime",
        }, format="json")
        self.assertEqual(alta.status_code, 201, alta.content)
        self.assertEqual(alta.data["codigo"], "T-00001")
        ticket_id = alta.data["id"]
        ticket = Ticket.objects.get(pk=ticket_id)
        self.assertEqual((ticket.institucion_id, ticket.financiador_id), (self.inst.pk, None))

        # El auditor integrante (rol «reportes») lo ve en la bandeja pero no actúa.
        bandeja = self.h("auditor").get(TICKETS, {"institucion": self.inst.pk, "vista": "bandeja"})
        self.assertEqual([t["id"] for t in bandeja.data["results"]], [ticket_id])
        self.assertEqual(self.h("auditor").post(f"{TICKETS}{ticket_id}/tomar/").status_code, 403)
        # Un miembro que no integra el área ni cargó el ticket no lo ve.
        self.assertEqual(self.h("mesa").get(f"{TICKETS}{ticket_id}/").status_code, 404)
        # La operadora (enfermería) lo toma, comenta en interno y pide un dato.
        operadora = self.h("operador")
        self.assertEqual(operadora.post(f"{TICKETS}{ticket_id}/tomar/").status_code, 200)
        r = operadora.post(f"{TICKETS}{ticket_id}/comentarios/", {"texto": "Revisar cola", "interno": True}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(operadora.post(f"{TICKETS}{ticket_id}/pedir-dato/", {"texto": "¿Qué impresora?"},
                                        format="json").status_code, 200)
        # El médico responde: vuelve a análisis y no ve el comentario interno.
        respuesta = self.h("medico").post(f"{TICKETS}{ticket_id}/comentarios/", {"texto": "La del 2º piso"}, format="json")
        self.assertEqual(respuesta.data["estado"], "en_analisis")
        self.assertNotIn("Revisar cola", [c["texto"] for c in respuesta.data["comentarios"]])
        # Prioridad: solo el referente operador (jefe de área) o el admin.
        self.assertEqual(operadora.post(f"{TICKETS}{ticket_id}/prioridad/", {"prioridad": "alta"},
                                        format="json").status_code, 403)
        self.assertEqual(self.h("referente").post(f"{TICKETS}{ticket_id}/prioridad/", {"prioridad": "alta"},
                                                  format="json").status_code, 200)
        # Deriva a Informática (área del hospital) y el admin lo soluciona.
        informatica = self.areas_inst["Informática"]
        r = operadora.post(f"{TICKETS}{ticket_id}/derivar/", {"area": informatica.pk, "motivo": "Es de red"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        r = self.h("admin").post(f"{TICKETS}{ticket_id}/solucionar/", {"texto": "Listo"}, format="json")
        self.assertEqual((r.status_code, r.data["estado"]), (200, "solucionado"))

    def test_derivar_a_un_area_de_otra_organizacion_se_rechaza(self):
        ticket = self.alta_hospital()
        catalogo.asegurar_catalogo(self.fin_gemelo)
        area_financiador = AreaTicketera.objects.get(financiador=self.fin_gemelo, nombre="Informática")
        r = self.h("admin").post(f"{TICKETS}{ticket.pk}/derivar/", {"area": area_financiador.pk, "motivo": "x"},
                                 format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Ticket.objects.get(pk=ticket.pk).area.nombre, "Soporte PLEXO")

    def test_motivo_de_otra_organizacion_no_esta_disponible(self):
        catalogo.asegurar_catalogo(self.fin_gemelo)
        motivo_financiador = MotivoTicket.objects.get(financiador=self.fin_gemelo, nombre=SOPORTE)
        r = self.h("medico").post(TICKETS, {"institucion": self.inst.pk, "motivo": motivo_financiador.pk,
                                            "descripcion": "x"}, format="json")
        self.assertEqual((r.status_code, r.data), (400, {"detail": "El motivo no está disponible."}))

    def test_el_motor_rechaza_area_y_motivo_del_financiador_con_el_mismo_id(self):
        catalogo.asegurar_catalogo(self.fin_gemelo)
        ticket = self.alta_hospital()
        with self.assertRaisesMessage(motor.ErrorTicket, "El área de destino no está disponible."):
            motor.derivar(ticket, self.del_hospital["admin"],
                          AreaTicketera.objects.get(financiador=self.fin_gemelo, nombre="Informática"), "x")
        with self.assertRaisesMessage(motor.ErrorTicket, "El motivo no está disponible."):
            motor.crear(institucion=self.inst, usuario=self.del_hospital["medico"], descripcion="x",
                        motivo=MotivoTicket.objects.get(financiador=self.fin_gemelo, nombre=SOPORTE))

    def test_carga_a_nombre_de_terceros_solo_mesa_de_entradas_operadora_o_admin(self):
        cuerpo = {
            "institucion": self.inst.pk, "motivo": self.motivos_inst["Certificados y constancias"].pk,
            "descripcion": "Pide constancia de atención", "canal": "telefono", "solicitante_nombre": "Ana Paciente",
            "tipo_solicitante": TipoSolicitante.objects.get(codigo=TipoSolicitante.AFILIADO).pk,
        }
        for rol, codigo in (("mesa", 201), ("admin", 201), ("operador", 403), ("medico", 403)):
            with self.subTest(rol=rol):
                self.assertEqual(self.h(rol).post(TICKETS, cuerpo, format="json").status_code, codigo)

    def test_aislamiento_con_un_financiador_del_mismo_id(self):
        del_hospital = self.alta_hospital()
        catalogo.asegurar_catalogo(self.fin_gemelo)
        del_financiador = motor.crear(financiador=self.fin_gemelo, usuario=self.admin_gemelo,
                                      motivo=MotivoTicket.objects.get(financiador=self.fin_gemelo, nombre=SOPORTE),
                                      descripcion="Del financiador")
        # Numeración propia de cada organización.
        self.assertEqual((del_hospital.codigo, del_financiador.codigo), ("T-00001", "T-00001"))
        gemelo = self.cliente(self.admin_gemelo)
        self.assertEqual(gemelo.get(f"{TICKETS}{del_hospital.pk}/").status_code, 404)
        listado = gemelo.get(TICKETS, {"financiador": MISMO_ID, "vista": "bandeja"}).data["results"]
        self.assertEqual([t["id"] for t in listado], [del_financiador.pk])
        admin = self.h("admin")
        self.assertEqual(admin.get(f"{TICKETS}{del_financiador.pk}/").status_code, 404)
        listado = admin.get(TICKETS, {"institucion": MISMO_ID, "vista": "bandeja"}).data["results"]
        self.assertEqual([t["id"] for t in listado], [del_hospital.pk])
        self.assertEqual(admin.get(TICKETS, {"financiador": MISMO_ID}).status_code, 403)

    def test_configuracion_solo_admin_y_con_miembros_de_la_institucion(self):
        for rol, codigo in (("medico", 403), ("referente", 403), ("admin", 200), ("superusuario", 200)):
            with self.subTest(rol=rol):
                self.assertEqual(self.h(rol).get(AREAS, {"institucion": self.inst.pk}).status_code, codigo)
        admin = self.h("admin")
        r = admin.post(AREAS, {"institucion": self.inst.pk, "nombre": "Guardia administrativa"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        area_id = r.data["id"]
        r = admin.patch(f"{AREAS}{area_id}/", {"integrantes": [{"usuario": self.admin_gemelo.pk}]}, format="json")
        self.assertEqual((r.status_code, r.data["detail"]),
                         (400, "Solo pueden integrar el área personas con acceso activo a la organización."))
        r = admin.patch(f"{AREAS}{area_id}/", {"integrantes": [{"usuario": self.del_hospital["medico"].pk}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([(i["usuario"], i["rol"]) for i in r.data["integrantes"]], [(self.del_hospital["medico"].pk, "operador")])
        r = admin.post(MOTIVOS, {"institucion": self.inst.pk, "nombre": "Pedido de camilla", "area_destino": area_id,
                                 "tipos": [TipoSolicitante.objects.get(codigo=TipoSolicitante.PERSONAL_INTERNO).pk]},
                       format="json")
        self.assertEqual(r.status_code, 201, r.content)
        r = admin.post(f"{PARAMETROS}?institucion={self.inst.pk}", {"dias_alerta_sin_tomar": 2}, format="json")
        self.assertEqual((r.status_code, r.data), (200, {"dias_alerta_sin_tomar": 2}))
        self.assertEqual(catalogo.dias_alerta_sin_tomar(self.fin_gemelo), 5)
        # El admin del financiador gemelo no configura el hospital, ni por id de objeto.
        gemelo = self.cliente(self.admin_gemelo)
        self.assertEqual(gemelo.get(f"{AREAS}{area_id}/").status_code, 403)

    def test_usuarios_lista_miembros_activos_con_su_nivel(self):
        r = self.h("admin").get(USUARIOS, {"institucion": self.inst.pk})
        self.assertEqual(r.status_code, 200)
        niveles = {fila["email"]: fila["rol"] for fila in r.data}
        self.assertEqual(niveles["medico-h@example.test"], "operador")
        self.assertEqual(niveles["reportes-h@example.test"], "auditor")
        self.assertEqual(niveles["admin-h@example.test"], "admin")
        self.assertNotIn("admin-gemelo@example.test", niveles)
        self.assertNotIn("super@example.test", niveles)

    def test_adjuntos_en_carpeta_propia_y_descarga_con_el_permiso_del_ticket(self):
        r = self.h("medico").post(TICKETS, {
            "institucion": self.inst.pk, "motivo": self.motivos_inst[SOPORTE].pk, "descripcion": "Con captura",
            "archivos": [SimpleUploadedFile("captura.pdf", b"%PDF-1.4 sintetico", content_type="application/pdf")],
        }, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        adjunto = AdjuntoTicket.objects.get(ticket_id=r.data["id"])
        self.assertTrue(adjunto.ruta.startswith(f"uploads/ticketera/institucion-{self.inst.pk}/"), adjunto.ruta)
        url = f"{BASE}/adjuntos/{adjunto.pk}/descargar/"
        self.assertEqual(self.h("medico").get(url).status_code, 200)
        self.assertEqual(self.cliente(self.admin_gemelo).get(url).status_code, 404)

    def test_permisos_por_objeto_usan_la_organizacion_del_ticket(self):
        ticket = self.alta_hospital()
        alcance = permisos.alcance_de_ticket(self.del_hospital["operador"], ticket)
        self.assertEqual(alcance.organizacion, org.Organizacion("institucion", self.inst.pk))
        self.assertIsNone(permisos.alcance_de_ticket(self.admin_gemelo, ticket))


class AlertaInstitucionTests(InstitucionBase, TestCase):
    def test_sin_coordinador_avisa_a_los_admin_del_hospital_con_enlace_a_su_mesa(self):
        ticket = self.alta_hospital(motivo=MANTENIMIENTO)
        ahora = ticket.en_area_desde + datetime.timedelta(days=5)
        self.assertEqual(alertas.alertar_sin_tomar(ahora=ahora), 1)
        notificacion = Notificacion.objects.get()
        self.assertEqual(notificacion.usuario, self.del_hospital["admin"])
        self.assertEqual(notificacion.enlace, f"/mesa-de-entradas/{ticket.pk}?institucion={self.inst.pk}")

    def test_respeta_el_plazo_configurado_por_la_institucion(self):
        catalogo.actualizar_parametros(self.inst, 10)
        ticket = self.alta_hospital(motivo=MANTENIMIENTO)
        self.assertEqual(alertas.alertar_sin_tomar(ahora=ticket.en_area_desde + datetime.timedelta(days=5)), 0)
        self.assertEqual(alertas.alertar_sin_tomar(ahora=ticket.en_area_desde + datetime.timedelta(days=10)), 1)

    def test_avisa_al_coordinador_del_area(self):
        ticket = self.alta_hospital()
        integrante = IntegranteArea.objects.get(area=self.areas_inst["Soporte PLEXO"], usuario=self.del_hospital["operador"])
        integrante.rol = self.areas_inst["Soporte PLEXO"].roles.get(coordinador=True)
        integrante.save()
        alertas.alertar_sin_tomar(ahora=ticket.en_area_desde + datetime.timedelta(days=5))
        self.assertEqual(list(Notificacion.objects.values_list("usuario", flat=True)), [self.del_hospital["operador"].pk])
