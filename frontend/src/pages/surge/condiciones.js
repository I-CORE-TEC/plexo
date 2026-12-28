export const operadores = {
  texto: ["es", "no_es"], numero: ["eq", "ne", "gt", "ge", "lt", "le"],
  seleccion: ["es", "no_es", "es_alguno"], multiple: ["incluye", "no_incluye", "incluye_alguno"],
  fecha: ["es", "anterior", "posterior", "edad_menor", "edad_mayor", "edad_igual", "edad_entre"],
  archivo: ["adjuntado", "no_adjuntado"],
};
export const sinValor = ["completo", "vacio", "adjuntado", "no_adjuntado"];
export const reglasDe = condicion => condicion?.reglas ?? (condicion ? [condicion] : []);
export const canalDe = (fila, paso) => paso?.canal && paso.canal !== "ambos" ? paso.canal : fila.canal || "ambos";

function cumple({ op = "es", valor }, dato) {
  if (dato == null || !String(dato).trim()) return op === "vacio" || op === "no_adjuntado";
  if (sinValor.includes(op)) return op === "completo" || op === "adjuntado";
  if (op.startsWith("edad_")) {
    const [a, m, d] = dato.split("-").map(Number);
    const [hoy, mes, anio] = new Intl.DateTimeFormat("es-AR", {
      timeZone: "America/Argentina/Buenos_Aires", day: "2-digit", month: "2-digit", year: "numeric",
    }).format(new Date()).split("/").map(Number);
    const edad = anio - a - Number(mes < m || (mes === m && hoy < d));
    if (op === "edad_entre") return edad >= +valor[0] && edad <= +valor[1];
    return op === "edad_igual" ? edad === +valor : op === "edad_menor" ? edad < +valor : edad > +valor;
  }
  switch (op) {
    case "es": return String(dato) === valor;
    case "no_es": return String(dato) !== valor;
    case "es_alguno": return valor.includes(dato);
    case "incluye": return dato.includes(valor);
    case "no_incluye": return !dato.includes(valor);
    case "incluye_alguno": return valor.some(v => dato.includes(v));
    case "anterior": return dato < valor;
    case "posterior": return dato > valor;
    case "eq": return +dato === +valor;
    case "ne": return +dato !== +valor;
    case "ge": return +dato >= +valor;
    case "gt": return +dato > +valor;
    case "le": return +dato <= +valor;
    case "lt": return +dato < +valor;
    default: return false;
  }
}

export function visible(condicion, respuestas) {
  if (!condicion) return true;
  return reglasDe(condicion)[condicion.modo === "alguna" ? "some" : "every"](regla => {
    const dato = respuestas.get(regla.campo);
    if (!regla.filas) return cumple(regla, dato);
    const filas = Array.isArray(dato) ? dato : [];
    if (regla.filas === "todas") return filas.length > 0 && filas.every(d => cumple(regla, d));
    return filas.some(d => cumple(regla, d)) === (regla.filas === "alguna");
  });
}
