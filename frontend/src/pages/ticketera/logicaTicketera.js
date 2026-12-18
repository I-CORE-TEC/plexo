// Lógica pura de la Mesa de entradas (sin JSX ni imports de la app: corre con `node --test`).
// El servidor decide qué puede hacer cada persona; acá sólo se arman textos, filtros y validaciones.

const MB = 1024 * 1024;
const TONOS_ESTADO = { recibido: "info", en_analisis: "amber", esperando_dato: "amber", solucionado: "green" };
const mismoId = (a, b) => a != null && b != null && String(a) === String(b);

export const motivosPara = (motivos, tipoId) => tipoId == null || tipoId === ""
  ? []
  : (motivos || []).filter((m) => (m.tipos || []).some((t) => mismoId(t, tipoId)));

function numero(valor) {
  return Number.isInteger(valor) ? String(valor) : valor.toFixed(1).replace(".", ",");
}

export function tamanoLegible(bytes) {
  if (bytes == null || Number.isNaN(Number(bytes))) return "—";
  const b = Number(bytes);
  if (b < 1024) return `${b} B`;
  if (b < MB) return `${numero(Math.round(b / 1024 * 10) / 10)} KB`;
  return `${numero(Math.round(b / MB * 10) / 10)} MB`;
}

const extensionDe = (nombre) => {
  const i = String(nombre || "").lastIndexOf(".");
  return i < 0 ? "" : String(nombre).slice(i + 1).toLowerCase();
};

export function validarAdjuntos(archivos, config) {
  const mensajes = [];
  if (!config) return mensajes;
  const lista = archivos || [];
  if (config.max_por_envio && lista.length > config.max_por_envio) {
    mensajes.push(`Podés adjuntar hasta ${config.max_por_envio} archivos por envío.`);
  }
  const permitidas = (config.extensiones || []).map((e) => String(e).toLowerCase().replace(/^\./, ""));
  for (const archivo of lista) {
    if (config.max_bytes && archivo.size > config.max_bytes) {
      mensajes.push(`«${archivo.name}» supera el límite de ${tamanoLegible(config.max_bytes)} por archivo.`);
    }
    if (permitidas.length && !permitidas.includes(extensionDe(archivo.name))) {
      mensajes.push(`«${archivo.name}» no es un tipo permitido. Podés adjuntar ${permitidas.map((e) => e.toUpperCase()).join(", ")}.`);
    }
  }
  return mensajes;
}

export const tonoEstado = (estado) => TONOS_ESTADO[estado] || "neutral";

export function etiqueta(lista, valor) {
  if (valor == null || valor === "") return "—";
  return (lista || []).find((item) => item.valor === valor)?.etiqueta || valor;
}

export function descripcionEvento(evento, contexto) {
  const estado = (valor) => etiqueta(contexto?.estados, valor);
  switch (evento.tipo) {
    case "alta": return "Ticket creado";
    case "cambio_estado": return `Estado: ${estado(evento.estado_anterior)} → ${estado(evento.estado_nuevo)}`;
    case "derivacion": {
      const desde = evento.area_anterior?.nombre;
      const base = `${desde ? `Derivado de ${desde} a` : "Derivado a"} ${evento.area_nueva?.nombre || "otra área"}`;
      return evento.detalle ? `${base}. ${evento.detalle}` : base;
    }
    case "comentario": return evento.interno ? "Comentario interno agregado" : "Comentario agregado";
    case "adjunto": return evento.detalle ? `Adjunto agregado: ${evento.detalle}` : "Adjunto agregado";
    case "prioridad": return evento.detalle ? `Prioridad: ${evento.detalle}` : "Prioridad modificada";
    default: return evento.tipo;
  }
}

const CLAVES_BANDEJA = ["estado", "area", "prioridad", "desde", "hasta", "search", "tomado", "page", "page_size"];

export function parametrosBandeja(filtros = {}) {
  const params = {};
  for (const clave of CLAVES_BANDEJA) {
    const valor = typeof filtros[clave] === "string" ? filtros[clave].trim() : filtros[clave];
    if (valor !== undefined && valor !== null && valor !== "") params[clave] = valor;
  }
  return params;
}

export function pestanasVisibles(permisos) {
  const claves = ["mios"];
  if ((permisos?.areas || []).length > 0 || permisos?.ve_todas_las_areas) claves.push("bandeja");
  if (permisos?.configurar) claves.push("configuracion");
  return claves;
}

export const areasFiltro = (contexto) => contexto?.permisos?.ve_todas_las_areas
  ? contexto.areas || []
  : contexto?.permisos?.areas || [];

export const areasDerivables = (contexto, areaActualId) =>
  (contexto?.areas || []).filter((area) => !mismoId(area.id, areaActualId));

export const FILTRO_TOMADO = [{ valor: "no", etiqueta: "Sin tomar" }, { valor: "si", etiqueta: "Tomados" }];

/** «Sin tomar» o «Tomado por X» para la lista. */
export const etiquetaTomado = (ticket) => ticket?.tomado_por ? `Tomado por ${ticket.tomado_por.nombre}` : "Sin tomar";

/** Línea del detalle; `formato` convierte el ISO en fecha legible. */
export function textoTomado(ticket, formato) {
  if (ticket?.tomado_por) {
    return ticket.tomado_en ? `Tomado por ${ticket.tomado_por.nombre} el ${formato(ticket.tomado_en)}` : `Tomado por ${ticket.tomado_por.nombre}`;
  }
  return ticket?.en_area_desde ? `Sin tomar · en el área desde ${formato(ticket.en_area_desde)}` : "Sin tomar";
}

// Organización dueña de la mesa de entradas: `{ tipo: "financiador" | "institucion", id }`.
// El tipo es la clave del parámetro (`financiador=5` o `institucion=5`) y de la cache, así
// un financiador y una institución con el mismo id nunca comparten datos ni enlaces.
export const parametrosOrganizacion = (organizacion) => ({ [organizacion.tipo]: organizacion.id });

export const claveOrganizacion = (organizacion) => `${organizacion.tipo}:${organizacion.id}`;

export function consultaOrganizacion(organizacion, extra = {}) {
  const parametros = new URLSearchParams(Object.entries({ ...parametrosOrganizacion(organizacion), ...extra }).map(([k, v]) => [k, String(v)]));
  return parametros.toString();
}

// Nivel de la persona en la mesa de entradas (el servidor lo informa igual para ambos tipos de organización).
export const NIVELES = { admin: "Administración", operador: "Operación", auditor: "Sólo lectura" };
