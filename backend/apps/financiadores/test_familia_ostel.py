"""Familias desde evidencia aplicada OSTEL; todas las personas son ficticias."""
from hashlib import sha256
from uuid import uuid4
import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import Usuario
from . import models as m
from .ostel_synthetic import COLUMNAS, Lote, generar_xlsx, _persona
from .test_equivalencias_ostel import cargar_catalogo_ostel


class FamiliaOstelFixture:
    def setUp(self):
        self.org = m.Financiador.objects.create(nombre="Familias OSTEL ficticias", tipo="obra_social")
        self.user = Usuario.objects.create_user("familia-ostel@example.invalid")
        self.member = m.MembresiaFinanciador.objects.create(financiador=self.org, usuario=self.user, rol="operador")
        self.client.force_authenticate(self.user)
        cargar_catalogo_ostel(self.org)
        self.base = f"/api/financiadores/{self.org.pk}/"
        self.raiz = dict(zip(COLUMNAS, _persona(1)))

    def importar(self, intermedias=(), raiz_primero=False, integrante_extra=None, raiz_extra=None):
        integrante = _persona(2, **{"NUMERO": "000002", "CUILTIT": self.raiz["CUIL"], "NROAFI": self.raiz["NROAFI"],
                                    **(integrante_extra or {})})
        raiz = _persona(1, **{"NUMERO": "000001", "CUILTIT": self.raiz["CUIL"], "CODPAR": "AAA", **(raiz_extra or {})})
        filas = (raiz, *intermedias, integrante) if raiz_primero else (integrante, *intermedias, raiz)
        archivo = generar_xlsx(Lote("familia", filas))
        respuesta = self.client.post(self.base + "previsualizar-ostel/", {
            "archivo": SimpleUploadedFile("familia-ficticia.xlsx", archivo),
            "clave": str(uuid4()), "fuente": "base", "cobertura_habilitada": False,
        }, format="multipart")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.lote = m.Importacion.objects.get(pk=respuesta.data["id"])
        self.aplicar_padron()
        self.familiar = m.Afiliado.objects.get(cuil=dict(zip(COLUMNAS, integrante))["CUIL"])
        self.url = self.base + f"padron/{self.familiar.pk}/familia-ostel/"
        self.fuente = {"importacion": self.lote.pk, "fila": len(filas) if raiz_primero else 1}

    def aplicar_padron(self):
        respuesta = self.client.post(self.base + "confirmar-importacion/", {"motivo": "Padrón OSTEL de prueba", "importacion": self.lote.pk}, format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.lote.refresh_from_db()
        self.assertGreater(self.lote.resumen["aplicada"], 0, [f["errores"] for f in self.lote.filas])

    def huella(self):
        tablas = (m.Afiliado, m.SaludPadron, m.HistorialAfiliacion, m.Importacion, m.EventoCobertura)
        datos = [list(t.objects.order_by("pk").values()) for t in tablas]
        return sha256(json.dumps(datos, sort_keys=True, default=str).encode()).hexdigest()

    def proponer(self):
        return self.client.get(self.url, self.fuente)

    def confirmar(self, propuesta):
        # La UI reenvía sólo los campos que el servidor acepta; parentesco y
        # observaciones de la propuesta son informativos y se recalculan.
        cuerpo = {k: v for k, v in propuesta.items() if k not in ("parentesco", "observaciones")}
        return self.client.post(self.url, {**self.fuente, **cuerpo}, format="json")


class FamiliaOstelTests(FamiliaOstelFixture, APITestCase):
    def test_orden_invertido_propuesta_inocua_y_confirmacion_auditada(self):
        self.importar()
        antes = self.huella()
        propuesta = self.proponer()
        self.assertEqual(propuesta.status_code, 200, getattr(propuesta, "data", None))
        self.assertEqual(self.huella(), antes)

        titular = m.Afiliado.objects.get(cuil=self.raiz["CUIL"])
        self.assertEqual(propuesta.data, {"titular": titular.pk, "revision": self.familiar.revision,
                                         "revision_titular": titular.revision, "parentesco": "",
                                         "observaciones": []})
        original = m.Importacion.objects.values().get(pk=self.lote.pk)
        respuesta = self.confirmar(propuesta.data)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual((respuesta.data["titular"], respuesta.data["parentesco"]), (titular.pk, ""))
        self.assertFalse(respuesta.data["cobertura_habilitada"])
        self.assertFalse(m.SaludPadron.objects.exists())
        self.assertEqual(m.Importacion.objects.values().get(pk=self.lote.pk), original)
        historia = m.HistorialAfiliacion.objects.filter(afiliado=self.familiar).latest("pk")
        self.assertEqual(historia.lote_id, self.lote.pk)
        self.assertEqual(historia.cambios, {"titular_id": {"anterior": None, "nuevo": titular.pk}})
        antes = self.huella()
        self.assertEqual(self.confirmar(self.proponer().data).status_code, 200)
        self.assertEqual(self.huella(), antes)

    def test_titular_primero_tambien_resuelve_sin_clasificar(self):
        self.importar(raiz_primero=True)
        respuesta = self.confirmar(self.proponer().data)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data["parentesco"], "")
        self.assertEqual(respuesta.data["titular"], m.Afiliado.objects.get(cuil=self.raiz["CUIL"]).pk)

    def test_titular_fuera_de_la_primera_tanda_requiere_aplicacion_no_inferencia(self):
        self.importar(tuple(_persona(n, NUMERO=str(n)) for n in range(3, 102)))
        antes = self.huella()
        self.assertEqual(self.proponer().status_code, 400)
        self.assertEqual(self.huella(), antes)
        self.aplicar_padron()
        self.assertEqual(self.confirmar(self.proponer().data).status_code, 200)

    def test_revisiones_esperadas_y_campos_explicitos(self):
        self.importar()
        propuesta = self.proponer().data
        for cambios, estado in (({"revision": 1}, 409), ({"revision_titular": 1}, 409),
                                ({"titular": self.familiar.pk}, 400), ({"parentesco": "otro"}, 400),
                                ({"revision": None}, 400)):
            antes = self.huella()
            base = {k: v for k, v in propuesta.items() if k not in ("parentesco", "observaciones")}
            self.assertEqual(self.client.post(self.url, {**self.fuente, **base, **cambios}, format="json").status_code, estado)
            self.assertEqual(self.huella(), antes)
        self.member.rol = "auditor"
        self.member.save()
        antes = self.huella()
        self.assertEqual(self.proponer().status_code, 200)
        self.assertEqual(self.confirmar(propuesta).status_code, 403)
        self.assertEqual(self.huella(), antes)

    def test_fuentes_incompletas_ambiguas_ciclicas_o_discordantes_se_detienen(self):
        self.importar()
        propuesta = self.proponer().data
        originales = json.loads(json.dumps(self.lote.filas))
        variantes = []
        for campo, valor in (("CUILTIT", "123"), ("CUIL", self.raiz["CUIL"])):
            filas = json.loads(json.dumps(originales))
            filas[0]["original"][campo] = valor
            variantes.append(filas)
        ciclo = json.loads(json.dumps(originales))
        ciclo[1]["original"]["CUILTIT"] = self.familiar.cuil
        variantes.extend([ciclo, [originales[0]], originales + [{**originales[1], "fila": 3}]])
        for indice in (0, 1):
            filas = json.loads(json.dumps(originales))
            filas[indice]["estado"] = "revision"
            variantes.append(filas)
        for filas in variantes:
            self.lote.filas = filas
            self.lote.save(update_fields=["filas"])
            antes = self.huella()
            self.assertEqual(self.proponer().status_code, 400)
            self.assertEqual(self.confirmar(propuesta).status_code, 400)
            self.assertEqual(self.huella(), antes)

    def test_identidad_actual_y_otro_vinculo_no_se_sobrescriben(self):
        self.importar()
        propuesta = self.proponer().data
        self.familiar.numero_interno = "CAMBIO-FICTICIO"
        self.familiar.save(update_fields=["numero_interno"])
        antes = self.huella()
        self.assertEqual(self.confirmar(propuesta).status_code, 400)
        self.assertEqual(self.huella(), antes)
        self.familiar.numero_interno = self.lote.filas[0]["datos"]["numero_interno"]
        otro = m.Afiliado.objects.create(financiador=self.org, numero="OTRO", documento="FICTICIOOTRO",
                                       nombre="Otro titular ficticio", desde=self.familiar.desde)
        self.familiar.titular = otro
        self.familiar.parentesco = "hijo"
        self.familiar.save()
        antes = self.huella()
        self.assertEqual(self.confirmar(propuesta).status_code, 400)
        self.assertEqual(self.huella(), antes)
        self.familiar.titular = m.Afiliado.objects.get(cuil=self.raiz["CUIL"])
        self.familiar.save()
        self.assertEqual(self.confirmar(self.proponer().data).data["parentesco"], "hijo")

    def test_lote_y_referencias_ajenas_no_se_utilizan(self):
        self.importar()
        propuesta = self.proponer().data
        otra = m.Financiador.objects.create(nombre="Otra ficticia", tipo="obra_social")
        self.lote.financiador = otra
        self.lote.save(update_fields=["financiador"])
        antes = self.huella()
        self.assertEqual(self.proponer().status_code, 404)
        self.assertEqual(self.confirmar(propuesta).status_code, 404)
        self.assertEqual(self.huella(), antes)

    def test_bajas_finalizacion_y_cuerpo_malformado_no_mutan(self):
        self.importar()
        propuesta = self.proponer().data
        for pk in (self.familiar.pk, propuesta["titular"]):
            obj = m.Afiliado.objects.get(pk=pk)
            for campo, valor in (("baja_efectiva", timezone.localdate()), ("finalizado_en", timezone.now())):
                setattr(obj, campo, valor)
                obj.save(update_fields=[campo])
                antes = self.huella()
                self.assertEqual(self.proponer().status_code, 400)
                self.assertEqual(self.confirmar(propuesta).status_code, 400)
                self.assertEqual(self.huella(), antes)
                setattr(obj, campo, None)
                obj.save(update_fields=[campo])
        antes = self.huella()
        self.assertEqual(self.client.post(self.url, [], format="json").status_code, 400)
        self.assertEqual(self.huella(), antes)


