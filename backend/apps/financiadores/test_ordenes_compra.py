from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connections
from django.test import TransactionTestCase, override_settings, skipUnlessDBFeature
from rest_framework.test import APITestCase

from apps.accounts.models import Usuario
from . import autorizaciones as a, models as m, ordenes_compra as servicio
from .compras_api import casos_financiador
from .test_autorizaciones import AutorizacionSetup
from .test_prescripciones_autorizacion import ALMACENAMIENTOS_CLINICOS, PDF
from .test_proveedores import cuit


class OrdenesCompraSetup(AutorizacionSetup):
    datos_pedido_extra = {}

    def setUp(self):
        super().setUp()
        self.membresia.rol = "admin"
        self.membresia.auditoria_medica = True
        self.membresia.perfil_compras = "jefe"
        self.membresia.save(update_fields=["rol", "auditoria_medica", "perfil_compras"])
        self.jefe = self.operador
        self.cargador = Usuario.objects.create_user("cargador@example.test", "clave")
        self.gerente = Usuario.objects.create_user("gerencia@example.test", "clave")
        self.designar(self.cargador, "operador")
        self.designar(self.gerente, "gerencia")
        self.base = f"/api/financiadores/{self.financiador.pk}/compras/"
        self.proveedores = [self.proveedor(n) for n in (2, 3, 4)]
        solicitud = self.solicitud()
        aprobada = a.resolver(solicitud=solicitud, usuario=self.jefe, **self.aprobacion(compra={
            "tipo_producto": "medicamento", "droga": "Droga de prueba", "nombre_comercial": "Medicamento de prueba",
            "matricula_numero": "123", "matricula_tipo": "nacional", "cuir": "FICTICIO", "tiene_recupero": False,
            "periodos": [{"fecha_retiro": (self.hoy + timedelta(days=i)).isoformat(), "cantidad": 1} for i in range(3)],
            **self.datos_pedido_extra,
        }))
        self.casos = list(aprobada.pedido_compra.casos_compra.order_by("periodo"))
        self.caso_compra = self.casos[0]

    def designar(self, usuario, perfil):
        m.MembresiaFinanciador.objects.update_or_create(financiador=self.financiador, usuario=usuario,
                                                       defaults={"rol": "operador", "perfil_compras": perfil})

    def proveedor(self, n, **extra):
        codigo = next(cuit(numero) for numero in range(n * 10, n * 10 + 10) if cuit(numero))
        datos = dict(financiador=self.financiador, razon_social=f"Farmacia {n}", cuit=codigo,
                     condicion_iva="Monotributo", rubros=["medicamentos"], correo_ordenes=f"ordenes{n}@example.test",
                     modalidad="anticipado")
        return m.Proveedor.objects.create(**{**datos, **extra})

    def post(self, endpoint, datos, usuario=None, caso=None, formato="json"):
        self.client.force_authenticate(usuario or self.jefe)
        return self.client.post(f"{self.base}{(caso or self.caso_compra).pk}/{endpoint}/", datos, format=formato)

    def cotizar(self, proveedor, total, caso=None, usuario=None):
        return self.post("presupuestos", {
            "proveedor_id": proveedor.pk, "total": total, "plazo_entrega": 2, "modalidad": "anticipado",
            "documento": SimpleUploadedFile("presupuesto.pdf", PDF, content_type="application/pdf"),
        }, caso=caso, usuario=usuario or self.cargador, formato="multipart")

    def seleccionar(self, presupuesto, caso=None, **motivos):
        return self.post("elegir-presupuesto", {"presupuesto_id": presupuesto, "motivo_eleccion": "precio", **motivos}, caso=caso)

    def seleccionar_directo(self, proveedor, caso=None, **datos):
        return self.post("elegir-presupuesto", {
            "proveedor_id": proveedor.pk, "total": "500.00", "plazo_entrega": 1, "modalidad": "anticipado",
            "motivo_eleccion": "rapidez", **datos,
        }, caso=caso)

    def emitir(self, seleccion, caso=None, **datos):
        return self.post("emitir-orden", {
            "seleccion_id": seleccion, "modalidad": "anticipado", "entrega": "Lugar de entrega ficticio", **datos,
        }, caso=caso)

