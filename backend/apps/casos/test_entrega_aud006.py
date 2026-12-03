"""AUD-006 (#172, #31): «enviar y seguir» para integraciones POST.

La intención se guarda en la transacción del caso y sale después del commit con
`Idempotency-Key`; los reintentos son acotados y un operador puede conciliar.
"""
import json
import os
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.casos import entregas, motor
from apps.casos.models import Caso, EntregaIntegracion, EventoCaso
from apps.flujos.models import Conexion, Flujo, Nodo, VersionFlujo
from apps.instituciones.models import Institucion

DESTINO = "https://receptor.example.test/turnos"


class _Respuesta:
    """Lo mínimo que el envío pide: context manager con status."""

    def __init__(self, status=200, cuerpo=b'{"ok": true, "dato": "RESPUESTA_PRIVADA"}'):
        self.status = status
        self._cuerpo = cuerpo

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=None):
        return self._cuerpo

    def getcode(self):
        return self.status


def _http(codigo):
    return HTTPError(DESTINO, codigo, "x", {}, None)


class Base(TestCase):
    def setUp(self):
        self.inst = Institucion.objects.create(nombre="Hospital ficticio")
        flujo = Flujo.objects.create(institucion=self.inst, titulo="Circuito con envío")
        self.ver = VersionFlujo.objects.create(flujo=flujo, numero=1)

    def nodo(self, tipo, titulo, **config):
        return Nodo.objects.create(version=self.ver, tipo=tipo, titulo=titulo, config=config)

    def unir(self, a, b):
        Conexion.objects.create(version=self.ver, origen=a, destino=b)

    def circuito(self, **config):
        config.setdefault("url", DESTINO)
        config.setdefault("metodo", "POST")
        config.setdefault("cuerpo", {"turno": 1})
        ini = self.nodo(Nodo.Tipo.INICIO, "Inicio")
        integ = self.nodo(Nodo.Tipo.INTEGRACION, "Crear turno en el HIS", **config)
        fin = self.nodo(Nodo.Tipo.FIN, "Cierre")
        self.unir(ini, integ)
        self.unir(integ, fin)
        return integ

    def caso_nuevo(self):
        return Caso.objects.create(institucion=self.inst, version=self.ver)

    def entrega(self, **extra):
        caso = self.caso_nuevo()
        ahora = timezone.now()
        datos = dict(caso=caso, titulo="Crear turno", url=DESTINO, metodo="POST", cuerpo={"turno": 1},
                     vence=ahora + timedelta(hours=1), disponible_en=ahora - timedelta(seconds=1))
        datos.update(extra)
        return EntregaIntegracion.objects.create(**datos)

    def adelantar(self, entrega):
        """Salta el backoff: hace la entrega elegible ahora."""
        EntregaIntegracion.objects.filter(pk=entrega.pk).update(disponible_en=timezone.now() - timedelta(seconds=1))


