// Lógica pura de la pantalla «Parámetros de auditoría» y del formulario de reglas.
export const MAX_MOTIVOS = 50;
export const MAX_LARGO_MOTIVO = 160;
export const AREAS_DICTAMEN = [
  { valor: "medica", etiqueta: "Auditoría Médica" },
  { valor: "odontologica", etiqueta: "Auditoría Odontológica" },
  { valor: "servicio_social", etiqueta: "Servicio Social" },
];
export const RESULTADOS_PREVISTA = {
  nueva: { tone: "green", label: "Nueva" },
  equivalencia: { tone: "blue", label: "Equivalencia" },
  existente: { tone: "gray", label: "Ya cargado" },
  error: { tone: "red", label: "Error" },
};
export const NOMBRE_NOMENCLADOR = "Nomenclador Prestacional Nacional";
export const MAX_FILAS_PREVISTA = 200;

const clave = (texto) => String(texto).trim().toLowerCase();
const entero = (valor) => (/^\d+$/.test(String(valor).trim()) ? Number(valor) : null);
const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;

export function validarParametros(form) {
  const errores = {};
  const rango = (campo, minimo, maximo, texto) => {
    const n = entero(form[campo] ?? "");
    if (n === null || n < minimo || n > maximo) errores[campo] = `${texto}: ingresá un número entero entre ${minimo} y ${maximo}.`;
  };
  rango("vigencia_indicacion_dias", 1, 365, "Vigencia de la indicación");
  rango("vigencia_autorizacion_dias", 1, 365, "Vigencia de la autorización");
  rango("plazo_posteriori_dias_habiles", 0, 30, "Plazo a posteriori");
  for (const [area, valor] of Object.entries(form.plazo_respuesta_areas || {})) {
    const n = entero(valor);
    if (n === null || n < 0 || n > 60) errores[`area:${area}`] = "Ingresá un número entero entre 0 y 60.";
  }
  return errores;
}

export function cuerpoParametros(form) {
  return {
    vigencia_indicacion_dias: Number(form.vigencia_indicacion_dias),
    vigencia_autorizacion_dias: Number(form.vigencia_autorizacion_dias),
    plazo_posteriori_dias_habiles: Number(form.plazo_posteriori_dias_habiles),
    plazo_respuesta_areas: Object.fromEntries(Object.entries(form.plazo_respuesta_areas || {}).map(([area, valor]) => [area, Number(valor)])),
  };
}

export function formularioDesde(datos) {
  return {
    vigencia_indicacion_dias: String(datos.vigencia_indicacion_dias ?? ""),
    vigencia_autorizacion_dias: String(datos.vigencia_autorizacion_dias ?? ""),
    plazo_posteriori_dias_habiles: String(datos.plazo_posteriori_dias_habiles ?? ""),
    plazo_respuesta_areas: Object.fromEntries(Object.entries(datos.plazo_respuesta_areas || {}).map(([area, valor]) => [area, String(valor)])),
  };
}

/** Agrega un motivo a la lista: sin vacíos, sin repetidos (ignora mayúsculas), con tope de largo y cantidad. */
export function agregarMotivo(lista, texto) {
  const motivo = String(texto).trim();
  if (!motivo) return { lista, error: "Escribí un motivo antes de agregarlo." };
  if (motivo.length > MAX_LARGO_MOTIVO) return { lista, error: `Cada motivo admite hasta ${MAX_LARGO_MOTIVO} caracteres.` };
  if (lista.some((item) => clave(item) === clave(motivo))) return { lista, error: "Ese motivo ya está en la lista." };
  if (lista.length >= MAX_MOTIVOS) return { lista, error: `La lista admite hasta ${MAX_MOTIVOS} motivos.` };
  return { lista: [...lista, motivo], error: "" };
}

export function validarMotivos(lista) {
  if (lista.length > MAX_MOTIVOS) return `La lista admite hasta ${MAX_MOTIVOS} motivos.`;
  const vistos = new Set();
  for (const item of lista) {
    const motivo = String(item).trim();
    if (!motivo) return "Hay un motivo vacío.";
    if (motivo.length > MAX_LARGO_MOTIVO) return `Cada motivo admite hasta ${MAX_LARGO_MOTIVO} caracteres.`;
    if (vistos.has(clave(motivo))) return "Hay motivos repetidos.";
    vistos.add(clave(motivo));
  }
  return "";
}

export function estadoContrato(contrato) {
  if (contrato.activo === false) return { tone: "gray", label: "Inactivo" };
  return contrato.vigente ? { tone: "green", label: "Vigente" } : { tone: "amber", label: "Vencido" };
}

export function resumenImportacion(resumen) {
  const { nuevas = 0, equivalencias = 0, existentes = 0, errores = 0 } = resumen || {};
  const partes = [plural(nuevas, "nueva", "nuevas"), plural(equivalencias, "equivalencia", "equivalencias"), plural(existentes, "ya cargada", "ya cargadas")];
  return `${partes.join(", ")}; ${errores ? `${plural(errores, "fila con error", "filas con error")}` : "sin errores"}.`;
}

export function puedeImportar({ vista, admin, version }) {
  return Boolean(admin && vista?.resumen && vista.resumen.errores === 0 && String(version || "").trim());
}

export function etiquetaArea(area) {
  return AREAS_DICTAMEN.find((item) => item.valor === (area || "medica"))?.etiqueta || area;
}

/** Texto de la columna «Cobertura» de una regla; vacío si no requiere autorización. */
export function etiquetaDictamen(regla) {
  if (!regla.requiere_autorizacion) return "";
  return regla.sin_dictamen ? "Dictamen: Administrativa" : `Dictamen: ${etiquetaArea(regla.area_dictamen)}`;
}

export const MIN_BUSQUEDA = 2;

/** Agrega la prestación a la selección o la quita si ya estaba (por id). */
export function alternarPrestacion(seleccion, prestacion) {
  return seleccion.some((p) => p.id === prestacion.id) ? seleccion.filter((p) => p.id !== prestacion.id) : [...seleccion, prestacion];
}