@override_settings(STORAGES=ALMACENAMIENTOS_CLINICOS)
class OrdenesCompraTests(OrdenesCompraSetup, APITestCase):
    def test_minimo_por_proveedor_activo_y_alerta(self):
        inactivo = self.proveedor(5, activo=False)
        ajeno = self.proveedor(6, rubros=["protesis"])
        self.assertEqual(self.cotizar(inactivo, 1).status_code, 400)
        self.assertEqual(self.cotizar(ajeno, 1).status_code, 400)
        self.assertEqual(self.cotizar(self.proveedores[0], 100, usuario=self.gerente).status_code, 403)
        menor = self.cotizar(self.proveedores[0], 100)
        self.assertEqual(menor.status_code, 201, menor.data)
        self.cotizar(self.proveedores[1], 130)
        self.cotizar(self.proveedores[1], 140)
        self.assertEqual(self.seleccionar(menor.data["id"]).status_code, 400)
        elegido = self.seleccionar(menor.data["id"], motivo_excepcion="Proveedor único")
        self.assertEqual(elegido.status_code, 200, elegido.data)
        self.assertEqual(elegido.data["estado"], "habilitada")
        aux = self.casos[1]
        aux.pedido.amparo_limite = self.hoy
        aux.pedido.save(update_fields=["amparo_limite"])
        uno = self.cotizar(self.proveedores[0], 100, caso=aux)
        self.assertEqual(self.seleccionar(uno.data["id"], caso=aux).data["estado"], "habilitada")

    def test_otro_precio_lleva_a_gerencia_y_separa_quien_preparo(self):
        [primero, segundo, _] = [self.cotizar(p, 100 * (i + 1)).data for i, p in enumerate(self.proveedores)]
        self.caso_compra.requiere_gerencia = True
        self.caso_compra.save(update_fields=["requiere_gerencia"])
        seleccion = self.seleccionar(segundo["id"], motivo_eleccion="rapidez")
        self.assertEqual(seleccion.status_code, 200, seleccion.data)
        self.assertTrue(seleccion.data["requiere_por_precio"])
        self.assertTrue(seleccion.data["requiere_por_auditoria"])
        self.assertEqual(seleccion.data["motivo_eleccion"], "rapidez")
        self.caso_compra.refresh_from_db()
        self.assertEqual(self.caso_compra.estado, "en_aprobacion")
        preparador = Usuario.objects.create_user("preparador@example.test", "clave")
        self.designar(preparador, "operador")
        preparada = self.post("preparar-orden", {
            "seleccion_id": seleccion.data["id"], "modalidad": "anticipado", "entrega": "Lugar de prueba",
        }, preparador)
        self.assertEqual(preparada.status_code, 200, preparada.data)
        self.assertEqual(preparada.data["preparacion"]["entrega"], "Lugar de prueba")
        self.designar(preparador, "gerencia")
        decision = {"seleccion_id": seleccion.data["id"], "aprobar": False, "motivo": "Revisar precio"}
        self.designar(self.cargador, "gerencia")
        consulta = f"{self.base}{self.caso_compra.pk}/cotizacion/"
        self.client.force_authenticate(self.cargador)
        self.assertFalse(self.client.get(consulta).data["puede_decidir"])
        self.assertEqual(self.post("decision-gerencia", decision, self.cargador).status_code, 403)
        self.assertEqual(self.post("decision-gerencia", decision, preparador).status_code, 403)
        self.assertEqual(self.post("decision-gerencia", decision, self.gerente).data["estado"], "rechazada")
        self.caso_compra.requiere_gerencia = False
        self.caso_compra.save(update_fields=["requiere_gerencia"])
        self.assertEqual(self.seleccionar(primero["id"]).data["estado"], "habilitada")

    def test_marca_de_auditoria_numeracion_pdf_anulacion_y_busqueda(self):
        m.ParametrosCompras.objects.create(financiador=self.financiador, minimo_presupuestos=1)
        self.casos[1].requiere_gerencia = True
        self.casos[1].save(update_fields=["requiere_gerencia"])
        bajo = self.cotizar(self.proveedores[0], 800000).data
        alto = self.cotizar(self.proveedores[1], 1200000, caso=self.casos[1]).data
        seleccion_baja = self.seleccionar(bajo["id"]).data
        self.assertEqual(seleccion_baja["estado"], "habilitada")
        seleccion_alta = self.seleccionar(alto["id"], caso=self.casos[1]).data
        self.assertTrue(seleccion_alta["requiere_por_auditoria"])
        self.assertFalse(seleccion_alta["requiere_por_monto"])
        self.assertEqual(self.emitir(seleccion_alta["id"], caso=self.casos[1]).status_code, 400)
        decision = {"seleccion_id": seleccion_alta["id"], "aprobar": True, "motivo": "Presupuesto verificado"}
        self.assertEqual(self.post("decision-gerencia", decision, self.gerente, caso=self.casos[1]).status_code, 200)
        una = self.emitir(seleccion_baja["id"])
        self.assertEqual(una.status_code, 200, una.data)
        self.assertEqual(self.emitir(seleccion_baja["id"]).data["id"], una.data["id"])
        self.assertEqual(self.emitir(seleccion_baja["id"], entrega="Otro destino").status_code, 400)
        dos = self.emitir(seleccion_alta["id"], caso=self.casos[1])
        self.assertEqual(dos.status_code, 200, dos.data)
        self.assertEqual([una.data["numero"][-4:], dos.data["numero"][-4:]], ["0001", "0002"])
        orden = una.data
        ruta = f"{self.base}{self.caso_compra.pk}/ordenes/{orden['id']}/"
        pdf = self.client.get(ruta + "pdf/")
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertIn(orden["numero"].encode(), pdf.content)
        self.assertEqual(self.client.get(self.base, {"search": orden["numero"]}).data["count"], 1)
        self.assertEqual(self.client.get(ruta + "aviso-anulacion/").status_code, 404)
        anulada = self.post("anular-orden", {"orden_id": orden["id"], "motivo": "El proveedor no tiene stock"})
        self.assertEqual(anulada.status_code, 200, anulada.data)
        aviso = self.client.get(ruta + "aviso-anulacion/")
        self.assertIn(b"El proveedor no tiene stock", aviso.content)
        self.caso_compra.refresh_from_db()
        self.assertEqual(self.caso_compra.estado, "por_cotizar")
        self.assertEqual(self.caso_compra.presupuestos.count(), 1)



    def test_parametros_y_designacion_limitados_al_administrador(self):
        url = f"{self.base}parametros/"
        valores = {"minimo_presupuestos": 2, "motivos_excepcion": ["Precio acordado"]}
        self.client.force_authenticate(self.cargador)
        self.assertEqual(self.client.put(url, valores, format="json").status_code, 403)
        self.client.force_authenticate(self.jefe)
        self.assertEqual(self.client.put(url, valores, format="json").status_code, 200)
        self.assertEqual(self.client.get(url).data, {**valores, "vigencia_entrega_dias": 30, "aviso_entrega_email": True})
        usuarios = f"/api/financiadores/{self.financiador.pk}/usuarios/"
        respuesta = self.client.post(usuarios, {
            "email": self.cargador.email, "nombre": "Compras de prueba", "rol": "operador", "perfil_compras": "jefe",
        }, format="json")
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data["perfil_compras"], "jefe")

    def test_cualquier_monto_sin_marca_no_pide_gerencia_y_con_marca_si(self):
        m.ParametrosCompras.objects.create(financiador=self.financiador, minimo_presupuestos=1)
        caro = self.cotizar(self.proveedores[0], 90000000).data
        barato = self.cotizar(self.proveedores[1], 100).data
        sin_marca = self.seleccionar(caro["id"])
        self.assertEqual(sin_marca.data["estado"], "habilitada", sin_marca.data)
        self.assertTrue(sin_marca.data["requiere_por_precio"])
        self.assertFalse(sin_marca.data["requiere_por_auditoria"])
        self.post("retirar-seleccion", {"seleccion_id": sin_marca.data["id"], "motivo": "Prueba"})
        self.caso_compra.requiere_gerencia = True
        self.caso_compra.save(update_fields=["requiere_gerencia"])
        con_marca = self.seleccionar(barato["id"])
        self.assertEqual(con_marca.data["estado"], "pendiente", con_marca.data)
        self.caso_compra.refresh_from_db()
        self.assertEqual(self.caso_compra.estado, "en_aprobacion")

    def test_motivo_de_eleccion_obligatorio(self):
        m.ParametrosCompras.objects.create(financiador=self.financiador, minimo_presupuestos=1)
        uno = self.cotizar(self.proveedores[0], 100).data
        self.client.force_authenticate(self.jefe)
        url = f"{self.base}{self.caso_compra.pk}/elegir-presupuesto/"
        self.assertEqual(self.client.post(url, {"presupuesto_id": uno["id"]}, format="json").status_code, 400)
        sin_detalle = self.seleccionar(uno["id"], motivo_eleccion="otro")
        self.assertEqual(sin_detalle.status_code, 400)
        self.assertIn("Detallá el motivo de elección.", str(sin_detalle.data))
        self.assertEqual(self.seleccionar(uno["id"], motivo_eleccion="inventado").status_code, 400)
        ok = self.seleccionar(uno["id"], motivo_eleccion="otro", motivo_eleccion_detalle="Contrato marco vigente")
        self.assertEqual(ok.status_code, 200, ok.data)
        self.assertEqual(ok.data["motivo_eleccion_detalle"], "Contrato marco vigente")
        evento = self.caso_compra.historial.filter(accion="presupuesto_elegido").get()
        self.assertEqual(evento.motivo, "Otro: Contrato marco vigente")

    def test_minimo_cero_permite_elegir_proveedor_sin_presupuestos(self):
        m.ParametrosCompras.objects.create(financiador=self.financiador, minimo_presupuestos=0)
        directo = self.seleccionar_directo(self.proveedores[0])
        self.assertEqual(directo.status_code, 200, directo.data)
        self.assertEqual(directo.data["estado"], "habilitada")
        self.assertTrue(directo.data["presupuesto"]["directo"])
        presupuesto = m.PresupuestoCompra.objects.get(pk=directo.data["presupuesto"]["id"])
        self.assertEqual((presupuesto.documento_ruta, presupuesto.cargado_por), ("", self.jefe))
        self.assertEqual(self.client.get(f"{self.base}{self.caso_compra.pk}/presupuestos/{presupuesto.pk}/pdf/").status_code, 404)
        self.assertEqual(self.emitir(directo.data["id"]).status_code, 200)

    def test_tras_rechazo_de_gerencia_se_puede_elegir_otro_proveedor_directo(self):
        m.ParametrosCompras.objects.create(financiador=self.financiador, minimo_presupuestos=0)
        self.caso_compra.requiere_gerencia = True
        self.caso_compra.save(update_fields=["requiere_gerencia"])
        primero = self.seleccionar_directo(self.proveedores[0])
        self.assertEqual(primero.status_code, 200, primero.data)
        rechazo = self.post("decision-gerencia", {"seleccion_id": primero.data["id"], "aprobar": False, "motivo": "Otro proveedor"}, self.gerente)
        self.assertEqual(rechazo.data["estado"], "rechazada")
        consulta = self.client.get(f"{self.base}{self.caso_compra.pk}/cotizacion/")
        self.assertTrue(consulta.data["sin_presupuestos"])
        segundo = self.seleccionar_directo(self.proveedores[1])
        self.assertEqual(segundo.status_code, 200, segundo.data)
        self.assertEqual(segundo.data["presupuesto"]["proveedor"], self.proveedores[1].pk)

    def test_presupuesto_real_cargado_bloquea_la_eleccion_directa_aun_con_un_directo_previo(self):
        m.ParametrosCompras.objects.create(financiador=self.financiador, minimo_presupuestos=0)
        self.caso_compra.requiere_gerencia = True
        self.caso_compra.save(update_fields=["requiere_gerencia"])
        primero = self.seleccionar_directo(self.proveedores[0])
        self.post("decision-gerencia", {"seleccion_id": primero.data["id"], "aprobar": False, "motivo": "x"}, self.gerente)
        self.assertEqual(self.cotizar(self.proveedores[1], 100).status_code, 201)
        self.assertFalse(self.client.get(f"{self.base}{self.caso_compra.pk}/cotizacion/").data["sin_presupuestos"])
        self.assertEqual(self.seleccionar_directo(self.proveedores[2]).status_code, 400)

    def test_eleccion_directa_validaciones(self):
        m.ParametrosCompras.objects.create(financiador=self.financiador, minimo_presupuestos=0)
        otro = self.proveedores[1]
        self.assertEqual(self.seleccionar_directo(self.proveedor(7, rubros=["protesis"])).status_code, 400)
        self.assertEqual(self.seleccionar_directo(otro, modalidad="cuenta_corriente").status_code, 400)
        self.assertEqual(self.post("elegir-presupuesto", {"proveedor_id": otro.pk, "motivo_eleccion": "precio"}).status_code, 400)
        ambos = self.seleccionar_directo(otro, presupuesto_id=1)
        self.assertEqual(ambos.status_code, 400)
        self.assertEqual(self.seleccionar_directo(otro).status_code, 200)
        self.assertEqual(m.PresupuestoCompra.objects.filter(caso=self.caso_compra).count(), 1)
        self.cotizar(self.proveedores[0], 100, caso=self.casos[1])
        self.assertEqual(self.seleccionar_directo(otro, caso=self.casos[1]).status_code, 400)

    def test_minimo_tres_con_dos_presupuestos_pide_motivo_de_excepcion(self):
        m.ParametrosCompras.objects.create(financiador=self.financiador, minimo_presupuestos=3)
        uno = self.cotizar(self.proveedores[0], 100).data
        self.cotizar(self.proveedores[1], 120)
        self.assertEqual(self.seleccionar(uno["id"]).status_code, 400)
        self.assertEqual(self.seleccionar(uno["id"], motivo_excepcion="Proveedor único").status_code, 200)

    def test_parametros_minimo_entre_cero_y_cinco(self):
        url = f"{self.base}parametros/"
        self.client.force_authenticate(self.jefe)
        valores = {"minimo_presupuestos": 0, "motivos_excepcion": ["Proveedor único"]}
        self.assertEqual(self.client.put(url, valores, format="json").status_code, 200)
        self.assertEqual(self.client.put(url, {**valores, "minimo_presupuestos": 5}, format="json").status_code, 200)
        self.assertEqual(self.client.put(url, {**valores, "minimo_presupuestos": 6}, format="json").status_code, 400)
        self.assertNotIn("umbral_gerencia", self.client.get(url).data)

    def test_marca_gerencia_por_caso(self):
        ruta = f"{self.base}{self.caso_compra.pk}/"
        self.client.force_authenticate(self.jefe)
        self.assertTrue(self.client.get(ruta).data["puede_marcar_gerencia"])
        self.assertFalse(self.client.get(ruta).data["requiere_gerencia"])
        marcado = self.post("marca-gerencia", {"requiere_gerencia": True, "motivo": "Monto sensible"})
        self.assertEqual(marcado.status_code, 200, marcado.data)
        self.assertTrue(marcado.data["requiere_gerencia"])
        self.assertEqual(self.caso_compra.historial.filter(accion="gerencia_marcada").count(), 1)
        self.post("marca-gerencia", {"requiere_gerencia": True})
        self.assertEqual(self.caso_compra.historial.filter(accion="gerencia_marcada").count(), 1)
        self.assertEqual(self.post("marca-gerencia", {"requiere_gerencia": True}, self.cargador).status_code, 403)
        self.assertEqual(self.post("marca-gerencia", {"requiere_gerencia": True}, self.gerente).status_code, 403)
        self.caso_compra.refresh_from_db()
        self.assertTrue(self.caso_compra.requiere_gerencia)
        desmarcado = self.post("marca-gerencia", {"requiere_gerencia": False})
        self.assertFalse(desmarcado.data["requiere_gerencia"])
        self.assertTrue(self.caso_compra.historial.filter(accion="gerencia_desmarcada").exists())
        # Con selección abierta ya no se puede cambiar.
        m.ParametrosCompras.objects.create(financiador=self.financiador, minimo_presupuestos=1)
        uno = self.cotizar(self.proveedores[0], 100).data
        self.seleccionar(uno["id"])
        self.assertEqual(self.post("marca-gerencia", {"requiere_gerencia": True}).status_code, 400)
        self.assertFalse(self.client.get(ruta).data["puede_marcar_gerencia"])


