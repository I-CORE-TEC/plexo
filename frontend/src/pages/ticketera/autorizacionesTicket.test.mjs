import test from "node:test";
import assert from "node:assert/strict";
import {
  CIE10, construirMultipart, formularioInicial, normalizarCie10, validarArchivosPedido, validarSolicitud,
} from "./autorizacionesTicket.js";
import { textoComprobante } from "../financiadores/prestadorSugerido.js";

const archivo = (name, size = 100, type = "application/pdf") => ({ name, size, type });
const valido = () => ({
  ...formularioInicial("2026-12-18"),
  tipo_pedido: "ambulatoria", medico_solicitante: "Dra. Ficticia", matricula: "MP 1234",
  prestaciones: [{ comun: "7", cantidad: "2" }],
});

test("formularioInicial usa la fecha de hoy, sin alerta y una fila de prestación", () => {
  const f = formularioInicial("2026-12-18");
  assert.equal(f.fecha_solicitud, "2026-12-18");
  assert.equal(f.alerta, "ninguna");
  assert.equal(f.prestaciones.length, 1);
});

test("normalizarCie10 recorta y pasa a mayúsculas; el formato acepta M54.5 y rechaza basura", () => {
  assert.equal(normalizarCie10("  m54.5 "), "M54.5");
  assert.ok(CIE10.test("M54.5") && CIE10.test("A00") && CIE10.test("S720") && CIE10.test("M545"));
  assert.ok(!CIE10.test("54.5") && !CIE10.test("MM54") && !CIE10.test("M5"));
});

test("un formulario completo no tiene errores", () => {
  assert.deepEqual(validarSolicitud(valido(), "2026-12-18"), []);
});

test("el amparo exige fecha límite y oficio", () => {
  const f = { ...valido(), alerta: "amparo" };
  const sin = validarSolicitud(f, "2026-12-18");
  assert.ok(sin.some((m) => /fecha límite/i.test(m)));
  assert.ok(sin.some((m) => /oficio/i.test(m)));
  assert.deepEqual(validarSolicitud({ ...f, amparo_limite: "2026-12-30", oficio: archivo("oficio.pdf") }, "2026-12-18"), []);
  assert.ok(validarSolicitud({ ...f, amparo_limite: "2026-12-30" }, "2026-12-18").some((m) => /oficio/i.test(m)));
});

test("prestaciones: no vacías, sin repetidas y con cantidad entera >= 1", () => {
  const con = (prestaciones) => validarSolicitud({ ...valido(), prestaciones }, "2026-12-18");
  assert.ok(con([{ comun: "", cantidad: "1" }]).some((m) => /prestaci/i.test(m)));
  assert.ok(con([]).some((m) => /prestaci/i.test(m)));
  assert.ok(con([{ comun: "7", cantidad: "1" }, { comun: "7", cantidad: "2" }]).some((m) => /repet/i.test(m)));
  assert.ok(con([{ comun: "7", cantidad: "0" }]).some((m) => /cantidad/i.test(m)));
  assert.ok(con([{ comun: "7", cantidad: "1.5" }]).some((m) => /cantidad/i.test(m)));
  assert.deepEqual(con([{ comun: "7", cantidad: "1" }, { comun: "8", cantidad: "3" }]), []);
});

test("diagnóstico CIE-10 opcional pero con formato válido; fecha no futura; médico y matrícula obligatorios", () => {
  const con = (cambios) => validarSolicitud({ ...valido(), ...cambios }, "2026-12-18");
  assert.deepEqual(con({ diagnostico_cie10: " m54.5 " }), []);
  assert.ok(con({ diagnostico_cie10: "xx" }).some((m) => /CIE-10/.test(m)));
  assert.ok(con({ fecha_solicitud: "2026-12-19" }).some((m) => /fecha de solicitud/i.test(m)));
  assert.ok(con({ medico_solicitante: " " }).some((m) => /médico/i.test(m)));
  assert.ok(con({ matricula: "" }).some((m) => /matrícula/i.test(m)));
  assert.ok(con({ tipo_pedido: "" }).some((m) => /tipo de pedido/i.test(m)));
});

test("validarArchivosPedido sólo admite PDF, JPEG, PNG o WebP", () => {
  assert.deepEqual(validarArchivosPedido([archivo("a.pdf"), archivo("b.JPG", 1, "image/jpeg"), archivo("c.webp", 1, "image/webp")]), []);
  assert.match(validarArchivosPedido([archivo("virus.exe", 1, "application/x-msdownload")])[0], /virus\.exe/);
});

test("construirMultipart arma los campos y archivos que espera la API", () => {
  const f = { ...valido(), diagnostico_cie10: "m54.5", prestador: "", prestador_texto: " Clínica X ", justificacion: " urgente ",
    alerta: "amparo", amparo_limite: "2026-12-30", oficio: archivo("oficio.pdf"),
    indicacion_medica: [archivo("ind.pdf")], documentacion: [archivo("d1.pdf"), archivo("d2.pdf")] };
  const datos = construirMultipart({ ticket: 5, afiliado: 9, formulario: f, clave: "uuid-1" });
  const g = (k) => datos.get(k);
  assert.equal(g("ticket"), "5"); assert.equal(g("afiliado"), "9"); assert.equal(g("clave"), "uuid-1");
  assert.equal(g("tipo_pedido"), "ambulatoria"); assert.equal(g("diagnostico_cie10"), "M54.5");
  assert.equal(g("prestador_propuesto_texto"), "Clínica X"); assert.equal(datos.has("prestador_propuesto"), false);
  assert.equal(g("justificacion"), "urgente");
  assert.equal(g("alerta"), "amparo"); assert.equal(g("amparo_limite"), "2026-12-30");
  assert.deepEqual(JSON.parse(g("prestaciones")), [{ comun: 7, cantidad: 2 }]);
  assert.equal(datos.getAll("documentacion").length, 2);
  assert.equal(datos.getAll("indicacion_medica").length, 1);
  assert.equal(datos.getAll("oficio_amparo").length, 1);
});

test("construirMultipart prefiere el prestador elegido y no manda amparo si no corresponde", () => {
  const f = { ...valido(), prestador: "12", prestador_texto: "ignorado", amparo_limite: "2026-12-30", oficio: archivo("o.pdf") };
  const datos = construirMultipart({ ticket: 5, afiliado: 9, formulario: f, clave: "k" });
  assert.equal(datos.get("prestador_propuesto"), "12");
  assert.equal(datos.has("prestador_propuesto_texto"), false);
  assert.equal(datos.has("amparo_limite"), false);
  assert.equal(datos.has("oficio_amparo"), false);
});

test("el panel del ticket muestra el comprobante o la nota de negativa", () => {
  assert.equal(textoComprobante({ tipo: "autorizacion", numero: "AUT-2026-0002" }), "Comprobante AUT-2026-0002");
  assert.equal(textoComprobante({ tipo: "negativa", numero: "" }), "Nota de negativa");
});
