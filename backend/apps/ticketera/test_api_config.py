"""API de contexto, configuración de áreas y motivos, y usuarios (S5, S17, S27, S29)."""
from django.test import TestCase

from apps.financiadores.models import Financiador

from . import catalogo
from .models import AreaTicketera, IntegranteArea, MotivoTicket, TipoSolicitante
from .test_api_base import BASE, SOPORTE, ApiBase

CONTEXTO = f"{BASE}/contexto/"
AREAS = f"{BASE}/areas/"
MOTIVOS = f"{BASE}/motivos/"
USUARIOS = f"{BASE}/usuarios/"


class ContextoTests(ApiBase, TestCase):
    def contexto(self, rol="admin", fin=None):
        r = self.cliente(rol).get(CONTEXTO, {"financiador": (fin or self.fin).pk})
        self.assertEqual(r.status_code, 200, r.content)
        return r.data

    def test_forma_exacta_del_contrato(self):
        c = self.contexto()
        self.assertEqual(set(c), {"organizacion", "permisos", "tipos_solicitante", "motivos", "areas", "canales",
                                  "estados", "prioridades", "adjuntos"})
        self.assertEqual(c["organizacion"], {"tipo": "financiador", "id": self.fin.pk, "nombre": "Obra social API"})
        self.assertEqual(set(c["permisos"]), {"configurar", "cargar_por_terceros", "ve_todas_las_areas", "areas"})
        self.assertEqual([set(t) for t in c["tipos_solicitante"]], [{"id", "codigo", "nombre"}] * 4)
        self.assertEqual([t["codigo"] for t in c["tipos_solicitante"]], ["afiliado", "prestador", "otro", "personal_interno"])
        self.assertEqual(len(c["motivos"]), 11)
        self.assertEqual(set(c["motivos"][0]), {"id", "nombre", "tipos", "area", "es_otros"})
        self.assertEqual(set(c["motivos"][0]["area"]), {"id", "nombre"})
        self.assertEqual(len(c["areas"]), 10)
        self.assertEqual(set(c["areas"][0]), {"id", "nombre", "es_mesa_entradas"})
        self.assertEqual(c["canales"], [{"valor": "web", "etiqueta": "Web"}, {"valor": "papel", "etiqueta": "Papel"},
                                        {"valor": "mail", "etiqueta": "Mail"}, {"valor": "telefono", "etiqueta": "Teléfono"},
                                        {"valor": "portal", "etiqueta": "Portal del paciente"}])
        self.assertEqual([e["valor"] for e in c["estados"]], ["recibido", "en_analisis", "esperando_dato", "solucionado"])
        self.assertEqual(c["estados"][2]["etiqueta"], "Esperando un dato tuyo")
        self.assertEqual(c["prioridades"], [{"valor": "normal", "etiqueta": "Normal"}, {"valor": "alta", "etiqueta": "Alta"}])
        self.assertEqual(c["adjuntos"], {"max_bytes": 10 * 1024 * 1024, "extensiones": ["pdf", "jpg", "jpeg", "png", "webp"],
                                         "max_por_envio": 5})

    def test_sin_tipos_de_solicitante_el_contexto_los_recrea(self):
        TipoSolicitante.objects.all().delete()
        c = self.contexto()
        self.assertEqual([t["codigo"] for t in c["tipos_solicitante"]], ["afiliado", "prestador", "otro", "personal_interno"])
        self.assertEqual(TipoSolicitante.objects.count(), 4)
        self.assertEqual(len(c["motivos"]), 11)

    def test_motivos_con_tipos_area_y_orden_para_filtrar_en_el_cliente(self):
        motivos = {m["nombre"]: m for m in self.contexto()["motivos"]}
        soporte = motivos[SOPORTE]
        self.assertEqual(soporte["tipos"], sorted(t.pk for t in self.tipos.values()))
        self.assertEqual(soporte["area"], {"id": self.areas["Soporte PLEXO"].pk, "nombre": "Soporte PLEXO"})
        self.assertEqual(motivos["Consulta de cobertura"]["tipos"], [self.tipos["afiliado"].pk])
        self.assertTrue(motivos["Otros"]["es_otros"])
        self.assertEqual(motivos["Otros"]["area"]["nombre"], "Mesa de entradas")
        self.assertEqual([m["nombre"] for m in self.contexto()["motivos"]][-1], "Otros")

    def test_solo_motivos_y_areas_activos(self):
        catalogo.actualizar_motivo(self.motivos["Consulta de cobertura"], activo=False)
        catalogo.actualizar_area(self.areas["Compras"], activa=False)
        c = self.contexto()
        self.assertNotIn("Consulta de cobertura", [m["nombre"] for m in c["motivos"]])
        self.assertNotIn("Compras", [a["nombre"] for a in c["areas"]])
        self.assertEqual(len(c["motivos"]), 10)
        self.assertEqual(len(c["areas"]), 9)

    def test_el_motivo_de_un_area_inactiva_no_se_ofrece(self):
        catalogo.actualizar_motivo(self.motivos["Reclamo de pago / retenciones"], activo=False)
        catalogo.actualizar_area(self.areas["Tesorería"], activa=False)
        self.assertNotIn("Reclamo de pago / retenciones", [m["nombre"] for m in self.contexto()["motivos"]])

    def test_permisos_segun_el_rol(self):
        soporte = self.areas["Soporte PLEXO"].pk
        mesa = self.areas["Mesa de entradas"].pk
        esperado = {
            "miembro": (False, False, False, []),
            "auditor": (False, False, False, [{"id": soporte, "nombre": "Soporte PLEXO", "referente": False, "puede_operar": False}]),
            "operador": (False, False, False, [{"id": soporte, "nombre": "Soporte PLEXO", "referente": False, "puede_operar": True}]),
            "referente": (False, False, False, [{"id": soporte, "nombre": "Soporte PLEXO", "referente": True, "puede_operar": True}]),
            "mesa": (False, True, False, [{"id": mesa, "nombre": "Mesa de entradas", "referente": False, "puede_operar": True}]),
            "admin": (True, True, True, []),
            "superusuario": (True, True, True, []),
        }
        for rol, (configurar, terceros, todas, areas) in esperado.items():
            with self.subTest(rol=rol):
                permisos = self.contexto(rol)["permisos"]
                self.assertEqual((permisos["configurar"], permisos["cargar_por_terceros"],
                                  permisos["ve_todas_las_areas"], permisos["areas"]), (configurar, terceros, todas, areas))

    def test_las_areas_inactivas_no_figuran_entre_las_del_usuario(self):
        IntegranteArea.objects.create(area=self.areas["Compras"], usuario=self.usuarios["operador"])
        catalogo.actualizar_area(self.areas["Compras"], activa=False)
        nombres = [a["nombre"] for a in self.contexto("operador")["permisos"]["areas"]]
        self.assertEqual(nombres, ["Soporte PLEXO"])

    def test_el_primer_uso_crea_el_catalogo_y_no_lo_repite(self):
        nueva = Financiador.objects.create(nombre="Obra social nueva", tipo="obra_social")
        admin = self.usuario("admin-nueva", "admin", fin=nueva)
        self.assertEqual(AreaTicketera.objects.filter(financiador=nueva).count(), 0)
        primero = self.cliente(admin).get(CONTEXTO, {"financiador": nueva.pk}).data
        self.assertEqual((AreaTicketera.objects.filter(financiador=nueva).count(),
                          MotivoTicket.objects.filter(financiador=nueva).count()), (10, 11))
        segundo = self.cliente(admin).get(CONTEXTO, {"financiador": nueva.pk}).data
        self.assertEqual(primero, segundo)
        self.assertEqual(AreaTicketera.objects.filter(financiador=nueva).count(), 10)

    def test_un_no_miembro_no_dispara_la_creacion_del_catalogo(self):
        nueva = Financiador.objects.create(nombre="Obra social sin uso", tipo="obra_social")
        self.assertEqual(self.cliente("admin").get(CONTEXTO, {"financiador": nueva.pk}).status_code, 403)
        self.assertEqual(AreaTicketera.objects.filter(financiador=nueva).count(), 0)

    def test_sin_sesion_responde_401_o_403(self):
        from rest_framework.test import APIClient
        for url in (CONTEXTO, AREAS, MOTIVOS, USUARIOS, f"{BASE}/tickets/"):
            self.assertIn(APIClient().get(url, {"financiador": self.fin.pk}).status_code, (401, 403))


