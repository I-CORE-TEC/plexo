"""Railway background workers (.railway/workers.ts) mirror docker-compose.yml (#37, #17).

The workers were defined only in docker-compose.yml and never existed in
Railway, so QA had no repartos/tiempos activity. These tests pin the versioned
Railway definition to the compose one: same commands, same tasks, and no
migrations or seeds from a worker.
"""
import re
import shlex
from pathlib import Path

import yaml
from django.core.management import get_commands, load_command_class
from django.test import SimpleTestCase

from apps.auditoria.periodicas import TAREAS

RAIZ = Path(__file__).resolve().parents[3]
WORKERS = ("tiempos", "repartos", "costos", "integraciones", "monitor", "respaldos")


def _comandos_iac():
    iac = (RAIZ / ".railway" / "workers.ts").read_text(encoding="utf-8")
    return iac, dict(re.findall(r'^\s+(\w+): \{ comando: "([^"]+)"', iac, re.MULTILINE))


def _comando_compose(servicio):
    compose = yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))
    definicion = compose["services"][servicio]
    argumentos = list(definicion.get("entrypoint") or []) + list(definicion["command"])
    # Compose interpolates ${INTERVALO_X:-120}; Railway gets the default literally.
    return [re.sub(r"^\$\{[A-Z_]+:-(\w+)\}$", r"\1", a) for a in argumentos]


class WorkersRailwayTest(SimpleTestCase):
    def test_declara_exactamente_los_workers_autorizados(self):
        _, comandos = _comandos_iac()
        self.assertEqual(sorted(comandos), sorted(WORKERS))

    def test_cada_comando_es_el_de_docker_compose(self):
        _, comandos = _comandos_iac()
        for nombre in WORKERS:
            with self.subTest(worker=nombre):
                self.assertEqual(shlex.split(comandos[nombre]), _comando_compose(nombre))

    def test_cada_comando_existe_y_sus_argumentos_son_validos(self):
        _, comandos = _comandos_iac()
        disponibles = get_commands()
        for nombre, comando in comandos.items():
            with self.subTest(worker=nombre):
                argumentos = shlex.split(comando)
                self.assertEqual(argumentos[:2], ["python", "manage.py"])
                clase = load_command_class(disponibles[argumentos[2]], argumentos[2])
                opciones = clase.create_parser("manage.py", argumentos[2]).parse_args(argumentos[3:])
                for tarea in getattr(opciones, "tareas", []):
                    self.assertIn(tarea, TAREAS)

    def test_pasa_por_el_entrypoint_sin_migrar_ni_sembrar(self):
        iac, _ = _comandos_iac()
        self.assertIn("startCommand: `/entrypoint.sh ${comando}`", iac)
        for literal in ('EJECUTAR_MIGRACIONES: "0"', 'SEED_DEMO: "0"', 'SEED_GUARDIA: "0"',
                        'DJANGO_DEBUG: "0"', 'restartPolicyType: "ON_FAILURE"'):
            self.assertIn(literal, iac)
        # Secrets are Railway references to the API service, never literals.
        self.assertIn('DJANGO_SECRET_KEY: api("DJANGO_SECRET_KEY")', iac)
        self.assertIn('DATABASE_URL: api("DATABASE_URL")', iac)

    def test_respaldos_escribe_en_un_volumen_con_rotacion(self):
        iac, _ = _comandos_iac()
        compose = yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))
        destino = compose["services"]["respaldos"]["volumes"][0].split(":")[1]
        self.assertRegex(iac, r'respaldos: \{ comando: "[^"]+",[^}]*volumen: "%s"' % re.escape(destino))
        self.assertIn("volumeMounts: { [montaje]: volume(", iac)
        self.assertRegex(iac, r'respaldos: \{ RESPALDOS_CONSERVAR: "\d+" \}')
