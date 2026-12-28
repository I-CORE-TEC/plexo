"""Servicios de parámetros de auditoría (#385).

API pública para los tickets que siguen en el M3 (#386–#391):
- `parametros(financiador)`: valores vigentes (los iniciales si nunca se guardaron).
- `vigencia_autorizacion(solicitud)`: desde y hasta que propone el parámetro (R15).
- `vence_indicacion(emision, financiador)`: último día válido de la indicación médica (R8).
- `limite_posteriori(fecha_prestacion, financiador)`: último día para pedir a posteriori (R20).
- `plazo_area(financiador, area)`: días hábiles de respuesta por área (D12).
- `sumar_dias_habiles(fecha, dias)`: lunes a viernes, sin calendario de feriados todavía.
- `area_dictamen(regla)`: "administrativa", el área de la regla o None si no requiere autorización.
- `contratos_capitados_vigentes(financiador, comun, fecha, zona=None)`: excluye vencidos e inactivos.
- `zona_prestador(financiador, institucion)`: zona asignada por el financiador o "".
- `prestacion_por_codigo(codigo)`: resuelve un código del catálogo o una equivalencia del Nomenclador.
"""
import unicodedata
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
from time import monotonic

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from openpyxl import load_workbook

from . import models as m
from .importaciones import _leer_archivo, _verificar_zip, limites_importacion
from .permisos import requerir_financiador
from .services import auditar

AREAS = dict(m.AREAS_AUDITORIA)
TIPOS = dict(m.TIPOS_MOTIVO)
CAMPOS_DIAS = {"vigencia_indicacion_dias": (1, 365), "vigencia_autorizacion_dias": (1, 365), "plazo_posteriori_dias_habiles": (0, 30)}
MAX_MOTIVOS, MAX_TEXTO, MAX_ZONA = 50, 160, 80
CATEGORIA_NOMENCLADOR = "Nomenclador Prestacional"


def motivos_iniciales():
    return m.motivos_auditoria_iniciales()


def parametros(financiador):
    return m.ParametrosAuditoria.objects.filter(financiador=financiador).first() or m.ParametrosAuditoria(financiador=financiador)


def sumar_dias_habiles(fecha, dias):
    """Suma días hábiles (lunes a viernes). Con 0 devuelve la misma fecha."""
    while dias > 0:
        fecha += timedelta(days=1)
        if fecha.weekday() < 5:
            dias -= 1
    return fecha


def plazo_area(financiador, area):
    if area not in AREAS:
        raise ValueError(f"Área desconocida: {area}")
    return parametros(financiador).plazo_respuesta_areas.get(area, m.plazos_area_iniciales()[area])


def vigencia_autorizacion(solicitud, hoy=None, parametros_actuales=None):
    """Vigencia desde la fecha de la solicitud (R15). Una manual no cubre días pasados."""
    dias = (parametros_actuales or parametros(solicitud.financiador)).vigencia_autorizacion_dias
    # La fecha de la solicitud es la del pedido de Mesa de Entradas cuando existe (#384, #387).
    inicio = solicitud.pedido.fecha_solicitud if solicitud.pedido_id else timezone.localdate(solicitud.creado)
    desde = max(inicio, hoy or timezone.localdate()) if solicitud.origen == "manual" else inicio
    return desde, inicio + timedelta(days=dias), dias


def vence_indicacion(emision, financiador):
    return emision + timedelta(days=parametros(financiador).vigencia_indicacion_dias)


def limite_posteriori(fecha_prestacion, financiador):
    return sumar_dias_habiles(fecha_prestacion, parametros(financiador).plazo_posteriori_dias_habiles)


def area_dictamen(regla):
    if not regla or not regla.requiere_autorizacion:
        return None
    if regla.sin_dictamen:
        return "administrativa"
    return regla.area_dictamen or "medica"


def validar_dictamen_regla(datos):
    requiere, sin, area = datos.get("requiere_autorizacion", False), datos.get("sin_dictamen", False), datos.get("area_dictamen", "")
    if (sin or area) and not requiere:
        raise ValidationError("El dictamen corresponde sólo a prestaciones que requieren autorización.")
    if sin and area:
        raise ValidationError("Una prestación sin dictamen profesional no lleva área de dictamen.")


def contratos_capitados_vigentes(financiador, comun, fecha, zona=None):
    qs = m.ContratoCapitado.objects.filter(
        financiador=financiador, activo=True, prestaciones=comun, vigente_desde__lte=fecha,
    ).filter(Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gte=fecha))
    if zona is not None:
        qs = qs.filter(zona=zona)
    return qs.select_related("institucion").distinct()


