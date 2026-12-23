// Lógica de las pantallas de Reintegros del financiador, sin React ni alias:
// se prueba con `node --test`. Los permisos no se calculan acá: los informa
// el servidor en `acciones[]` y `puede_controlar`.
import { claveDeOperacion } from "../../../lib/claveOperacion.js";

export const ESTADOS = {
  mesa: "Mesa de Entradas", documentacion: "Documentación pedida", administrativa: "Auditoría administrativa",
  medica: "Auditoría médica", gerencia: "En Gerencia", autorizar: "Para autorizar",
  liquidacion: "En liquidación", tesoreria: "En Tesorería", rechazado: "Rechazado",
};
const TONOS = { documentacion: "amber", rechazado: "error", tesoreria: "green", liquidacion: "green" };
export const tonoEstado = (estado) => TONOS[estado] || "info";

export const DOCUMENTOS_PEDIBLES = { factura: "Factura", indicacion: "Indicación médica", cbu: "Certificado de CBU", otro: "Otro documento" };

const PASOS = [["mesa", "Mesa de Entradas"], ["auditoria", "Auditoría administrativa"], ["autorizacion", "Autorización"], ["liquidacion", "Liquidación"], ["tesoreria", "Tesorería"]];
const PASO_DE = { mesa: 0, administrativa: 1, medica: 1, gerencia: 1, autorizar: 2, autorizacion: 2, liquidacion: 3, tesoreria: 4 };
const DERIVADO = { medica: "Derivado a Auditoría médica", gerencia: "Derivado a Gerencia" };
const TEXTOS = { completada: "Completada", en_curso: "En curso", pendiente: "Pendiente" };

/** Estado de cada paso, siempre con texto: el color no alcanza para leerlo. */
export function pasosTramite({ estado, historial = [] }) {
  const frenado = { documentacion: "pedir_documentacion", rechazado: "rechazar" }[estado];
  const evento = frenado && [...historial].reverse().find((e) => e.accion === frenado);
  const actual = PASO_DE[frenado ? evento?.area : estado] ?? 0;
  return PASOS.map(([clave, label], i) => {
    let situacion = i < actual || estado === "tesoreria" ? "completada" : i > actual ? "pendiente" : frenado ? "detenida" : "en_curso";
    const texto = situacion === "detenida" ? ESTADOS[estado] : (situacion === "en_curso" && DERIVADO[estado]) || TEXTOS[situacion];
    return { clave, label, estado: situacion, texto };
  });
}

// Las acciones con formulario propio (datos fiscales, dictamen y valorización) no son botones sueltos.
const BOTONES = {
  pasar_auditoria: ["Pasar a auditoría", "primary"], aprobar: ["Aprobar", "primary"], autorizar: ["Autorizar reintegro", "primary"],
  derivar: ["Derivar", "secondary"], devolver: ["Devolver a Auditoría administrativa", "primary"],
  pedir_documentacion: ["Pedir documentación", "secondary"], rechazar: ["Rechazar", "danger"],
};
export const accionesBoton = (acciones) => Object.keys(BOTONES)
  .filter((accion) => acciones?.includes(accion))
  .map((accion) => ({ accion, label: BOTONES[accion][0], variante: BOTONES[accion][1] }));

const HECHOS = {
  presentar: "Solicitud presentada.", responder: "Documentación recibida.", pasar_auditoria: "Adjuntos controlados. Pasó a auditoría.",
  guardar_fiscal: "Datos fiscales guardados.", aprobar: "Aprobado, con datos fiscales completos.", derivar: "Derivado.",
  dictaminar: "Dictamen favorable.", devolver: "Devuelto a Auditoría administrativa.", autorizar: "Autorizado.",
  cerrar_liquidacion: "Liquidación cerrada.", pedir_documentacion: "Pidió documentación.", rechazar: "Rechazado.",
};
export const textoEvento = (evento) => evento.accion === "derivar" && DERIVADO[evento.estado_resultante]
  ? `${DERIVADO[evento.estado_resultante]}.` : HECHOS[evento.accion] || evento.accion;

/** La última decisión de cada área, en el orden en que ocurrieron. */
export function resumenPorArea(historial = []) {
  const ultimas = new Map();
  for (const evento of historial) {
    if (!evento.area || evento.accion === "guardar_fiscal") continue;
    ultimas.delete(evento.area);
    ultimas.set(evento.area, evento);
  }
  return [...ultimas.values()];
}

/** La misma clave al reintentar el mismo contenido; otra si cambió algo (también la revisión). */
export function cuerpoAccion(memoria, ruta, accion, revision, campos = {}, generar) {
  const datos = { accion, revision, ...campos };
  return { ...datos, clave: claveDeOperacion(memoria, ruta, datos, generar) };
}

export function erroresDeCampo(error) {
  if (error?.status !== 400 || !error.data || typeof error.data !== "object") return {};
  return Object.fromEntries(Object.entries(error.data).map(([campo, valor]) => [campo, [valor].flat().join(" ")]));
}

// --- Datos fiscales ----------------------------------------------------------

export const CAMPOS_FISCALES = ["cuit_emisor", "punto_venta", "numero_comprobante", "cae", "importe_fiscal", "cbu"];
const sinSeparadores = (valor) => String(valor ?? "").replace(/[-\s]/g, "");
const relleno = (largo) => (valor) => { const v = String(valor ?? "").trim(); return /^\d+$/.test(v) ? v.padStart(largo, "0") : v; };

