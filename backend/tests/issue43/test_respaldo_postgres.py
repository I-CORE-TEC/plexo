"""Ensayo #192: migración, respaldo y restauración en PostgreSQL con datos ficticios.

Sólo corre con SALUD_ENSAYO_RESPALDO_PG=1 (lo fija `tests/issue43/ejecutar.py`) y
contra PostgreSQL. Cada base auxiliar lleva nombre único y una marca propia; al
terminar se borran únicamente las bases que llevan la marca de esta corrida.
Nunca se ejecuta una migración inversa ni se restaura sobre una base existente.
"""
from copy import deepcopy
from decimal import Decimal
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
from unittest.mock import patch
from uuid import uuid4

import psycopg
from django.db import connection, connections, router
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.casos.models import Caso
from apps.financiadores.cobertura import seleccionar_afiliacion
from apps.financiadores.models import ConfiguracionHospital, ReservaCobertura
from apps.financiadores.test_cobertura import CoberturaSetup
from apps.finanzas.cobros import capturar_cobros_atencion
from apps.finanzas.dinero import registrar_movimiento
from apps.finanzas.models import HechoAtencionCosteable, MovimientoDinero, ObligacionFinanciera

PREFIJO = "salud_ensayo192_"
# Último estado anterior a financiadores, igual que el ensayo SQLite de test_preparacion.
POSTERIOR_A_FINANCIADORES = ("finanzas", "0025_hechoatencioncosteable_cobertura_contexto_and_more")

OBLIGACIONES = """SELECT id, tipo, hecho_id, gasto_id, institucion_id, importe_original::text, moneda,
    contraparte_nombre, clave::text, solicitud::text FROM finanzas_obligacionfinanciera ORDER BY id"""
MOVIMIENTOS = """SELECT id, obligacion_id, tipo, original_id, ajuste_id, importe::text, fecha::text,
    clave::text, estado FROM finanzas_movimientodinero ORDER BY id"""
HECHOS = "SELECT id, caso_origen_id, nodo_origen_id, cobertura_contexto::text FROM finanzas_hechoatencioncosteable ORDER BY id"
DISTRIBUCIONES = """SELECT id, reserva_id, obligacion_financiador_id, obligacion_paciente_id
    FROM financiadores_distribucioncobertura ORDER BY id"""
RESERVAS = "SELECT id, estado, hecho_id FROM financiadores_reservacobertura ORDER BY id"
MIGRACIONES = "SELECT app, name FROM django_migrations ORDER BY app, name"


def _habilitado():
    return os.environ.get("SALUD_ENSAYO_RESPALDO_PG") == "1" and connection.vendor == "postgresql"


def _credenciales():
    cfg = connection.settings_dict
    return {"host": cfg["HOST"] or "localhost", "port": str(cfg["PORT"] or 5432),
            "user": cfg["USER"], "password": cfg["PASSWORD"] or ""}


def _admin():
    c = _credenciales()
    return psycopg.connect(host=c["host"], port=c["port"], user=c["user"], password=c["password"],
                           dbname="postgres", autocommit=True)


def _mayor(texto):
    encontrado = re.search(r"(\d+)(?:\.\d+)?", texto)
    return int(encontrado.group(1)) if encontrado else None


class _BasesMarcadas:
    """Crea bases con nombre único y borra sólo las que llevan esta marca."""

    def __init__(self):
        self.ficha = secrets.token_hex(6)
        self.marca = f"salud-ensayo-192:{self.ficha}"
        self.creadas = []

    def crear(self, sufijo):
        nombre = f"{PREFIJO}{sufijo}_{self.ficha}"
        with _admin() as admin:
            # Si ya existe, CREATE falla y no es nuestra: nunca se reutiliza.
            admin.execute(f'CREATE DATABASE "{nombre}"')
            self.creadas.append(nombre)
            admin.execute(f"COMMENT ON DATABASE \"{nombre}\" IS '{self.marca}'")
        return nombre

    def borrar(self):
        with _admin() as admin:
            for nombre in reversed(self.creadas):
                fila = admin.execute(
                    "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = %s", [nombre],
                ).fetchone()
                if fila and fila[0] == self.marca:
                    admin.execute(f'DROP DATABASE "{nombre}" WITH (FORCE)')
        self.creadas.clear()


def _ejecutable(nombre):
    ruta = shutil.which(nombre)
    if not ruta:
        raise AssertionError(f"Falta `{nombre}` en PATH: el ensayo PostgreSQL no puede omitirse en silencio.")
    return ruta


