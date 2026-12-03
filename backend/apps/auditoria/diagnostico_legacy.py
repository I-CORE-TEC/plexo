"""Diagnóstico de solo lectura de datos legacy (#172, AUD-035).

Informa qué datos existentes violan invariantes que el código nuevo exige,
ANTES de migrar: unicidad de stock (AUD-013) y de cualquier `UniqueConstraint`
o `unique_together` aún no creado en la base, definiciones de formulario que se
congelarán (AUD-011/012), adjuntos sin dueño autoritativo (AUD-050) y entradas
de historia clínica cuyo sello no verifica.

Garantía de solo lectura, en dos capas (`solo_lectura`):
- una transacción `READ ONLY` en PostgreSQL, cuando no hay otra abierta;
- un guardia en el cliente que rechaza toda sentencia que no sea lectura.

Nunca imprime contenido clínico ni rutas: sólo conteos e identificadores.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field

from django.apps import apps
from django.db import connections, transaction
from django.db.models import Count, Exists, OuterRef, Q

MUESTRA = 10
_LECTURA = ("SELECT", "SHOW", "SAVEPOINT", "RELEASE", "ROLLBACK", "BEGIN", "COMMIT", "SET TRANSACTION READ ONLY",
            "SET LOCAL", "PRAGMA", "EXPLAIN", "DECLARE", "FETCH", "CLOSE")
_ESCRITURA_EN_CTE = ("INSERT", "UPDATE", "DELETE", "MERGE")


class EscrituraProhibida(RuntimeError):
    """Se intentó escribir durante el diagnóstico de solo lectura."""


def _guardia(execute, sql, params, many, context):
    texto = " ".join(str(sql).split()).upper()
    permitido = texto.startswith(_LECTURA) or (
        texto.startswith("WITH") and not any(f" {p} " in f" {texto} " for p in _ESCRITURA_EN_CTE)
    )
    if not permitido or many:
        raise EscrituraProhibida(f"Diagnóstico de solo lectura: sentencia rechazada ({texto[:40]}).")
    return execute(sql, params, many, context)


@contextmanager
def solo_lectura(alias="default"):
    conexion = connections[alias]
    en_transaccion_ajena = conexion.in_atomic_block
    with transaction.atomic(using=alias):
        if conexion.vendor == "postgresql" and not en_transaccion_ajena:
            with conexion.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
        with conexion.execute_wrapper(_guardia):
            yield conexion


@dataclass
class Grupo:
    clave: str
    titulo: str
    cantidad: int = 0
    etiqueta_ids: str = "ids"
    ids: list = field(default_factory=list)
    detalle: dict = field(default_factory=dict)
    bloqueante: bool = True
    lineas: list = field(default_factory=list)  # texto extra por hallazgo (sin datos clínicos)

    def como_dict(self):
        return {"clave": self.clave, "titulo": self.titulo, "cantidad": self.cantidad,
                "etiqueta_ids": self.etiqueta_ids, "ids": self.ids, "detalle": self.detalle,
                "bloqueante": self.bloqueante, "lineas": self.lineas}


@dataclass
class Resultado:
    grupos: list = field(default_factory=list)
    omitidos: list = field(default_factory=list)  # (clave, motivo)

    @property
    def bloqueantes(self):
        return [g for g in self.grupos if g.bloqueante and g.cantidad]

    def como_dict(self):
        return {"ok": not self.bloqueantes, "grupos": [g.como_dict() for g in self.grupos if g.cantidad],
                "omitidos": [{"clave": c, "motivo": m} for c, m in self.omitidos]}


def _tabla_y_columnas(conexion, modelo):
    """Columnas de la tabla en la base (vacío si la tabla no existe todavía)."""
    tabla = modelo._meta.db_table
    with conexion.cursor() as cursor:
        if tabla not in conexion.introspection.table_names(cursor):
            return set()
        return {c.name for c in conexion.introspection.get_table_description(cursor, tabla)}


def _faltan_columnas(conexion, modelo, campos):
    columnas = _tabla_y_columnas(conexion, modelo)
    faltan = [c for c in campos if c not in columnas]
    return faltan if columnas else ["(tabla)"]


def _restricciones(modelo):
    for restriccion in modelo._meta.constraints:
        if getattr(restriccion, "fields", None) and not getattr(restriccion, "expressions", None):
            yield restriccion.name, list(restriccion.fields), restriccion.condition
    for i, campos in enumerate(modelo._meta.unique_together):
        yield f"unique_together_{i}", list(campos), None


def duplicados_de_restricciones(alias="default", muestra=MUESTRA):
    """Grupos que violarían un `UniqueConstraint`/`unique_together` del modelo.

    Devuelve `(grupos, revisadas)`. Compara contra la base: si el índice ya existe
    el resultado es vacío; sirve para correrlo antes de migrar. Las filas con
    NULL en algún campo no cuentan: SQL no las considera iguales.
    """
    conexion = connections[alias]
    grupos, revisadas = [], 0
    for modelo in apps.get_models():
        if modelo._meta.proxy or not modelo._meta.managed:
            continue
        for nombre, campos, condicion in _restricciones(modelo):
            atributos = [modelo._meta.get_field(c).attname for c in campos]
            columnas = [modelo._meta.get_field(c).column for c in campos]
            if _faltan_columnas(conexion, modelo, columnas):
                continue
            consulta = modelo._base_manager.using(alias).order_by()
            if condicion is not None:
                consulta = consulta.filter(condicion)
            for atributo in atributos:
                consulta = consulta.filter(**{f"{atributo}__isnull": False})
            repetidos = (consulta.values(*atributos).annotate(filas=Count("pk")).filter(filas__gt=1))
            revisadas += 1
            total = repetidos.count()
            if not total:
                continue
            ejemplo = list(repetidos.order_by(*atributos)[:muestra])
            grupos.append(Grupo(
                clave=f"duplicados_{modelo._meta.label_lower}_{nombre}",
                titulo=f"Filas duplicadas que violan {nombre} ({modelo._meta.label})",
                cantidad=total, etiqueta_ids="claves",
                ids=[",".join(f"{a}={fila[a]}" for a in atributos) + f" filas={fila['filas']}" for fila in ejemplo],
            ))
    return grupos, revisadas


def _formularios_sin_marca(conexion, muestra):
    from apps.formularios import integridad
    from apps.formularios.models import Formulario

    if _faltan_columnas(conexion, Formulario, ["congelado_at"]):
        return None
    pendientes = Formulario.objects.filter(congelado_at__isnull=True).order_by("pk")
    ids = [f.pk for f in pendientes.iterator() if integridad.esta_congelado(f)]
    grupo = Grupo(
        clave="formularios_congelados_sin_marca",
        titulo="Formularios en uso (publicados o con valores) sin marca de congelación: "
               "su edición será rechazada (AUD-011/012); se marcan al primer uso",
        cantidad=len(ids), etiqueta_ids="formularios", ids=ids[:muestra], bloqueante=False,
    )
    return grupo


def _adjuntos(conexion, muestra):
    from apps.registros.models import ArchivoClinico, Estudio

    if _faltan_columnas(conexion, ArchivoClinico, ["ciudadano_id", "objeto_tipo", "objeto_id", "ruta"]):
        return None
    dueno = ArchivoClinico.objects.filter(
        ruta=OuterRef("archivo"), objeto_tipo="Estudio", objeto_id=OuterRef("pk"),
        ciudadano_id=OuterRef("historia__ciudadano_id"),
    )
    estudios = list(
        Estudio.objects.exclude(archivo="").annotate(con_dueno=Exists(dueno)).filter(con_dueno=False)
        .order_by("pk").values_list("pk", flat=True)
    )
    sin_dueno = ArchivoClinico.objects.filter(proposito=ArchivoClinico.Proposito.ESTUDIO).filter(
        Q(ciudadano__isnull=True) | Q(objeto_id__isnull=True)
    )
    por_proposito = {p: n for p, n in sin_dueno.order_by().values_list("proposito").annotate(n=Count("pk"))}
    return [
        Grupo(clave="estudios_sin_dueno", titulo="Estudios con archivo sin dueño autoritativo (AUD-050)",
              cantidad=len(estudios), etiqueta_ids="ids", ids=estudios[:muestra],
              lineas=[f"estudios_sin_dueno={len(estudios)} ids={','.join(map(str, estudios[:muestra]))}"]
              if estudios else []),
        Grupo(clave="archivos_sin_dueno", titulo="Archivos de estudio sin paciente/recurso asociado (AUD-050)",
              cantidad=sin_dueno.count(), etiqueta_ids="archivos", detalle=por_proposito,
              ids=list(sin_dueno.order_by("pk").values_list("pk", flat=True)[:muestra])),
    ]


def _historias(conexion, muestra):
    from apps.registros import integridad
    from apps.registros.models import EntradaHistoria, HistoriaClinica

    faltan = _faltan_columnas(conexion, EntradaHistoria, ["sello", "sello_version", "sello_previo", "firmada_at"])
    if faltan:
        return None
    ids_historia = EntradaHistoria.objects.filter(firmada=True).order_by().values_list("historia_id", flat=True)
    rotas, lineas = [], []
    for historia in HistoriaClinica.objects.filter(pk__in=ids_historia).order_by("pk").iterator():
        veredicto = integridad.verificar_historia(historia)
        if veredicto["ok"]:
            continue
        rotas.append(historia.pk)
        if len(rotas) <= muestra:
            for problema in veredicto["problemas"]:
                lineas.append(f"historia_id={historia.pk} entrada={problema['entrada']} motivo={problema['motivo']}")
    return Grupo(
        clave="historias_con_sello_roto", titulo="Historias clínicas cuyo sellado de integridad no verifica",
        cantidad=len(rotas), etiqueta_ids="historias", ids=rotas[:muestra], lineas=lineas,
    )


def diagnosticar(alias="default", muestra=MUESTRA, rolling=False):
    resultado = Resultado()
    with solo_lectura(alias) as conexion:
        duplicados, _ = duplicados_de_restricciones(alias, muestra)
        resultado.grupos.extend(duplicados)
        for clave, funcion in (("formularios", _formularios_sin_marca), ("adjuntos", _adjuntos),
                               ("historias", _historias)):
            salida = funcion(conexion, muestra)
            if salida is None:
                resultado.omitidos.append((clave, "esquema sin migrar: faltan tablas o columnas para revisar"))
            elif isinstance(salida, list):
                resultado.grupos.extend(salida)
            else:
                resultado.grupos.append(salida)
        if rolling:
            from . import migraciones_rolling

            riesgosas = migraciones_rolling.pendientes_riesgosas(conexion)
            resultado.grupos.append(Grupo(
                clave="migraciones_pendientes_no_aditivas",
                titulo="Migraciones pendientes que rompen al código de la versión anterior (deploy rolling)",
                cantidad=len(riesgosas), etiqueta_ids="operaciones",
                ids=[f"{h.app}.{h.migracion}: {h.descripcion}" for h in riesgosas[:muestra]],
            ))
    return resultado