@skipUnlessDBFeature("has_select_for_update")
class NumeracionConcurrenteTests(OrdenesCompraSetup, TransactionTestCase):
    def test_dos_casos_mismo_financiador_reciben_numeros_consecutivos(self):
        selecciones = []
        for caso in self.casos[:2]:
            presupuesto = m.PresupuestoCompra.objects.create(
                caso=caso, proveedor=self.proveedores[0], total=100, plazo_entrega=1,
                modalidad="anticipado", cargado_por=self.cargador, documento_ruta="ficticio.pdf",
            )
            seleccion = m.SeleccionCompra.objects.create(
                caso=caso, presupuesto=presupuesto, estado="habilitada", requiere_por_precio=False,
                requiere_por_monto=False, elegida_por=self.jefe,
            )
            selecciones.append((caso.pk, seleccion.pk))
        espera = Barrier(2)

        def emitir(ids):
            close_old_connections()
            caso_id, seleccion_id = ids
            try:
                espera.wait(timeout=10)
                return servicio.bloquear_operacion(
                    self.financiador, casos_financiador(self.financiador), caso_id,
                    lambda caso: servicio.emitir_orden(
                        self.financiador, caso, self.jefe, seleccion_id,
                        modalidad="anticipado", entrega="Lugar de entrega ficticio",
                    ).numero,
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as hilos:
            numeros = sorted(hilos.map(emitir, selecciones))
        self.assertEqual([n[-4:] for n in numeros], ["0001", "0002"])
