"""
Cómo un viewset deja registrado que alguien miró datos clínicos.

La regla de oro: **registrar no puede hacer fallar la lectura**. Si el registro
de auditoría rompe, un médico tiene que poder seguir viendo la historia del
paciente que tiene delante. Se anota el problema y se sigue: perder una línea de
auditoría es malo, no poder atender es peor.
"""
import ipaddress
import logging
from itertools import islice

from django.db import transaction
from rest_framework.settings import api_settings

from apps.simulacion.contexto import usuario_real

from .models import AccesoClinico

log = logging.getLogger(__name__)
TAMANIO_LOTE_ACCESOS = 500


def ip_cliente(request):
    """La IP del cliente para auditoría, o None si no es una IP válida.

    Respeta `NUM_PROXIES` como `get_ident` de DRF (portal y límites): el valor
    que agregó el proxy propio, no el primero de `X-Forwarded-For`, que lo
    escribe el cliente (#172, AUD-044). Un valor inválido queda en None —IP no confiable—
    en lugar de hacer fallar la escritura en la columna `inet` y perder el evento.
    """
    # Misma regla que `BaseThrottle.get_ident`, sobre META: así también sirve a
    # los registradores que reciben un pedido sin `headers`.
    meta = getattr(request, "META", None) or {}
    remoto, reenviado = meta.get("REMOTE_ADDR"), meta.get("HTTP_X_FORWARDED_FOR")
    proxies = api_settings.NUM_PROXIES
    if proxies is not None and (proxies == 0 or not reenviado):
        candidato = remoto
    elif reenviado:
        saltos = reenviado.split(",")
        candidato = saltos[-min(proxies, len(saltos))] if proxies is not None else saltos[0]
    else:
        candidato = remoto
    try:
        return str(ipaddress.ip_address((candidato or "").strip()))
    except ValueError:
        return None


def _registrar_fallo(tipo, recurso, institucion_id, error):
    """Deja el hueco de auditoría a la vista de `/api/estado/`; nunca propaga."""
    from .models import FalloAuditoria

    try:
        with transaction.atomic():
            FalloAuditoria.objects.create(
                tipo=str(tipo)[:20], recurso=str(recurso)[:80],
                institucion_id=institucion_id, error=type(error).__name__[:120],
            )
    except Exception:
        log.exception("no se pudo registrar el fallo de auditoría")


def _institucion_del_pedido(request):
    """
    De qué institución habla un acceso que NO apunta a una persona.

    Un listado o una exportación no tienen un ciudadano de quien tomar la
    institución, y sin institución el acceso queda afuera de lo que
    `AccesoClinicoViewSet` deja leer: el admin del hospital abre el filtro
    «Exportación a archivo» y ve una lista vacía, o sea que el registro le
    contesta «acá no pasó nada» el día que alguien se bajó el padrón entero con
    documento, obra social y alergias. Quien responde ante el paciente y ante la
    Ley 25.326 es la institución, no el proveedor del software.

    Se toma del contexto del pedido: el `?institucion=` del listado —si el
    usuario actúa ahí— o su única membresía activa. Con varias membresías y sin
    filtro, elegir una sería anotar algo que no pasó: queda en nulo.

    Es el último recurso. Un listado con resultados se atribuye a las
    instituciones de las filas que devolvió (`_instituciones_alcanzadas`), que es
    el dato real; acá se cae sólo cuando no hay filas de donde sacarlo.
    """
    u = getattr(request, "user", None)
    if not (u and u.is_authenticated):
        return None
    ids = set(u.membresias.filter(activo=True).values_list("institucion_id", flat=True))
    # El Admin entrega un HttpRequest de Django, sin `query_params` de DRF.
    parametros = getattr(request, "query_params", None) or getattr(request, "GET", {})
    pedida = (parametros.get("institucion") or "").strip()
    if pedida.isdigit():
        pedida = int(pedida)
        # Sin este chequeo, cualquiera podría ensuciar el registro de otra
        # institución mandando un id que no le corresponde.
        return pedida if (u.is_superuser or pedida in ids) else None
    return next(iter(ids)) if len(ids) == 1 else None


