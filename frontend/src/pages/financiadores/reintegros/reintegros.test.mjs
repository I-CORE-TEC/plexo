import test from "node:test";
import assert from "node:assert/strict";
import {
  accionesBoton, conFiltros, consultaBandeja, cuerpoAccion, erroresDeCampo, erroresFiscales, errorImporteReconocido,
  fiscalInicial, hayCambiosFiscales, leerFiltros, normalizarImporte, pasosTramite, resumenPorArea, terminacionCbu,
} from "./reintegros.js";

const estados = (ficha) => pasosTramite(ficha).map((p) => p.estado);

test("el seguimiento sale del estado y del historial, con texto por paso", () => {
  assert.deepEqual(estados({ estado: "mesa" }), ["en_curso", "pendiente", "pendiente", "pendiente", "pendiente"]);
  const medica = pasosTramite({ estado: "medica" });
  assert.equal(medica[1].texto, "Derivado a Auditoría médica");
  assert.deepEqual(medica.map((p) => p.label), ["Mesa de Entradas", "Auditoría administrativa", "Autorización", "Liquidación", "Tesorería"]);
  assert.deepEqual(estados({ estado: "tesoreria" }), Array(5).fill("completada"));
  const pedido = pasosTramite({ estado: "documentacion", historial: [{ accion: "pedir_documentacion", area: "autorizacion" }] });
  assert.deepEqual(pedido.map((p) => p.estado), ["completada", "completada", "detenida", "pendiente", "pendiente"]);
  assert.equal(pedido[2].texto, "Documentación pedida");
  const rechazo = pasosTramite({ estado: "rechazado", historial: [{ accion: "rechazar", area: "medica" }] });
  assert.deepEqual(rechazo.map((p) => p.texto), ["Completada", "Rechazado", "Pendiente", "Pendiente", "Pendiente"]);
});

test("los botones salen sólo de acciones[] y tienen nombre", () => {
  assert.deepEqual(accionesBoton(["guardar_fiscal", "aprobar", "derivar", "pedir_documentacion", "rechazar"]).map((a) => a.label),
    ["Aprobar", "Derivar", "Pedir documentación", "Rechazar"]);
  assert.deepEqual(accionesBoton(["devolver"]).map((a) => a.label), ["Devolver a Auditoría administrativa"]);
  assert.deepEqual(accionesBoton(["dictaminar", "cerrar_liquidacion"]), []);
  assert.deepEqual(accionesBoton(undefined), []);
});

test("la clave se repite al reintentar lo mismo y cambia con el contenido", () => {
  const memoria = new Map();
  let n = 0;
  const generar = () => `k${++n}`;
  const uno = cuerpoAccion(memoria, "/r/1/", "rechazar", 2, { motivo: "a" }, generar);
  assert.deepEqual(uno, { accion: "rechazar", revision: 2, motivo: "a", clave: "k1" });
  assert.equal(cuerpoAccion(memoria, "/r/1/", "rechazar", 2, { motivo: "a" }, generar).clave, "k1");
  assert.equal(cuerpoAccion(memoria, "/r/1/", "rechazar", 2, { motivo: "b" }, generar).clave, "k2");
  assert.equal(cuerpoAccion(memoria, "/r/1/", "rechazar", 3, { motivo: "a" }, generar).clave, "k3");
});

const sinFiscal = { numero_factura: "3", importe: "48000.00", fiscal: { cuit_emisor: "", punto_venta: "", numero_comprobante: "", cae: "", cbu: "", importe_fiscal: null } };

test("con los datos fiscales vacíos se sugiere lo declarado, marcado para verificar", () => {
  const { valores, sugeridos } = fiscalInicial(sinFiscal);
  assert.equal(valores.numero_comprobante, "3");
  assert.equal(valores.importe_fiscal, "48000,00");
  assert.deepEqual(sugeridos, ["numero_comprobante", "importe_fiscal"]);
  const cargado = fiscalInicial({ ...sinFiscal, fiscal: { ...sinFiscal.fiscal, cae: "1".repeat(14) } });
  assert.equal(cargado.valores.importe_fiscal, "");
  assert.deepEqual(cargado.sugeridos, []);
  assert.equal(fiscalInicial({ ...sinFiscal, numero_factura: "00002-00000015" }).valores.numero_comprobante, "00000015");
  assert.equal(fiscalInicial({ ...sinFiscal, numero_factura: "A-123456789" }).valores.numero_comprobante, "");
});