@override_settings(INTEGRACIONES_PERMITIDAS=["receptor.example.test"])
class EnviarYSeguirTests(Base):
    def test_el_caso_avanza_sin_esperar_al_post_y_queda_la_intencion(self):
        self.circuito()
        caso = self.caso_nuevo()
        with patch("apps.casos.entregas.urlopen", side_effect=AssertionError("salió a la red")) as red, \
                patch("apps.casos.motor.urlopen", side_effect=AssertionError("salió a la red")):
            with self.captureOnCommitCallbacks(execute=False) as despachos:
                motor.iniciar(caso)
        caso.refresh_from_db()
        self.assertEqual(caso.estado, Caso.Estado.CERRADO)
        self.assertEqual(red.call_count, 0)
        entrega = EntregaIntegracion.objects.get(caso=caso)
        self.assertEqual((entrega.estado, entrega.metodo, entrega.url, entrega.cuerpo),
                         ("pendiente", "POST", DESTINO, {"turno": 1}))
        self.assertTrue(EventoCaso.objects.filter(caso=caso, detalle="envío programado").exists())
        self.assertEqual(len(despachos), 1, "el envío se agenda para después del commit")

    def test_sin_envio_inmediato_solo_queda_para_el_worker(self):
        self.circuito()
        with override_settings(INTEGRACIONES_ENTREGA_INMEDIATA=False):
            with self.captureOnCommitCallbacks(execute=False) as despachos:
                motor.iniciar(self.caso_nuevo())
        self.assertEqual(despachos, [])
        self.assertEqual(EntregaIntegracion.objects.count(), 1)

    def test_si_la_transaccion_se_deshace_no_queda_nada_que_enviar(self):
        from django.db import transaction

        self.circuito()
        caso = self.caso_nuevo()
        with patch("apps.casos.entregas.urlopen") as red:
            with self.captureOnCommitCallbacks(execute=True) as despachos:
                with self.assertRaises(RuntimeError):
                    with transaction.atomic():
                        motor.iniciar(caso)
                        raise RuntimeError("el paso siguiente falló")
        self.assertEqual(EntregaIntegracion.objects.count(), 0)
        self.assertEqual(despachos, [])
        self.assertEqual(red.call_count, 0)
        self.assertFalse(entregas.procesar_siguiente())

    def test_el_ensayo_no_crea_entregas(self):
        self.circuito()
        resultado = motor.ensayar(self.ver, [{}])
        self.assertTrue(resultado["termino"])
        self.assertEqual(EntregaIntegracion.objects.count(), 0)

    def test_get_sigue_siendo_sincronico_y_guarda_la_respuesta(self):
        from apps.formularios.models import Campo, Formulario

        form = Formulario.objects.create(institucion=self.inst, titulo="Cobertura")
        campo = Campo.objects.create(formulario=form, label="Plan", tipo="texto_corto", orden=0)
        integ = self.nodo(Nodo.Tipo.INTEGRACION, "Consultar plan", url=DESTINO, metodo="GET",
                          guardar_en=campo.id, ruta="plan")
        caso = self.caso_nuevo()
        with patch("apps.casos.motor.urlopen", return_value=_Respuesta(cuerpo=b'{"plan": "PAMI"}')) as red:
            motor._llamar_externo(caso, integ)
        self.assertEqual(red.call_count, 1)
        self.assertEqual(caso.valores.get(campo=campo).valor, "PAMI")
        self.assertEqual(EntregaIntegracion.objects.count(), 0)

    def test_un_get_obligatorio_que_falla_sigue_deteniendo_el_caso(self):
        integ = self.nodo(Nodo.Tipo.INTEGRACION, "Consultar", url=DESTINO, metodo="GET", obligatorio=True)
        with patch("apps.casos.motor.urlopen", side_effect=URLError("sin red")):
            with self.assertRaises(motor.ErrorMotor):
                motor._llamar_externo(self.caso_nuevo(), integ)


