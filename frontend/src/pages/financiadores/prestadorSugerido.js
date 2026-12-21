// Lógica pura de la elección de prestador (#387) y del texto del comprobante.
export const MOTIVO_OTRO = "Otro";

/** Insignias de un prestador sugerido: el primero es el recomendado; "En la zona" según el servidor. */
export function etiquetasPrestador(prestador, indice) {
  return [...(indice === 0 ? ["Sugerido"] : []), ...(prestador?.en_zona ? ["En la zona"] : [])];
}

/** Elegir el primero no pide motivo; cualquier otro exige uno, y "Otro" exige además texto. */
export function motivoEleccionValido(posicion, motivo, texto) {
  if (posicion === 0) return true;
  if (!String(motivo || "").trim()) return false;
  return motivo !== MOTIVO_OTRO || Boolean(String(texto || "").trim());
}

export function formatoArancel(valor) {
  const numero = Number(valor);
  if (valor === null || valor === undefined || valor === "" || !Number.isFinite(numero)) return "—";
  return new Intl.NumberFormat("es-AR", { style: "currency", currency: "ARS" }).format(numero).replace(/\u00a0/g, " ");
}

export function cuerpoEleccion({ revision, institucion, posicion, motivo, texto, clave }) {
  const cuerpo = { revision, institucion, clave };
  if (posicion === 0) return cuerpo;
  cuerpo.motivo = motivo;
  if (motivo === MOTIVO_OTRO) cuerpo.texto = String(texto || "").trim();
  return cuerpo;
}

export function textoComprobante(comprobante) {
  if (!comprobante) return "";
  return comprobante.tipo === "negativa" ? "Nota de negativa" : `Comprobante ${comprobante.numero}`.trim();
}
