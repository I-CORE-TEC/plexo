from django.test import override_settings
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APITestCase
from apps.accounts.models import Membresia, Usuario
from apps.auditoria.models import AccesoClinico
from apps.instituciones.models import Institucion
from apps.registros.models import Ciudadano, ContactoCiudadano, ConsentimientoComunicaciones
from django.core.management import call_command

C = "/api/contactos-ciudadano/"
K = "/api/consentimientos-comunicaciones/"

class CanalPacienteSeguridadTests(APITestCase):
    """Adversarial regression probes from the independent verification (#22)."""

    def setUp(self):
        self.A = Institucion.objects.create(nombre="A")
        self.B = Institucion.objects.create(nombre="B", pais_telefono="US")
        self.u = Usuario.objects.create_user("u@t.l", "x", nombre="U", apellido="U")
        Membresia.objects.create(usuario=self.u, institucion=self.A, rol="administrativo", activo=True)
        # in B only configurador (no padron_admision)
        Membresia.objects.create(usuario=self.u, institucion=self.B, rol="configurador", activo=True)
        self.ca = Ciudadano.objects.create(institucion=self.A, nombre="a", apellido="a", documento="30111222")
        self.cb = Ciudadano.objects.create(institucion=self.B, nombre="b", apellido="b", documento="30999888")
        self.nn = Ciudadano.objects.create(institucion=self.A, nombre="n", apellido="n", documento="")
        self.nn2 = Ciudadano.objects.create(institucion=self.A, nombre="n", apellido="n2", documento="SIN DOCUMENTO")
        self.kb = ContactoCiudadano.objects.create(ciudadano=self.cb, tipo="celular", valor="+12025550123")
        self.client.force_authenticate(self.u)

    def post(self, c, **kw):
        return self.client.post(C, {"ciudadano": c.id, "tipo": "celular", "valor": "11 5555-1234", **kw}, format="json")

    def test_mixed_membership_cross_inst(self):
        self.assertIn(self.post(self.cb).status_code, (400, 403))
        self.assertEqual(ContactoCiudadano.objects.filter(ciudadano=self.cb).count(), 1)
        r = self.client.get(C + f"?ciudadano={self.cb.id}"); self.assertEqual(r.status_code, 200)
        rows = r.data["results"] if isinstance(r.data, dict) else r.data
        self.assertEqual(rows, [])
        self.assertIn(self.client.get(f"{C}{self.kb.id}/").status_code, (403,404))
        self.assertIn(self.client.patch(f"{C}{self.kb.id}/", {"preferido": True}, format="json").status_code, (403,404))
        self.assertIn(self.client.post(f"{C}{self.kb.id}/verificar/", {"via": "mostrador"}, format="json").status_code, (403,404))
        r = self.client.post(K, {"ciudadano": self.cb.id, "otorgado": True, "modo": "verbal", "alcance": ["turnos"]}, format="json")
        self.assertIn(r.status_code, (400, 403)); self.assertEqual(ConsentimientoComunicaciones.objects.count(), 0)
        self.assertIn(self.client.get(f"/api/ciudadanos/{self.cb.id}/").status_code, (403,404))

    def test_patch_immutables(self):
        k = self.post(self.ca).data
        url = f"{C}{k['id']}/"
        for body in ({"valor": "+541100000000"}, {"tipo": "correo"}, {"ciudadano": self.nn.id}):
            self.assertEqual(self.client.patch(url, body, format="json").status_code, 400, body)
        r = self.client.patch(url, {"verificado": True, "verificado_via": "mostrador", "verificado_por": self.u.id}, format="json")
        k2 = ContactoCiudadano.objects.get(pk=k["id"]); self.assertFalse(k2.verificado); self.assertEqual(k2.verificado_via, "")
        self.assertEqual(self.client.patch(url, {"activo": False}, format="json").status_code, 200)
        self.assertEqual(self.client.patch(url, {"activo": True}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {"preferido": True}, format="json").status_code, 400)
        self.assertEqual(self.client.put(url, {}, format="json").status_code, 405)
        self.assertEqual(self.client.delete(url).status_code, 405)

    def test_post_forged(self):
        r = self.post(self.ca, verificado=True, activo=False, verificado_via="mostrador")
        self.assertEqual(r.status_code, 201); self.assertFalse(r.data["verificado"]); self.assertTrue(r.data["activo"])
        self.assertEqual(r.data["valor"], "+541155551234")

    def test_nn(self):
        for n in (self.nn, self.nn2):
            r = self.post(n); self.assertEqual(r.status_code, 201, r.data)  # unverified contact allowed
            self.assertFalse(r.data["verificado"])
            v = self.client.post(f"{C}{r.data['id']}/verificar/", {"via": "mostrador"}, format="json")
            self.assertEqual(v.status_code, 400, (n.documento, v.data))
            k = self.client.post(K, {"ciudadano": n.id, "otorgado": True, "modo": "verbal", "alcance": ["turnos"]}, format="json")
            self.assertEqual(k.status_code, 400, (n.documento, k.data))
            self.assertIn("ciudadano", k.data)

    def test_consent_immutable(self):
        r = self.client.post(K, {"ciudadano": self.ca.id, "otorgado": True, "modo": "verbal", "alcance": ["turnos", "turnos"], "tomado_por": 999, "institucion": self.B.id}, format="json")
        self.assertEqual(r.status_code, 201, r.data); self.assertEqual(r.data["alcance"], ["turnos"])
        o = ConsentimientoComunicaciones.objects.get(); self.assertEqual(o.institucion_id, self.A.id); self.assertEqual(o.tomado_por_id, self.u.id)
        u = f"{K}{r.data['id']}/"
        for m in ("put", "patch", "delete"):
            self.assertEqual(getattr(self.client, m)(u, {}, format="json").status_code, 405, m)
        self.assertEqual(self.client.post(K, {"ciudadano": self.ca.id, "otorgado": True, "modo": "verbal"}, format="json").status_code, 400)
        self.assertEqual(self.client.post(K, {"ciudadano": self.ca.id, "otorgado": True, "modo": "verbal", "alcance": ["foo"]}, format="json").status_code, 400)
        self.assertEqual(self.client.post(K, {"ciudadano": self.ca.id, "otorgado": False, "modo": "verbal", "alcance": []}, format="json").status_code, 201)
        d = self.client.get(f"/api/ciudadanos/{self.ca.id}/").data
        self.assertFalse(d["consentimiento_comunicaciones"]["otorgado"])

    def test_acceptance(self):
        r = self.post(self.ca); self.assertEqual((r.data["valor"], r.data["verificado"]), ("+541155551234", False))
        r = self.post(self.ca, valor="abc"); self.assertEqual(r.status_code, 400); print("ABC MSG", r.data)
        ca2 = Ciudadano.objects.create(institucion=self.A, nombre="z", apellido="z", documento="2222")
        self.assertEqual(self.post(ca2).status_code, 201)
        r = self.client.post(C, {"ciudadano": self.ca.id, "tipo": "correo", "valor": "bad"}, format="json"); print("MAIL", r.status_code, r.data)

    def test_audit(self):
        k = self.post(self.ca).data
        AccesoClinico.objects.all().delete()
        self.client.post(f"{C}{k['id']}/verificar/", {"via": "mostrador"}, format="json")
        print("AUDIT verificar", AccesoClinico.objects.count())
        self.client.get(f"/api/ciudadanos/{self.ca.id}/")
        print("AUDIT ciudadano detail", list(AccesoClinico.objects.values_list("recurso","tipo")))
        AccesoClinico.objects.all().delete()
        self.client.get(C)  # list unfiltered
        print("AUDIT list unfiltered", list(AccesoClinico.objects.values_list("recurso","tipo","institucion_id")))
        AccesoClinico.objects.all().delete()
        self.client.get(f"{C}?ciudadano={self.cb.id}")
        print("AUDIT list B cit (foreign)", list(AccesoClinico.objects.values_list("recurso","ciudadano_id","institucion_id")))
        AccesoClinico.objects.all().delete()
        self.client.get(f"{K}?ciudadano={self.ca.id}&formato=csv")
        print("AUDIT csv", list(AccesoClinico.objects.values_list("recurso","tipo")))
        AccesoClinico.objects.all().delete()
        r = self.client.get(f"{C}?formato=csv"); print("CSV contactos", r.status_code)

    def test_nplus1(self):
        def n(url):
            with CaptureQueriesContext(connection) as q:
                self.assertEqual(self.client.get(url).status_code, 200)
            return len(q)
        for i in range(2): self.post(self.ca, valor=f"11 5555-12{i}0")
        a = (n(C), n(K), n(f"/api/ciudadanos/?page_size=50"))
        for i in range(12):
            c = Ciudadano.objects.create(institucion=self.A, nombre="x", apellido=f"x{i}", documento=f"4000{i:04d}")
            self.post(c, valor=f"11 5555-13{i:02d}")
            self.client.post(K, {"ciudadano": c.id, "otorgado": True, "modo": "verbal", "alcance": ["turnos"]}, format="json")
        b = (n(C), n(K), n(f"/api/ciudadanos/?page_size=50"))
        print("NPLUS1", a, b)
