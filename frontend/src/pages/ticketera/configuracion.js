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
  if (!area) return { nombre: "", activa: true, integrantes: [], roles: [] };
  return {
    nombre: area.nombre ?? "",
    activa: area.activa !== false,
    roles: (area.roles || []).map((r) => ({ nombre: r.nombre ?? "", coordinador: Boolean(r.coordinador) })),
    integrantes: (area.integrantes || []).map((i) => ({ ...i, referente: Boolean(i.referente), rolArea: i.rol_area || "" })),
  };
}

const nombreRol = (r) => String(r.nombre ?? "").trim();
const claveRol = (r) => nombreRol(r).toLocaleLowerCase("es");

/** Cuerpo de alta y de PATCH: el conjunto completo de roles e integrantes reemplaza al anterior. */
export function cuerpoArea(f) {
  return {
    nombre: String(f.nombre ?? "").trim(),
    activa: Boolean(f.activa),
    roles: (f.roles || []).map((r) => ({ nombre: nombreRol(r), coordinador: Boolean(r.coordinador) })),
    integrantes: (f.integrantes || []).map((i) => ({
      usuario: i.usuario,
      referente: Boolean(i.referente),
      rol_area: String(i.rolArea ?? "").trim() || null,
    })),
  };
}

export function validarArea(f) {
  const errores = {};
  if (!String(f.nombre ?? "").trim()) errores.nombre = "Ingresá el nombre del área.";
  const roles = f.roles || [];
  if (roles.some((r) => !nombreRol(r))) errores.roles = "Cada rol necesita un nombre.";
  else if (new Set(roles.map(claveRol)).size !== roles.length) errores.roles = "Los nombres de los roles no se pueden repetir.";
  else if (roles.filter((r) => r.coordinador).length > 1) errores.roles = "Solo un rol puede ser el coordinador.";
  if (!errores.roles) {
    const existentes = new Set(roles.map(nombreRol));
    if ((f.integrantes || []).some((i) => String(i.rolArea ?? "").trim() && !existentes.has(String(i.rolArea).trim()))) {
      errores.integrantes = "Hay integrantes con un rol que ya no existe en el área.";
    }
  }
  return errores;
}

// Ojo: `rol` es el rol de acceso de la persona (admin, etc.); el rol de área vive en `rolArea` (API: `rol_area`).
/** Marca un único rol como coordinador (o ninguno si se desmarca). */
export const marcarCoordinador = (roles, indice, coordinador) =>
  roles.map((r, i) => ({ ...r, coordinador: coordinador && i === indice }));

/** Renombra un rol y arrastra a los integrantes que lo tenían asignado. */
export function renombrarRol(f, indice, nombre) {
  const anterior = f.roles[indice]?.nombre;
  return {
    ...f,
    roles: f.roles.map((r, i) => (i === indice ? { ...r, nombre } : r)),
    integrantes: f.integrantes.map((i) => (anterior && i.rolArea === anterior ? { ...i, rolArea: nombre } : i)),
  };
}

/** Quita un rol; sus integrantes quedan «Sin rol». */
export function quitarRol(f, indice) {
  const anterior = f.roles[indice]?.nombre;
  return {
    ...f,
    roles: f.roles.filter((_, i) => i !== indice),
    integrantes: f.integrantes.map((i) => (anterior && i.rolArea === anterior ? { ...i, rolArea: "" } : i)),
  };
}

export const DIAS_ALERTA_MAX = 365;

/** Valor del campo «días» → entero 0..365 o error. */
export function validarDiasAlerta(valor) {
  const texto = String(valor ?? "").trim();
  if (!/^\d+$/.test(texto) || Number(texto) > DIAS_ALERTA_MAX) {
    return { error: `Ingresá un número entero entre 0 y ${DIAS_ALERTA_MAX}.` };
  }
  return { dias: Number(texto) };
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
