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
        return self.post("elegir-presupuesto", {"presupuesto_id": presupuesto, **motivos}, caso=caso)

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
        self.assertEqual(self.seleccionar(segundo["id"]).status_code, 400)
        seleccion = self.seleccionar(segundo["id"], motivo_otro_precio="Entrega más rápida")
        self.assertEqual(seleccion.status_code, 200, seleccion.data)
        self.assertTrue(seleccion.data["requiere_por_precio"])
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
        self.assertEqual(self.seleccionar(primero["id"]).data["estado"], "habilitada")

    def test_umbral_numeracion_pdf_anulacion_y_busqueda(self):
        m.ParametrosCompras.objects.create(financiador=self.financiador, minimo_presupuestos=1,
                                          umbral_gerencia=Decimal("1000000"))
        bajo = self.cotizar(self.proveedores[0], 800000).data
        alto = self.cotizar(self.proveedores[1], 1200000, caso=self.casos[1]).data
        seleccion_baja = self.seleccionar(bajo["id"]).data
        self.assertEqual(seleccion_baja["estado"], "habilitada")
        seleccion_alta = self.seleccionar(alto["id"], caso=self.casos[1]).data
        self.assertTrue(seleccion_alta["requiere_por_monto"])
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
        valores = {"minimo_presupuestos": 2, "umbral_gerencia": None, "motivos_excepcion": ["Precio acordado"]}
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
