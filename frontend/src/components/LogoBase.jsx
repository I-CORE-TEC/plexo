import { NOMBRE_SISTEMA } from "@/lib/marcaBase";
import { identidadDe } from "@/clientes/identidad";
import { crearLogos } from "./Logo";

// Marca de Plexo fija. Solo la importa la landing comercial (Presentacion.jsx), a
// través de la redirección de build en vite.config.js: así la landing no cambia
// con el perfil de cliente (#326).
export const { LogoMark, LogoFull, Logo } = crearLogos({
  nombre: NOMBRE_SISTEMA,
  nombreLogo: "PLEXO",
  identidad: identidadDe("plexo"),
});
