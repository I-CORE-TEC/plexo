import { api } from "./client";
import { filasDe } from "./financiadores";
import { query } from "./queries";

// Contrato S29 (docs de la épica #345). Las rutas son relativas a la base `/api` del cliente.
export const claveTicketera = (usuarioId, financiadorId, ...resto) => ["ticketera", usuarioId, financiadorId, ...resto];

export const obtenerContexto = (financiadorId) => api.get(`/ticketera/contexto/${query({ financiador: financiadorId })}`);

export const listarTickets = (financiadorId, params = {}) => api.get(`/ticketera/tickets/${query({ financiador: financiadorId, ...params })}`);

const CAMPOS_ALTA = ["tipo_solicitante", "motivo", "descripcion", "solicitante_nombre", "solicitante_identificacion", "solicitante_contacto", "canal"];

function agregar(form, clave, valor) {
  if (valor === undefined || valor === null || valor === "") return;
  form.append(clave, String(valor));
}

export function crearTicket(financiadorId, datos, archivos = []) {
  const form = new FormData();
  form.append("financiador", String(financiadorId));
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

export const listarAreas = (financiadorId) => todasLasFilas(`/ticketera/areas/${query({ financiador: financiadorId })}`);
export const crearArea = (financiadorId, body) => api.post(`/ticketera/areas/${query({ financiador: financiadorId })}`, { financiador: financiadorId, ...body });
export const actualizarArea = (id, body) => api.patch(`/ticketera/areas/${id}/`, body);

export const listarMotivos = (financiadorId) => todasLasFilas(`/ticketera/motivos/${query({ financiador: financiadorId })}`);
export const crearMotivo = (financiadorId, body) => api.post(`/ticketera/motivos/${query({ financiador: financiadorId })}`, { financiador: financiadorId, ...body });
export const actualizarMotivo = (id, body) => api.patch(`/ticketera/motivos/${id}/`, body);

export const usuariosTicketera = async (financiadorId) => filasDe(await api.get(`/ticketera/usuarios/${query({ financiador: financiadorId })}`));

export const obtenerParametros = (financiadorId) => api.get(`/ticketera/parametros/${query({ financiador: financiadorId })}`);
export const guardarParametros = (financiadorId, body) => api.post(`/ticketera/parametros/${query({ financiador: financiadorId })}`, body);
