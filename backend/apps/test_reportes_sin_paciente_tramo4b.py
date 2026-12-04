"""AUD-039 P1 (tramo 4b): traslados, camas y estadías sin datos del paciente
para quien sólo tiene el rol `reportes`.

Decisión del dueño: "Ocultar datos del paciente a reportes, como en turnos"
(#294). Las filas se siguen viendo —el reporte cuenta traslados y ocupación—,
pero sin identificar a la persona: `identifica_paciente: false`, los campos de
identidad en blanco, y buscar por paciente no devuelve nada. Se mira
institución por institución: quien tiene otro rol en la institución (o en el
otro lado de un traslado) ve completo, igual que en turnos.
"""
from django.utils import timezone

from apps.instituciones.models import Cama, EstadiaCama
from apps.red.models import Traslado
from apps.test_matriz_cobertura_aud039_auditoria172 import _Mundos, _ids, _texto


def _filas(respuesta):
    datos = respuesta.json()
    return datos["results"] if isinstance(datos, dict) and "results" in datos else datos


class TrasladosSinPacienteTests(_Mundos):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.t_ab = Traslado.objects.create(
            origen=cls.inst_a, destino=cls.inst_b, caso_origen=cls.a.caso,
            ciudadano=cls.a.ciudadano, detalle="Resumen clínico de Paciente A",
            respuesta="Lo recibimos, avisen a la familia de Paciente A",
        )

    def test_reportes_lista_el_traslado_sin_identificar_al_paciente(self):
        respuesta = self.cliente(self.reportes_a).get("/api/traslados/")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.assertEqual(_ids(respuesta), {self.t_ab.pk})
        fila = _filas(respuesta)[0]
        self.assertIs(fila["identifica_paciente"], False)
        for campo in ("ciudadano", "ciudadano_destino", "paciente", "documento", "caso_origen", "caso_destino"):
            self.assertIsNone(fila[campo], campo)
        self.assertEqual(fila["detalle"], "")
        self.assertEqual(fila["respuesta"], "")
        # Lo que no identifica sigue: el reporte cuenta traslados por estado y lado.
        self.assertEqual(fila["origen"], self.inst_a.pk)
        self.assertEqual(fila["estado"], self.t_ab.estado)
        texto = _texto(respuesta)
        self.assertNotIn("Paciente A", texto)
        self.assertNotIn(self.a.ciudadano.documento, texto)

    def test_el_detalle_para_reportes_tampoco_identifica(self):
        respuesta = self.cliente(self.reportes_a).get(f"/api/traslados/{self.t_ab.pk}/")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.assertIs(respuesta.json()["identifica_paciente"], False)
        self.assertNotIn("Paciente A", _texto(respuesta))

    def test_buscar_por_paciente_no_devuelve_nada_a_reportes(self):
        api = self.cliente(self.reportes_a)
        for consulta in ("Paciente", self.a.ciudadano.documento):
            with self.subTest(consulta=consulta):
                respuesta = api.get("/api/traslados/", {"search": consulta})
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                self.assertEqual(_ids(respuesta), set())

    def test_quien_opera_en_algun_lado_ve_completo(self):
        celdas = [
            ("admin_a (origen)", self.admin_a),
            ("admin_b (destino)", self.admin_b),
            # Reportes en A pero admin en B (destino): opera en un lado del traslado.
            ("admin B + reportes A", self.cruz_b_rep_a),
            ("admin A + configurador B", self.cruz_a_conf_b),
        ]
        for nombre, actor in celdas:
            with self.subTest(actor=nombre):
                respuesta = self.cliente(actor).get(f"/api/traslados/{self.t_ab.pk}/")
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                datos = respuesta.json()
                self.assertIs(datos["identifica_paciente"], True)
                self.assertEqual(datos["ciudadano"], self.a.ciudadano.pk)
                self.assertEqual(datos["detalle"], "Resumen clínico de Paciente A")
                busqueda = self.cliente(actor).get("/api/traslados/", {"search": self.a.ciudadano.documento})
                self.assertEqual(_ids(busqueda), {self.t_ab.pk})