def zona_prestador(financiador, institucion):
    return m.ZonaPrestador.objects.filter(financiador=financiador, institucion=institucion).values_list("zona", flat=True).first() or ""


def prestadores(financiador):
    """Instituciones con convenio activo: las únicas que el financiador puede zonificar o capitar."""
    from apps.instituciones.models import Institucion
    ids = m.Convenio.objects.filter(financiador=financiador, estado="activo").values("institucion")
    return Institucion.objects.filter(pk__in=ids).order_by("nombre", "pk")


def prestacion_por_codigo(codigo):
    codigo = str(codigo).strip()
    return (m.PrestacionComun.objects.filter(codigo=codigo).first()
            or m.PrestacionComun.objects.filter(equivalencias_nomenclador__codigo=codigo).first())


# --- Edición -------------------------------------------------------------

def _texto_lista(valores, campo, maximo):
    if not isinstance(valores, list) or len(valores) > MAX_MOTIVOS:
        raise ValidationError({campo: f"Indicá una lista de hasta {MAX_MOTIVOS} elementos."})
    limpios = []
    for valor in valores:
        if not isinstance(valor, str) or not valor.strip() or len(valor.strip()) > maximo:
            raise ValidationError({campo: f"Cada elemento debe tener texto y hasta {maximo} caracteres."})
        limpios.append(" ".join(valor.split()))
    if len({v.casefold() for v in limpios}) != len(limpios):
        raise ValidationError({campo: "Los elementos no se pueden repetir."})
    return limpios


def _entero(valor, campo, minimo, maximo):
    if isinstance(valor, bool) or not isinstance(valor, int) or not minimo <= valor <= maximo:
        raise ValidationError({campo: f"Indicá un número entero entre {minimo} y {maximo}."})
    return valor


def _validar(actual, datos):
    cambios = {}
    for campo, (minimo, maximo) in CAMPOS_DIAS.items():
        if campo in datos:
            cambios[campo] = _entero(datos[campo], campo, minimo, maximo)
    if "plazo_respuesta_areas" in datos:
        plazos = datos["plazo_respuesta_areas"]
        if not isinstance(plazos, dict) or set(plazos) - set(AREAS):
            raise ValidationError({"plazo_respuesta_areas": "Indicá plazos sólo para las áreas de auditoría."})
        cambios["plazo_respuesta_areas"] = {**m.plazos_area_iniciales(), **actual.plazo_respuesta_areas,
            **{area: _entero(dias, "plazo_respuesta_areas", 0, 60) for area, dias in plazos.items()}}
    if "motivos" in datos:
        motivos = datos["motivos"]
        if not isinstance(motivos, dict) or set(motivos) - set(TIPOS):
            raise ValidationError({"motivos": "Indicá motivos sólo para los tipos admitidos."})
        nuevos = {**m.motivos_auditoria_iniciales(), **actual.motivos}
        for tipo, lista in motivos.items():
            nuevos[tipo] = _texto_lista(lista, "motivos", MAX_TEXTO)
            if not nuevos[tipo]:
                raise ValidationError({"motivos": f"La lista de {TIPOS[tipo].lower()} necesita al menos un motivo."})
        cambios["motivos"] = nuevos
    if "zonas" in datos:
        zonas = _texto_lista(datos["zonas"], "zonas", MAX_ZONA)
        en_uso = set(m.ZonaPrestador.objects.filter(financiador=actual.financiador).values_list("zona", flat=True))
        en_uso |= set(m.ContratoCapitado.objects.filter(financiador=actual.financiador).values_list("zona", flat=True))
        quitadas = sorted(en_uso - set(zonas))
        if quitadas:
            raise ValidationError({"zonas": f"No se puede quitar una zona en uso por prestadores o contratos: {', '.join(quitadas)}."})
        cambios["zonas"] = zonas
    return cambios


@transaction.atomic
def guardar_parametros(financiador, usuario, datos, *, validar_permiso=True):
    m.Financiador.objects.select_for_update().get(pk=financiador.pk)
    if validar_permiso:
        requerir_financiador(usuario, financiador.pk, admin=True)
    actual = parametros(financiador)
    cambios = _validar(actual, datos)
    for campo, valor in cambios.items():
        setattr(actual, campo, valor)
    actual.actualizado_por = usuario
    actual.save()
    auditar(usuario, "configurar_auditoria", actual.pk, financiador=financiador)
    return actual


def _zona_valida(financiador, zona):
    zona = " ".join(str(zona or "").split())
    if zona and zona not in parametros(financiador).zonas:
        raise ValidationError({"zona": "Elegí una zona de la lista de zonas del financiador."})
    return zona


def _prestador_valido(financiador, institucion_id):
    institucion = prestadores(financiador).filter(pk=institucion_id).first()
    if not institucion:
        raise ValidationError({"institucion": "El prestador debe tener un convenio activo con el financiador."})
    return institucion


