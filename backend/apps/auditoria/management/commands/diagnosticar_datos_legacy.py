"""Diagnóstico de solo lectura de datos legacy antes de un deploy (#172, AUD-035).

    python manage.py diagnosticar_datos_legacy            # texto
    python manage.py diagnosticar_datos_legacy --json     # para automatizar
    python manage.py diagnosticar_datos_legacy --rolling  # + migraciones pendientes no aditivas

Código de salida 0 sin hallazgos bloqueantes; distinto de cero si los hay. No
modifica ningún dato (ver `apps.auditoria.diagnostico_legacy.solo_lectura`).
"""
import json

from django.core.management.base import BaseCommand, CommandError

from apps.auditoria import diagnostico_legacy


class Command(BaseCommand):
    help = "Informa datos existentes que las invariantes nuevas rechazarían. Solo lectura."

    def add_arguments(self, parser):
        parser.add_argument("--json", action="store_true", help="Salida JSON en stdout.")
        parser.add_argument("--rolling", action="store_true",
                            help="Incluye las migraciones pendientes que rompen al código anterior.")
        parser.add_argument("--muestra", type=int, default=diagnostico_legacy.MUESTRA,
                            help="Máximo de identificadores de ejemplo por hallazgo.")
        parser.add_argument("--database", default="default")

    def handle(self, *args, **opciones):
        resultado = diagnostico_legacy.diagnosticar(
            opciones["database"], muestra=max(1, opciones["muestra"]), rolling=opciones["rolling"]
        )
        if opciones["json"]:
            self.stdout.write(json.dumps(resultado.como_dict(), ensure_ascii=False, indent=2))
        else:
            self._texto(resultado)
        if resultado.bloqueantes:
            raise CommandError(
                f"Hay {len(resultado.bloqueantes)} hallazgo(s) bloqueante(s); no se modificó ningún dato."
            )

    def _texto(self, resultado):
        escribir = self.stdout.write
        for grupo in resultado.grupos:
            if not grupo.cantidad:
                continue
            marca = "HALLAZGO" if grupo.bloqueante else "AVISO"
            escribir(f"[{marca}] {grupo.titulo}: {grupo.cantidad}")
            if grupo.detalle:
                escribir("    " + " ".join(f"{k}={v}" for k, v in sorted(grupo.detalle.items())))
            if grupo.lineas:
                for linea in grupo.lineas:
                    escribir(f"    {linea}")
            elif grupo.ids:
                escribir(f"    {grupo.etiqueta_ids}={','.join(map(str, grupo.ids))}")
        for clave, motivo in resultado.omitidos:
            escribir(f"[OMITIDO] {clave}: {motivo}")
        if not resultado.bloqueantes:
            escribir("Sin hallazgos bloqueantes." if any(g.cantidad for g in resultado.grupos)
                     else "Sin hallazgos.")
        escribir("No se modificó ningún dato.")
