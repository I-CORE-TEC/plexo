"""#320: identidad CARNET + NIV, precedencia de bajas y campos de identidad OSTEL del padrón.

Datos inventados y base de pruebas aislada; todo se prueba por la API pública.
"""
from datetime import date, datetime
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Usuario
from .models import Afiliado, Financiador, HistorialAfiliacion, MembresiaFinanciador, Plan
from .ostel_synthetic import Lote, _cuil, _persona, generar_xlsx

MOTIVO = "Padrón OSTEL de diciembre"


def fila(indice, **cambios):
    return _persona(indice, NUMERO=f"{indice:06d}", **cambios)


class IdentidadOstelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org = Financiador.objects.create(nombre="Identidad ficticia", tipo="obra_social")
        cls.user = Usuario.objects.create_user("identidad-ostel@example.invalid", nombre="Operador ficticio")
        MembresiaFinanciador.objects.create(financiador=cls.org, usuario=cls.user, rol="operador")
        cls.plan = Plan.objects.create(financiador=cls.org, codigo="PLAN-A", nombre="Plan ficticio A")

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.base = f"/api/financiadores/{self.org.pk}/"

    def existente(self, indice, **campos):
        documento = str(99018500 + indice)
        valores = dict(financiador=self.org, numero=f"FIC185-{indice:04d}-AAA", numero_interno=f"{indice:06d}",
                       documento=documento, cuil=_cuil(documento), nombre=f"PERSONA FICTICIA OSTEL {indice:04d}",
                       desde=date(2025, 1, 1), plan=self.plan, cobertura_habilitada=False)
        valores.update(campos)
        return Afiliado.objects.create(**valores)

    def finalizado(self, indice, **campos):
        obj = self.existente(indice, **campos)
        obj.finalizado_en = timezone.make_aware(datetime(2026, 7, 1, 12, 0))
        obj.motivo_finalizacion = "Cierre ficticio anterior"
        obj.save(update_fields=["finalizado_en", "motivo_finalizacion"])
        return obj

    def preview(self, filas):
        r = self.client.post(self.base + "previsualizar-ostel/", {
            "archivo": SimpleUploadedFile("identidad.xlsx", generar_xlsx(Lote("identidad", tuple(filas)))),
            "clave": str(uuid4()), "fuente": "base", "cobertura_habilitada": False,
        }, format="multipart")
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def aplicar(self, lote, grupos, **extra):
        return self.client.post(self.base + "aplicar-ostel/", {
            "importacion": lote["id"], "grupos": grupos, "motivo": MOTIVO, **extra}, format="json")

    def huella(self):
        return (list(Afiliado.objects.order_by("pk").values()), list(HistorialAfiliacion.objects.order_by("pk").values()))

    def grupos(self, lote):
        return [(f["estado"], f["grupo"]) for f in lote["filas"]]

    # S1/A1: campos de identidad persistidos --------------------------------
    def test_alta_guarda_codemp_carnet_y_niv_de_la_fila(self):
        lote = self.preview([fila(1, CODEMP=" EMP-7 ", CARNET="C-0001", NIV=1)])
        self.assertEqual(self.aplicar(lote, ["alta"]).status_code, 200)
        obj = Afiliado.objects.get(documento="99018501")
        self.assertEqual((obj.codemp, obj.carnet, obj.niv), ("EMP-7", "C-0001", "1"))

    def test_modificacion_actualiza_identidad_y_deja_historia_sin_borrar_con_vacios(self):
        self.existente(1, codemp="EMP-VIEJA", carnet="C-0001", niv="01")
        lote = self.preview([fila(1, CODEMP="EMP-NUEVA", CARNET=None, NIV=None, A_CALLE="CALLE NUEVA")])
        self.assertEqual(self.aplicar(lote, ["modificacion"]).status_code, 200)
        obj = Afiliado.objects.get(documento="99018501")
        self.assertEqual((obj.codemp, obj.carnet, obj.niv), ("EMP-NUEVA", "C-0001", "01"))
        historia = HistorialAfiliacion.objects.filter(afiliado=obj).order_by("pk")
        cambios = {k: v for h in historia for k, v in h.cambios.items()}
        self.assertEqual(cambios["codemp"], {"anterior": "EMP-VIEJA", "nuevo": "EMP-NUEVA"})
        self.assertNotIn("carnet", cambios)

    def test_categoria_tipo_ostel_se_filtra_solo_desde_filas_aplicadas_no_bajas(self):
        historico = self.existente(3, regimen="pasivo")
        self.finalizado(4)
        altas = [fila(1, TIPO=" a "), fila(2, TIPO="p")]
        lote = self.preview(altas)

        def consulta(categoria):
            r = self.client.get(self.base + "padron/", {"flt_categoria_ostel": categoria})
            self.assertEqual(r.status_code, 200, r.data)
            return [afiliado["documento"] for afiliado in r.data["results"]]

        def aplicar(lote, grupo, **extra):
            r = self.aplicar(lote, [grupo], **extra)
            self.assertEqual(r.status_code, 200, r.data)
            self.assertEqual({fila["estado"] for fila in r.data["filas"]}, {"aplicada"}, r.data)

        self.assertEqual(consulta("activo"), [])
        self.assertEqual(consulta("pasivo"), [])
        aplicar(lote, "alta")
        self.assertEqual(consulta("activo"), ["99018501"])
        self.assertEqual(consulta("pasivo"), ["99018502"])
        for tipo in (None, "DESCONOCIDO"):
            invalida = self.preview([fila(2, TIPO=tipo, A_CALLE="Calle ficticia")])
            aplicar(invalida, "modificacion")
            self.assertEqual(consulta("pasivo"), ["99018502"])
        cambio = self.preview([fila(2, TIPO="A")])
        aplicar(cambio, "modificacion")
        self.assertEqual(consulta("activo"), ["99018501", "99018502"])
        cambio_con_baja = self.preview([fila(2, TIPO="P", FECBAJ=timezone.localdate())])
        aplicar(cambio_con_baja, "baja", confirmar_bajas=True)
        self.assertEqual(consulta("activo"), ["99018501", "99018502"])
        reingreso = self.preview([fila(4, TIPO="P", FECING=date(2026, 7, 2))])
        aplicar(reingreso, "reingreso")
        self.assertEqual(consulta("pasivo"), ["99018504"])
        self.assertNotIn(historico.documento, consulta("pasivo"))

    # S3: CARNET + NIV --------------------------------------------------------
    def test_carnet_niv_repetido_en_el_lote_es_conflicto_en_todas_las_filas(self):
        lote = self.preview([fila(1, CARNET="C-1", NIV="01"), fila(2, CARNET=" C-1 ", NIV="01"), fila(3, CARNET="C-1", NIV="02")])
        self.assertEqual(self.grupos(lote), [("revision", "conflicto"), ("revision", "conflicto"), ("valida", "alta")])
        self.assertIn("CARNET + NIV repetido en el lote", lote["filas"][0]["errores"][0])
        self.assertEqual(lote["filas"][0]["columnas_error"], ["CARNET", "NIV"])
        self.assertEqual(self.aplicar(lote, ["alta"]).status_code, 200)
        self.assertEqual(list(Afiliado.objects.values_list("documento", flat=True)), ["99018503"])

    def test_carnet_o_niv_vacios_no_cuentan_como_duplicado(self):
        lote = self.preview([fila(1, CARNET="C-1"), fila(2, CARNET="C-1"), fila(3, NIV="01"), fila(4, NIV="01")])
        self.assertEqual({g for _, g in self.grupos(lote)}, {"alta"})

    def test_carnet_niv_de_otra_persona_del_padron_es_conflicto_y_no_fusiona(self):
        self.existente(1, carnet="C-9", niv="01")
        lote = self.preview([fila(2, CARNET="C-9", NIV="01")])
        self.assertEqual(self.grupos(lote), [("revision", "conflicto")])
        self.assertIn("CARNET + NIV pertenece a otra persona del padrón", lote["filas"][0]["errores"][0])
        antes = self.huella()
        self.aplicar(lote, ["alta"])
        self.assertEqual(self.huella(), antes)

    def test_carnet_niv_de_la_misma_persona_del_padron_no_es_conflicto(self):
        self.existente(1, carnet="C-9", niv="01")
        lote = self.preview([fila(1, CARNET="C-9", NIV="01")])
        self.assertEqual(self.grupos(lote), [("valida", "modificacion")])

    # S4: precedencia ----------------------------------------------------------
    def test_baja_manda_sobre_la_fila_de_padron_de_la_misma_persona(self):
        self.existente(1)
        for filas in ([fila(1, A_CALLE="CALLE NUEVA"), fila(1, FECBAJ=date(2026, 6, 30))],
                      [fila(1, FECBAJ=date(2026, 6, 30)), fila(1, A_CALLE="CALLE NUEVA")]):
            Afiliado.objects.filter(documento="99018501").update(finalizado_en=None, motivo_finalizacion="")
            lote = self.preview(filas)
            self.assertEqual(self.grupos(lote), [("valida", "baja"), ("valida", "baja")])
            self.assertEqual({f["fecha_baja"] for f in lote["filas"]}, {"2026-06-30"})
            respuesta = self.aplicar(lote, ["baja"], confirmar_bajas=True)
            self.assertEqual(respuesta.status_code, 200, respuesta.data)
            obj = Afiliado.objects.get(documento="99018501")
            self.assertIsNotNone(obj.finalizado_en)
            self.assertEqual(obj.calle, "")  # la ficha de la fila de padrón no se aplicó

    def test_fila_de_padron_con_ingreso_posterior_a_la_baja_contradice_y_ambas_van_a_conflicto(self):
        self.existente(1)
        lote = self.preview([fila(1, FECING=date(2026, 8, 1)), fila(1, FECBAJ=date(2026, 6, 30))])
        self.assertEqual(self.grupos(lote), [("revision", "conflicto"), ("revision", "conflicto")])
        self.assertTrue(all("FECING posterior a la FECBAJ" in f["errores"][0] for f in lote["filas"]))
        antes = self.huella()
        self.aplicar(lote, ["baja", "modificacion", "reingreso"], confirmar_bajas=True)
        self.assertEqual(self.huella(), antes)

    def test_dos_bajas_o_dos_filas_de_padron_de_la_misma_persona_siguen_siendo_repetidas(self):
        self.existente(1)
        for filas in ([fila(1), fila(1)], [fila(1, FECBAJ=date(2026, 6, 30)), fila(1, FECBAJ=date(2026, 6, 30))]):
            lote = self.preview(filas)
            self.assertEqual({g for _, g in self.grupos(lote)}, {"conflicto"})
            self.assertIn("repetido en el lote", lote["filas"][0]["errores"][0])

    def test_reingreso_exige_ingreso_estrictamente_posterior_a_la_ultima_baja(self):
        self.finalizado(1)
        self.finalizado(2)
        lote = self.preview([fila(1, FECING=date(2026, 7, 1)), fila(2, FECING=date(2026, 7, 2))])
        self.assertEqual(self.grupos(lote), [("revision", "conflicto"), ("valida", "reingreso")])
        self.assertIn("FECING no es posterior a la baja anterior.", lote["filas"][0]["errores"])

    def test_reingreso_contra_baja_posterior_del_mismo_lote_va_a_conflicto(self):
        self.finalizado(1)
        lote = self.preview([fila(1, FECING=date(2026, 8, 1)), fila(1, FECBAJ=date(2026, 9, 1))])
        self.assertEqual(self.grupos(lote), [("revision", "conflicto"), ("revision", "conflicto")])

    def test_baja_de_persona_ausente_del_padron_va_a_conflicto_aunque_venga_con_fila_de_padron(self):
        lote = self.preview([fila(1), fila(1, FECBAJ=date(2026, 6, 30))])
        self.assertEqual(self.grupos(lote), [("revision", "conflicto"), ("revision", "conflicto")])

    def test_par_con_numero_distinto_sigue_repetido(self):
        self.existente(1)
        lote = self.preview([fila(1), _persona(1, NUMERO="000099", FECBAJ=date(2026, 6, 30))])
        self.assertTrue(all(g == "conflicto" for _, g in self.grupos(lote)))

    def test_aplicar_par_no_doble_finaliza_ni_borra_identidad(self):
        self.existente(1, codemp="E1", carnet="C1", niv="00")
        lote = self.preview([fila(1, A_CALLE="X"), fila(1, FECBAJ=date(2026, 6, 30))])
        self.assertEqual(self.aplicar(lote, ["baja", "modificacion"], confirmar_bajas=True).status_code, 200)
        o = Afiliado.objects.get(documento="99018501")
        self.assertEqual((o.codemp, o.carnet, o.niv), ("E1", "C1", "00"))
        self.assertEqual(HistorialAfiliacion.objects.filter(afiliado=o).count(), 1)