def _comprobar_cliente():
    with _admin() as admin:
        servidor = _mayor(admin.execute("SHOW server_version").fetchone()[0])
    for herramienta in ("pg_dump", "pg_restore"):
        salida = subprocess.run([_ejecutable(herramienta), "--version"], capture_output=True, text=True, check=True).stdout
        cliente = _mayor(salida.split(")")[-1] if ")" in salida else salida)
        # Un cliente de otra versión mayor puede volcar sin error un archivo que no se restaura.
        if cliente != servidor:
            raise AssertionError(f"{herramienta} {cliente} no coincide con el servidor PostgreSQL {servidor}.")


def _volcar(base, archivo):
    c = _credenciales()
    subprocess.run([_ejecutable("pg_dump"), "-h", c["host"], "-p", c["port"], "-U", c["user"], "-d", base,
                    "--format=custom", "--no-owner", "--no-acl", "-f", str(archivo)],
                   env={**os.environ, "PGPASSWORD": c["password"]}, check=True, capture_output=True)
    if archivo.stat().st_size < 1024:
        raise AssertionError(f"El respaldo de {base} salió de {archivo.stat().st_size} bytes.")


def _restaurar(archivo, base):
    c = _credenciales()
    subprocess.run([_ejecutable("pg_restore"), "-h", c["host"], "-p", c["port"], "-U", c["user"], "-d", base,
                    "--no-owner", "--no-acl", "--exit-on-error", str(archivo)],
                   env={**os.environ, "PGPASSWORD": c["password"]}, check=True, capture_output=True)


def _leer(base, *consultas):
    c = _credenciales()
    with psycopg.connect(host=c["host"], port=c["port"], user=c["user"], password=c["password"], dbname=base) as bd:
        return [bd.execute(consulta).fetchall() for consulta in consultas]


def _tablas(base):
    c = _credenciales()
    with psycopg.connect(host=c["host"], port=c["port"], user=c["user"], password=c["password"], dbname=base) as bd:
        return {fila[0] for fila in bd.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}


class _SoloBaseEnsayo:
    def __init__(self, alias):
        self.alias = alias

    def db_for_read(self, model, **hints):
        return self.alias

    db_for_write = db_for_read


def _prohibir_consulta_default(execute, sql, params, many, context):
    raise AssertionError("El ensayo intentó consultar una conexión ajena a su base aislada.")


