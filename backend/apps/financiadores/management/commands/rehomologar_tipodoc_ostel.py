"""Re-homologa el TIPODOC de los lotes OSTEL ya aplicados con el catálogo de OSTEL (#318).

Sin `--aplicar` sólo informa qué haría. Requiere el diccionario OSTEL cargado
(`cargar_diccionario_ostel`) y un usuario con escritura en el padrón del
financiador, que queda como autor en el historial.
"""
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import Usuario
from apps.financiadores import equivalencias_ostel, rehomologacion_ostel
from apps.financiadores.models import Financiador


class Command(BaseCommand):
    help = ("Recalcula el tipo de documento de las filas OSTEL aplicadas desde su TIPODOC original "
            "con el catálogo de OSTEL. Sólo corrige lo que escribió la tabla interna anterior; "
            "los valores cambiados después quedan como conflicto. Sin --aplicar no escribe.")

    def add_arguments(self, parser):
        parser.add_argument("--financiador", type=int, required=True, help="ID del financiador.")
        parser.add_argument("--usuario", required=True, help="Email del usuario autor de las correcciones.")
        parser.add_argument("--aplicar", action="store_true", help="Escribe las correcciones (por defecto sólo informa).")

    def handle(self, *args, financiador, usuario, aplicar, **opciones):
        financiador_obj = Financiador.objects.filter(pk=financiador).first()
        if financiador_obj is None:
            raise CommandError("El financiador no existe.")
        if not equivalencias_ostel.catalogo(financiador_obj).get("tipos_documento"):
            raise CommandError("El financiador no tiene cargado el diccionario de tipos de documento de OSTEL.")
        usuario_obj = Usuario.objects.filter(email=usuario).first()
        if usuario_obj is None:
            raise CommandError("El usuario no existe.")
        if aplicar:
            resumen, plan = rehomologacion_ostel.aplicar(financiador=financiador_obj, usuario=usuario_obj)
        else:
            plan = rehomologacion_ostel.planificar(financiador_obj)
            resumen = {}
            for decision in plan:
                resumen[decision["accion"]] = resumen.get(decision["accion"], 0) + 1
        # Sin datos personales: sólo IDs internos, lote, fila y códigos.
        for decision in plan:
            if decision["accion"] in ("conflicto", "error"):
                self.stdout.write(f"{decision['accion']}: afiliado {decision['afiliado']}, lote {decision['lote']}, "
                                  f"fila {decision['fila']}, TIPODOC {decision['tipodoc']}, "
                                  f"actual {decision['actual'] or '(vacío)'}, catálogo {decision['nuevo'] or '-'}"
                                  + (f" ({decision['error']})" if decision.get("error") else ""))
        modo = "aplicado" if aplicar else "simulación"
        self.stdout.write(f"{modo}: " + (", ".join(f"{k}: {v}" for k, v in sorted(resumen.items())) or "sin filas aplicadas"))
