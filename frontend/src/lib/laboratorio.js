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

const SUPERINDICES = "⁰¹²³⁴⁵⁶⁷⁸⁹";
/**
 * La unidad como se lee en un informe. Sólo para mostrar: se guarda y se compara
 * la original. «10*6/uL» al lado de «4,1» se lee como otro número.
 */
export const unidadDe = (unidad) => (unidad || "")
  .replace(/^10[*^](\d+)/, (_, n) => `×10${[...n].map((d) => SUPERINDICES[d]).join("")}`).replace(/\/uL$/, "/µL")
  .replace("[IU]", "UI").replace(/^\{(.+)\}$/, "$1");

export const valorDe = (r) =>
  r.valor_numerico !== null ? `${r.comparador || ""}${decimal(r.valor_numerico)}` : r.valor_texto;

/**
 * Un rango numérico escrito con punto, con la misma coma que usan los valores.
 * «150.000 - 450.000» puede llevar puntos de miles: queda como lo mandó el laboratorio.
 */
const MILES = /^[1-9]\d{0,2}\.\d{3}$/;
const conMiles = (rango) => {
  const cifras = rango.match(/\d+(?:[.,]\d+)?/g) || [];
  // pH «7.350-7.450», densidad «1.005-1.030»: mismo criterio que `_con_miles` en el servidor.
  if (cifras.length === 2 && /^(\d\.)\d{3}\|\1\d{3}$/.test(cifras.join("|")) && cifras.some((c) => !c.endsWith("00"))) return false;
  return cifras.some((c) => MILES.test(c)) && !cifras.some((c) => /[.,]/.test(c) && !MILES.test(c));
};
export const conComa = (rango) => (/^[<>=\d.,\s–-]+$/.test(rango) && !conMiles(rango) ? rango.replace(/(\d)\.(\d)/g, "$1,$2") : rango);

export function rangoDe(r) {
  if (r.rango_texto) return conComa(r.rango_texto);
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
const CRITICO = {
  alto: { marca: "↑↑", texto: "Crítico alto" },
  bajo: { marca: "↓↓", texto: "Crítico bajo" },
  alterado: { marca: "!!", texto: "Crítico" },
};

/** Cómo se avisa el desvío. «Crítico» sólo si lo marcó el laboratorio. */
export const desvioDe = (r) => (r.critico ? CRITICO : DESVIO)[r.fuera_de_rango] || null;

const MUESTRAS = { "Ser/Plas": "suero o plasma", Bld: "sangre", PPP: "plasma", Urine: "orina" };
export const muestraDe = (codigo) => MUESTRAS[codigo.muestra] || codigo.muestra;
