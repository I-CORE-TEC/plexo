// Perfiles de cliente: qué tema, fuentes, favicon e identidad usa cada build.
// Se elige en build con VITE_CLIENTE (ver docs/TEMAS-POR-CLIENTE.md).
//
// Módulo de datos puro: lo importan tanto vite.config.js (Node) como la app, por
// eso no usa import.meta.env, ni imports de assets, ni fs.

// Perfil que aplica cuando VITE_CLIENTE no está definida: Plexo, sin cambios.
export const PERFIL_BASE = "plexo";

export const PERFILES = Object.freeze({
  plexo: Object.freeze({
    id: "plexo",
    nombre: "PLEXO",
    tema: "plexo",
    fuentes: ["https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500&display=swap"],
    favicon: null,
    dial: false,
  }),
  ostel: Object.freeze({
    id: "ostel",
    nombre: "OSTEL",
    tema: "ostel",
    // El kit lista Plex Sans 400/500/600; se carga también 700 porque las pantallas
    // de Plexo usan font-bold y sin ese peso el navegador sintetizaría la negrita.
    fuentes: ["https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600;700&display=swap"],
    favicon: "src/clientes/ostel/favicon.svg",
    dial: true,
  }),
});

// Devuelve el perfil de `valor` (el contenido de VITE_CLIENTE). Vacío → perfil base.
// Un valor desconocido lanza: el build debe fallar a la vista, no caer en otro tema.
export function resolverPerfil(valor) {
  const clave = typeof valor === "string" ? valor.trim() : "";
  if (!clave) return PERFILES[PERFIL_BASE];
  // hasOwnProperty y no Object.hasOwn: este módulo también corre en el navegador
  // y el target de Vite incluye Safari 14, que no tiene Object.hasOwn.
  if (Object.prototype.hasOwnProperty.call(PERFILES, clave)) return PERFILES[clave];
  throw new Error(
    `VITE_CLIENTE="${clave}" no corresponde a ningún perfil de cliente. Perfiles disponibles: ${Object.keys(PERFILES).join(", ")}.`,
  );
}
