/**
 * `/api/estado/` lo leen administradores y operación (decisión del dueño,
 * tramo 4b, AUD-039 P4): rol admin (`config_institucional`) en alguna
 * institución, gobierno de plataforma o superusuario. El tablero sólo lo
 * consulta si quien mira puede verlo, así el resto no dispara un 403 por minuto.
 */
export function puedeVerEstadoProcesos(user) {
  if (!user) return false;
  if (user.is_superuser) return true;
  const caps = Object.values(user.capacidades_por_institucion || {}).flat();
  return caps.includes("config_institucional") || caps.includes("gobierno_plataforma");
}