class CamasYEstadiasSinPacienteTests(_Mundos):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        ahora = timezone.now()
        for m in (cls.a, cls.b):
            Cama.objects.filter(pk=m.cama.pk).update(estado=Cama.Estado.OCUPADA, caso=m.caso, desde=ahora)
        cls.est_a = EstadiaCama.objects.create(cama=cls.a.cama, caso=cls.a.caso, desde=ahora)
        cls.est_b = EstadiaCama.objects.create(cama=cls.b.cama, caso=cls.b.caso, desde=ahora)

    def test_reportes_ve_la_ocupacion_sin_paciente(self):
        respuesta = self.cliente(self.reportes_a).get("/api/camas/")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        fila = next(f for f in _filas(respuesta) if f["id"] == self.a.cama.pk)
        self.assertEqual(fila["estado"], Cama.Estado.OCUPADA)
        self.assertIs(fila["identifica_paciente"], False)
        for campo in ("paciente", "caso", "caso_id"):
            self.assertIsNone(fila[campo], campo)
        self.assertNotIn("Paciente A", _texto(respuesta))

    def test_el_csv_de_camas_para_reportes_no_trae_al_paciente(self):
        respuesta = self.cliente(self.reportes_a).get("/api/camas/", {"formato": "csv"})
        self.assertEqual(respuesta.status_code, 200)
        contenido = b"".join(respuesta.streaming_content).decode("utf-8")
        self.assertIn("Cama A", contenido)
        self.assertNotIn("Paciente A", contenido)

    def test_reportes_lista_estadias_sin_caso(self):
        respuesta = self.cliente(self.reportes_a).get("/api/estadias-cama/")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.assertEqual(_ids(respuesta), {self.est_a.pk})
        fila = _filas(respuesta)[0]
        self.assertIs(fila["identifica_paciente"], False)
        self.assertIsNone(fila["caso"])
        self.assertEqual(fila["cama"], self.a.cama.pk)

    def test_membresia_cruzada_oculta_solo_donde_es_reportes(self):
        respuesta = self.cliente(self.cruz_b_rep_a).get("/api/estadias-cama/")
        filas = {f["id"]: f for f in _filas(respuesta)}
        self.assertIsNone(filas[self.est_a.pk]["caso"])
        self.assertEqual(filas[self.est_b.pk]["caso"], self.b.caso.pk)
        camas = {f["id"]: f for f in _filas(self.cliente(self.cruz_b_rep_a).get("/api/camas/"))}
        self.assertIsNone(camas[self.a.cama.pk]["paciente"])
        self.assertEqual(camas[self.b.cama.pk]["caso"], self.b.caso.pk)

    def test_el_admin_sigue_viendo_completo(self):
        camas = {f["id"]: f for f in _filas(self.cliente(self.admin_a).get("/api/camas/"))}
        self.assertIs(camas[self.a.cama.pk]["identifica_paciente"], True)
        self.assertEqual(camas[self.a.cama.pk]["caso"], self.a.caso.pk)
        self.assertIn("Paciente", camas[self.a.cama.pk]["paciente"])
        estadias = _filas(self.cliente(self.admin_a).get("/api/estadias-cama/"))
        self.assertEqual(estadias[0]["caso"], self.a.caso.pk)


