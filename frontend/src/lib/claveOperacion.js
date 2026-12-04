/**
 * Clave de operación de farmacia (#172, AUD-053).
 *
 * El servidor exige una `clave` (UUID v4) en cada movimiento de stock: la misma
 * clave con el mismo contenido se responde como repetición, sin volver a mover
 * stock. Una clave por operación del usuario:
 *
 * - Reintentar la misma operación (misma ruta y mismo contenido) reutiliza su
 *   clave, así una respuesta incierta (corte de red, timeout) nunca mueve el
 *   stock dos veces.
 * - Si cambia el contenido, la operación es otra y recibe una clave nueva.
 * - Quien llama hace `memoria.clear()` tras un éxito, para que una operación
 *   idéntica posterior cuente como nueva y no como repetición.
 *
 * @param {Map<string, string>} memoria claves por firma (un `useRef(new Map())` por componente)
 * @param {string} ruta URL del POST
 * @param {object} datos cuerpo de la operación, sin la clave
 * @param {() => string} [generar] generador de claves (inyectable en tests)
 * @returns {string} la clave a enviar
 */
export function claveDeOperacion(memoria, ruta, datos, generar = () => crypto.randomUUID()) {
  const firma = ruta + JSON.stringify(datos);
  if (!memoria.has(firma)) memoria.set(firma, generar());
  return memoria.get(firma);
}