@transaction.atomic
def asignar_zona(financiador, usuario, institucion_id, zona):
    requerir_financiador(usuario, financiador.pk, admin=True)
    m.Financiador.objects.select_for_update().get(pk=financiador.pk)
    institucion = _prestador_valido(financiador, institucion_id)
    zona = _zona_valida(financiador, zona)
    if zona:
        m.ZonaPrestador.objects.update_or_create(financiador=financiador, institucion=institucion, defaults={"zona": zona})
    else:
        m.ZonaPrestador.objects.filter(financiador=financiador, institucion=institucion).delete()
    auditar(usuario, "zona_prestador", institucion.pk, financiador=financiador)
    return institucion, zona


@transaction.atomic
def guardar_contrato(financiador, usuario, datos, contrato=None):
    requerir_financiador(usuario, financiador.pk, admin=True)
    m.Financiador.objects.select_for_update().get(pk=financiador.pk)
    if contrato is not None:
        contrato = m.ContratoCapitado.objects.select_for_update().get(pk=contrato.pk)
    valores = {}
    if "institucion" in datos:
        valores["institucion"] = _prestador_valido(financiador, datos["institucion"])
    if "zona" in datos:
        valores["zona"] = _zona_valida(financiador, datos["zona"])
        if not valores["zona"]:
            raise ValidationError({"zona": "Elegí la zona del contrato."})
    for campo in ("vigente_desde", "vigente_hasta", "activo", "observaciones"):
        if campo in datos:
            valores[campo] = datos[campo]
    desde = valores.get("vigente_desde", contrato.vigente_desde if contrato else None)
    hasta = valores.get("vigente_hasta", contrato.vigente_hasta if contrato else None)
    if hasta and desde and hasta < desde:
        raise ValidationError({"vigente_hasta": "La fecha de fin no puede ser anterior al inicio."})
    prestaciones = None
    if "prestaciones" in datos:
        ids = set(datos["prestaciones"])
        prestaciones = list(m.PrestacionComun.objects.filter(pk__in=ids, activo=True))
        if not ids or len(prestaciones) != len(ids):
            raise ValidationError({"prestaciones": "Elegí al menos una prestación activa del catálogo."})
    if contrato is None:
        contrato = m.ContratoCapitado.objects.create(financiador=financiador, creado_por=usuario, **valores)
    else:
        for campo, valor in valores.items():
            setattr(contrato, campo, valor)
        contrato.save()
    if prestaciones is not None:
        contrato.prestaciones.set(prestaciones)
    auditar(usuario, "contrato_capitado", contrato.pk, financiador=financiador)
    return contrato


# --- Nomenclador ---------------------------------------------------------

ENCABEZADOS_NOMENCLADOR = {
    "codigo": {"codigo", "cod", "codigo prestacion"},
    "descripcion": {"descripcion", "prestacion", "nombre", "detalle"},
    "capitulo": {"capitulo", "categoria", "seccion"},
    "equivalente": {"equivalente", "codigo equivalente", "equivalencia", "codigo existente"},
}


def _normalizar(texto):
    texto = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return " ".join(texto.replace("_", " ").casefold().split())


def _celda(valor):
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return " ".join(str(valor).split())


def _leer_nomenclador(archivo):
    limite = {**limites_importacion(), "filas": getattr(settings, "FINANCIADORES_NOMENCLADOR_MAX_FILAS", 20000)}
    inicio = monotonic()
    contenido = _leer_archivo(archivo, limite)
    _verificar_zip(contenido, limite, inicio)
    try:
        libro = load_workbook(BytesIO(contenido), read_only=True, data_only=True, keep_links=False)
    except Exception as exc:
        raise ValidationError("No se pudo leer la planilla .xlsx.") from exc
    try:
        hoja = libro.worksheets[0]
        hoja.reset_dimensions()
        filas = hoja.iter_rows(values_only=True)
        cabecera = [_normalizar(c) for c in next(filas, ())]
        columnas = {}
        for campo, nombres in ENCABEZADOS_NOMENCLADOR.items():
            columnas[campo] = next((i for i, nombre in enumerate(cabecera) if nombre in nombres), None)
        if columnas["codigo"] is None or columnas["descripcion"] is None:
            raise ValidationError("La primera fila debe tener las columnas Código y Descripción.")
        datos = []
        for numero, fila in enumerate(filas, start=2):
            if len(datos) >= limite["filas"]:
                raise ValidationError(f"El archivo supera las {limite['filas']} filas permitidas.")
            if monotonic() - inicio > limite["segundos"]:
                raise ValidationError("La lectura excedió el tiempo permitido.")
            valores = {campo: _celda(fila[i]) if i is not None and i < len(fila) else "" for campo, i in columnas.items()}
            if any(valores.values()):
                datos.append({"fila": numero, **valores})
        return datos, sha256(contenido).hexdigest()
    finally:
        libro.close()


