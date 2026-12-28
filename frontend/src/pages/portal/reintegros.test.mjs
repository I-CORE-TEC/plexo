import assert from "node:assert/strict";
import { test } from "node:test";

import {
  armarRespuesta, armarSolicitud, claveDeEnvio, erroresDelServidor, huellaEnvio, normalizarImporte,
  validarArchivo, validarDocumentos, validarPaso1,
} from "./reintegros.js";

const REGLAS = { formatos: ["application/pdf", "image/jpeg"], limite_mb: 1 };
const DOCUMENTOS = [
  { clave: "factura", nombre: "Factura", obligatorio: true },
  { clave: "cbu", nombre: "Certificado de CBU", obligatorio: false },
];
const archivo = (nombre = "factura.pdf", type = "application/pdf", bytes = 10) => new File([new Uint8Array(bytes)], nombre, { type });
const DATOS = {
  motivo: "Pagué particular", prestador: "Consultorio Demo", fecha_factura: "2026-12-10",
  numero_factura: "0001-00000001", importe: "48.000,00",
};

test("el importe se lee como se escribe en la Argentina", () => {
  assert.equal(normalizarImporte("48.000,50"), "48000.50");
  assert.equal(normalizarImporte("$ 48.000"), "48000");
  assert.equal(normalizarImporte("48000.5"), "48000.5");
  for (const malo of ["", "0", "-3", "abc", "1,234", "1.2.3", "1234567890123"]) assert.equal(normalizarImporte(malo), null, malo);
});

test("el paso 1 pide cada dato", () => {
  const vacios = { motivo: " ", prestador: "", fecha_factura: "", numero_factura: "", importe: "" };
  assert.deepEqual(Object.keys(validarPaso1(vacios, "2026-12-23")), ["motivo", "prestador", "fecha_factura", "numero_factura", "importe"]);
  assert.deepEqual(validarPaso1(DATOS, "2026-12-23"), {});
  assert.equal(validarPaso1({ ...DATOS, afiliacion: "" }, "2026-12-23").afiliacion, "Elegí la afiliación.");
});

test("el paso 1 rechaza una fecha futura y un número con letras", () => {
  const errores = validarPaso1({ ...DATOS, fecha_factura: "2026-12-24", numero_factura: "A-1" }, "2026-12-23");
  assert.equal(errores.fecha_factura, "La fecha no puede ser posterior a hoy.");
  assert.equal(errores.numero_factura, "Usá sólo números y guiones.");
});

test("un archivo se valida con los formatos y el límite que informa la API", () => {
  assert.equal(validarArchivo(archivo(), REGLAS), "");
  assert.equal(validarArchivo(archivo("indicacion.docx", "application/msword"), REGLAS), "No pudimos usar «indicacion.docx». Subí una foto o un PDF.");
  assert.equal(validarArchivo(archivo("grande.pdf", "application/pdf", 1024 * 1024 + 1), REGLAS), "«grande.pdf» supera los 1 MB.");
  assert.equal(validarArchivo(archivo("vacio.pdf", "application/pdf", 0), REGLAS), "«vacio.pdf» está vacío.");
});

test("el paso 2 exige sólo lo obligatorio según la API y nombre y archivo en cada otro", () => {
  assert.deepEqual(validarDocumentos(DOCUMENTOS, {}, []), { factura: "Adjuntá este documento." });
  assert.deepEqual(validarDocumentos(DOCUMENTOS, { factura: archivo() }, [{ nombre: " ", archivo: null }]), {
    nombre_otro_1: "Escribí qué documento es, en hasta 80 letras.", otro_1: "Adjuntá este documento.",
  });
});

test("la clave se conserva al reintentar y cambia al editar datos o archivos", () => {
  let n = 0;
  const generar = () => `clave-${++n}`;
  const factura = archivo();
  const huella = (datos, f) => huellaEnvio({ ...datos }, { factura: f });
  const primera = claveDeEnvio(null, huella(DATOS, factura), generar);
  assert.equal(claveDeEnvio(primera, huella(DATOS, factura), generar).clave, "clave-1");
  const editada = claveDeEnvio(primera, huella({ ...DATOS, motivo: "Otro" }, factura), generar);
  assert.equal(editada.clave, "clave-2");
  // Otro archivo, aunque se llame y pese igual.
  assert.equal(claveDeEnvio(primera, huella(DATOS, archivo()), generar).clave, "clave-3");
});

test("el envío arma el multipart del contrato", () => {
  const datos = armarSolicitud({
    afiliacion: 7, datos: DATOS, archivos: { factura: archivo() }, version: "v1", clave: "c-1",
    otros: [{ nombre: " Informe ", archivo: archivo("informe.pdf") }],
  });
  assert.deepEqual(
    Object.fromEntries([...datos].map(([k, v]) => [k, typeof v === "string" ? v : v.name])),
    {
      afiliacion: "7", motivo: "Pagué particular", prestador: "Consultorio Demo", fecha_factura: "2026-12-10",
      numero_factura: "0001-00000001", importe: "48000.00", acepta_terminos: "true", terminos_version: "v1",
      clave_envio: "c-1", factura: "factura.pdf", otro_1: "informe.pdf", nombre_otro_1: "Informe",
    },
  );
});

test("la respuesta manda «otro» como otro_1 con su nombre", () => {
  const datos = armarRespuesta({ clave: "c-2", comentario: "Va", archivos: { indicacion: archivo("i.pdf"), otro: archivo("o.pdf") } });
  assert.deepEqual([...datos.keys()], ["clave", "comentario", "indicacion", "otro_1", "nombre_otro_1"]);
  assert.equal(datos.get("nombre_otro_1"), "Otro documento");
});

test("los errores del servidor vuelven al paso que tiene el campo", () => {
  assert.deepEqual(erroresDelServidor({ importe: ["Mal."], factura: ["Pesa mucho."] }), {
    paso: 1, errores: { importe: "Mal.", factura: "Pesa mucho." },
  });
  assert.equal(erroresDelServidor({ nombre_otro_1: ["x"] }).paso, 2);
  assert.equal(erroresDelServidor({ adjuntos: ["x"] }).paso, 2);
  assert.equal(erroresDelServidor({ terminos_version: ["Los términos cambiaron."] }).paso, 3);
  assert.equal(erroresDelServidor({ afiliacion: ["x"] }).paso, 1);
  assert.equal(erroresDelServidor({ detail: "No." }), null);
});
