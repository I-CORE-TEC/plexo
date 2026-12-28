// Lógica de las pantallas de reintegros del afiliado, sin React: la prueba
// `reintegros.test.mjs` con node. El contrato está en docs/REINTEGROS.md.

const FALTA_DOCUMENTO = "Adjuntá este documento.";
const FALTA_NOMBRE = "Escribí qué documento es, en hasta 80 letras.";
const CAMPOS_PASO_1 = ["afiliacion", "motivo", "prestador", "fecha_factura", "numero_factura", "importe"];
const CAMPOS_PASO_3 = ["acepta_terminos", "terminos_version", "clave_envio"];
const ARCHIVO_O_NOMBRE = /^(factura|indicacion|cbu|adjuntos|(nombre_)?otro_\d)$/;

/** «48.000,50», «48000.5» o «$ 48.000» → el texto que espera la API; `null` si no es un importe. */
export function normalizarImporte(texto) {
  let valor = String(texto ?? "").replace(/[\s$]/g, "");
  if (valor.includes(",")) valor = valor.replace(/\./g, "").replace(",", ".");
  else if (/^\d{1,3}(\.\d{3})+$/.test(valor)) valor = valor.replace(/\./g, "");
  return /^\d{1,12}(\.\d{1,2})?$/.test(valor) && Number(valor) > 0 ? valor : null;
}

/** `hoy` es `AAAA-MM-DD`. Devuelve `{campo: mensaje}` en el orden de la pantalla. */
export function validarPaso1(datos, hoy) {
  const errores = {};
  if ("afiliacion" in datos && !datos.afiliacion) errores.afiliacion = "Elegí la afiliación.";
  if (!datos.motivo.trim()) errores.motivo = "Contanos el motivo del reintegro.";
  if (!datos.prestador.trim()) errores.prestador = "Ingresá el prestador o profesional.";
  if (!datos.fecha_factura) errores.fecha_factura = "Ingresá la fecha de la factura.";
  else if (datos.fecha_factura > hoy) errores.fecha_factura = "La fecha no puede ser posterior a hoy.";
  const numero = datos.numero_factura.trim();
  if (!numero) errores.numero_factura = "Ingresá el número de factura.";
  else if (!/^\d[\d-]{0,19}$/.test(numero)) errores.numero_factura = "Usá sólo números y guiones.";
  if (!datos.importe.trim()) errores.importe = "Ingresá el importe total de la factura.";
  else if (!normalizarImporte(datos.importe)) errores.importe = "Ingresá un importe mayor a cero, por ejemplo 48.000,50.";
  return errores;
}

/** Texto del problema, o vacío si el archivo se puede mandar. */
export function validarArchivo(archivo, { formatos, limite_mb }) {
  if (!formatos.includes(archivo.type)) return `No pudimos usar «${archivo.name}». Subí una foto o un PDF.`;
  if (!archivo.size) return `«${archivo.name}» está vacío.`;
  if (archivo.size > limite_mb * 1024 * 1024) return `«${archivo.name}» supera los ${limite_mb} MB.`;
  return "";
}

/** `documentos` es la lista de la API; `otros`, `[{nombre, archivo}]`. */
export function validarDocumentos(documentos, archivos, otros) {
  const errores = {};
  for (const { clave, obligatorio } of documentos) if (obligatorio && !archivos[clave]) errores[clave] = FALTA_DOCUMENTO;
  otros.forEach(({ nombre, archivo }, i) => {
    const largo = nombre.trim().length;
    if (!largo || largo > 80) errores[`nombre_otro_${i + 1}`] = FALTA_NOMBRE;
    if (!archivo) errores[`otro_${i + 1}`] = FALTA_DOCUMENTO;
  });
  return errores;
}

// Cada archivo elegido es un objeto nuevo: con su número, cambiarlo por otro del
// mismo nombre y tamaño también cambia la huella.
const numeros = new WeakMap();
let ultimo = 0;
function numeroDe(archivo) {
  if (!numeros.has(archivo)) numeros.set(archivo, ++ultimo);
  return numeros.get(archivo);
}

/** Identifica el contenido de un envío: sus textos y los archivos elegidos. */
export function huellaEnvio(...partes) {
  return JSON.stringify(partes, (_, valor) => (valor instanceof Blob ? `archivo-${numeroDe(valor)}` : valor));
}

/** Misma huella, misma clave (reintento). Si algo cambió, una clave nueva. */
export function claveDeEnvio(anterior, huella, generar = () => crypto.randomUUID()) {
  return anterior?.huella === huella ? anterior : { huella, clave: generar() };
}

export function armarSolicitud({ afiliacion, datos, archivos, otros, version, clave }) {
  const form = new FormData();
  form.set("afiliacion", String(afiliacion));
  for (const campo of ["motivo", "prestador", "fecha_factura", "numero_factura"]) form.set(campo, datos[campo].trim());
  form.set("importe", normalizarImporte(datos.importe));
  form.set("acepta_terminos", "true");
  form.set("terminos_version", version);
  form.set("clave_envio", clave);
  for (const [campo, archivo] of Object.entries(archivos)) if (archivo) form.set(campo, archivo);
  otros.forEach(({ nombre, archivo }, i) => {
    form.set(`otro_${i + 1}`, archivo);
    form.set(`nombre_otro_${i + 1}`, nombre.trim());
  });
  return form;
}

/** Respuesta a un pedido de documentación: un archivo por documento pedido. */
export function armarRespuesta({ clave, comentario, archivos }) {
  const form = new FormData();
  form.set("clave", clave);
  form.set("comentario", comentario.trim());
  for (const [campo, archivo] of Object.entries(archivos)) {
    if (!archivo) continue;
    if (campo !== "otro") form.set(campo, archivo);
    else {
      form.set("otro_1", archivo);
      form.set("nombre_otro_1", "Otro documento");
    }
  }
  return form;
}

/**
 * De un 400 `{campo: [mensajes]}` a los errores por campo y el primer paso que
 * los tiene. `null` si no nombra ningún campo del formulario.
 */
export function erroresDelServidor(data) {
  const errores = {};
  const pasos = [];
  for (const [campo, valor] of Object.entries(data || {})) {
    const paso = CAMPOS_PASO_1.includes(campo) ? 1 : ARCHIVO_O_NOMBRE.test(campo) ? 2 : CAMPOS_PASO_3.includes(campo) ? 3 : null;
    if (!paso) continue;
    errores[campo] = [valor].flat().join(" ");
    pasos.push(paso);
  }
  return pasos.length ? { paso: Math.min(...pasos), errores } : null;
}