class FamiliaOstelNrorefTests(FamiliaOstelFixture, APITestCase):
    """Definición de OSTEL (04/12/2026, #320): NROAFI + CODEMP + CODPAR AAA identifica al titular; CUILTIT y NROREF corroboran."""
    DISCORDANTE = "NROREF y NROAFI + CODEMP identifican titulares distintos; requiere revisión. No se elige uno automáticamente."

    def texto_error(self, respuesta):
        return json.dumps(respuesta.data, ensure_ascii=False)

    def rechazadas(self, mensaje):
        propuesta = self.proponer()
        self.assertEqual(propuesta.status_code, 400)
        self.assertIn(mensaje, self.texto_error(propuesta))
        antes = self.huella()
        respuesta = self.client.post(self.url, {**self.fuente, "titular": 1, "revision": 1, "revision_titular": 1}, format="json")
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn(mensaje, self.texto_error(respuesta))
        self.assertEqual(self.huella(), antes)

    def test_nroref_coherente_propone_parentesco_y_confirma_con_historia(self):
        self.importar(integrante_extra={"NROREF": "000001", "CODPAR": "H01", "SEXO": "F"})
        titular = m.Afiliado.objects.get(cuil=self.raiz["CUIL"])
        propuesta = self.proponer()
        self.assertEqual(propuesta.status_code, 200, getattr(propuesta, "data", None))
        self.assertEqual(propuesta.data, {"titular": titular.pk, "revision": self.familiar.revision,
                                         "revision_titular": titular.revision, "parentesco": "hija",
                                         "observaciones": []})
        self.assertNotIn("H01", json.dumps(propuesta.data))
        respuesta = self.confirmar(propuesta.data)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual((respuesta.data["titular"], respuesta.data["parentesco"]), (titular.pk, "hija"))
        self.familiar.refresh_from_db()
        self.assertEqual((self.familiar.titular_id, self.familiar.parentesco), (titular.pk, "hija"))
        historia = m.HistorialAfiliacion.objects.filter(afiliado=self.familiar).latest("pk")
        self.assertEqual(historia.cambios, {"titular_id": {"anterior": None, "nuevo": titular.pk},
                                            "parentesco": {"anterior": "", "nuevo": "hija"}})
        self.assertIn("Parentesco por catálogo PARIENTE de OSTEL v2026-12-09-catalogo-ostel.", historia.motivo)

    def test_nroref_discordante_con_cuiltit_requiere_revision_sin_mutar(self):
        self.importar((_persona(3, NUMERO="000003"),), integrante_extra={"NROREF": "000003"})
        self.rechazadas(self.DISCORDANTE)

    def test_nroref_propio_con_cuiltit_ajeno_es_discordancia(self):
        self.importar(integrante_extra={"NROREF": "000002"})
        self.rechazadas(self.DISCORDANTE)

    def test_nroref_ambiguo_en_el_lote_requiere_revision(self):
        self.importar((_persona(3, NUMERO="000003"),), integrante_extra={"NROREF": "000001"})
        filas = self.lote.filas
        for fila in filas:
            if fila["original"]["NUMERO"] == "000003":
                fila["original"]["NUMERO"] = "000001"
        self.lote.filas = filas
        self.lote.save(update_fields=["filas"])
        self.rechazadas("NROREF es ambiguo en el lote; requiere revisión.")

    def test_nroref_ausente_del_lote_usa_nroafi_codemp_con_nota_historica(self):
        self.importar(integrante_extra={"NROREF": "999999"})
        propuesta = self.proponer()
        self.assertEqual(propuesta.status_code, 200, getattr(propuesta, "data", None))
        self.assertEqual(propuesta.data["observaciones"], [
            "NROREF no coincide con ningún NUMERO del lote (excepción histórica o titular fuera del lote): se usa NROAFI + CODEMP."])
        self.assertEqual(self.confirmar(propuesta.data).status_code, 200)
        self.assertEqual(m.Afiliado.objects.get(pk=self.familiar.pk).titular.cuil, self.raiz["CUIL"])

    def test_titular_con_nroref_ajeno_no_es_raiz(self):
        self.importar(raiz_extra={"NROREF": "000009"})
        self.rechazadas("La referencia no identifica una raíz familiar de un nivel; requiere revisión.")

    def test_titular_con_nroref_propio_sigue_siendo_raiz(self):
        self.importar(raiz_extra={"NROREF": "000001"}, integrante_extra={"NROREF": "000001"})
        self.assertEqual(self.confirmar(self.proponer().data).status_code, 200)

    def test_confirmar_completa_parentesco_vacio(self):
        self.importar(integrante_extra={"CODPAR": "CO1", "SEXO": "M"})
        propuesta = self.proponer().data
        self.assertEqual(propuesta["parentesco"], "conyuge")
        self.assertEqual(self.confirmar(propuesta).data["parentesco"], "conyuge")
        self.familiar.refresh_from_db()
        self.assertEqual(self.familiar.parentesco, "conyuge")

    def test_parentesco_existente_no_se_reemplaza(self):
        self.importar(integrante_extra={"CODPAR": "CO1", "SEXO": "M"})
        self.familiar.parentesco = "conviviente"
        self.familiar.save(update_fields=["parentesco"])
        propuesta = self.proponer().data
        self.assertEqual(propuesta["parentesco"], "conviviente")
        respuesta = self.confirmar(propuesta)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data["parentesco"], "conviviente")
        historia = m.HistorialAfiliacion.objects.filter(afiliado=self.familiar).latest("pk")
        self.assertNotIn("parentesco", historia.cambios)
        self.assertNotIn("Parentesco por equivalencia", historia.motivo)

    def test_codpar_desconocido_deja_parentesco_sin_clasificar(self):
        self.importar(integrante_extra={"CODPAR": "PAR-FICTICIO", "SEXO": "F"})
        propuesta = self.proponer().data
        self.assertEqual(propuesta["parentesco"], "")
        self.assertEqual(self.confirmar(propuesta).data["parentesco"], "")

    def test_solo_cuiltit_sin_nroref_vincula_como_antes(self):
        self.importar()
        propuesta = self.proponer()
        self.assertEqual(propuesta.data["observaciones"], [])
        respuesta = self.confirmar(propuesta.data)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        historia = m.HistorialAfiliacion.objects.filter(afiliado=self.familiar).latest("pk")
        self.assertEqual(historia.cambios, {"titular_id": {"anterior": None, "nuevo": propuesta.data["titular"]}})
        self.assertNotIn("Parentesco por equivalencia", historia.motivo)

    def test_nroref_numerico_de_excel_se_compara_como_texto_literal(self):
        # 1.0 se lee como "1"; no coincide con el NUMERO textual "000001" (ceros significativos).
        self.importar(integrante_extra={"NROREF": 1.0})
        propuesta = self.proponer()
        self.assertEqual(propuesta.status_code, 200, getattr(propuesta, "data", None))
        self.assertEqual(propuesta.data["observaciones"], [
            "NROREF no coincide con ningún NUMERO del lote (excepción histórica o titular fuera del lote): se usa NROAFI + CODEMP."])

    def test_nroref_numerico_coincide_con_numero_numerico_del_titular(self):
        self.importar(raiz_extra={"NUMERO": "1"}, integrante_extra={"NROREF": 1.0})
        propuesta = self.proponer()
        self.assertEqual(propuesta.status_code, 200, getattr(propuesta, "data", None))
        self.assertEqual(propuesta.data["observaciones"], [])


