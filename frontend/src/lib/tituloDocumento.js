// Título de la pestaña: «Sección · Sistema». Función pura para poder probarla
// sin DOM; el Shell la aplica una sola vez para todas las rutas.
export function tituloDocumento(seccion, nombreSistema) {
  const parte = String(seccion ?? "").trim();
  return !parte || parte === nombreSistema ? nombreSistema : `${parte} · ${nombreSistema}`;
}
