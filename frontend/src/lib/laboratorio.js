/**
 * Cómo se escriben y se leen los números de un resultado de laboratorio (#515).
 *
 * Se trabaja con el texto decimal que manda el servidor: pasarlo a `Number`
 * redondea, y en un resultado clínico el número que se ve es el que se informó.
 */

/** «5.400000» → «5,4». Vacío si no hay valor. */
export function decimal(valor) {
  if (valor === null || valor === undefined || valor === "") return "";
  const s = String(valor);
  return (s.includes(".") ? s.replace(/0+$/, "").replace(/\.$/, "") : s).replace(".", ",");
}

/**
 * Lo que se tipeó, como decimal para la API.
 *
 * «150.000» se rechaza: puede ser ciento cincuenta o ciento cincuenta mil, y
 * adivinar cambia el resultado por mil.
 */
export function leerDecimal(texto) {
  const s = String(texto || "").trim();
  if (!s) return { valor: null };
  if (/^-?\d{1,3}(\.\d{3})+(,\d+)?$/.test(s)) {
    return { error: `Escribí el número sin puntos de miles y con coma para los decimales. «${s}» se puede leer de dos formas.` };
  }
  if (!/^-?\d+([.,]\d{1,6})?$/.test(s)) return { error: "Escribí sólo el número, con coma para los decimales (hasta seis)." };
  return { valor: s.replace(",", ".") };
}

export const valorDe = (r) =>
  r.valor_numerico !== null ? `${r.comparador || ""}${decimal(r.valor_numerico)}` : r.valor_texto;

export function rangoDe(r) {
  if (r.rango_texto) return r.rango_texto;
  const [min, max] = [decimal(r.rango_minimo), decimal(r.rango_maximo)];
  if (min && max) return `${min} a ${max}`;
  if (min) return `desde ${min}`;
  return max ? `hasta ${max}` : "";
}

/**
 * El desvío siempre se dice con palabras y símbolo, no sólo con color.
 * `null` es «no se sabe», que no es lo mismo que «dentro del rango».
 */
export const DESVIO = {
  alto: { marca: "↑", texto: "Alto" },
  bajo: { marca: "↓", texto: "Bajo" },
  alterado: { marca: "!", texto: "Alterado" },
};
