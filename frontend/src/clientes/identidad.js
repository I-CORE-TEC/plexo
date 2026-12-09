// Assets visuales por perfil de cliente (clave = id de `perfiles.js`).
// Aparte de `perfiles.js` porque importa SVGs vía Vite y ese módulo también corre en Node.
// El isotipo es opcional: sin él, `Logo` usa la inicial sobre el verde de Plexo.
import plexoColor from "@/assets/marca/plexo-color.svg";
import plexoBlanco from "@/assets/marca/plexo-blanco.svg";
import ostelLogoClaro from "./ostel/logo-horizontal-claro.svg";
import ostelLogoOscuro from "./ostel/logo-horizontal-oscuro.svg";
import ostelIsotipoClaro from "./ostel/isotipo-magenta.svg";
import ostelIsotipoOscuro from "./ostel/isotipo-oscuro-magenta400.svg";

// logoClaro: para fondos claros; logoOscuro: para fondos oscuros.
const IDENTIDADES = {
  plexo: { logoClaro: plexoColor, logoOscuro: plexoBlanco, isotipoClaro: null, isotipoOscuro: null },
  ostel: {
    logoClaro: ostelLogoClaro,
    logoOscuro: ostelLogoOscuro,
    isotipoClaro: ostelIsotipoClaro,
    isotipoOscuro: ostelIsotipoOscuro,
  },
};

export function identidadDe(id) {
  const identidad = IDENTIDADES[id];
  if (!identidad) throw new Error(`Sin identidad visual para el perfil "${id}".`);
  return identidad;
}
