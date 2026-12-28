// Lógica pura del circuito entre áreas de auditoría: sin React para poder probarla con node --test.

export const AREAS = {
  ingresada: "Ingresada", administrativa: "Auditoría Administrativa", medica: "Auditoría Médica", odontologica: "Auditoría Odontológica",
  servicio_social: "Servicio Social", gerencia: "Gerencia", cierre: "En cierre",
};
export const TIPOS = [["", "Todos los tipos"], ["practica", "Práctica"], ["medicamento", "Medicamento"], ["protesis", "Prótesis"], ["ortesis", "Órtesis"]];
export const DECISIONES = {
  autorizar: "Autorizar", observar: "Observar", rechazar: "Rechazar", derivar_gerencia: "Derivar a Gerencia", integracion: "Derivar a Integración",
};
export const ACCIONES = {
  derivar: "Derivar a otra área", dictaminar: "Dictaminar", resolver_gerencia: "Resolver como Gerencia", cerrar: "Cerrar solicitud",
};

export const textoPlural = (n, singular, plural) => `${n} ${n === 1 ? singular : plural}`;

export const areasBandeja = (circuito) => (circuito?.areas || []).filter((a) => a.bandeja_visible);

/** Destinos para derivar, sin el área donde ya está la solicitud; cada uno con su nombre. */
export function destinosDerivar(circuito, etapa) {
  const nombres = Object.fromEntries((circuito?.areas || []).map((a) => [a.id, a.nombre]));
  return (circuito?.destinos_derivar || [])
    .map((d) => (typeof d === "string" ? { id: d, nombre: nombres[d] || AREAS[d] || d } : { id: d.id, nombre: d.nombre || nombres[d.id] || AREAS[d.id] || d.id }))
    .filter((d) => d.id !== etapa);
}

/** «N solicitudes en el área · X con alerta · Y con plazo vencido», o vacío si faltan los conteos. */
export function resumenArea(conteos) {
  if (!conteos || conteos.con_alerta === undefined) return "";
  const total = Number(conteos.pendiente ?? 0) + Number(conteos.observada ?? 0);
  return `${textoPlural(total, "solicitud", "solicitudes")} en el área · ${conteos.con_alerta ?? 0} con alerta · ${conteos.plazo_area_vencido ?? 0} con plazo vencido`;
}

/** Valida el formulario de dictamen o de resolución de Gerencia en el cliente (el servidor valida de nuevo). */
export function decisionValida(f, cantidadSolicitada) {
  if (!f.decision || !String(f.motivo || "").trim()) return false;
  if (f.decision === "rechazar") return Boolean(f.motivo_rechazo);
  if (f.decision !== "autorizar") return true;
  const cantidad = Number(f.cantidad_aprobada);
  return Number.isInteger(cantidad) && cantidad > 0 && cantidad <= Number(cantidadSolicitada)
    && Boolean(f.vigencia_desde) && Boolean(f.vigencia_hasta) && f.vigencia_desde <= f.vigencia_hasta;
}

/** Cuerpo del POST sin revision ni clave: cantidad y vigencia sólo al autorizar, motivo de lista sólo al rechazar. */
export function cuerpoDecision(f) {
  const cuerpo = { decision: f.decision, motivo: String(f.motivo).trim() };
  if (f.decision === "autorizar") Object.assign(cuerpo, { cantidad_aprobada: Number(f.cantidad_aprobada), vigencia_desde: f.vigencia_desde, vigencia_hasta: f.vigencia_hasta });
  if (f.decision === "rechazar") cuerpo.motivo_rechazo = f.motivo_rechazo;
  return cuerpo;
}

// #389 (R9): medicamentos, prótesis y órtesis van siempre a Auditoría Médica.
export const DESTINOS_COMPRA = ["administrativa", "medica"];
export const destinosSegunProducto = (destinos, esCompra) => (esCompra ? destinos.filter((d) => DESTINOS_COMPRA.includes(d.id)) : destinos);

/** Decisiones del formulario. Para compras, la marca de Gerencia reemplaza a «derivar a Gerencia». */
export function decisionesCircuito(accion, etapa, esCompra) {
  if (accion === "resolver_gerencia") return ["autorizar", "rechazar"];
  return ["autorizar", "observar", "rechazar", ...(esCompra ? [] : ["derivar_gerencia"]), ...(etapa === "servicio_social" ? ["integracion"] : [])];
}

/** Gerencia aprueba lo que dictaminó Auditoría Médica: misma cantidad y vigencia. */
export function valoresGerencia(compraDictaminada) {
  if (!compraDictaminada) return {};
  return { cantidad_aprobada: String(compraDictaminada.cantidad), vigencia_desde: compraDictaminada.vigencia_desde, vigencia_hasta: compraDictaminada.vigencia_hasta };
}