@override_settings(INTEGRACIONES_PERMITIDAS=["receptor.example.test"])
class ReintentosTests(Base):
    def test_la_clave_de_idempotencia_es_la_misma_en_todos_los_reintentos(self):
        entrega = self.entrega()
        pedidos = []

        def red(pedido, timeout):
            pedidos.append(pedido)
            if len(pedidos) < 3:
                raise _http(503)
            return _Respuesta(200)

        with patch("apps.casos.entregas.urlopen", side_effect=red):
            for _ in range(3):
                self.assertTrue(entregas.procesar_siguiente())
                self.adelantar(entrega)
        claves = {p.get_header("Idempotency-key") for p in pedidos}
        self.assertEqual(claves, {str(entrega.clave_idempotencia)})
        self.assertEqual(len(pedidos), 3)
        self.assertEqual(json.loads(pedidos[0].data), {"turno": 1})
        entrega.refresh_from_db()
        self.assertEqual((entrega.estado, entrega.codigo_http, entrega.intentos), ("confirmado", 200, 3))
        self.assertIsNotNone(entrega.terminado_en)

    def test_los_reintentos_son_acotados_y_lo_agotado_queda_fallido_y_visible(self):
        entrega = self.entrega()
        with override_settings(INTEGRACIONES_ENTREGA_MAX_INTENTOS=3), \
                patch("apps.casos.entregas.urlopen", side_effect=URLError("caído")) as red:
            for _ in range(6):
                entregas.procesar_siguiente()
                self.adelantar(entrega)
        self.assertEqual(red.call_count, 3)
        entrega.refresh_from_db()
        self.assertEqual((entrega.estado, entrega.resultado, entrega.intentos), ("fallido", "agotada", 3))
        fallo = EventoCaso.objects.filter(caso=entrega.caso, titulo__startswith="Integración fallida").get()
        self.assertEqual(fallo.nodo_id, None)
        self.assertNotIn(DESTINO, fallo.detalle)

    def test_el_backoff_crece_y_tiene_tope(self):
        entrega = self.entrega()
        with override_settings(INTEGRACIONES_ENTREGA_BACKOFF_INICIAL_SEGUNDOS=30,
                               INTEGRACIONES_ENTREGA_BACKOFF_MAXIMO_SEGUNDOS=100), \
                patch("apps.casos.entregas.urlopen", side_effect=_http(500)):
            esperas = []
            for _ in range(4):
                antes = timezone.now()
                entregas.procesar_siguiente()
                entrega.refresh_from_db()
                esperas.append(round((entrega.disponible_en - antes).total_seconds()))
                self.adelantar(entrega)
        self.assertEqual([e // 10 for e in esperas], [3, 6, 10, 10])
        self.assertEqual(entrega.estado, "enviado")

    def test_una_entrega_no_lista_no_se_envia_antes_de_su_backoff(self):
        self.entrega(disponible_en=timezone.now() + timedelta(minutes=5))
        with patch("apps.casos.entregas.urlopen") as red:
            self.assertFalse(entregas.procesar_siguiente())
        self.assertEqual(red.call_count, 0)

    def test_un_rechazo_permanente_no_se_reintenta(self):
        entrega = self.entrega()
        with patch("apps.casos.entregas.urlopen", side_effect=_http(422)) as red:
            entregas.procesar_siguiente()
            self.adelantar(entrega)
            self.assertFalse(entregas.procesar_siguiente())
        self.assertEqual(red.call_count, 1)
        entrega.refresh_from_db()
        self.assertEqual((entrega.estado, entrega.codigo_http, entrega.resultado), ("fallido", 422, "rechazada"))

    def test_429_y_5xx_son_transitorios(self):
        for codigo in (429, 502):
            with self.subTest(codigo=codigo):
                entrega = self.entrega()
                with patch("apps.casos.entregas.urlopen", side_effect=_http(codigo)):
                    entregas.procesar_siguiente()
                entrega.refresh_from_db()
                self.assertEqual(entrega.estado, "enviado")
                self.assertEqual(entrega.codigo_http, codigo)
                entrega.delete()

    def test_una_redireccion_no_se_sigue_y_queda_fallida(self):
        entrega = self.entrega()
        with patch("apps.casos.entregas.urlopen", side_effect=_http(302)):
            entregas.procesar_siguiente()
        entrega.refresh_from_db()
        self.assertEqual((entrega.estado, entrega.codigo_http), ("fallido", 302))

    def test_un_destino_no_habilitado_falla_sin_salir_a_la_red(self):
        entrega = self.entrega(url="https://otro.example.test/x")
        with patch("apps.casos.entregas.urlopen") as red:
            entregas.procesar_siguiente()
        self.assertEqual(red.call_count, 0)
        entrega.refresh_from_db()
        self.assertEqual((entrega.estado, entrega.resultado), ("fallido", "destino_no_habilitado"))

    def test_una_entrega_vencida_se_cierra_sin_enviar(self):
        entrega = self.entrega(vence=timezone.now() - timedelta(seconds=1))
        with patch("apps.casos.entregas.urlopen") as red:
            self.assertFalse(entregas.procesar_siguiente())
        self.assertEqual(red.call_count, 0)
        entrega.refresh_from_db()
        self.assertEqual(entrega.estado, "fallido")

    def test_una_reserva_vigente_no_se_toma_y_una_vencida_si(self):
        ahora = timezone.now()
        entrega = self.entrega(reserva="11111111-1111-1111-1111-111111111111",
                               reservado_hasta=ahora + timedelta(minutes=2), estado="enviado", intentos=1)
        with patch("apps.casos.entregas.urlopen", return_value=_Respuesta(200)) as red:
            self.assertFalse(entregas.procesar_siguiente())
            EntregaIntegracion.objects.filter(pk=entrega.pk).update(reservado_hasta=ahora - timedelta(seconds=1))
            self.assertTrue(entregas.procesar_siguiente())
        self.assertEqual(red.call_count, 1)
        entrega.refresh_from_db()
        self.assertEqual((entrega.estado, entrega.intentos), ("confirmado", 2))

    def test_la_respuesta_del_destino_no_se_guarda_ni_se_registra(self):
        entrega = self.entrega()
        with patch("apps.casos.entregas.urlopen", return_value=_Respuesta(200)):
            entregas.procesar_siguiente()
        textos = [entrega.resultado, *EventoCaso.objects.filter(caso=entrega.caso).values_list("detalle", flat=True)]
        self.assertFalse(any("RESPUESTA_PRIVADA" in t for t in textos))


# El receptor sintético es loopback con puerto efímero: se habilita sólo acá
# (la política de egreso de AUD-005 los bloquea por defecto).
@override_settings(INTEGRACIONES_PERMITIDAS=["127.0.0.1"], INTEGRACIONES_TIMEOUT=3,
                   EGRESO_REDES_PERMITIDAS=["127.0.0.0/8"], EGRESO_PUERTOS_PERMITIDOS=None)
class ReceptorRealTests(Base):
    """Un receptor HTTP local de verdad: llega el cuerpo y el Idempotency-Key."""

    def test_el_receptor_recibe_el_post_con_la_clave_y_se_confirma(self):
        recibidos = []

        class Receptor(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                largo = int(self.headers.get("Content-Length", 0))
                recibidos.append((self.headers.get("Idempotency-Key"), json.loads(self.rfile.read(largo))))
                self.send_response(201)
                self.end_headers()

        servidor = ThreadingHTTPServer(("127.0.0.1", 0), Receptor)
        hilo = Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        hilo.start()
        self.addCleanup(hilo.join, 3)
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        ambiente = patch.dict(os.environ, {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"})
        ambiente.start()
        self.addCleanup(ambiente.stop)

        entrega = self.entrega(url=f"http://127.0.0.1:{servidor.server_port}/turnos")
        self.assertTrue(entregas.procesar_siguiente())
        self.assertEqual(recibidos, [(str(entrega.clave_idempotencia), {"turno": 1})])
        entrega.refresh_from_db()
        self.assertEqual((entrega.estado, entrega.codigo_http), ("confirmado", 201))


@override_settings(INTEGRACIONES_PERMITIDAS=["receptor.example.test"])
class ConciliacionTests(Base):
    def comando(self, *args):
        salida = StringIO()
        call_command("procesar_integraciones", *args, stdout=salida)
        return salida.getvalue()

    def test_estado_cuenta_por_estado_sin_payloads(self):
        self.entrega()
        self.entrega(estado="fallido")
        datos = json.loads(self.comando("--estado"))
        self.assertEqual(datos, {"pendiente": 1, "enviado": 0, "confirmado": 0, "fallido": 1})

    def test_reintentar_devuelve_a_pendiente_con_la_misma_clave_y_se_reenvia(self):
        entrega = self.entrega(estado="fallido", intentos=8, resultado="agotada", terminado_en=timezone.now())
        clave = entrega.clave_idempotencia
        self.comando("--reintentar", str(entrega.pk))
        entrega.refresh_from_db()
        self.assertEqual((entrega.estado, entrega.intentos, entrega.clave_idempotencia), ("pendiente", 0, clave))
        with patch("apps.casos.entregas.urlopen", return_value=_Respuesta(200)) as red:
            self.comando("--una-pasada")
        self.assertEqual(red.call_args.args[0].get_header("Idempotency-key"), str(clave))
        entrega.refresh_from_db()
        self.assertEqual(entrega.estado, "confirmado")

    def test_reintentar_es_idempotente_no_reenvia_lo_confirmado_ni_lo_inexistente(self):
        confirmada = self.entrega(estado="confirmado")
        with self.assertRaises(CommandError):
            self.comando("--reintentar", str(confirmada.pk))
        with self.assertRaises(CommandError):
            self.comando("--reintentar", "999999")
        confirmada.refresh_from_db()
        self.assertEqual(confirmada.estado, "confirmado")

    def test_una_pasada_respeta_el_tope_de_trabajos(self):
        for _ in range(3):
            self.entrega()
        with patch("apps.casos.entregas.urlopen", return_value=_Respuesta(200)) as red:
            self.comando("--una-pasada", "--max-trabajos", "2")
        self.assertEqual(red.call_count, 2)
        self.assertEqual(EntregaIntegracion.objects.filter(estado="pendiente").count(), 1)


@override_settings(INTEGRACIONES_PERMITIDAS=["receptor.example.test"])
class PublicacionTests(Base):
    def errores(self, **config):
        self.circuito(**config)
        return [p["titulo"] for p in motor.validar_version(self.ver) if p["sev"] == "error"]

    def test_publicar_rechaza_guardar_en_en_un_post(self):
        self.assertIn("Envío con respuesta o detención", self.errores(guardar_en=7, ruta="a"))

    def test_publicar_rechaza_obligatorio_en_un_post(self):
        self.assertIn("Envío con respuesta o detención", self.errores(obligatorio=True))

    def test_un_post_simple_se_puede_publicar(self):
        self.assertEqual(self.errores(), [])

    def test_un_get_con_obligatorio_sigue_permitido(self):
        self.assertEqual(self.errores(metodo="GET", obligatorio=True), [])

    def test_el_modo_fhir_obligatorio_sigue_permitido(self):
        self.assertEqual(self.errores(fhir="Patient", obligatorio=True), [])
