import { FILTROS_LEGACY_PADRON, obtenerColumnasPadron } from "../components/financiadores/padronTablaEstado.js";

const tieneFiltroPadron = (key) => ["plan", "estado", "derecho", "documento", ...FILTROS_LEGACY_PADRON].includes(key) || key.startsWith("flt_");
const criteriosExplicitos = new Set(["plan", "estado", "derecho", "documento", "search", "ordering", "page", "page_size", "columnas", ...FILTROS_LEGACY_PADRON]);

export function crearVistaPadron(parametros) {
  const filtros = {};
  for (const [key, value] of parametros) {
    if (tieneFiltroPadron(key) && value !== "") filtros[key] = value;
  }
  return { columnas: obtenerColumnasPadron(parametros), filtros };
}

export function tieneCriteriosExplicitos(parametros) {
  return [...parametros.keys()].some((key) => criteriosExplicitos.has(key) || key.startsWith("flt_"));
}

export function aplicarVistaPadron(parametros, vista) {
  const nuevos = new URLSearchParams(parametros);
  for (const key of [...nuevos.keys()]) {
    if (key === "columnas" || tieneFiltroPadron(key)) nuevos.delete(key);
  }
  if (Array.isArray(vista?.columnas) && vista.columnas.length) nuevos.set("columnas", vista.columnas.join(","));
  for (const [key, value] of Object.entries(vista?.filtros || {})) {
    if (tieneFiltroPadron(key) && typeof value === "string" && value !== "") nuevos.set(key, value);
  }
  return nuevos;
}