def clasificar_nomenclador(filas):
    codigos = [f["codigo"] for f in filas if f["codigo"]]
    existentes = set(m.PrestacionComun.objects.filter(codigo__in=codigos).values_list("codigo", flat=True))
    equivalencias = dict(m.EquivalenciaNomenclador.objects.filter(codigo__in=codigos).values_list("codigo", "comun__codigo"))
    destinos = {c: pk for c, pk in m.PrestacionComun.objects.filter(codigo__in=[f["equivalente"] for f in filas if f["equivalente"]]).values_list("codigo", "pk")}
    vistos = set()
    resumen = {"nuevas": 0, "equivalencias": 0, "existentes": 0, "errores": 0}
    for f in filas:
        codigo, detalle = f["codigo"], ""
        if not codigo or len(codigo) > 60:
            resultado, detalle = "error", "Falta el código o supera los 60 caracteres."
        elif codigo.casefold() in vistos:
            resultado, detalle = "error", "El código está repetido en el archivo."
        elif not f["descripcion"]:
            resultado, detalle = "error", "Falta la descripción."
        elif codigo in existentes:
            resultado, detalle = "existente", "El código ya está en el catálogo; no se modifica."
        elif codigo in equivalencias:
            resultado, detalle = "existente", f"Ya figura como equivalente de {equivalencias[codigo]}."
        elif f["equivalente"]:
            if f["equivalente"] in destinos:
                resultado, detalle = "equivalencia", f"Se registra como equivalente de {f['equivalente']}."
            else:
                resultado, detalle = "error", f"El código equivalente {f['equivalente']} no está en el catálogo."
        else:
            resultado = "nueva"
            if len(f["descripcion"]) > 160:
                detalle = "La descripción se recorta a 160 caracteres."
        if codigo:
            vistos.add(codigo.casefold())
        f.update(resultado=resultado, detalle=detalle)
        clave = {"nueva": "nuevas", "equivalencia": "equivalencias", "existente": "existentes", "error": "errores"}[resultado]
        resumen[clave] += 1
    return filas, resumen, destinos


def previsualizar_nomenclador(financiador, usuario, archivo):
    requerir_financiador(usuario, financiador.pk, admin=True)
    filas, _ = _leer_nomenclador(archivo)
    filas, resumen, _ = clasificar_nomenclador(filas)
    return filas, resumen


def importar_nomenclador(financiador, usuario, archivo, nombre, version):
    requerir_financiador(usuario, financiador.pk, admin=True)
    nombre, version = " ".join(str(nombre or "").split()), " ".join(str(version or "").split())
    if not nombre or len(nombre) > 120 or not version or len(version) > 40:
        raise ValidationError("Indicá el nombre (hasta 120 caracteres) y la versión (hasta 40) del nomenclador.")
    filas, huella = _leer_nomenclador(archivo)
    try:
        with transaction.atomic():
            m.Financiador.objects.select_for_update().get(pk=financiador.pk)
            filas, resumen, destinos = clasificar_nomenclador(filas)
            if resumen["errores"]:
                raise ValidationError(f"Corregí las {resumen['errores']} filas con error antes de importar; volvé a ver la vista previa.")
            importacion = m.ImportacionNomenclador.objects.create(
                financiador=financiador, nombre=nombre, version=version, huella=huella, creado_por=usuario,
                nuevas=resumen["nuevas"], equivalencias=resumen["equivalencias"], existentes=resumen["existentes"])
            m.PrestacionComun.objects.bulk_create([
                m.PrestacionComun(codigo=f["codigo"], nombre=f["descripcion"][:160], categoria=(f["capitulo"] or CATEGORIA_NOMENCLADOR)[:80],
                                  importacion_nomenclador=importacion)
                for f in filas if f["resultado"] == "nueva"])
            m.EquivalenciaNomenclador.objects.bulk_create([
                m.EquivalenciaNomenclador(codigo=f["codigo"], descripcion=f["descripcion"][:160], comun_id=destinos[f["equivalente"]], importacion=importacion)
                for f in filas if f["resultado"] == "equivalencia"])
            auditar(usuario, "importar_nomenclador", importacion.pk, financiador=financiador, motivo=f"{nombre} {version}"[:255])
    except IntegrityError as exc:
        raise ValidationError("Otro proceso cargó códigos al mismo tiempo. Volvé a ver la vista previa e importá de nuevo.") from exc
    return importacion, resumen
