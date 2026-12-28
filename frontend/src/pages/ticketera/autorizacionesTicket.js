// Lógica pura de la solicitud de autorización iniciada desde un ticket (#384).

export const CIE10 = /^[A-Z][0-9]{2}(\.?[0-9A-Z]{1,4})?$/;
export const normalizarCie10 = (valor) => String(valor ?? "").trim().toUpperCase();

const TIPOS_ARCHIVO = ["application/pdf", "image/jpeg", "image/png", "image/webp"];
const EXTENSIONES = ["pdf", "jpg", "jpeg", "png", "webp"];

export const filaPrestacion = () => ({ comun: "", cantidad: "1" });

export function formularioInicial(hoy) {
  return {
    tipo_pedido: "", fecha_solicitud: hoy, medico_solicitante: "", matricula: "", diagnostico_cie10: "",
    prestador: "", prestador_texto: "", prestaciones: [filaPrestacion()], alerta: "ninguna", amparo_limite: "",
    oficio: null, justificacion: "", indicacion_medica: [], documentacion: [], rechazo_conformado: [], fecha_indicacion: "",
  };
}

/** Prestaciones del selector: las del plan que requieren autorización y las que no, marcadas como tales. */
export function opcionesPrestacion(prestaciones, sinAutorizacion) {
  const etiqueta = (p, marca) => `${p.codigo} · ${p.nombre}${marca ? " (no requiere autorización)" : ""}`;
  return [
    ...(prestaciones || []).map((p) => ({ ...p, sinAutorizacion: false, etiqueta: etiqueta(p, false) })),
    ...(sinAutorizacion || []).map((p) => ({ ...p, sinAutorizacion: true, etiqueta: etiqueta(p, true) })),
  ];
}

export const mensajeSinAutorizacion = (p) => `${p.codigo} · ${p.nombre} no requiere autorización para el plan del afiliado: no se abre solicitud.`;

/** La indicación no puede emitirse después de la solicitud (ni en el futuro). */
export const fechaIndicacionMax = (f, hoy) => (f.fecha_solicitud && f.fecha_solicitud < hoy ? f.fecha_solicitud : hoy);

export function validarFechaIndicacion(f, hoy) {
  if (!f.fecha_indicacion) return null;
  if (hoy && f.fecha_indicacion > hoy) return "La fecha de emisión de la indicación no puede ser futura.";
  if (f.fecha_solicitud && f.fecha_indicacion > f.fecha_solicitud) return "La indicación no puede ser posterior a la fecha de solicitud.";
  return null;
}

/** PDF, JPEG, PNG o WebP: acepta por tipo declarado o, si falta, por extensión. */
export function validarArchivosPedido(archivos) {
  return (archivos || []).filter((a) => {
    const extension = String(a.name || "").split(".").pop().toLowerCase();
    return a.type ? !TIPOS_ARCHIVO.includes(a.type) : !EXTENSIONES.includes(extension);
  }).map((a) => `«${a.name}» no es un PDF ni una imagen (JPEG, PNG o WebP).`);
}

/** Devuelve la lista de mensajes que impiden enviar; vacía si el formulario es válido. */
export function validarSolicitud(f, hoy, sinAutorizacion = new Set()) {
  const errores = [];
  if (!f.tipo_pedido) errores.push("Elegí el tipo de pedido.");
  if (!f.fecha_solicitud) errores.push("Indicá la fecha de solicitud.");
  else if (hoy && f.fecha_solicitud > hoy) errores.push("La fecha de solicitud no puede ser futura.");
  if (!String(f.medico_solicitante || "").trim()) errores.push("Indicá el médico solicitante.");
  if (!String(f.matricula || "").trim()) errores.push("Indicá la matrícula del médico.");
  const cie = normalizarCie10(f.diagnostico_cie10);
  if (cie && !CIE10.test(cie)) errores.push("El diagnóstico CIE-10 no tiene un formato válido (por ejemplo M54.5).");
  const errorIndicacion = validarFechaIndicacion(f, hoy);
  if (errorIndicacion) errores.push(errorIndicacion);
  const filas = f.prestaciones || [];
  if (filas.some((p) => p.comun && sinAutorizacion.has(String(p.comun)))) errores.push("Quitá las prestaciones que no requieren autorización: no se abre solicitud para ellas.");
  const elegidas = filas.filter((p) => p.comun);
  if (!elegidas.length) errores.push("Agregá al menos una prestación.");
  if (new Set(elegidas.map((p) => String(p.comun))).size !== elegidas.length) errores.push("No cargues prestaciones repetidas: sumá la cantidad en una sola fila.");
  if (filas.some((p) => p.comun && !/^\d+$/.test(String(p.cantidad).trim()) || p.comun && Number(p.cantidad) < 1)) errores.push("La cantidad de cada prestación debe ser un número entero de 1 o más.");
  if (f.alerta === "amparo") {
    if (!f.amparo_limite) errores.push("El amparo requiere la fecha límite.");
    if (!f.oficio) errores.push("El amparo requiere adjuntar el oficio judicial (PDF).");
  }
  errores.push(...validarArchivosPedido([...(f.indicacion_medica || []), ...(f.documentacion || []), ...(f.rechazo_conformado || []), ...(f.oficio ? [f.oficio] : [])]));
  return errores;
}

/** Cuerpo multipart de `POST /autorizaciones-cobertura/desde-ticket/`. */
export function construirMultipart({ ticket, afiliado, formulario: f, clave }) {
  const datos = new FormData();
  const poner = (campo, valor) => datos.append(campo, String(valor));
  poner("ticket", ticket); poner("afiliado", afiliado);
  poner("tipo_pedido", f.tipo_pedido); poner("fecha_solicitud", f.fecha_solicitud);
  poner("medico_solicitante", f.medico_solicitante.trim()); poner("matricula", f.matricula.trim());
  poner("diagnostico_cie10", normalizarCie10(f.diagnostico_cie10));
  if (f.fecha_indicacion) poner("fecha_indicacion", f.fecha_indicacion);
  if (f.prestador) poner("prestador_propuesto", f.prestador);
  else if (f.prestador_texto.trim()) poner("prestador_propuesto_texto", f.prestador_texto.trim());
  const amparo = f.alerta === "amparo";
  poner("alerta", f.alerta);
  if (amparo) poner("amparo_limite", f.amparo_limite);
  poner("justificacion", f.justificacion.trim());
  poner("prestaciones", JSON.stringify(f.prestaciones.filter((p) => p.comun).map((p) => ({ comun: Number(p.comun), cantidad: Number(p.cantidad) }))));
  poner("clave", clave);
  for (const a of f.indicacion_medica || []) datos.append("indicacion_medica", a);
  for (const a of f.documentacion || []) datos.append("documentacion", a);
  // #386: constancia del prestador capitado; sin ella, sólo Gerencia libera la prestación.
  for (const a of f.rechazo_conformado || []) datos.append("rechazo_conformado", a);
  if (amparo && f.oficio) datos.append("oficio_amparo", f.oficio);
  return datos;
}

/** Fecha local de hoy como YYYY-MM-DD (para `max` y el valor inicial del campo). */
export function hoyISO(ahora = new Date()) {
  return new Date(ahora.getTime() - ahora.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

export const CONFIG_ARCHIVOS_PEDIDO = { extensiones: ["pdf", "jpg", "jpeg", "png", "webp"], max_por_envio: 10 };
