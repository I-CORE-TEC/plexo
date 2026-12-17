export const MAX_MOTIVOS = 50;
export const MAX_LARGO_MOTIVO = 160;
export const MOTIVOS_INICIALES = ["Urgencia", "Amparo", "Proveedor único", "Producto sin alternativa", "Precio acordado"];

export const normalizarMotivo = (texto) => texto.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
const limpiar = (texto) => texto.trim().slice(0, MAX_LARGO_MOTIVO);

/** Catálogo inicial más lo configurado al abrir, sin repetidos (ignora mayúsculas y tildes). */
export function sugerenciasMotivos(configurados) {
  const vistos = new Set();
  return [...MOTIVOS_INICIALES, ...configurados].filter((motivo) => {
    const clave = normalizarMotivo(motivo);
    if (vistos.has(clave)) return false;
    vistos.add(clave);
    return true;
  });
}

/** Opciones para el buscador: sugerencias filtradas y, al final, «Agregar» si el texto es nuevo. */
export function opcionesMotivos({ sugerencias, seleccionados, busqueda }) {
  const elegidos = new Set(seleccionados.map(normalizarMotivo));
  const texto = limpiar(busqueda);
  const clave = normalizarMotivo(texto);
  const opciones = sugerencias
    .filter((motivo) => !elegidos.has(normalizarMotivo(motivo)) && normalizarMotivo(motivo).includes(clave))
    .map((motivo) => ({ id: motivo, label: motivo, motivo }));
  const existe = sugerencias.some((motivo) => normalizarMotivo(motivo) === clave) || elegidos.has(clave);
  if (texto && !existe) opciones.push({ id: `nuevo:${texto}`, label: `Agregar «${texto}»`, motivo: texto, nuevo: true });
  return opciones;
}

export function agregarMotivo(lista, texto) {
  const motivo = limpiar(texto);
  if (!motivo || lista.length >= MAX_MOTIVOS) return lista;
  if (lista.some((actual) => normalizarMotivo(actual) === normalizarMotivo(motivo))) return lista;
  return [...lista, motivo];
}