class FiltrosYTextoLibreSinPacienteTests(_Mundos):
    """Lo que el verificador encontró después del primer pase (tramo 4b)."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        ahora = timezone.now()
        Cama.objects.filter(pk=cls.a.cama.pk).update(
            estado=Cama.Estado.OCUPADA, caso=cls.a.caso, desde=ahora,
            motivo="Ingresa Paciente A por la guardia",
        )
        cls.est_a = EstadiaCama.objects.create(cama=cls.a.cama, caso=cls.a.caso, desde=ahora)

    def test_filtrar_estadias_por_caso_no_sirve_para_sondear(self):
        # Con el filtro, reportes podría preguntar «¿este caso estuvo en una
        # cama?» probando ids. Para reportes el parámetro no filtra nada.
        api = self.cliente(self.reportes_a)
        sin_filtro = _ids(api.get("/api/estadias-cama/"))
        for caso in (self.a.caso.pk, 999999):
            with self.subTest(caso=caso):
                respuesta = api.get("/api/estadias-cama/", {"caso": caso})
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                self.assertEqual(_ids(respuesta), sin_filtro)

    def test_el_motivo_de_la_cama_no_llega_a_reportes(self):
        respuesta = self.cliente(self.reportes_a).get(f"/api/camas/{self.a.cama.pk}/")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.assertEqual(respuesta.json()["motivo"], "")
        self.assertNotIn("Paciente A", _texto(respuesta))

    def test_el_admin_sigue_viendo_el_motivo(self):
        respuesta = self.cliente(self.admin_a).get(f"/api/camas/{self.a.cama.pk}/")
        self.assertEqual(respuesta.json()["motivo"], "Ingresa Paciente A por la guardia")


class TablerosSinPacienteTests(_Mundos):
    """El «top de demoras» y los casos del área nombran al paciente."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from apps.casos.models import Caso, ItemFila

        Caso.objects.filter(pk=cls.a.caso.pk).update(area_actual=cls.a.area)
        ItemFila.objects.create(caso=cls.a.caso, nodo=cls.a.nodo, ticket="A-T4B")

    def _tableros(self, actor):
        api = self.cliente(actor)
        return (
            api.get(f"/api/instituciones/{self.inst_a.pk}/tablero/"),
            api.get(f"/api/areas/{self.a.area.pk}/tablero/"),
        )

    def test_reportes_ve_las_demoras_sin_paciente(self):
        institucion, area = self._tableros(self.reportes_a)
        for nombre, respuesta in (("institución", institucion), ("área", area)):
            with self.subTest(tablero=nombre):
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                datos = respuesta.json()
                self.assertIs(datos["identifica_paciente"], False)
                self.assertTrue(datos["top_demoras"], "la demora se sigue contando")
                for fila in datos["top_demoras"]:
                    self.assertIsNone(fila["paciente"])
                    self.assertIsNone(fila["caso_id"])
                self.assertNotIn("Paciente A", _texto(respuesta))
        casos = area.json()["casos"]
        self.assertTrue(casos)
        for fila in casos:
            self.assertIsNone(fila["paciente"])
            self.assertIsNone(fila["id"])

    def test_el_admin_ve_el_paciente_en_los_tableros(self):
        institucion, area = self._tableros(self.admin_a)
        for nombre, respuesta in (("institución", institucion), ("área", area)):
            with self.subTest(tablero=nombre):
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                datos = respuesta.json()
                self.assertIs(datos["identifica_paciente"], True)
                self.assertEqual(datos["top_demoras"][0]["paciente"], "Paciente A")
                self.assertEqual(datos["top_demoras"][0]["caso_id"], self.a.caso.pk)
        self.assertEqual(area.json()["casos"][0]["id"], self.a.caso.pk)