def _datos_acceso(
    request, tipo, recurso, ciudadano=None, objeto_id="", detalle="", resultados=0,
    institucion_id=None, motivo="", variante="",
):
    """Normalización compartida; no escribe ni decide si el fallo es tolerable."""
    return {
        # Simulando un perfil, quien mira es el superusuario (va explícito y no
        # por `pre_save` porque `registrar_accesos` usa `bulk_create`).
        "usuario": usuario_real(request),
        "simulacion": getattr(request, "simulacion", None),
        "ciudadano": ciudadano,
        "institucion_id": (
            getattr(ciudadano, "institucion_id", None)
            or institucion_id
            or _institucion_del_pedido(request)
        ),
        "tipo": tipo,
        "recurso": recurso,
        "objeto_id": str(objeto_id or "")[:40],
        "detalle": (detalle or "")[:300],
        "motivo": motivo,
        "variante": variante,
        "resultados": resultados,
        "ip": ip_cliente(request),
    }


def registrar_acceso(
    request, tipo, recurso, ciudadano=None, objeto_id="", detalle="", resultados=0,
    institucion_id=None, estricto=False, motivo="", variante="",
):
    """
    Escribe UNA línea del registro de accesos.

    Está suelta y no dentro del mixin para que cualquier camino que exponga
    datos clínicos —el viewset, la fachada FHIR, lo que venga— anote por el
    mismo lado. Una segunda implementación es una segunda forma de olvidarse.

    `recurso` es el nombre del MODELO y no el de la URL: una ruta se puede
    renombrar y el registro tiene que seguir diciendo lo mismo dentro de diez
    años, que es cuanto hay que conservarlo.

    `institucion_id` es para quien ya sabe a qué institución pertenece lo que se
    leyó —un listado sabe de dónde salieron sus filas—; sin eso hay que
    adivinarlo del contexto del pedido, y adivinar mal deja el acceso fuera de
    la vista de quien tiene que responder por él.
    """
    try:
        # Savepoint: si la escritura falla dentro de la transacción de la
        # lectura, la transacción sigue usable para responder.
        with transaction.atomic():
            AccesoClinico.objects.create(**_datos_acceso(
                request, tipo, recurso, ciudadano=ciudadano, objeto_id=objeto_id,
                detalle=detalle, resultados=resultados, institucion_id=institucion_id,
                motivo=motivo, variante=variante,
            ))
    except Exception as error:
        # Ver la regla de oro del módulo: la atención no se detiene porque falle
        # la auditoría. Queda en el log y en FalloAuditoria, que `/api/estado/`
        # muestra hasta que alguien lo revise.
        log.exception("no se pudo registrar el acceso clínico")
        _registrar_fallo(tipo, recurso, getattr(ciudadano, "institucion_id", None) or institucion_id, error)
        if estricto:
            # Las consultas administrativas de terceros requieren evidencia de
            # lectura. La atención clínica conserva el comportamiento habitual.
            raise


def registrar_accesos(request, tipo, recurso, accesos, *, estricto=False):
    """Escribe accesos completos en lotes de hasta 500, todos o ninguno.

    Cada entrada usa los mismos campos que ``registrar_acceso``. La institución
    explícita corresponde a la fuente histórica leída y prevalece sobre la
    institución actual del ciudadano. El registrador individual conserva su
    precedencia histórica y su tolerancia a fallos para las lecturas clínicas.

    ``AccesoClinico`` no tiene save personalizado ni señales de guardado. Django
    completa ``momento`` (auto_now_add) también en bulk_create; no se omiten
    conflictos ni se difiere la evidencia. Si el llamador registra un evento
    adicional, debe envolver ambos pasos en su misma transacción.
    """
    try:
        entradas = iter(accesos)
        with transaction.atomic():
            while bloque := list(islice(entradas, TAMANIO_LOTE_ACCESOS)):
                objetos = []
                for acceso in bloque:
                    datos = _datos_acceso(request, tipo, recurso, **acceso)
                    if acceso.get("institucion_id") is not None:
                        datos["institucion_id"] = acceso["institucion_id"]
                    objetos.append(AccesoClinico(**datos))
                AccesoClinico.objects.bulk_create(objetos, batch_size=TAMANIO_LOTE_ACCESOS)
    except Exception as error:
        log.exception("no se pudo registrar el lote de accesos clínicos")
        _registrar_fallo(tipo, recurso, None, error)
        if estricto:
            raise


