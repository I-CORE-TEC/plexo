"""Contrato fail-closed de docker/postgres/iniciar-db.sh (#172 AUD-017, #188)."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from django.test import SimpleTestCase

SCRIPT = Path(__file__).resolve().parents[3] / "docker" / "postgres" / "iniciar-db.sh"
SH = shutil.which("sh")


def _posix(p: Path) -> str:
    s = p.as_posix()
    if os.name == "nt" and len(s) > 1 and s[1] == ":":
        s = f"/{s[0].lower()}{s[2:]}"
    return s


@unittest.skipUnless(SCRIPT.exists() and SH, "falta iniciar-db.sh o sh")
class IniciarDbTests(SimpleTestCase):
    COMPLETO = {
        "WALG_S3_PREFIX": "s3://bucket/x",
        "AWS_ACCESS_KEY_ID": "k",
        "AWS_SECRET_ACCESS_KEY": "s",
        "WALG_LIBSODIUM_KEY": "z",
        "AWS_REGION": "us-east-1",
    }

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        stub = Path(self._tmp.name) / "docker-entrypoint.sh"
        stub.write_bytes(b'#!/bin/sh\necho "ENTRYPOINT $*"\n')
        stub.chmod(0o755)

    def _run(self, **extra):
        env = {
            "STUB_DIR": _posix(Path(self._tmp.name)),
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        }
        env.update(extra)
        return subprocess.run(
            [SH, "-c", 'PATH="$STUB_DIR:$PATH" exec sh "$0" "$@"', _posix(SCRIPT), "postgres"],
            env=env, capture_output=True, text=True, timeout=30,
        )

    def test_sin_prefijo_arranca_como_la_imagen_oficial(self):
        r = self._run()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ENTRYPOINT postgres", r.stdout)
        self.assertNotIn("archive_mode=on", r.stdout)

    def test_prefijo_sin_credenciales_no_arranca(self):
        r = self._run(WALG_S3_PREFIX="s3://bucket/x")
        self.assertNotEqual(r.returncode, 0)
        for nombre in ("AWS_ACCESS_KEY_ID", "WALG_LIBSODIUM_KEY", "AWS_REGION/AWS_ENDPOINT"):
            self.assertIn(nombre, r.stderr)
        self.assertNotIn("ENTRYPOINT", r.stdout)

    def test_configuracion_completa_enciende_el_archivado(self):
        r = self._run(**self.COMPLETO)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("archive_mode=on", r.stdout)
        self.assertIn("archive_timeout=300", r.stdout)

    def test_timeout_configurable(self):
        r = self._run(ARCHIVO_WAL_TIMEOUT="60", **self.COMPLETO)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("archive_timeout=60", r.stdout)