class FamiliaOstelNroafiCodempTests(FamiliaOstelFixture, APITestCase):
    """#320: el grupo se arma por NROAFI + CODEMP; CUILTIT y NROREF sólo corroboran cuando vienen."""

    def rechazada(self):
        antes = self.huella()
        self.assertEqual(self.proponer().status_code, 400)
        self.assertEqual(self.confirmar({"titular": 1, "revision": 1, "revision_titular": 1}).status_code, 400)
        self.assertEqual(self.huella(), antes)

    def test_grupo_sin_cuiltit_se_arma_por_nroafi_y_codemp(self):
        self.importar(integrante_extra={"CUILTIT": None})
        titular = m.Afiliado.objects.get(cuil=self.raiz["CUIL"])
        propuesta = self.proponer()
        self.assertEqual(propuesta.status_code, 200, getattr(propuesta, "data", None))
        self.assertEqual(propuesta.data["titular"], titular.pk)
        self.assertEqual(propuesta.data["observaciones"], ["CUILTIT sin informar: el grupo se arma por NROAFI + CODEMP."])
        respuesta = self.confirmar(propuesta.data)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.familiar.refresh_from_db()
        self.assertEqual(self.familiar.titular_id, titular.pk)

    def test_otro_codemp_con_mismo_nroafi_no_es_el_mismo_grupo(self):
        self.importar(integrante_extra={"CODEMP": "OTRA-EMPRESA"})
        self.rechazada()

    def test_grupo_sin_codpar_aaa_va_a_revision(self):
        self.importar(raiz_extra={"CODPAR": "00"})
        self.rechazada()

    def test_dos_titulares_aaa_en_el_grupo_van_a_revision(self):
        otro = _persona(3, NUMERO="000003", NROAFI=self.raiz["NROAFI"], CODPAR="AAA")
        self.importar((otro,))
        self.rechazada()

    def test_cuiltit_que_senala_a_otra_persona_va_a_revision(self):
        otra = _persona(3, NUMERO="000003")
        self.importar((otra,), integrante_extra={"CUILTIT": dict(zip(COLUMNAS, otra))["CUIL"]})
        self.rechazada()

    def test_nroref_no_reemplaza_a_cuiltit_ausente_si_contradice_al_grupo(self):
        self.importar((_persona(3, NUMERO="000003"),), integrante_extra={"CUILTIT": None, "NROREF": "000003"})
        self.rechazada()

    def test_nroref_coherente_corrobora_sin_cuiltit(self):
        self.importar(integrante_extra={"CUILTIT": None, "NROREF": "000001"})
        propuesta = self.proponer()
        self.assertEqual(propuesta.status_code, 200, getattr(propuesta, "data", None))
        self.assertEqual(self.confirmar(propuesta.data).status_code, 200)

    def test_niv_contradictorio_con_aaa_va_a_revision(self):
        self.importar(raiz_extra={"NIV": "01"})
        self.rechazada()

    def test_niv_cero_sin_aaa_va_a_revision(self):
        self.importar(integrante_extra={"NIV": "00"})
        self.rechazada()

    def test_niv_cero_del_titular_y_nivel_del_integrante_no_definen_parentesco(self):
        self.importar(raiz_extra={"NIV": "00"}, integrante_extra={"NIV": "01"})
        propuesta = self.proponer()
        self.assertEqual(propuesta.status_code, 200, getattr(propuesta, "data", None))
        self.assertEqual(propuesta.data["parentesco"], "")
