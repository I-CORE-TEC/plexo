// Plazo de respuesta de una autorización: etiqueta y texto del motivo por el que no se puede resolver.
// El día se compara en la zona del sistema (Argentina), no en la del navegador.
export const ZONA_PLAZO = "America/Argentina/Buenos_Aires";

const formatoDia = new Intl.DateTimeFormat("en-CA", { timeZone: ZONA_PLAZO, year: "numeric", month: "2-digit", day: "2-digit" });
const diaDe = (fecha) => formatoDia.format(fecha);

/** «sin_plazo» | «vencida» | «hoy» | «a_tiempo». `ahora` se inyecta para poder probarlo. */
export function estadoPlazo(plazo, ahora = new Date()) {
  if (!plazo) return "sin_plazo";
  const limite = new Date(plazo);
  if (Number.isNaN(limite.getTime())) return "sin_plazo";
  if (limite.getTime() <= ahora.getTime()) return "vencida";
  return diaDe(limite) === diaDe(ahora) ? "hoy" : "a_tiempo";
}

export const ETIQUETA_PLAZO = {
  a_tiempo: { texto: "A tiempo", tono: "green" },
  hoy: { texto: "Vence hoy", tono: "amber" },
  vencida: { texto: "Vencida", tono: "error" },
};

const ESTADOS_ABIERTOS = ["pendiente", "observada"];
export const esAbierta = (estado) => ESTADOS_ABIERTOS.includes(estado);

/** Frase para el panel de la solicitud cuando no hay acciones de resolución; `fecha` ya viene formateada. */
export function textoSinAcciones(motivo, plazo, fecha) {
  switch (motivo) {
    case "plazo_vencido":
      return `El plazo de respuesta venció el ${fecha(plazo)}; la solicitud no puede resolverse.`;
    case "sin_permiso":
      return "No tenés el permiso «Resuelve autorizaciones». Un administrador del financiador puede otorgarlo desde Usuarios.";
    case "estado_terminal":
      return "La solicitud ya fue resuelta; no admite nuevas decisiones.";
    case "ambito":
      return "Las solicitudes de autorización las resuelve el financiador; desde acá sólo podés consultarlas.";
    default:
      return "Esta solicitud está disponible sólo para consulta con tu acceso actual.";
  }
}
