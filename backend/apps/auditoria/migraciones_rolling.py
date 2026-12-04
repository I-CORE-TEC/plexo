"""Compatibilidad rolling de las migraciones (#172, AUD-035).

En un deploy rolling el código de la versión anterior sigue escribiendo contra
el esquema nuevo mientras las réplicas se reemplazan. Una migración es segura
para eso cuando es *aditiva*: no quita ni renombra nada que el código viejo
use, y lo que agrega no le exige valores que no conoce.

Este módulo recorre las operaciones de cada migración y marca las que no lo
son. No ejecuta nada ni toca la base: sólo lee el grafo de migraciones.

Lo que NO detecta (revisión manual): constraints o índices únicos nuevos que
el código viejo pueda violar, `RunPython` con efectos sobre datos y bloqueos
largos de tabla. Ver docs/OPERACION-LEGACY-ROLLING.md.
"""
import re
from typing import NamedTuple

from django.db import migrations
from django.db.models import NOT_PROVIDED


class Hallazgo(NamedTuple):
    app: str
    migracion: str
    descripcion: str


# Migraciones ya desplegadas (inmutables) con operaciones no aditivas, aceptadas
# como deuda histórica al cortar esta línea base. Una migración NUEVA no puede
# entrar acá sin justificar el expand/contract en su PR; las existentes no se
# pueden arreglar (ya se aplicaron), por eso se identifican por migración.
LINEA_BASE = frozenset({
    ('agenda', '0003_agenda_enlace_virtual_agenda_modalidad_turno_enlace_and_more'),
    ('agenda', '0004_remove_turno_un_titular_por_horario_and_more'),
    ('agenda', '0005_remove_turno_un_turno_por_cupo_turno_motivo_registro_and_more'),
    ('agenda', '0007_turno_via'),
    ('auditoria', '0004_accesoclinico_motivo_accesoclinico_variante'),
    ('casos', '0002_initial'),
    ('casos', '0005_caso_bloquea_origen_caso_esperando_caso_estudio'),
    ('casos', '0009_itemfila_rellamado'),
    ('casos', '0010_caso_paso_desde_caso_reactivar_en_caso_sla_avisado'),
    ('casos', '0011_itemfila_ausente_itemfila_ausente_at'),
    ('casos', '0013_itemfila_turno_a_ticket'),
    ('casos', '0014_caso_espera_autorizacion'),
    ('contenttypes', '0002_remove_content_type_name'),
    ('financiadores', '0003_historialafiliacion_documento'),
    ('financiadores', '0004_membresiafinanciador_creo_cuenta'),
    ('financiadores', '0005_remove_convenio_fin_convenio_unico_and_more'),
    ('financiadores', '0006_autorizaciones_previas'),
    ('financiadores', '0007_responsabilidad_autorizaciones'),
    ('financiadores', '0008_solicitudautorizacion_origen_and_more'),
    ('financiadores', '0010_padron_expansion_compatible'),
    ('financiadores', '0022_retirar_borradorregladerechos'),
    ('finanzas', '0006_hechoatencioncosteable_componentes_congelados'),
    ('finanzas', '0011_sensibilidad_componentes'),
    ('finanzas', '0012_unidad_base_y_moneda_del_costo_directo'),
    ('finanzas', '0024_aprobaciones'),
    ('finanzas', '0025_hechoatencioncosteable_cobertura_contexto_and_more'),
    ('finanzas', '0026_reparto_institucional'),
    ('finanzas', '0028_valorcomponente_motivo_importe_cero'),
    # #13 (tramo 4b): borrar el texto libre de obra social en un solo paso, por
    # decisión del dueño ("Borrarlos directamente, ya que no hay datos reales
    # aun cargados"). Sin expand/contract: mientras dure el reemplazo de réplicas,
    # el código viejo puede fallar al crear o editar un paciente. Se acepta
    # porque hoy sólo hay entornos de demo y QA, sin datos reales.
    ('registros', '0014_eliminar_obra_social_texto_libre'),
    ('flujos', '0004_nodo_pantalla_token'),
    ('flujos', '0008_versionflujo_tipo_circuito'),
    ('formularios', '0002_campo_maximo_campo_minimo_campo_unidad_and_more'),
    ('instituciones', '0002_institucion_tipo'),
    ('instituciones', '0003_area_descripcion_area_responsable'),
    ('instituciones', '0004_institucion_estado'),
    ('registros', '0002_estudio_realizado'),
    ('registros', '0003_entradahistoria_matricula'),
    ('registros', '0005_entradahistoria_firmada_at_entradahistoria_sello_and_more'),
    ('registros', '0010_sello_version'),
    ('registros', '0011_consentimientodatos_consentimiento_referido_and_more'),
})

