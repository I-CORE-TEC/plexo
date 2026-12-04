// Reglas del panel de integración que no dependen de React (#172 AUD-006, #31).
// Un POST es «enviar y seguir»: no guarda la respuesta ni detiene el caso.

export const metodoDe = (config) => String((config || {}).metodo || "GET").toUpperCase();

// Campos que dejan de aplicar al pasar a POST: se limpian para no publicar un POST rechazado.
export function configAlCambiarMetodo(metodo) {
  return metodo === "POST"
    ? { metodo, guardar_en: null, ruta: null, obligatorio: false }
    : { metodo };
}

// «Guardar la respuesta en» y la ruta sólo existen para consultas (GET), no en modo FHIR.
export const mostrarGuardarRespuesta = (config) => !(config || {}).fhir && metodoDe(config) !== "POST";

// «Detener el caso si falla» no aplica a un POST común; el modo FHIR sigue siendo sincrónico.
export const mostrarObligatorio = (config) => !!(config || {}).fhir || metodoDe(config) !== "POST";
