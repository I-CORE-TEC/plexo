// Lógica pura del pedido de compra (#361, #389): sin React para poder probarla con node --test.

/** Pedido listo para el servidor: recupero como booleano, períodos numéricos y sin campos vacíos que no aplican. */
export function cuerpoCompra(compra) {
  const { periodos = [], ...producto } = compra;
  return {
    ...producto,
    tiene_recupero: compra.tiene_recupero === "si",
    amparo_limite: compra.amparo_limite || null,
    ...(compra.diagnostico_sistema ? {} : { diagnostico_codigo: "" }),
    ...(periodos.length ? { periodos: periodos.map((p) => ({ ...p, cantidad: Number(p.cantidad) })) } : {}),
  };
}

/** Recupero obligatorio (R18): sí con resolución, o no. */
export const compraCompleta = (compra) => Boolean(compra.tipo_producto && compra.tiene_recupero
  && (compra.tiene_recupero !== "si" || String(compra.resolucion_recupero || "").trim()));

/** Cuerpo JSON, o FormData si hay oficio o receta en papel para adjuntar. */
export function envioConCompra(entrada, compra, adjuntos = {}) {
  const cuerpo = { ...entrada, compra: cuerpoCompra(compra) };
  const oficio = compra.amparo_limite && adjuntos.oficio;
  const receta = !compra.cuir && adjuntos.receta_papel;
  if (!oficio && !receta) return { multipart: false, cuerpo };
  const datos = new FormData();
  for (const [campo, valor] of Object.entries(cuerpo)) datos.append(campo, campo === "compra" ? JSON.stringify(valor) : valor);
  if (oficio) datos.append("oficio", oficio);
  if (receta) datos.append("receta_papel", receta);
  return { multipart: true, cuerpo: datos };
}
