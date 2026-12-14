"""
Canal con el paciente: contactos verificables y consentimiento de comunicaciones.

Se prueba por la API, con el rol que lo usaría en la vida real (mesa de
entradas), y mirando lo que queda guardado y en el registro de accesos.
"""
from io import StringIO

from django.core.management import call_command
from rest_framework.test import APITestCase

from apps.accounts.models import Membresia, Usuario
from apps.auditoria.models import AccesoClinico
from apps.instituciones.models import Institucion
from apps.registros.models import (
    Ciudadano, ConsentimientoComunicaciones, ConsentimientoDatos, ContactoCiudadano,
)
from apps.registros.models import es_nn
from apps.registros.telefonos import normalizar_celular

CONTACTOS = "/api/contactos-ciudadano/"
CONSENTIMIENTOS = "/api/consentimientos-comunicaciones/"


class CanalPacienteTestCase(APITestCase):
    def setUp(self):
        self.inst = Institucion.objects.create(nombre="Hospital Central")
        self.adm = Usuario.objects.create_user("adm@test.local", "x", nombre="Sofía", apellido="Gómez")
        Membresia.objects.create(usuario=self.adm, institucion=self.inst, rol="administrativo", activo=True)
        self.paciente = Ciudadano.objects.create(
            institucion=self.inst, nombre="Juan", apellido="Pérez", documento="30111222",
        )
        self.otro = Ciudadano.objects.create(
            institucion=self.inst, nombre="Ana", apellido="López", documento="27418305",
        )
        self.client.force_authenticate(self.adm)

    def crear_contacto(self, ciudadano=None, tipo="celular", valor="11 5555-1234", **extra):
        ciudadano = ciudadano or self.paciente
        return self.client.post(
            CONTACTOS, {"ciudadano": ciudadano.id, "tipo": tipo, "valor": valor, **extra}, format="json",
        )


class NormalizacionTests(CanalPacienteTestCase):
    def test_celular_argentino_queda_en_e164(self):
        self.assertEqual(normalizar_celular("11 5555-1234", "AR"), "+541155551234")

    def test_alta_de_celular_normaliza_y_nace_sin_verificar(self):
        r = self.crear_contacto()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["valor"], "+541155551234")
        self.assertFalse(r.data["verificado"])
        self.assertEqual(r.data["verificado_via"], "")
        c = ContactoCiudadano.objects.get(pk=r.data["id"])
        self.assertEqual(c.valor, "+541155551234")
        self.assertFalse(c.verificado)
        self.assertTrue(c.activo)

    def test_pais_por_defecto_de_la_institucion(self):
        self.inst.pais_telefono = "UY"
        self.inst.save()
        r = self.crear_contacto(valor="099 123 456")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["valor"], "+59899123456")

    def test_numero_con_prefijo_internacional_se_respeta(self):
        r = self.crear_contacto(valor="+34 612 34 56 78")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["valor"], "+34612345678")

    def test_texto_invalido_se_rechaza_con_mensaje_claro(self):
        r = self.crear_contacto(valor="abc")
        self.assertEqual(r.status_code, 400)
        self.assertIn("valor", r.data)
        self.assertIn("teléfono", str(r.data["valor"]).lower())
        self.assertEqual(ContactoCiudadano.objects.count(), 0)

    def test_correo_se_guarda_en_minusculas_y_se_valida(self):
        r = self.crear_contacto(tipo="correo", valor="  Juan.Perez@Ejemplo.COM ")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["valor"], "juan.perez@ejemplo.com")
        malo = self.crear_contacto(tipo="correo", valor="no-es-un-correo")
        self.assertEqual(malo.status_code, 400)
        self.assertIn("valor", malo.data)

    def test_tipo_invalido_se_rechaza(self):
        self.assertEqual(self.crear_contacto(tipo="fax").status_code, 400)

    def test_no_se_puede_crear_ya_verificado(self):
        r = self.crear_contacto(verificado=True, verificado_via="mostrador")
        self.assertEqual(r.status_code, 201)
        self.assertFalse(r.data["verificado"])
        self.assertEqual(r.data["verificado_via"], "")


