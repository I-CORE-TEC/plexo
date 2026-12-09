// Nombre visible del producto. Cambia seguido mientras se define la marca, por eso
// sale de `VITE_NOMBRE_SISTEMA` y no está escrito en las pantallas. Vite lo
// incrusta en el build: cambiarlo exige volver a construir el frontend.
// Sin override, toma el nombre del perfil de cliente (`VITE_CLIENTE`).
// Ver docs/NOMBRE-DEL-SISTEMA.md y docs/TEMAS-POR-CLIENTE.md.
import { resolverPerfil } from "@/clientes/perfiles";

export const PERFIL = resolverPerfil(import.meta.env.VITE_CLIENTE);
export const NOMBRE_SISTEMA = import.meta.env.VITE_NOMBRE_SISTEMA?.trim() || PERFIL.nombre;
