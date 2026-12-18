import { api } from "./client";
import { filasDe } from "./financiadores";
import { query } from "./queries";
import { claveOrganizacion, parametrosOrganizacion } from "@/pages/ticketera/logicaTicketera";

// Contrato S29 (docs de la épica #345). Las rutas son relativas a la base `/api` del cliente.
// `organizacion` = `{ tipo: "financiador" | "institucion", id }`: la misma API sirve a ambas.
export const claveTicketera = (usuarioId, organizacion, ...resto) => ["ticketera", usuarioId, claveOrganizacion(organizacion), ...resto];

export const obtenerContexto = (organizacion) => api.get(`/ticketera/contexto/${query(parametrosOrganizacion(organizacion))}`);

export const listarTickets = (organizacion, params = {}) => api.get(`/ticketera/tickets/${query({ ...parametrosOrganizacion(organizacion), ...params })}`);

const CAMPOS_ALTA = ["tipo_solicitante", "motivo", "descripcion", "solicitante_nombre", "solicitante_identificacion", "solicitante_contacto", "canal"];

function agregar(form, clave, valor) {
  if (valor === undefined || valor === null || valor === "") return;
  form.append(clave, String(valor));
}

export function crearTicket(organizacion, datos, archivos = []) {
  const form = new FormData();
  for (const [clave, valor] of Object.entries(parametrosOrganizacion(organizacion))) form.append(clave, String(valor));
  for (const campo of CAMPOS_ALTA) agregar(form, campo, datos[campo]);
  for (const archivo of archivos) form.append("archivos", archivo);
  return api.multipart("/ticketera/tickets/", form);
}

export const obtenerTicket = (id) => api.get(`/ticketera/tickets/${id}/`);

export function accionTicket(id, accion, body = {}, archivos = []) {
  const ruta = `/ticketera/tickets/${id}/${accion}/`;
  if (!archivos.length) return api.post(ruta, body);
  const form = new FormData();
  for (const [clave, valor] of Object.entries(body)) agregar(form, clave, valor);
  for (const archivo of archivos) form.append("archivos", archivo);
  return api.multipart(ruta, form);
}

export const descargarAdjunto = (adjunto) => api.download(`/ticketera/adjuntos/${adjunto.id}/descargar/`, adjunto.nombre);

async function todasLasFilas(ruta) {
  const filas = [];
  for (let page = 1; ; page += 1) {
    const data = await api.get(`${ruta}${ruta.includes("?") ? "&" : "?"}page=${page}`);
    filas.push(...filasDe(data));
    if (Array.isArray(data) || !data?.next) return filas;
  }
}

export const listarAreas = (organizacion) => todasLasFilas(`/ticketera/areas/${query(parametrosOrganizacion(organizacion))}`);
export const crearArea = (organizacion, body) => api.post(`/ticketera/areas/${query(parametrosOrganizacion(organizacion))}`, { ...parametrosOrganizacion(organizacion), ...body });
export const actualizarArea = (id, body) => api.patch(`/ticketera/areas/${id}/`, body);

export const listarMotivos = (organizacion) => todasLasFilas(`/ticketera/motivos/${query(parametrosOrganizacion(organizacion))}`);
export const crearMotivo = (organizacion, body) => api.post(`/ticketera/motivos/${query(parametrosOrganizacion(organizacion))}`, { ...parametrosOrganizacion(organizacion), ...body });
export const actualizarMotivo = (id, body) => api.patch(`/ticketera/motivos/${id}/`, body);

export const usuariosTicketera = async (organizacion) => filasDe(await api.get(`/ticketera/usuarios/${query(parametrosOrganizacion(organizacion))}`));

export const obtenerParametros = (organizacion) => api.get(`/ticketera/parametros/${query(parametrosOrganizacion(organizacion))}`);
export const guardarParametros = (organizacion, body) => api.post(`/ticketera/parametros/${query(parametrosOrganizacion(organizacion))}`, body);