class ContactoReglasTests(CanalPacienteTestCase):
    def test_el_mismo_numero_en_dos_ciudadanos_queda_en_ambos(self):
        a = self.crear_contacto(self.paciente)
        b = self.crear_contacto(self.otro)
        self.assertEqual((a.status_code, b.status_code), (201, 201))
        self.client.post(f"{CONTACTOS}{a.data['id']}/verificar/", {"via": "mostrador"}, format="json")
        self.assertTrue(ContactoCiudadano.objects.get(pk=a.data["id"]).verificado)
        self.assertFalse(ContactoCiudadano.objects.get(pk=b.data["id"]).verificado)

    def test_un_solo_preferido_por_tipo(self):
        a = self.crear_contacto(valor="11 5555-1111", preferido=True)
        b = self.crear_contacto(valor="11 5555-2222")
        correo = self.crear_contacto(tipo="correo", valor="a@b.com", preferido=True)
        self.assertTrue(a.data["preferido"])
        r = self.client.patch(f"{CONTACTOS}{b.data['id']}/", {"preferido": True}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(ContactoCiudadano.objects.get(pk=a.data["id"]).preferido)
        self.assertTrue(ContactoCiudadano.objects.get(pk=b.data["id"]).preferido)
        # el preferido de otro tipo no se toca
        self.assertTrue(ContactoCiudadano.objects.get(pk=correo.data["id"]).preferido)
        # crear uno nuevo preferido también desplaza al anterior
        c = self.crear_contacto(valor="11 5555-3333", preferido=True)
        self.assertEqual(
            list(ContactoCiudadano.objects.filter(ciudadano=self.paciente, tipo="celular", preferido=True)
                 .values_list("pk", flat=True)),
            [c.data["id"]],
        )

    def test_desactivar_no_borra_y_no_se_reactiva(self):
        a = self.crear_contacto()
        url = f"{CONTACTOS}{a.data['id']}/"
        r = self.client.patch(url, {"activo": False}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(ContactoCiudadano.objects.get(pk=a.data["id"]).activo)
        self.assertEqual(self.client.patch(url, {"activo": True}, format="json").status_code, 400)
        self.assertEqual(self.client.delete(url).status_code, 405)
        self.assertTrue(ContactoCiudadano.objects.filter(pk=a.data["id"]).exists())

    def test_el_cambio_de_numero_agrega_uno_nuevo_y_desactiva_el_viejo(self):
        viejo = self.crear_contacto(valor="11 5555-1111")
        nuevo = self.crear_contacto(valor="11 5555-2222")
        self.client.patch(f"{CONTACTOS}{viejo.data['id']}/", {"activo": False}, format="json")
        self.assertFalse(nuevo.data["verificado"])
        r = self.client.get(f"{CONTACTOS}?ciudadano={self.paciente.id}")
        self.assertEqual({c["valor"]: c["activo"] for c in r.data["results"] if True} if "results" in r.data
                         else {c["valor"]: c["activo"] for c in r.data},
                         {"+541155551111": False, "+541155552222": True})

    def test_patch_no_puede_cambiar_el_valor_ni_la_verificacion(self):
        a = self.crear_contacto()
        r = self.client.patch(
            f"{CONTACTOS}{a.data['id']}/",
            {"valor": "+541100000000", "verificado": True, "tipo": "correo", "ciudadano": self.otro.id},
            format="json",
        )
        self.assertIn(r.status_code, (200, 400))
        c = ContactoCiudadano.objects.get(pk=a.data["id"])
        self.assertEqual(c.valor, "+541155551234")
        self.assertFalse(c.verificado)
        self.assertEqual(c.tipo, "celular")
        self.assertEqual(c.ciudadano_id, self.paciente.id)
        self.assertEqual(self.client.put(f"{CONTACTOS}{a.data['id']}/", {}, format="json").status_code, 405)


class VerificacionTests(CanalPacienteTestCase):
    def test_verificar_en_mostrador_registra_quien_cuando_y_via(self):
        a = self.crear_contacto()
        r = self.client.post(f"{CONTACTOS}{a.data['id']}/verificar/", {"via": "mostrador"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(r.data["verificado"])
        self.assertEqual(r.data["verificado_via"], "mostrador")
        self.assertEqual(r.data["verificado_por_nombre"], "Sofía Gómez")
        self.assertIsNotNone(r.data["verificado_at"])
        c = ContactoCiudadano.objects.get(pk=a.data["id"])
        self.assertTrue(c.verificado)
        self.assertEqual(c.verificado_por_id, self.adm.id)

    def test_via_distinta_de_mostrador_se_rechaza(self):
        a = self.crear_contacto()
        r = self.client.post(f"{CONTACTOS}{a.data['id']}/verificar/", {"via": "codigo"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(ContactoCiudadano.objects.get(pk=a.data["id"]).verificado)

    def test_no_se_verifica_un_contacto_inactivo(self):
        a = self.crear_contacto()
        self.client.patch(f"{CONTACTOS}{a.data['id']}/", {"activo": False}, format="json")
        r = self.client.post(f"{CONTACTOS}{a.data['id']}/verificar/", {"via": "mostrador"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("detail", r.data)

    def test_nn_no_puede_tener_contacto_verificado(self):
        nn = Ciudadano.objects.create(institucion=self.inst, nombre="NN", apellido="Guardia", documento="")
        # un contacto sin verificar sí puede existir (alta administrativa)...
        c = ContactoCiudadano.objects.create(ciudadano=nn, tipo="celular", valor="+541155550000")
        r = self.client.post(f"{CONTACTOS}{c.id}/verificar/", {"via": "mostrador"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("detail", r.data)
        self.assertFalse(ContactoCiudadano.objects.get(pk=c.id).verificado)

    def test_nn_por_marcador_de_documento_tambien(self):
        nn = Ciudadano.objects.create(institucion=self.inst, nombre="X", apellido="Y", documento="SINDOCUMENTO")
        c = ContactoCiudadano.objects.create(ciudadano=nn, tipo="celular", valor="+541155550001")
        r = self.client.post(f"{CONTACTOS}{c.id}/verificar/", {"via": "mostrador"}, format="json")
        self.assertEqual(r.status_code, 400)


class ConsentimientoComunicacionesTests(CanalPacienteTestCase):
    def otorgar(self, alcance=("turnos",), ciudadano=None, **extra):
        return self.client.post(CONSENTIMIENTOS, {
            "ciudadano": (ciudadano or self.paciente).id, "otorgado": True, "modo": "verbal",
            "alcance": list(alcance), **extra,
        }, format="json")

    def revocar(self, ciudadano=None):
        return self.client.post(CONSENTIMIENTOS, {
            "ciudadano": (ciudadano or self.paciente).id, "otorgado": False, "modo": "verbal", "alcance": [],
        }, format="json")

    def test_otorgar_guarda_alcance_quien_y_donde(self):
        r = self.otorgar(("turnos", "llamados", "resultados"), observaciones="en mostrador")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["alcance"], ["turnos", "llamados", "resultados"])
        self.assertEqual(r.data["tomado_por_nombre"], "Sofía Gómez")
        c = ConsentimientoComunicaciones.objects.get()
        self.assertEqual(c.tomado_por_id, self.adm.id)
        self.assertEqual(c.institucion_id, self.inst.id)

    def test_sin_alcance_no_hay_consentimiento_valido(self):
        r = self.otorgar(alcance=())
        self.assertEqual(r.status_code, 400)
        self.assertIn("alcance", r.data)
        self.assertEqual(ConsentimientoComunicaciones.objects.count(), 0)

    def test_alcance_fuera_del_conjunto_cerrado_se_rechaza(self):
        r = self.otorgar(alcance=("turnos", "marketing"))
        self.assertEqual(r.status_code, 400)
        self.assertIn("alcance", r.data)

    def test_revocacion_con_alcance_se_rechaza(self):
        r = self.client.post(CONSENTIMIENTOS, {
            "ciudadano": self.paciente.id, "otorgado": False, "modo": "verbal", "alcance": ["turnos"],
        }, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("alcance", r.data)

    def test_la_revocacion_es_el_vigente_y_el_anterior_queda_en_el_historial(self):
        primero = self.otorgar(("turnos",))
        revocacion = self.revocar()
        self.assertEqual(revocacion.status_code, 201, revocacion.data)
        self.assertEqual(revocacion.data["alcance"], [])
        lista = self.client.get(f"{CONSENTIMIENTOS}?ciudadano={self.paciente.id}")
        filas = lista.data["results"] if isinstance(lista.data, dict) else lista.data
        self.assertEqual([f["id"] for f in filas], [revocacion.data["id"], primero.data["id"]])
        ficha = self.client.get(f"/api/ciudadanos/{self.paciente.id}/")
        self.assertEqual(ficha.data["consentimiento_comunicaciones"]["id"], revocacion.data["id"])
        self.assertFalse(ficha.data["consentimiento_comunicaciones"]["otorgado"])
        self.assertEqual(ConsentimientoComunicaciones.objects.count(), 2)

    def test_son_append_only(self):
        r = self.otorgar()
        url = f"{CONSENTIMIENTOS}{r.data['id']}/"
        self.assertEqual(self.client.patch(url, {"otorgado": False}, format="json").status_code, 405)
        self.assertEqual(self.client.put(url, {}, format="json").status_code, 405)
        self.assertEqual(self.client.delete(url).status_code, 405)

    def test_ficha_sin_consentimiento_devuelve_null(self):
        ficha = self.client.get(f"/api/ciudadanos/{self.paciente.id}/")
        self.assertIn("consentimiento_comunicaciones", ficha.data)
        self.assertIsNone(ficha.data["consentimiento_comunicaciones"])

    def test_ficha_con_consentimiento_vigente(self):
        self.otorgar(("turnos", "llamados"))
        c = self.client.get(f"/api/ciudadanos/{self.paciente.id}/").data["consentimiento_comunicaciones"]
        self.assertEqual(set(c), {"id", "otorgado", "modo", "alcance", "momento"})
        self.assertEqual(c["alcance"], ["turnos", "llamados"])

    def test_nn_no_puede_tener_consentimiento(self):
        for documento in ("", "NN"):
            nn = Ciudadano.objects.create(
                institucion=self.inst, nombre="NN", apellido=f"G{documento}", documento=documento,
            )
            r = self.otorgar(ciudadano=nn)
            self.assertEqual(r.status_code, 400)
            self.assertIn("ciudadano", r.data)
            self.assertIn("sin documento", str(r.data["ciudadano"]).lower())
        self.assertEqual(ConsentimientoComunicaciones.objects.count(), 0)


class PermisosYAuditoriaTests(CanalPacienteTestCase):
    def setUp(self):
        super().setUp()
        self.config = Usuario.objects.create_user("cfg@test.local", "x", nombre="Cora", apellido="Figueroa")
        Membresia.objects.create(usuario=self.config, institucion=self.inst, rol="configurador", activo=True)
        self.otra = Institucion.objects.create(nombre="Hospital de Villa Sur")
        self.ajeno = Ciudadano.objects.create(
            institucion=self.otra, nombre="Elena", apellido="Acosta", documento="30999888",
        )
        self.contacto_ajeno = ContactoCiudadano.objects.create(
            ciudadano=self.ajeno, tipo="celular", valor="+541155559999",
        )

    def test_sin_padron_admision_es_403(self):
        self.client.force_authenticate(self.config)
        for url in (CONTACTOS, CONSENTIMIENTOS):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.crear_contacto().status_code, 403)

    def test_otra_institucion_no_ve_ni_escribe(self):
        self.assertEqual(self.client.get(f"{CONTACTOS}{self.contacto_ajeno.id}/").status_code, 404)
        r = self.client.get(f"{CONTACTOS}?ciudadano={self.ajeno.id}")
        filas = r.data["results"] if isinstance(r.data, dict) else r.data
        self.assertEqual(filas, [])
        self.assertEqual(
            self.client.post(f"{CONTACTOS}{self.contacto_ajeno.id}/verificar/", {"via": "mostrador"}, format="json").status_code,
            404,
        )
        self.assertEqual(self.crear_contacto(self.ajeno).status_code, 403)
        self.assertEqual(self.client.post(CONSENTIMIENTOS, {
            "ciudadano": self.ajeno.id, "otorgado": True, "modo": "verbal", "alcance": ["turnos"],
        }, format="json").status_code, 403)

    def test_listar_por_ciudadano_queda_en_el_registro_de_accesos(self):
        self.crear_contacto()
        AccesoClinico.objects.all().delete()
        self.client.get(f"{CONTACTOS}?ciudadano={self.paciente.id}")
        self.assertTrue(AccesoClinico.objects.filter(
            ciudadano=self.paciente, recurso="contactociudadano", usuario=self.adm,
        ).exists())
        self.client.get(f"{CONSENTIMIENTOS}?ciudadano={self.paciente.id}")
        self.assertTrue(AccesoClinico.objects.filter(
            ciudadano=self.paciente, recurso="consentimientocomunicaciones",
        ).exists())

    def test_el_detalle_de_un_contacto_queda_en_el_registro_de_accesos(self):
        a = self.crear_contacto()
        AccesoClinico.objects.all().delete()
        self.assertEqual(self.client.get(f"{CONTACTOS}{a.data['id']}/").status_code, 200)
        self.assertTrue(AccesoClinico.objects.filter(
            ciudadano=self.paciente, recurso="contactociudadano", objeto_id=str(a.data["id"]),
        ).exists())


class SinRegresionTests(CanalPacienteTestCase):
    def test_el_consentimiento_de_datos_y_la_ficha_siguen_igual(self):
        ConsentimientoDatos.objects.create(
            ciudadano=self.paciente, institucion=self.inst, otorgado=True, modo="verbal", alcance="Atención",
        )
        ficha = self.client.get(f"/api/ciudadanos/{self.paciente.id}/")
        self.assertEqual(ficha.status_code, 200)
        self.assertEqual(ficha.data["consentimiento"]["alcance"], "Atención")
        self.assertTrue(ficha.data["consentimiento"]["otorgado"])
        lista = self.client.get(f"/api/consentimientos/?ciudadano={self.paciente.id}")
        self.assertEqual(lista.status_code, 200)
        # el alta de datos sigue exigiendo su propia evidencia
        r = self.client.post("/api/consentimientos/", {
            "ciudadano": self.paciente.id, "otorgado": True, "modo": "escrito", "alcance": "x",
            "version_texto": "v1",
        }, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("evidencia_archivo", r.data)


class SeedTests(APITestCase):
    def sembrar(self):
        call_command("seed_volumen", casos=4, pacientes=14, activos=6, dias=5,
                     stdout=StringIO(), stderr=StringIO())

    def test_el_seed_deja_contactos_y_consentimientos_en_parte_del_padron(self):
        call_command("seed_guardia", stdout=StringIO())
        self.sembrar()
        con_contacto = Ciudadano.objects.filter(contactos__isnull=False).distinct().count()
        self.assertGreater(con_contacto, 0)
        self.assertLess(con_contacto, Ciudadano.objects.count())
        self.assertTrue(ContactoCiudadano.objects.filter(verificado=True, verificado_via="mostrador").exists())
        self.assertTrue(ContactoCiudadano.objects.filter(verificado=False).exists())
        self.assertTrue(ConsentimientoComunicaciones.objects.filter(otorgado=True).exists())
        # sólo números ficticios y ningún NN con contacto verificado o consentimiento
        for c in ContactoCiudadano.objects.filter(tipo="celular"):
            self.assertTrue(c.valor.startswith("+54115555"), c.valor)
        for c in ContactoCiudadano.objects.filter(tipo="correo"):
            self.assertTrue(c.valor.endswith("@example.org"), c.valor)
        for ciudadano in Ciudadano.objects.all():
            if es_nn(ciudadano):
                self.assertFalse(ciudadano.contactos.exists())
                self.assertFalse(ciudadano.consentimientos_comunicaciones.exists())
        # un solo preferido activo por (ciudadano, tipo)
        for c in Ciudadano.objects.all():
            for tipo in ("celular", "correo"):
                self.assertLessEqual(c.contactos.filter(tipo=tipo, preferido=True).count(), 1)
