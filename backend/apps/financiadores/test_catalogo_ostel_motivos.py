"""MOTIVO (TABLAS, tabla 02): descripción y LOGICO se guardan tal cual, sin interpretar (#318 S5)."""
from django.test import TestCase

from .diccionario import cargar_codigos, leer_diccionario_ostel
from .models import CodigoFinanciador, Financiador
from .test_codigos_financiador import diccionario

PRIORITARIOS = ("02", "06", "09", "12", "20", "38", "73", "80", "89")


class MotivosBajaCatalogoTests(TestCase):
    def test_los_nueve_motivos_prioritarios_cargan_con_descripcion_y_logico_crudos(self):
        logicos = (None, 0, 1, True, False, None, 0, 1, None)
        # (TABLA, CODIGO, DESCRIP, VALOR, LOGICO, USADO, FILTRO, ACTIVO, CODSSS)
        filas = [("02", codigo, f"DESCRIPCION DE MOTIVO {codigo}", None, logico, None, None, True, None)
                 for codigo, logico in zip(PRIORITARIOS, logicos)]
        org = Financiador.objects.create(nombre="OSTEL motivos ficticia", tipo="obra_social")
        codigos, omitidas = leer_diccionario_ostel(diccionario(parentescos=[], catalogo=filas))
        cargar_codigos(org, codigos)
        self.assertEqual(omitidas, 0)
        motivos = {c.codigo: c for c in CodigoFinanciador.objects.filter(financiador=org, tabla="motivos_baja")}
        self.assertEqual(tuple(sorted(motivos)), PRIORITARIOS)
        for codigo, logico in zip(PRIORITARIOS, logicos):
            motivo = motivos[codigo]
            self.assertEqual(motivo.descripcion, f"DESCRIPCION DE MOTIVO {codigo}")
            # LOGICO no se interpreta: se conserva el valor del archivo (vacío incluido).
            self.assertIn("LOGICO", motivo.atributos, codigo)
            self.assertEqual(motivo.atributos["LOGICO"], logico, codigo)
            self.assertIs(type(motivo.atributos["LOGICO"]), type(logico), codigo)
