// Helpers puros (Node) que usa vite.config.js para completar index.html según el
// perfil de cliente. Viven aparte para poder probarlos sin Vite.
import { PERFILES, PERFIL_BASE } from "./perfiles.js";

const escapar = (t) => t.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

// Favicon por defecto: la inicial del nombre sobre el color de marca de Plexo.
export function faviconGenerado(nombre) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="16" fill="#079B9D"/><text x="32" y="34" fill="#fff" font-family="Arial, sans-serif" font-size="36" font-weight="700" text-anchor="middle" dominant-baseline="middle">${escapar(nombre.charAt(0))}</text></svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}

function enlacesDeFuentes(perfil) {
  // La landing comercial conserva el tema base y usa Inter, así que un build con
  // tema carga las fuentes base y después las del tema (sin duplicar).
  const hojas = [...new Set([...PERFILES[PERFIL_BASE].fuentes, ...perfil.fuentes])];
  return hojas.map((href) => `<link href="${href}" rel="stylesheet" />`).join("\n    ");
}

export function aplicarIdentidadAlHtml(html, { perfil, nombre, favicon }) {
  let out = html
    .replaceAll("%NOMBRE_SISTEMA%", escapar(nombre))
    .replaceAll("%FAVICON_SISTEMA%", favicon)
    .replaceAll("%FUENTES_TEMA%", enlacesDeFuentes(perfil));
  if (perfil.tema !== PERFIL_BASE) {
    out = out.replace('<html lang="es">', `<html lang="es" data-tema="${perfil.tema}">`);
  }
  return out;
}

// La landing comercial (Presentacion.jsx) no debe cambiar y no se edita (#326):
// sus imports de identidad se fijan en build a las variantes base.
export function resolverImportLanding(source, importer) {
  if (!importer) return null;
  if (!importer.replaceAll("\\", "/").endsWith("/src/pages/Presentacion.jsx")) return null;
  // El alias «@» de Vite se aplica antes que los plugins, así que el import puede
  // llegar como «@/lib/marca» o ya resuelto a «<raíz>/src/lib/marca(.js)».
  const destino = source.replaceAll("\\", "/").replace(/\.jsx?$/, "");
  if (destino === "@/lib/marca" || destino.endsWith("/src/lib/marca")) return "@/lib/marcaBase";
  if (destino === "@/components/Logo" || destino.endsWith("/src/components/Logo")) return "@/components/LogoBase";
  return null;
}