class EnsayoRespaldoPostgresTests(CoberturaSetup, TransactionTestCase):
    # Las filas sembradas por migraciones vuelven después del flush para otras pruebas.
    serialized_rollback = True

    def setUp(self):
        if not _habilitado():
            self.skipTest("Ensayo #192: requiere PostgreSQL y SALUD_ENSAYO_RESPALDO_PG=1 (tests/issue43/ejecutar.py).")
        _comprobar_cliente()
        self.bases = _BasesMarcadas()
        self.addCleanup(self.bases.borrar)
        directorio = tempfile.TemporaryDirectory(prefix="salud-ensayo192-")
        self.addCleanup(directorio.cleanup)
        self.directorio = Path(directorio.name)
        super().setUp()

    def test_migracion_desde_esquema_previo_conserva_dinero_y_el_respaldo_previo_restaura(self):
        alias = "ensayo192_" + secrets.token_hex(4)
        origen = self.bases.crear("migracion")
        config = deepcopy(connection.settings_dict)
        config["NAME"] = origen
        connections.databases[alias] = config
        bd = connections[alias]
        try:
            # Migraciones antiguas usan el ORM sin alias: se enrutan al ensayo y se
            # prohíbe consultar la base de pruebas mientras migran.
            with patch.object(router, "routers", [_SoloBaseEnsayo(alias)]), \
                    connection.execute_wrapper(_prohibir_consulta_default):
                executor = MigrationExecutor(bd)
                actuales = executor.loader.graph.leaf_nodes()
                posteriores = set(executor.loader.graph.backwards_plan(POSTERIOR_A_FINANCIADORES))
                anteriores = sorted(
                    clave for clave, nodo in executor.loader.graph.node_map.items()
                    if clave not in posteriores and not any(hijo.key not in posteriores for hijo in nodo.children)
                )
                executor.migrate(anteriores)
                apps = executor.loader.project_state(anteriores).apps
                hospital = apps.get_model("instituciones", "Institucion").objects.using(alias).create(nombre="Ensayo ficticio 192")
                autor = apps.get_model("accounts", "Usuario").objects.using(alias).create(email="ensayo192@prueba.local", password="!")
                hecho = apps.get_model("finanzas", "HechoAtencionCosteable").objects.using(alias).create(
                    institucion_id=hospital.pk, evento_origen_id=101, caso_origen_id=202,
                    nodo_origen_id=303, ocurrida_en=timezone.now(),
                )
                obligacion = apps.get_model("finanzas", "ObligacionFinanciera").objects.using(alias).create(
                    institucion_id=hospital.pk, hecho_id=hecho.pk, tipo="cobrar", importe_original=Decimal("125.50"),
                    periodo_economico=timezone.localdate().replace(day=1), contraparte_nombre="Ficticio legado",
                    clave=uuid4(), solicitud={"origen": "ensayo-legado"},
                )
                apps.get_model("finanzas", "MovimientoDinero").objects.using(alias).create(
                    institucion_id=hospital.pk, obligacion_id=obligacion.pk, tipo="cobro", importe=Decimal("25.25"),
                    fecha=timezone.localdate(), autor_id=autor.pk, clave=uuid4(),
                )
                bd.close()
                antes = _leer(origen, OBLIGACIONES, MOVIMIENTOS)
                previo = self.directorio / "previo.dump"
                _volcar(origen, previo)

                executor = MigrationExecutor(bd)
                executor.migrate(actuales)
                self.assertEqual(executor.migration_plan(actuales), [])
                bd.close()
            self.assertEqual(_leer(origen, OBLIGACIONES, MOVIMIENTOS), antes)
            self.assertIn("financiadores_afiliado", _tablas(origen))
            [[(_, _, _, contexto)]] = _leer(origen, HECHOS)
            self.assertEqual(contexto, "{}", "El hecho anterior no debe recibir un origen de cobertura inventado.")

            # Volver atrás = restaurar el respaldo previo en OTRA base, nunca migrar hacia atrás.
            restaurada = self.bases.crear("previo")
            _restaurar(previo, restaurada)
            self.assertEqual(_leer(restaurada, OBLIGACIONES, MOVIMIENTOS), antes)
            self.assertNotIn("financiadores_afiliado", _tablas(restaurada))
        finally:
            bd.close()
            del connections[alias]
            del connections.databases[alias]

    def test_respaldo_del_circuito_actual_restaura_identidades_importes_y_origen(self):
        # Cobertura: reserva aceptada, atención, cargos 80/20 y cobro parcial.
        reserva = self.reservar(acepta=True)
        self.atencion()
        capturar_cobros_atencion(HechoAtencionCosteable.objects.get(caso=self.caso).pk)
        reserva.refresh_from_db()
        financiador = reserva.distribucion.obligacion_financiador
        registrar_movimiento(obligacion=financiador, importe=Decimal("30"), fecha=self.hoy, clave=uuid4(), usuario=self.admin)

        # Suspender cobertura por la API existente (A.4): no libera reservas ni borra deuda.
        abierta = self.reservar()
        self.conceder("configurar_cobros")
        cliente = APIClient()
        cliente.force_authenticate(self.usuario)
        respuesta = cliente.post("/api/coberturas/configurar/", {
            "institucion": self.institucion.pk, "activo": False, "dias_reserva_antigua": 7,
        }, format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertFalse(ConfiguracionHospital.objects.get(institucion=self.institucion).activo)
        self.assertEqual(ReservaCobertura.objects.get(pk=abierta.pk).estado, "reservada")

        # Desactivar cobertura no suspende el cobro legado de una atención nueva sin reserva.
        legado = Caso.objects.create(institucion=self.institucion, version=self.caso.version,
                                     ciudadano=self.paciente, area_actual=self.area)
        self.caso = legado
        hecho_legado = self.atencion()
        capturar_cobros_atencion(hecho_legado.pk)
        self.assertEqual(
            list(ObligacionFinanciera.objects.filter(hecho=hecho_legado).values_list("importe_original", "contraparte_nombre")),
            [(Decimal("100.00"), "Responsable explícito")],
        )
        self.assertEqual(HechoAtencionCosteable.objects.get(pk=hecho_legado.pk).cobertura_contexto, {})
        self.assertEqual(ObligacionFinanciera.objects.count(), 3)
        self.assertEqual(MovimientoDinero.objects.count(), 1)

        consultas = (OBLIGACIONES, MOVIMIENTOS, HECHOS, DISTRIBUCIONES, RESERVAS, MIGRACIONES)
        base = connection.settings_dict["NAME"]
        connection.close()
        antes = _leer(base, *consultas)
        archivo = self.directorio / "actual.dump"
        _volcar(base, archivo)
        restaurada = self.bases.crear("actual")
        _restaurar(archivo, restaurada)
        despues = _leer(restaurada, *consultas)
        for nombre, original, restaurado in zip(("obligaciones", "movimientos", "hechos", "distribuciones",
                                                 "reservas", "migraciones"), antes, despues):
            self.assertEqual(restaurado, original, nombre)
        # El origen de cobertura del hecho cubierto sobrevive al respaldo.
        contextos = [fila[3] for fila in despues[2]]
        self.assertEqual(sum(1 for contexto in contextos if '"reservas"' in contexto), 1)
        self.assertIn("{}", contextos)
