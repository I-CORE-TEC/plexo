"""Compatibilidad rolling de las migraciones (#172, AUD-035).

Durante un deploy rolling el código de la versión anterior sigue escribiendo
contra el esquema nuevo. Estas pruebas fijan qué operaciones lo rompen y que el
árbol actual no agrega ninguna fuera de la línea base aceptada.
"""
from django.db import migrations, models
from django.db.migrations.state import ProjectState
from django.test import SimpleTestCase

from apps.auditoria import migraciones_rolling as rolling


def migracion(*operaciones, nombre="0002_prueba"):
    clase = type("Migration", (migrations.Migration,), {"operations": list(operaciones)})
    return clase(nombre, "demo")


def crear_modelo():
    return migrations.CreateModel(
        "Cosa", [("id", models.AutoField(primary_key=True)), ("viejo", models.CharField(max_length=5, null=True))]
    )


def estado_con_modelo():
    estado = ProjectState()
    crear_modelo().state_forwards("demo", estado)
    return estado


def descripciones(*operaciones):
    return [h.descripcion for h in rolling.hallazgos_de_migracion(migracion(*operaciones), estado_con_modelo())]


class ReglasRollingTests(SimpleTestCase):
    def test_remove_field_rompe_al_escritor_viejo(self):
        self.assertEqual(descripciones(migrations.RemoveField("cosa", "viejo")), ["RemoveField cosa.viejo"])

    def test_delete_model_rename_field_y_rename_model_se_marcan(self):
        self.assertEqual(descripciones(migrations.DeleteModel("cosa")), ["DeleteModel cosa"])
        self.assertEqual(
            descripciones(migrations.RenameField("cosa", "viejo", "nuevo")), ["RenameField cosa.viejo->nuevo"]
        )
        self.assertEqual(descripciones(migrations.RenameModel("cosa", "otra")), ["RenameModel cosa->otra"])

    def test_add_field_not_null_sin_db_default_se_marca(self):
        campo = models.IntegerField(default=0)  # el default de Python no queda en la base
        self.assertEqual(
            descripciones(migrations.AddField("cosa", "n", campo)), ["AddField cosa.n NOT NULL sin db_default"]
        )

    def test_add_field_nullable_con_db_default_o_m2m_no_se_marca(self):
        self.assertEqual(descripciones(migrations.AddField("cosa", "n", models.IntegerField(null=True))), [])
        self.assertEqual(descripciones(migrations.AddField("cosa", "n", models.IntegerField(db_default=0))), [])
        self.assertEqual(descripciones(migrations.AddField("cosa", "m", models.ManyToManyField("demo.Cosa"))), [])

    def test_add_field_en_un_modelo_creado_en_la_misma_migracion_no_se_marca(self):
        otra = migrations.CreateModel("Nueva", [("id", models.AutoField(primary_key=True))])
        encontrados = rolling.hallazgos_de_migracion(
            migracion(otra, migrations.AddField("nueva", "n", models.IntegerField(default=0))), ProjectState()
        )
        self.assertEqual(encontrados, [])

    def test_alter_field_a_not_null_sin_db_default_se_marca(self):
        self.assertEqual(
            descripciones(migrations.AlterField("cosa", "viejo", models.CharField(max_length=5))),
            ["AlterField cosa.viejo pasa a NOT NULL sin db_default"],
        )
        self.assertEqual(
            descripciones(migrations.AlterField("cosa", "viejo", models.CharField(max_length=5, db_default=""))), []
        )
        self.assertEqual(
            descripciones(migrations.AlterField("cosa", "viejo", models.CharField(max_length=9, null=True))), []
        )

    def test_runsql_destructivo_se_marca_y_el_inocuo_no(self):
        self.assertEqual(descripciones(migrations.RunSQL("DROP INDEX x")), ["RunSQL DROP"])
        self.assertEqual(descripciones(migrations.RunSQL(["alter table a rename to b"])), ["RunSQL RENAME"])
        self.assertEqual(
            descripciones(migrations.RunSQL("ALTER TABLE a ALTER COLUMN c TYPE bigint")), ["RunSQL ALTER TYPE"]
        )
        self.assertEqual(descripciones(migrations.RunSQL("CREATE INDEX x ON a (b)", reverse_sql="DROP INDEX x")), [])

    def test_el_estado_se_actualiza_entre_operaciones(self):
        # Tras agregar la columna nullable, volverla NOT NULL se juzga contra ese estado.
        encontrados = descripciones(
            migrations.AddField("cosa", "n", models.IntegerField(null=True)),
            migrations.AlterField("cosa", "n", models.IntegerField()),
        )
        self.assertEqual(encontrados, ["AlterField cosa.n pasa a NOT NULL sin db_default"])


class ArbolActualTests(SimpleTestCase):
    def test_el_arbol_no_tiene_hallazgos_fuera_de_la_linea_base(self):
        nuevos = [h for h in rolling.hallazgos_del_arbol() if not rolling.en_linea_base(h)]
        self.assertEqual(nuevos, [], "Operación nueva que rompe al escritor viejo: justificar expand/contract.")

    def test_la_linea_base_no_tiene_entradas_obsoletas(self):
        actuales = {(h.app, h.migracion) for h in rolling.hallazgos_del_arbol()}
        self.assertEqual(set(rolling.LINEA_BASE) - actuales, set())
