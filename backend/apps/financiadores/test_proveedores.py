from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook
from rest_framework.test import APITestCase

from apps.accounts.models import Usuario
from .models import CambioProveedor, Financiador, MembresiaFinanciador, Proveedor
from .proveedores import CAMPOS, CAMPOS_PLANTILLA


def cuit(numero):
    base = f"30{numero:08d}"
    digito = (11 - sum(int(n) * p for n, p in zip(base, (5, 4, 3, 2, 7, 6, 5, 4, 3, 2))) % 11) % 11
    return f"{base}{digito}" if digito < 10 else None


class ProveedoresTests(APITestCase):
    def setUp(self):
        self.org = Financiador.objects.create(nombre="Financiador de prueba", tipo="mutual")
        self.otra = Financiador.objects.create(nombre="Otra organización", tipo="mutual")
        self.usuario = Usuario.objects.create_user("compras@example.test", "clave", nombre="Compras")
        self.tesorero = Usuario.objects.create_user("tesoreria@example.test", "clave", nombre="Tesorería")
        MembresiaFinanciador.objects.create(financiador=self.org, usuario=self.usuario, rol="admin")
        MembresiaFinanciador.objects.create(
            financiador=self.org, usuario=self.tesorero, rol="operador", tesoreria_proveedores=True,
        )
        MembresiaFinanciador.objects.create(financiador=self.otra, usuario=self.tesorero, rol="operador")
        self.client.force_authenticate(self.usuario)
        self.url = f"/api/financiadores/{self.org.pk}/proveedores/"
        self.payload = {
            "razon_social": "Farmacia de prueba", "cuit": cuit(2), "condicion_iva": "Responsable inscripto",
            "rubros": ["medicamentos"], "correo_ordenes": "ordenes@example.test", "modalidad": "anticipado",
        }

    def crear(self):
        respuesta = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        return respuesta.data["id"]

    def test_abm_cuit_punto_retiro_y_baja_logica(self):
        invalido = {**self.payload, "cuit": "30000000000"}
        self.assertEqual(self.client.post(self.url, invalido, format="json").status_code, 400)
        pk = self.crear()
        self.assertEqual(self.client.post(self.url, self.payload, format="json").status_code, 400)
        detalle = f"{self.url}{pk}/"
        cambio = self.client.patch(detalle, {
            "puntos_retiro": [{"nombre": "Sucursal Centro", "direccion": "Calle de prueba 100"}],
            "activo": False,
        }, format="json")
        self.assertEqual(cambio.status_code, 200, cambio.data)
        self.assertEqual(cambio.data["puntos_retiro"][0]["nombre"], "Sucursal Centro")
        self.assertEqual(self.client.get(self.url, {"activos": "true"}).data["count"], 0)
        self.assertEqual(self.client.get(detalle).status_code, 200)
        historial = self.client.get(f"{detalle}historial/").data["results"]
        self.assertTrue(any(f["anterior"].get("activo") is True and f["nuevo"]["activo"] is False for f in historial))

    def test_banco_aislado_por_permiso_financiador_y_en_historial(self):
        pk = self.crear()
        detalle = f"{self.url}{pk}/"
        banco = f"{detalle}datos-bancarios/"
        datos = {"banco": "Banco ficticio", "titular": "Farmacia de prueba", "cbu": "2850590940090418135201"}
        self.assertEqual(self.client.get(banco).status_code, 403)
        self.assertEqual(self.client.put(banco, datos, format="json").status_code, 403)
        self.client.force_authenticate(self.tesorero)
        respuesta = self.client.put(banco, datos, format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(self.client.get(banco).data["cbu"], datos["cbu"])
        externo = Proveedor.objects.create(financiador=self.otra, **self.payload)
        otra_url = f"/api/financiadores/{self.otra.pk}/proveedores/{externo.pk}/datos-bancarios/"
        self.assertEqual(self.client.get(otra_url).status_code, 403)
        self.client.force_authenticate(self.usuario)
        self.assertNotIn("datos_bancarios", self.client.get(detalle).data)
        self.assertEqual(self.client.get(f"{detalle}historial/").data["count"], 1)
        self.assertEqual(CambioProveedor.objects.filter(proveedor_id=pk, bancario=True).count(), 1)

    def test_excel_vista_previa_y_confirmacion_de_filas_validas(self):
        libro = Workbook()
        libro.active.title = "Proveedores"
        libro.active.append(CAMPOS)
        cuits = [v for n in range(20) if (v := cuit(n))][:9]
        for numero, codigo in enumerate([*cuits, cuits[0]]):
            libro.active.append([f"Farmacia {numero}", codigo, "Monotributo", "medicamentos", None,
                                 "compras@example.test", "anticipado", None])
        salida = BytesIO()
        libro.save(salida)
        contenido = salida.getvalue()
        url = f"{self.url}importacion/"

        def enviar(**extra):
            archivo = SimpleUploadedFile("proveedores.xlsx", contenido)
            return self.client.post(url, {"archivo": archivo, **extra}, format="multipart")

        vista = enviar()
        self.assertEqual(vista.status_code, 200, vista.data)
        self.assertEqual(Proveedor.objects.count(), 0)
        self.assertEqual(sum(not fila["error"] for fila in vista.data["filas"]), 9)
        resultado = enviar(confirmacion=vista.data["confirmacion"])
        self.assertEqual(resultado.status_code, 200, resultado.data)
        self.assertEqual(resultado.data["creados"], 9)
        self.assertEqual(resultado.data["errores"][0]["fila"], 11)
        self.assertEqual(CambioProveedor.objects.count(), 9)

    def contactos(self):
        return [
            {"area": "presupuesto", "nombre": "Ana Presupuesto", "telefono": "1155550001", "correo": ""},
            {"area": "facturacion", "nombre": "Beto Facturación", "telefono": "", "correo": "facturacion@example.test"},
            {"area": "tesoreria", "nombre": "Cami Tesorería", "telefono": "1155550003", "correo": "tesoreria@example.test"},
        ]

    def test_ingresos_brutos_y_contactos_por_area(self):
        datos = {**self.payload, "ingresos_brutos": " 901-123456-7 ", "contactos": self.contactos()}
        creado = self.client.post(self.url, datos, format="json")
        self.assertEqual(creado.status_code, 201, creado.data)
        self.assertEqual(creado.data["ingresos_brutos"], "901-123456-7")
        self.assertEqual([c["area"] for c in creado.data["contactos"]], ["presupuesto", "facturacion", "tesoreria"])
        detalle = f"{self.url}{creado.data['id']}/"
        leido = self.client.get(detalle).data
        self.assertEqual(leido["contactos"][1]["correo"], "facturacion@example.test")
        self.assertEqual(Proveedor.objects.get(pk=creado.data["id"]).contactos, leido["contactos"])
        cambio = self.client.patch(detalle, {"ingresos_brutos": "902-1", "contactos": self.contactos()[:1]}, format="json")
        self.assertEqual(cambio.status_code, 200, cambio.data)
        self.assertEqual(len(cambio.data["contactos"]), 1)
        historial = self.client.get(f"{detalle}historial/").data["results"]
        self.assertTrue(any(f["anterior"].get("ingresos_brutos") == "901-123456-7" and f["nuevo"]["ingresos_brutos"] == "902-1"
                            and len(f["anterior"]["contactos"]) == 3 and len(f["nuevo"]["contactos"]) == 1 for f in historial))

    def test_contactos_invalidos_se_rechazan(self):
        base = self.contactos()[0]
        for contacto in (
            {**base, "area": "compras"},
            {**base, "telefono": "", "correo": ""},
            {**base, "nombre": ""},
            {**base, "correo": "no-es-correo"},
            {**base, "extra": "x"},
        ):
            respuesta = self.client.post(self.url, {**self.payload, "contactos": [contacto]}, format="json")
            self.assertEqual(respuesta.status_code, 400, contacto)
        self.assertEqual(self.client.post(self.url, {**self.payload, "contactos": [base] * 16}, format="json").status_code, 400)
        self.assertEqual(Proveedor.objects.count(), 0)
        sin = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(sin.data["contactos"], [])
        self.assertEqual(sin.data["ingresos_brutos"], "")

    def test_patch_con_contacto_incompleto_valida_sin_error_interno(self):
        creado = self.client.post(self.url, self.payload, format="json")
        detalle = f"{self.url}{creado.data['id']}/"
        sin_medio = self.client.patch(detalle, {"contactos": [{"area": "tesoreria", "nombre": "Cami"}]}, format="json")
        self.assertEqual(sin_medio.status_code, 400, sin_medio.data)
        solo_correo = self.client.patch(detalle, {"contactos": [
            {"area": "tesoreria", "nombre": "Cami", "correo": "tesoreria@example.test"}]}, format="json")
        self.assertEqual(solo_correo.status_code, 200, solo_correo.data)
        self.assertEqual(Proveedor.objects.get(pk=creado.data["id"]).contactos, [
            {"area": "tesoreria", "nombre": "Cami", "telefono": "", "correo": "tesoreria@example.test"}])

    def test_cuenta_corriente_exige_plazo(self):
        sin_plazo = {**self.payload, "modalidad": "cuenta_corriente"}
        self.assertEqual(self.client.post(self.url, sin_plazo, format="json").status_code, 400)
        con_plazo = self.client.post(self.url, {**sin_plazo, "plazo_dias": 30}, format="json")
        self.assertEqual(con_plazo.status_code, 201, con_plazo.data)
        self.assertEqual((con_plazo.data["modalidad"], con_plazo.data["plazo_dias"]), ("cuenta_corriente", 30))

    def test_excel_importa_ingresos_brutos_y_no_contactos(self):
        self.assertEqual(CAMPOS[-1], "ingresos_brutos")
        self.assertNotIn("contactos", CAMPOS)
        libro = Workbook()
        libro.active.title = "Proveedores"
        libro.active.append(CAMPOS)
        libro.active.append(["Farmacia IIBB", cuit(2), "Monotributo", "medicamentos", None, "c@example.test", "anticipado", None, "901-55"])
        salida = BytesIO()
        libro.save(salida)
        contenido = salida.getvalue()
        url = f"{self.url}importacion/"
        vista = self.client.post(url, {"archivo": SimpleUploadedFile("p.xlsx", contenido)}, format="multipart")
        resultado = self.client.post(url, {"archivo": SimpleUploadedFile("p.xlsx", contenido),
                                           "confirmacion": vista.data["confirmacion"]}, format="multipart")
        self.assertEqual(resultado.data["creados"], 1, resultado.data)
        proveedor = Proveedor.objects.get()
        self.assertEqual((proveedor.ingresos_brutos, proveedor.contactos), ("901-55", []))
        plantilla = self.client.get(f"{self.url}plantilla/")
        self.assertEqual(plantilla.status_code, 200)

    def importar(self, encabezado, filas):
        libro = Workbook()
        libro.active.title = "Proveedores"
        libro.active.append(encabezado)
        for fila in filas:
            libro.active.append(fila)
        salida = BytesIO()
        libro.save(salida)
        contenido = salida.getvalue()
        url = f"{self.url}importacion/"
        vista = self.client.post(url, {"archivo": SimpleUploadedFile("p.xlsx", contenido)}, format="multipart")
        self.assertEqual(vista.status_code, 200, vista.data)
        return self.client.post(url, {"archivo": SimpleUploadedFile("p.xlsx", contenido),
                                      "confirmacion": vista.data["confirmacion"]}, format="multipart")

    def fila(self, numero, *contactos):
        return ["Farmacia", cuit(numero), "Monotributo", "medicamentos", None, "c@example.test", "anticipado", None, "901-55", *contactos]

    def test_excel_importa_contactos_por_area(self):
        self.assertEqual(CAMPOS_PLANTILLA[-3:], ("contacto_presupuesto", "contacto_facturacion", "contacto_tesoreria"))
        resultado = self.importar(CAMPOS_PLANTILLA, [self.fila(2, "Ana Perez; 1155550001; ana@example.test", None, "Cami; ; tesoreria@example.test")])
        self.assertEqual(resultado.data["creados"], 1, resultado.data)
        self.assertEqual(Proveedor.objects.get().contactos, [
            {"area": "presupuesto", "nombre": "Ana Perez", "telefono": "1155550001", "correo": "ana@example.test"},
            {"area": "tesoreria", "nombre": "Cami", "telefono": "", "correo": "tesoreria@example.test"},
        ])

    def test_excel_contacto_mal_formado_da_error_de_fila(self):
        resultado = self.importar(CAMPOS_PLANTILLA, [self.fila(2, "Solo nombre", None, None), self.fila(3, None, "Beto; ; mal-correo", None)])
        self.assertEqual(resultado.status_code, 200, resultado.data)
        self.assertEqual(resultado.data["creados"], 0)
        self.assertEqual([e["fila"] for e in resultado.data["errores"]], [2, 3])
        self.assertEqual(Proveedor.objects.count(), 0)

    def test_excel_con_encabezados_anteriores_sigue_importando(self):
        for numero, encabezado in ((2, CAMPOS), (3, CAMPOS[:-1])):
            fila = self.fila(numero)[:len(encabezado)]
            self.assertEqual(self.importar(encabezado, [fila]).data["creados"], 1)
        self.assertEqual(Proveedor.objects.count(), 2)
