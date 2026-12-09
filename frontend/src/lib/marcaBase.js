// Nombre del producto sin perfil de cliente. Lo usa solo la landing comercial
// (vite.config.js le redirige `@/lib/marca` en build) para que nunca cambie con el
// perfil elegido en `VITE_CLIENTE`.
export const NOMBRE_SISTEMA = import.meta.env.VITE_NOMBRE_SISTEMA?.trim() || "PLEXO";