class BarridaReportesSinPacienteTests(_Mundos):
    """Barrida: ninguna ruta GET de la API identifica a un paciente de A ante
    quien sólo tiene `reportes` en A (listado, detalle, CSV y acciones GET).

    Las rutas que reportes no puede leer (403/404/405) no cuentan: ahí no hay
    nada que filtrar. Cola, consumos de farmacia y estadías se cargan acá para
    que la barrida tenga filas que mirar.
    """

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from apps.casos.models import Caso, ItemFila
        from apps.farmacia.models import Movimiento

        ahora = timezone.now()
        Caso.objects.filter(pk=cls.a.caso.pk).update(area_actual=cls.a.area)
        ItemFila.objects.create(caso=cls.a.caso, nodo=cls.a.nodo, ticket="A-BAR")
        Movimiento.objects.create(
            tipo=Movimiento.Tipo.CONSUMO, insumo=cls.a.insumo, lote=cls.a.lote, origen=cls.a.deposito,
            cantidad=1, caso=cls.a.caso, motivo="Consumo de Paciente A",
        )
        Cama.objects.filter(pk=cls.a.cama.pk).update(estado=Cama.Estado.OCUPADA, caso=cls.a.caso, desde=ahora)
        EstadiaCama.objects.create(cama=cls.a.cama, caso=cls.a.caso, desde=ahora)
        Traslado.objects.create(origen=cls.inst_a, destino=cls.inst_b, caso_origen=cls.a.caso,
                                ciudadano=cls.a.ciudadano, detalle="Paciente A")

    def _identifica(self, texto):
        marcas = ("Paciente A", "Libre A", self.a.ciudadano.documento, self.a.ciudadano_libre.documento)
        return [m for m in marcas if m in texto]

    def _contenido(self, respuesta):
        if getattr(respuesta, "streaming", False):
            return b"".join(respuesta.streaming_content).decode("utf-8", "replace")
        return respuesta.content.decode("utf-8", "replace")

    def test_ninguna_ruta_get_identifica_al_paciente(self):
        from config.api import router

        api = self.cliente(self.reportes_a)
        fugas = []
        for prefijo, viewset, _ in router.registry:
            if "get" not in getattr(viewset, "http_method_names", ["get"]):
                continue
            base = f"/api/{prefijo}/"
            urls = [base, base + "?formato=csv"]
            for accion in viewset.get_extra_actions():
                if "get" in accion.mapping and not accion.detail:
                    urls.append(base + accion.url_path + "/")
            listado = api.get(base)
            if listado.status_code == 200 and listado.get("Content-Type", "").startswith("application/json"):
                datos = listado.json()
                filas = datos.get("results", []) if isinstance(datos, dict) else datos
                for fila in filas[:3]:
                    if isinstance(fila, dict) and "id" in fila:
                        urls.append(f"{base}{fila['id']}/")
                        for accion in viewset.get_extra_actions():
                            if "get" in accion.mapping and accion.detail:
                                urls.append(f"{base}{fila['id']}/{accion.url_path}/")
            for url in urls:
                respuesta = api.get(url)
                if respuesta.status_code == 400:
                    # Los tableros y reportes piden la institución: se reintenta con A.
                    url += ("&" if "?" in url else "?") + f"institucion={self.inst_a.pk}"
                    respuesta = api.get(url)
                if respuesta.status_code != 200:
                    continue
                marcas = self._identifica(self._contenido(respuesta))
                if marcas:
                    fugas.append(f"{url} -> {marcas}")
        self.assertEqual(fugas, [], "\n".join(fugas))

    def test_filtros_y_busquedas_no_sondean_la_cola_ni_los_consumos(self):
        api = self.cliente(self.reportes_a)
        for url, params in (
            ("/api/items-fila/", {"caso": self.a.caso.pk}),
            ("/api/movimientos-stock/", {"caso": self.a.caso.pk}),
            ("/api/movimientos-stock/", {"search": "Paciente"}),
        ):
            with self.subTest(url=url, params=params):
                respuesta = api.get(url, params)
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                self.assertEqual(_ids(respuesta), set())

    def test_trazar_lote_no_nombra_a_quien_le_toco(self):
        respuesta = self.cliente(self.reportes_a).get("/api/movimientos-stock/trazar-lote/", {"lote": self.a.lote.pk})
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        datos = respuesta.json()
        self.assertIs(datos["identifica_paciente"], False)
        self.assertEqual(len(datos["pacientes"]), 1, "el consumo se sigue contando")
        self.assertIsNone(datos["pacientes"][0]["paciente"])
        self.assertIsNone(datos["pacientes"][0]["caso"])

    def test_quien_opera_farmacia_y_cola_ve_completo(self):
        api = self.cliente(self.admin_a)
        cola = _filas(api.get("/api/items-fila/", {"caso": self.a.caso.pk}))
        self.assertEqual(cola[0]["persona"], "Paciente A")
        consumos = api.get("/api/movimientos-stock/", {"caso": self.a.caso.pk})
        fila = _filas(consumos)[0]
        self.assertEqual((fila["paciente"], fila["motivo"]), ("Paciente A", "Consumo de Paciente A"))
        traza = api.get("/api/movimientos-stock/trazar-lote/", {"lote": self.a.lote.pk}).json()
        self.assertEqual(traza["pacientes"][0]["paciente"], "Paciente A")
