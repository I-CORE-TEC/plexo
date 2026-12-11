// Lógica pura de la pantalla de configuración de la Ticketera (sin React ni `@/`).

const porNombre = (a, b) => String(a.nombre ?? "").localeCompare(String(b.nombre ?? ""), "es", { sensitivity: "base" });

/** Id del USUARIO de una persona ofrecida por `/api/ticketera/usuarios/`. */
export const idUsuario = (miembro) => miembro.usuario;

/** Personas que todavía no integran el área, por nombre (el servidor ya devuelve solo activas). */
export function miembrosDisponibles(miembros, integrantes) {
  const usados = new Set((integrantes || []).map((i) => String(i.usuario)));
  return (miembros || [])
    .filter((m) => !usados.has(String(idUsuario(m))))
    .sort(porNombre);
}

export function formularioArea(area) {
  if (!area) return { nombre: "", activa: true, integrantes: [] };
  return {
    nombre: area.nombre ?? "",
    activa: area.activa !== false,
    integrantes: (area.integrantes || []).map((i) => ({ ...i, referente: Boolean(i.referente) })),
  };
}

/** Cuerpo de alta y de PATCH: el conjunto completo de integrantes reemplaza al anterior. */
export function cuerpoArea(f) {
  return {
    nombre: String(f.nombre ?? "").trim(),
    activa: Boolean(f.activa),
    integrantes: (f.integrantes || []).map((i) => ({ usuario: i.usuario, referente: Boolean(i.referente) })),
  };
}

export function validarArea(f) {
  const errores = {};
  if (!String(f.nombre ?? "").trim()) errores.nombre = "Ingresá el nombre del área.";
  return errores;
}

export const puedeDesactivarArea = (area) => !area?.es_mesa_entradas;

export function formularioMotivo(motivo) {
  if (!motivo) return { nombre: "", tipos: [], area_destino: "", activo: true };
  return {
    nombre: motivo.nombre ?? "",
    tipos: [...(motivo.tipos || [])],
    area_destino: motivo.area_destino == null ? "" : String(motivo.area_destino),
    activo: motivo.activo !== false,
  };
}

export function cuerpoMotivo(f) {
  return {
    nombre: String(f.nombre ?? "").trim(),
    tipos: [...new Set((f.tipos || []).map(Number))].sort((a, b) => a - b),
    area_destino: Number(f.area_destino),
    activo: Boolean(f.activo),
  };
}

export function validarMotivo(f) {
  const errores = {};
  if (!String(f.nombre ?? "").trim()) errores.nombre = "Ingresá el nombre del motivo.";
  if (!(f.tipos || []).length) errores.tipos = "Elegí al menos un tipo de solicitante.";
  if (f.area_destino === "" || f.area_destino == null) errores.area_destino = "Elegí el área destino.";
  return errores;
}

export const puedeEditarActivoMotivo = (motivo) => !motivo?.es_otros;

/** Áreas activas por nombre; conserva la actual de un motivo aunque se haya desactivado. */
export function areasDestino(areas, actual) {
  return (areas || [])
    .filter((a) => a.activa !== false || (actual != null && actual !== "" && String(a.id) === String(actual)))
    .sort(porNombre);
}