/** «54.000,50», «54000,5» o «54000.50» → «54000.50». `null` si no es un importe. */
export function normalizarImporte(valor) {
  let texto = String(valor ?? "").trim();
  if (texto.includes(",")) texto = texto.replace(/\./g, "").replace(",", ".");
  if (!/^\d{1,12}(\.\d{1,2})?$/.test(texto)) return null;
  const [entero, decimales = ""] = texto.split(".");
  return `${BigInt(entero)}.${decimales.padEnd(2, "0")}`;
}

const NORMALIZAR = {
  cuit_emisor: sinSeparadores, cbu: sinSeparadores, cae: (v) => String(v ?? "").trim(),
  punto_venta: relleno(5), numero_comprobante: relleno(8),
  importe_fiscal: (v) => normalizarImporte(v) ?? String(v ?? "").trim(),
};
export const cuerpoFiscal = (valores) => Object.fromEntries(CAMPOS_FISCALES.map((c) => [c, NORMALIZAR[c](valores[c])]));

export const importeEditable = (valor) => valor == null ? "" : String(valor).replace(".", ",");

/** Lo guardado; si no hay nada cargado, lo que declaró el afiliado como sugerencia a verificar. */
export function fiscalInicial(ficha) {
  const guardado = ficha.fiscal || {};
  const valores = Object.fromEntries(CAMPOS_FISCALES.map((c) => [c, c === "importe_fiscal" ? importeEditable(guardado[c]) : guardado[c] || ""]));
  const sugeridos = [];
  if (CAMPOS_FISCALES.every((c) => !guardado[c])) {
    const numero = /^\s*(?:\d{1,5}-)?(\d{1,8})\s*$/.exec(ficha.numero_factura || "")?.[1];
    if (numero) { valores.numero_comprobante = numero; sugeridos.push("numero_comprobante"); }
    if (ficha.importe) { valores.importe_fiscal = importeEditable(ficha.importe); sugeridos.push("importe_fiscal"); }
  }
  return { valores, sugeridos };
}

export function hayCambiosFiscales(valores, guardado = {}) {
  const nuevo = cuerpoFiscal(valores);
  const previo = cuerpoFiscal(guardado);
  return CAMPOS_FISCALES.some((c) => nuevo[c] !== previo[c]);
}

const REGLAS_FISCALES = {
  cuit_emisor: [/^\d{11}$/, "Ingresá el CUIT del emisor.", "El CUIT tiene 11 números."],
  punto_venta: [/^(?!0+$)\d{5}$/, "Ingresá el punto de venta.", "Ingresá hasta 5 números, mayor a cero."],
  numero_comprobante: [/^(?!0+$)\d{8}$/, "Ingresá el número de comprobante.", "Ingresá hasta 8 números, mayor a cero."],
  cae: [/^\d{14}$/, "Ingresá el CAE.", "El CAE tiene 14 números."],
  importe_fiscal: [/^(?!0\.00$)\d+\.\d{2}$/, "Ingresá el importe de la factura.", "Ingresá un importe mayor a cero, por ejemplo 48000,00."],
  cbu: [/^\d{22}$/, "Ingresá el CBU de destino.", "El CBU tiene 22 números."],
};
// El dígito verificador de CUIT y CBU lo controla el servidor.
export function erroresFiscales(valores) {
  const cuerpo = cuerpoFiscal(valores);
  return Object.fromEntries(CAMPOS_FISCALES.flatMap((campo) => {
    const [patron, falta, invalido] = REGLAS_FISCALES[campo];
    return patron.test(cuerpo[campo]) ? [] : [[campo, cuerpo[campo] ? invalido : falta]];
  }));
}

export function errorImporteReconocido(valor, maximo) {
  if (!String(valor ?? "").trim()) return "Ingresá el importe reconocido para cerrar la liquidación.";
  const importe = normalizarImporte(valor);
  if (importe === null || importe === "0.00") return "Ingresá un importe mayor a cero, por ejemplo 48000,00.";
  const centavos = (v) => BigInt(v.replace(".", ""));
  return maximo && centavos(importe) > centavos(normalizarImporte(maximo)) ? "No puede superar el importe de la factura." : "";
}

export const terminacionCbu = (cbu) => cbu ? `Terminado en ${String(cbu).slice(-4)}` : "Sin informar";

// --- Bandeja en la URL -------------------------------------------------------

const FILTROS = ["estado", "buscar", "desde", "hasta"];

export function leerFiltros(params) {
  const [estado, buscar, desde, hasta] = FILTROS.map((c) => params.get(c) || "");
  return { estado: Object.hasOwn(ESTADOS, estado) ? estado : "", buscar, desde, hasta, pagina: Math.max(1, Math.trunc(Number(params.get("pagina"))) || 1) };
}

/** Conserva el resto de la query (en particular `financiador`); filtrar vuelve a la página 1. */
export function conFiltros(params, cambios) {
  const nuevos = new URLSearchParams(params);
  if (FILTROS.some((c) => c in cambios)) nuevos.delete("pagina");
  for (const [clave, valor] of Object.entries(cambios)) {
    if (!valor || clave === "pagina" && valor === 1) nuevos.delete(clave);
    else nuevos.set(clave, String(valor));
  }
  return nuevos;
}

export function consultaBandeja({ pagina, ...filtros }) {
  const params = new URLSearchParams(Object.entries(filtros).filter(([, valor]) => valor));
  params.set("page", String(pagina));
  return params.toString();
}