test("detecta cambios fiscales sin guardar ignorando el formato", () => {
  const guardado = { cuit_emisor: "20123456786", punto_venta: "00001", numero_comprobante: "00000003", cae: "1".repeat(14), cbu: "2".repeat(22), importe_fiscal: "54000.00" };
  const igual = { ...guardado, cuit_emisor: "20-12345678-6", punto_venta: "1", numero_comprobante: "3", importe_fiscal: "54.000,00" };
  assert.equal(hayCambiosFiscales(igual, guardado), false);
  assert.equal(hayCambiosFiscales({ ...igual, cae: "3".repeat(14) }, guardado), true);
  assert.equal(hayCambiosFiscales(fiscalInicial(sinFiscal).valores, sinFiscal.fiscal), true);
});

test("valida los datos fiscales antes de enviar", () => {
  const vacios = erroresFiscales(fiscalInicial({ ...sinFiscal, numero_factura: "", importe: null }).valores);
  assert.equal(Object.keys(vacios).length, 6);
  assert.equal(vacios.cuit_emisor, "Ingresá el CUIT del emisor.");
  const bien = { cuit_emisor: "20-12345678-6", punto_venta: "1", numero_comprobante: "3", cae: "1".repeat(14), cbu: "2".repeat(22), importe_fiscal: "54.000,00" };
  assert.deepEqual(erroresFiscales(bien), {});
  assert.equal(erroresFiscales({ ...bien, cae: "123" }).cae, "El CAE tiene 14 números.");
  assert.equal(normalizarImporte("54.000,50"), "54000.50");
  assert.equal(normalizarImporte("48.000"), null);
});

test("el importe reconocido es obligatorio, mayor a cero y no supera la factura", () => {
  assert.equal(errorImporteReconocido("", "100.00"), "Ingresá el importe reconocido para cerrar la liquidación.");
  assert.match(errorImporteReconocido("0", "100.00"), /mayor a cero/);
  assert.equal(errorImporteReconocido("100,01", "100.00"), "No puede superar el importe de la factura.");
  assert.equal(errorImporteReconocido("100,00", "100.00"), "");
});

test("los filtros viven en la URL sin perder el financiador", () => {
  const params = new URLSearchParams("financiador=21&pagina=3&estado=mesa");
  assert.deepEqual(leerFiltros(params), { estado: "mesa", buscar: "", desde: "", hasta: "", pagina: 3 });
  assert.equal(conFiltros(params, { estado: "medica" }).toString(), "financiador=21&estado=medica");
  assert.equal(conFiltros(params, { estado: "" }).toString(), "financiador=21");
  assert.equal(conFiltros(params, { pagina: 2 }).toString(), "financiador=21&pagina=2&estado=mesa");
  assert.equal(conFiltros(params, { reintegro: 7 }).toString(), "financiador=21&pagina=3&estado=mesa&reintegro=7");
  assert.equal(consultaBandeja(leerFiltros(params)), "estado=mesa&page=3");
  assert.equal(leerFiltros(new URLSearchParams("estado=otro&pagina=x")).estado, "");
});

test("los errores 400 se asignan a cada campo", () => {
  assert.deepEqual(erroresDeCampo({ status: 400, data: { cae: ["Mal.", "Otra."], adjuntos: ["Falta."] } }), { cae: "Mal. Otra.", adjuntos: "Falta." });
  assert.deepEqual(erroresDeCampo({ status: 403, data: { detail: "No" } }), {});
});

test("muestra la última decisión de cada área y sólo el final del CBU", () => {
  const filas = resumenPorArea([
    { id: 1, accion: "presentar", area: "" },
    { id: 2, accion: "pasar_auditoria", area: "mesa" },
    { id: 3, accion: "derivar", area: "administrativa" },
    { id: 4, accion: "dictaminar", area: "medica" },
    { id: 5, accion: "guardar_fiscal", area: "administrativa" },
    { id: 6, accion: "aprobar", area: "administrativa" },
  ]);
  assert.deepEqual(filas.map((e) => e.id), [2, 4, 6]);
  assert.equal(terminacionCbu("0".repeat(18) + "1234"), "Terminado en 1234");
  assert.equal(terminacionCbu(""), "Sin informar");
});
