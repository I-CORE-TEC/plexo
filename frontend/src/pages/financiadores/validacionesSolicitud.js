// Lógica pura de las validaciones a la fecha de solicitud (#386): sin React para probarla con node --test.

export const AREAS_PROFESIONALES = ["medica", "odontologica", "servicio_social"];
export const MENSAJE_SOLO_GERENCIA = "Prestación capitada sin rechazo conformado: sólo Gerencia puede liberarla.";
export const NOTA_ADVERTENCIAS = "Las validaciones advierten, no deciden: para seguir con una advertencia indicá el motivo.";

const ETIQUETAS_NIVEL = { ok: "Cumple", advertencia: "Advertencia", error: "No cumple", info: "Informativo" };

/** Texto del nivel: se muestra siempre, para que no dependa sólo del color. */
export const etiquetaNivel = (nivel) => ETIQUETAS_NIVEL[nivel] || ETIQUETAS_NIVEL.info;

// `destino` es el id de un área o "aprobar" (aprobación en un solo paso, que sigue la misma regla que un área profesional).
const esProfesional = (destino) => destino === "aprobar" || AREAS_PROFESIONALES.includes(destino);

export const requiereMotivoAdvertencia = (validaciones, destino) => Number(validaciones?.advertencias) > 0 && esProfesional(destino);

export const bloqueadoSoloGerencia = (validaciones, destino) => Boolean(validaciones?.solo_gerencia) && esProfesional(destino);

/** Quita las áreas profesionales cuando la prestación sólo puede liberarla Gerencia. */
export const destinosPermitidos = (destinos, validaciones) => (validaciones?.solo_gerencia ? destinos.filter((d) => !AREAS_PROFESIONALES.includes(d.id)) : destinos);

export const motivoAdvertenciaCompleto = (validaciones, destino, motivo) => !requiereMotivoAdvertencia(validaciones, destino) || Boolean(String(motivo ?? "").trim());

/** Fragmento del cuerpo del POST: el motivo recortado sólo cuando el servidor lo exige. */
export const cuerpoMotivoAdvertencia = (validaciones, destino, motivo) => (requiereMotivoAdvertencia(validaciones, destino) ? { motivo_advertencia: String(motivo).trim() } : {});
