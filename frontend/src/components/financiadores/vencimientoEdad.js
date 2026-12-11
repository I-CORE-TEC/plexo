// Vencimiento por edad (PARIENTE.VENCE). Sólo informa: la baja sale del archivo
// del financiador. Devuelve null cuando no hay nada que avisar.
const fecha = (iso) => String(iso).split("-").reverse().join("/");

export function avisoVencimientoEdad(v) {
  if (!v || (v.estado !== "proximo" && v.estado !== "vencido")) return null;
  const titulo = v.estado === "vencido" ? "Vencido por edad" : "Próximo a vencer por edad";
  const detalle = [v.vence ? `${v.estado === "vencido" ? "desde" : "el"} ${fecha(v.vence)}` : null, v.motivo ? `motivo ${v.motivo}` : null].filter(Boolean).join(" · ");
  return { tono: v.estado === "vencido" ? "error" : "amber", titulo, detalle, texto: detalle ? `${titulo} (${detalle})` : titulo };
}

// Cambio de titular: vencimiento puntual de 3 meses para el grupo familiar.
// Sólo informa; no termina la afiliación. `iso` es YYYY-MM-DD o vacío.
export function avisoCambioTitular(iso, hoy = new Date()) {
  if (!iso) return null;
  const hoyIso = `${hoy.getFullYear()}-${String(hoy.getMonth() + 1).padStart(2, "0")}-${String(hoy.getDate()).padStart(2, "0")}`;
  const vencido = String(iso) <= hoyIso;
  const titulo = vencido ? "Vencido por cambio de titular" : "Vence por cambio de titular";
  const detalle = `${vencido ? "desde" : ""} ${fecha(iso)}`.trim();
  return { tono: vencido ? "error" : "amber", titulo, detalle, texto: vencido ? `${titulo} (${detalle})` : `${titulo}: ${fecha(iso)}` };
}