class AuditaLecturaClinica:
    """
    Registra quién consulta datos clínicos.

    Se aplica a los viewsets que exponen la historia de una persona. Los que
    declaran `protege_lectura` son exactamente esos, y hay un test que verifica
    que ninguno quede sin auditar: agregar un recurso clínico nuevo sin este
    mixin haría un agujero que nadie notaría.

    `ciudadano_path` dice cómo llegar desde el objeto hasta la persona, que es
    de quien habla la ley.
    """

    ciudadano_path: str = "ciudadano"

    def _ciudadano_de(self, obj):
        # `self` = el objeto YA es la persona (el padrón de pacientes).
        if self.ciudadano_path == "self":
            return obj
        cur = obj
        for parte in self.ciudadano_path.split("__"):
            if cur is None:
                return None
            cur = getattr(cur, parte, None)
        return cur

    def _anotar(self, tipo, ciudadano=None, objeto_id="", detalle="", resultados=0,
                institucion_id=None):
        registrar_acceso(
            self.request, tipo, self.queryset.model._meta.model_name,
            ciudadano=ciudadano, objeto_id=objeto_id, detalle=detalle,
            resultados=resultados, institucion_id=institucion_id,
        )

    def retrieve(self, request, *args, **kwargs):
        respuesta = super().retrieve(request, *args, **kwargs)
        obj = self.get_object()
        self._anotar(
            AccesoClinico.Tipo.DETALLE,
            ciudadano=self._ciudadano_de(obj),
            objeto_id=getattr(obj, "pk", ""),
        )
        return respuesta

    def list(self, request, *args, **kwargs):
        respuesta = super().list(request, *args, **kwargs)
        try:
            self._anotar_listado(request, respuesta)
        except Exception:
            # La regla de oro del módulo, que hasta acá no cubría este bloque:
            # sólo el `create` estaba adentro del guarda. Con `?ciudadano=undefined`
            # —un bug del frontend, un link viejo, un integrador que manda
            # `Patient/12`— la búsqueda del paciente levantaba ValueError DESPUÉS
            # de que la respuesta ya estaba armada, y el padrón dejaba de abrir en
            # medio de una guardia por culpa del registro de auditoría.
            log.exception("no se pudo registrar el listado clínico")
        return respuesta

    def _anotar_listado(self, request, respuesta):
        # Qué se buscó. Es lo que distingue «buscó a una persona por documento»
        # de «abrió el padrón entero», que son dos accesos muy distintos.
        filtros = {
            k: v for k, v in request.query_params.items()
            if k not in ("page", "page_size", "ordering", "formato", "sep")
        }

        exportacion = request.query_params.get("formato") == "csv"
        if exportacion:
            # La exportación devuelve un `StreamingHttpResponse`, que no tiene
            # `.data`: contar sobre la respuesta daba 0 SIEMPRE. El acceso más
            # grave que este registro tiene que poder mostrar —alguien se llevó
            # el padrón en un archivo— quedaba anotado sin decir si fueron tres
            # pacientes o cuarenta mil, que es toda la diferencia en un reclamo.
            cuantos = self.filter_queryset(self.get_queryset()).count()
        else:
            datos = getattr(respuesta, "data", None)
            cuantos = (
                datos.get("count", len(datos.get("results", [])))
                if isinstance(datos, dict) else (len(datos) if isinstance(datos, list) else 0)
            )

        # Un listado filtrado a UNA persona se registra como acceso a esa
        # persona: es lo que ocurrió, y si no, buscar por `?ciudadano=X` sería
        # una forma de leer una historia sin dejar rastro a su nombre.
        ciudadano = self._ciudadano_filtrado(filtros)

        tipo = AccesoClinico.Tipo.EXPORTACION if exportacion else AccesoClinico.Tipo.LISTADO
        texto = " ".join(f"{k}={v}" for k, v in sorted(filtros.items()))
        if ciudadano is not None:
            self._anotar(tipo, ciudadano=ciudadano, detalle=texto, resultados=cuantos or 0)
            return

        # A qué instituciones tocó de verdad este listado.
        #
        # Sin esto, un administrativo con cargo en dos hospitales pedía
        # `/api/ciudadanos/?formato=csv`, se llevaba los dos padrones en un
        # archivo —documento, fecha de nacimiento, condiciones y
        # alergias— y el acceso quedaba sin institución, o sea invisible para
        # los dos admins que responden por esa base ante la Ley 25.326. Igual
        # con el superusuario del proveedor, que no tiene ninguna membresía: el
        # hospital no podía auditar ni a su propio empleado con doble cargo ni a
        # su proveedor. Una fila por institución, cada una con SU cantidad: así
        # el admin de A lee «se exportaron 2 de sus pacientes» y el de B también.
        por_institucion = self._instituciones_alcanzadas()
        if len(por_institucion) <= 1:
            unica = por_institucion[0][0] if por_institucion else None
            self._anotar(tipo, detalle=texto, resultados=cuantos or 0, institucion_id=unica)
            return
        for institucion_id, n in por_institucion:
            self._anotar(tipo, detalle=texto, resultados=n, institucion_id=institucion_id)

    def _ciudadano_filtrado(self, filtros):
        """La persona a la que se limitó el listado, o None."""
        for clave in ("ciudadano", "historia__ciudadano"):
            valor = filtros.get(clave)
            # Sólo se consulta si el valor puede ser un id. Un `?ciudadano=undefined`
            # buscado tal cual explota contra la base, y el listado clínico ya
            # está resuelto: el paciente se queda sin ver su historia porque el
            # registro no supo qué hacer con un parámetro basura.
            if valor and str(valor).isdigit():
                from apps.registros.models import Ciudadano

                return Ciudadano.objects.filter(pk=valor).first()
        return None

    def _instituciones_alcanzadas(self):
        """`[(institucion_id, cuántas filas), …]` de lo que este listado devolvió."""
        campo = getattr(self, "institucion_path", None)
        if not campo:
            return []
        from django.db.models import Count

        modelo = self.queryset.model
        # Se rearma la consulta desde el modelo en vez de agrupar el queryset del
        # viewset: ése trae anotaciones y precargas que no tienen nada que ver
        # con contar por institución y romperían el GROUP BY.
        filas = (
            modelo.objects
            .filter(pk__in=self.filter_queryset(self.get_queryset()).values("pk"))
            .order_by()
            .values(campo)
            .annotate(n=Count("pk"))
        )
        return [(f[campo], f["n"]) for f in filas]