class AreasTests(ApiBase, TestCase):
    def test_listado_con_integrantes_y_roles(self):
        r = self.cliente("admin").get(AREAS, {"financiador": self.fin.pk})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data), 10)
        soporte = next(a for a in r.data if a["nombre"] == "Soporte PLEXO")
        self.assertEqual(set(soporte), {"id", "nombre", "activa", "es_mesa_entradas", "roles", "integrantes"})
        self.assertEqual(
            [(i["usuario"], i["nombre"], i["email"], i["rol"], i["referente"]) for i in soporte["integrantes"]],
            [(self.usuarios["auditor"].pk, "Auditor", "auditor@example.test", "auditor", False),
             (self.usuarios["operador"].pk, "Operador", "operador@example.test", "operador", False),
             (self.usuarios["referente"].pk, "Referente", "referente@example.test", "operador", True)])
        self.assertTrue(next(a for a in r.data if a["nombre"] == "Mesa de entradas")["es_mesa_entradas"])

    def test_el_listado_incluye_las_inactivas(self):
        catalogo.actualizar_area(self.areas["Compras"], activa=False)
        r = self.cliente("admin").get(AREAS, {"financiador": self.fin.pk})
        self.assertEqual(next(a for a in r.data if a["nombre"] == "Compras")["activa"], False)

    def test_la_baja_de_la_membresia_deja_rol_nulo(self):
        from apps.financiadores.models import MembresiaFinanciador
        MembresiaFinanciador.objects.filter(usuario=self.usuarios["operador"]).update(activo=False)
        r = self.cliente("admin").get(f"{AREAS}{self.areas['Soporte PLEXO'].pk}/")
        rol = {i["usuario"]: i["rol"] for i in r.data["integrantes"]}
        self.assertIsNone(rol[self.usuarios["operador"].pk])

    def test_crear_area_con_integrantes(self):
        r = self.cliente("admin").post(AREAS, {
            "financiador": self.fin.pk, "nombre": "Sanidad",
            "integrantes": [{"usuario": self.usuarios["operador"].pk, "referente": True},
                            {"usuario": self.usuarios["miembro"].pk}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.data["nombre"], r.data["activa"], r.data["es_mesa_entradas"]), ("Sanidad", True, False))
        self.assertEqual(sorted((i["usuario"], i["referente"]) for i in r.data["integrantes"]),
                         sorted([(self.usuarios["operador"].pk, True), (self.usuarios["miembro"].pk, False)]))

    def test_crear_area_invalida_no_deja_nada_a_medias(self):
        admin = self.cliente("admin")
        r = admin.post(AREAS, {"financiador": self.fin.pk, "nombre": "Sanidad",
                               "integrantes": [{"usuario": self.ajeno.pk}]}, format="json")
        self.assertEqual((r.status_code, r.data), (400, {"detail": "Solo pueden integrar el área personas con acceso activo a la organización."}))
        self.assertFalse(AreaTicketera.objects.filter(nombre="Sanidad").exists())
        r = admin.post(AREAS, {"financiador": self.fin.pk, "nombre": "tesorería"}, format="json")
        self.assertEqual((r.status_code, r.data), (400, {"detail": "Ya existe «tesorería» en esta organización."}))
        r = admin.post(AREAS, {"financiador": self.fin.pk, "nombre": ""}, format="json")
        self.assertEqual((r.status_code, r.data), (400, {"detail": "Indicá un nombre."}))

    def test_editar_nombre_activa_e_integrantes_reemplaza_el_conjunto(self):
        compras = self.areas["Compras"]
        url = f"{AREAS}{compras.pk}/"
        admin = self.cliente("admin")
        r = admin.patch(url, {"integrantes": [{"usuario": self.usuarios["operador"].pk, "referente": True}]}, format="json")
        self.assertEqual([(i["usuario"], i["referente"]) for i in r.data["integrantes"]], [(self.usuarios["operador"].pk, True)])
        r = admin.patch(url, {"integrantes": [{"usuario": self.usuarios["miembro"].pk}]}, format="json")
        self.assertEqual([i["usuario"] for i in r.data["integrantes"]], [self.usuarios["miembro"].pk])
        self.assertEqual(IntegranteArea.objects.filter(area=compras).count(), 1)
        r = admin.patch(url, {"nombre": "Compras y suministros", "activa": False}, format="json")
        self.assertEqual((r.status_code, r.data["nombre"], r.data["activa"]), (200, "Compras y suministros", False))
        self.assertEqual(len(r.data["integrantes"]), 1)  # sin `integrantes` en el cuerpo, no se tocan

    def test_reglas_del_catalogo_responden_400(self):
        admin = self.cliente("admin")
        mesa = admin.patch(f"{AREAS}{self.areas['Mesa de entradas'].pk}/", {"activa": False}, format="json")
        self.assertEqual((mesa.status_code, mesa.data), (400, {"detail": "La mesa de entradas no se puede desactivar."}))
        con_motivos = admin.patch(f"{AREAS}{self.areas['Tesorería'].pk}/", {"activa": False}, format="json")
        self.assertEqual(con_motivos.status_code, 400)

    def test_area_inexistente_es_404_y_sin_delete_ni_put(self):
        admin = self.cliente("admin")
        self.assertEqual(admin.get(f"{AREAS}999999/").status_code, 404)
        url = f"{AREAS}{self.areas['Compras'].pk}/"
        self.assertEqual(admin.delete(url).status_code, 405)
        self.assertEqual(admin.put(url, {"nombre": "x"}, format="json").status_code, 405)

    def test_es_mesa_entradas_es_de_solo_lectura(self):
        url = f"{AREAS}{self.areas['Compras'].pk}/"
        r = self.cliente("admin").patch(url, {"es_mesa_entradas": True}, format="json")
        self.assertEqual((r.status_code, r.data["es_mesa_entradas"]), (200, False))


class MotivosTests(ApiBase, TestCase):
    def test_listado_incluye_inactivos(self):
        catalogo.actualizar_motivo(self.motivos["Consulta de cobertura"], activo=False)
        r = self.cliente("admin").get(MOTIVOS, {"financiador": self.fin.pk})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data), 11)
        cobertura = next(m for m in r.data if m["nombre"] == "Consulta de cobertura")
        self.assertEqual(set(cobertura), {"id", "nombre", "area_destino", "tipos", "activo", "es_otros"})
        self.assertEqual((cobertura["activo"], cobertura["area_destino"], cobertura["tipos"]),
                         (False, self.areas["Atención al afiliado"].pk, [self.tipos["afiliado"].pk]))

    def test_crear_motivo(self):
        r = self.cliente("admin").post(MOTIVOS, {
            "financiador": self.fin.pk, "nombre": "Pedido de credencial", "area_destino": self.areas["Beneficiarios / Padrón"].pk,
            "tipos": [self.tipos["afiliado"].pk, self.tipos["otro"].pk]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.data["nombre"], r.data["activo"], r.data["es_otros"], sorted(r.data["tipos"])),
                         ("Pedido de credencial", True, False, sorted([self.tipos["afiliado"].pk, self.tipos["otro"].pk])))
        ofrecido = self.cliente("admin").get(CONTEXTO, {"financiador": self.fin.pk}).data["motivos"]
        self.assertIn("Pedido de credencial", [m["nombre"] for m in ofrecido])

    def test_crear_motivo_invalido_responde_400(self):
        admin = self.cliente("admin")
        base = {"financiador": self.fin.pk, "nombre": "Nuevo", "area_destino": self.areas["Compras"].pk,
                "tipos": [self.tipos["afiliado"].pk]}
        ajena = AreaTicketera.objects.filter(financiador=self.otra).first()
        for cuerpo, mensaje in (
            ({**base, "area_destino": 999999}, "El área de destino no existe en esta organización."),
            ({**base, "area_destino": ajena.pk}, "El área de destino no existe en esta organización."),
            ({**base, "tipos": []}, "Elegí al menos un tipo de solicitante."),
            ({**base, "tipos": [999999]}, "Algún tipo de solicitante no existe o no está disponible."),
            ({**base, "nombre": "otros"}, "Ya existe «otros» en esta organización."),
        ):
            with self.subTest(mensaje=mensaje):
                r = admin.post(MOTIVOS, cuerpo, format="json")
                self.assertEqual((r.status_code, r.data), (400, {"detail": mensaje}))
        sin_area = {k: v for k, v in base.items() if k != "area_destino"}
        self.assertEqual(admin.post(MOTIVOS, sin_area, format="json").status_code, 400)
        self.assertFalse(MotivoTicket.objects.filter(nombre="Nuevo").exists())

    def test_editar_motivo(self):
        url = f"{MOTIVOS}{self.motivos['Consulta de cobertura'].pk}/"
        admin = self.cliente("admin")
        r = admin.patch(url, {"nombre": "Cobertura", "area_destino": self.areas["Compras"].pk,
                              "tipos": [self.tipos["afiliado"].pk, self.tipos["prestador"].pk], "activo": False}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.data["nombre"], r.data["area_destino"], r.data["activo"], sorted(r.data["tipos"])),
                         ("Cobertura", self.areas["Compras"].pk, False,
                          sorted([self.tipos["afiliado"].pk, self.tipos["prestador"].pk])))
        self.assertEqual(admin.get(url).data["nombre"], "Cobertura")

    def test_reglas_de_otros(self):
        url = f"{MOTIVOS}{self.motivos['Otros'].pk}/"
        admin = self.cliente("admin")
        r = admin.patch(url, {"activo": False}, format="json")
        self.assertEqual((r.status_code, r.data), (400, {"detail": "«Otros» no se puede desactivar."}))
        r = admin.patch(url, {"area_destino": self.areas["Compras"].pk}, format="json")
        self.assertEqual((r.status_code, r.data), (400, {"detail": "«Otros» siempre llega a la mesa de entradas."}))
        r = admin.patch(url, {"es_otros": False}, format="json")
        self.assertTrue(r.data["es_otros"])

    def test_area_desconocida_al_editar_responde_400_y_motivo_inexistente_404(self):
        admin = self.cliente("admin")
        url = f"{MOTIVOS}{self.motivos['Consulta de cobertura'].pk}/"
        self.assertEqual(admin.patch(url, {"area_destino": 999999}, format="json").status_code, 400)
        self.assertEqual(admin.get(f"{MOTIVOS}999999/").status_code, 404)
        self.assertEqual(admin.delete(url).status_code, 405)
        self.assertEqual(admin.put(url, {"nombre": "x"}, format="json").status_code, 405)