_DROP = re.compile(r"\bDROP\b", re.IGNORECASE)
_RENAME = re.compile(r"\bRENAME\b", re.IGNORECASE)
_ALTER_TYPE = re.compile(
    r"\bALTER\s+TABLE\b.*?\bALTER\s+(?:COLUMN\s+)?\S+\s+(?:SET\s+DATA\s+)?TYPE\b", re.IGNORECASE | re.DOTALL
)


def _sin_default_en_base(campo):
    return campo.db_default is NOT_PROVIDED


def _texto_sql(sql):
    if isinstance(sql, str):
        return sql
    if isinstance(sql, (list, tuple)):
        return "\n".join(_texto_sql(s[0] if isinstance(s, (list, tuple)) else s) for s in sql)
    return ""


def _campo_previo(estado, app_label, modelo, campo):
    try:
        return estado.models[(app_label, modelo.lower())].fields.get(campo)
    except KeyError:
        return None


def hallazgos_de_migracion(migracion, estado):
    """Operaciones de `migracion` que rompen al escritor viejo.

    `estado` es el `ProjectState` previo a la migración; no se modifica.
    """
    app = migracion.app_label
    estado = estado.clone()
    creados = set()
    encontrados = []

    def marcar(descripcion):
        encontrados.append(Hallazgo(app, migracion.name, descripcion))

    for op in migracion.operations:
        if isinstance(op, migrations.CreateModel):
            creados.add(op.name.lower())
        elif isinstance(op, migrations.RemoveField):
            marcar(f"RemoveField {op.model_name}.{op.name}")
        elif isinstance(op, migrations.DeleteModel):
            marcar(f"DeleteModel {op.name}")
        elif isinstance(op, migrations.RenameField):
            marcar(f"RenameField {op.model_name}.{op.old_name}->{op.new_name}")
        elif isinstance(op, migrations.RenameModel):
            marcar(f"RenameModel {op.old_name}->{op.new_name}")
        elif isinstance(op, migrations.AddField):
            campo = op.field
            if (op.model_name.lower() not in creados and not campo.many_to_many
                    and not campo.null and _sin_default_en_base(campo)):
                marcar(f"AddField {op.model_name}.{op.name} NOT NULL sin db_default")
        elif isinstance(op, migrations.AlterField):
            previo = _campo_previo(estado, app, op.model_name, op.name)
            if (op.model_name.lower() not in creados and previo is not None and previo.null
                    and not op.field.null and _sin_default_en_base(op.field)):
                marcar(f"AlterField {op.model_name}.{op.name} pasa a NOT NULL sin db_default")
        elif isinstance(op, migrations.RunSQL):
            texto = _texto_sql(op.sql)
            if _DROP.search(texto):
                marcar("RunSQL DROP")
            if _RENAME.search(texto):
                marcar("RunSQL RENAME")
            if _ALTER_TYPE.search(texto):
                marcar("RunSQL ALTER TYPE")
        op.state_forwards(app, estado)
    return encontrados


def _cargar_grafo():
    from django.db.migrations.loader import MigrationLoader

    return MigrationLoader(None, ignore_no_migrations=True)


def hallazgos_por_migracion(cargador=None):
    """`{(app, nombre): [Hallazgo]}` para todo el árbol, en orden de dependencias."""
    from django.db.migrations.state import ProjectState

    cargador = cargador or _cargar_grafo()
    orden = []
    vistos = set()
    for hoja in sorted(cargador.graph.leaf_nodes()):
        for clave in cargador.graph.forwards_plan(hoja):
            if clave not in vistos:
                vistos.add(clave)
                orden.append(clave)
    estado = ProjectState()
    resultado = {}
    for clave in orden:
        migracion = cargador.graph.nodes[clave]
        resultado[clave] = hallazgos_de_migracion(migracion, estado)
        estado = migracion.mutate_state(estado, preserve=True)
    return resultado


def hallazgos_del_arbol(cargador=None):
    return [h for lista in hallazgos_por_migracion(cargador).values() for h in lista]


def en_linea_base(hallazgo):
    return (hallazgo.app, hallazgo.migracion) in LINEA_BASE


def pendientes_riesgosas(conexion):
    """Migraciones sin aplicar en `conexion` cuyas operaciones rompen al código viejo."""
    from django.db.migrations.executor import MigrationExecutor

    ejecutor = MigrationExecutor(conexion)
    pendientes = {
        (migracion.app_label, migracion.name)
        for migracion, hacia_atras in ejecutor.migration_plan(ejecutor.loader.graph.leaf_nodes())
        if not hacia_atras
    }
    todos = hallazgos_por_migracion(ejecutor.loader)
    return [h for clave, lista in todos.items() if clave in pendientes for h in lista]