class AuditaDetalleClinico(AuditaLecturaClinica):
    """Audita la lectura de UN caso, no la navegación de bandejas (#172, AUD-008).

    Decisión del dueño: casos, valores y eventos hablan de un paciente, pero la
    bandeja los lista cada 30 s; registrar esos listados sería ruido que tapa lo
    relevante. Se registra el detalle, un listado filtrado a un caso (`?caso=`)
    y la exportación; los listados generales no.
    """

    def list(self, request, *args, **kwargs):
        caso_id = (request.query_params.get("caso") or "").strip()
        if request.query_params.get("formato") == "csv":
            return super().list(request, *args, **kwargs)
        # Saltea el registro de listados del mixin clínico, no el listado.
        respuesta = super(AuditaLecturaClinica, self).list(request, *args, **kwargs)
        if caso_id.isdigit():
            try:
                from apps.casos.models import Caso

                caso = Caso.objects.select_related("ciudadano").filter(pk=caso_id).first()
                if caso is not None:
                    datos = getattr(respuesta, "data", None)
                    cuantos = datos.get("count", 0) if isinstance(datos, dict) else len(datos or [])
                    self._anotar(AccesoClinico.Tipo.LISTADO, ciudadano=caso.ciudadano,
                                 detalle=f"caso={caso_id}", resultados=cuantos,
                                 institucion_id=caso.institucion_id)
            except Exception:
                log.exception("no se pudo registrar la lectura del caso")
        return respuesta