class UsuariosTests(ApiBase, TestCase):
    def test_el_admin_lista_los_miembros_activos_con_el_id_del_usuario(self):
        from apps.financiadores.models import MembresiaFinanciador
        baja = self.usuario("baja", "operador")
        MembresiaFinanciador.objects.filter(usuario=baja).update(activo=False)
        r = self.cliente("admin").get(USUARIOS, {"financiador": self.fin.pk})
        self.assertEqual(r.status_code, 200)
        self.assertIsInstance(r.data, list)
        self.assertEqual(set(r.data[0]), {"usuario", "nombre", "email", "rol"})
        por_usuario = {u["usuario"]: u for u in r.data}
        self.assertEqual(por_usuario[self.usuarios["operador"].pk],
                         {"usuario": self.usuarios["operador"].pk, "nombre": "Operador",
                          "email": "operador@example.test", "rol": "operador"})
        self.assertEqual(por_usuario[self.usuarios["auditor"].pk]["rol"], "auditor")
        self.assertNotIn(baja.pk, por_usuario)
        self.assertNotIn(self.ajeno.pk, por_usuario)
        self.assertNotIn(self.usuarios["superusuario"].pk, por_usuario)
        nombres = [u["nombre"].lower() for u in r.data]
        self.assertEqual(nombres, sorted(nombres))

    def test_el_superusuario_lista_los_miembros_de_la_organizacion_pedida(self):
        r = self.cliente("superusuario").get(USUARIOS, {"financiador": self.otra.pk})
        self.assertEqual([u["usuario"] for u in r.data], [self.ajeno.pk])

    def test_el_resto_recibe_403(self):
        for rol in ("miembro", "auditor", "operador", "referente", "mesa"):
            with self.subTest(rol=rol):
                self.assertEqual(self.cliente(rol).get(USUARIOS, {"financiador": self.fin.pk}).status_code, 403)
        self.assertEqual(self.cliente(self.ajeno).get(USUARIOS, {"financiador": self.fin.pk}).status_code, 403)
        self.assertEqual(self.cliente(self.usuario("sin-membresia")).get(USUARIOS, {"financiador": self.fin.pk}).status_code, 403)
