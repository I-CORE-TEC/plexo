/**
 * Precondiciones y siembra de la aceptación de Guardia (#5).
 *
 * Deja la base en un estado conocido y falla con un mensaje que dice QUÉ falta,
 * en vez de dejar que aparezca como un «timeout esperando un selector» tres
 * pantallas más adelante.
 *
 * `seed_guardia` borra TODOS los casos de la institución: por eso exige que
 * quien corre esto confirme que la base es descartable.
 */
import { spawnSync } from "node:child_process";

const API = `http://127.0.0.1:${process.env.GUARDIA_E2E_API_PORT || 8192}`;
const API_BASE = process.env.GUARDIA_E2E_API || API;

export const ACTORES = {
  admision: "guardia.adm@hospital.gob.ar",
  enfermeria: "guardia.enf@hospital.gob.ar",
  medico: "guardia.med@hospital.gob.ar",
  cardiologo: "cardio.med@hospital.gob.ar",
  laboratorio: "lab.med@hospital.gob.ar",
  internacion: "int.adm@hospital.gob.ar",
};
export const CLAVE = process.env.DEMO_PASSWORD || "demo1234";

function fallar(titulo, detalle) {
  throw new Error(`\n\n  [Guardia E2E · precondición] ${titulo}\n${detalle ? `  ${detalle}\n` : ""}`);
}

async function json(url, opciones) {
  const r = await fetch(url, opciones);
  return { ok: r.ok, status: r.status, cuerpo: await r.json().catch(() => null) };
}

export default async function globalSetup() {
  if (process.env.GUARDIA_E2E_BASE_DESCARTABLE !== "1") {
    fallar(
      "Falta confirmar que la base es descartable.",
      "Esta aceptación corre `seed_guardia`, que BORRA los casos de la institución.\n" +
        "  Apuntala a una base vacía y propia (DATABASE_URL) y exportá GUARDIA_E2E_BASE_DESCARTABLE=1.",
    );
  }

  // Estado conocido: flujos, boxes, camas y usuarios del escenario, sin casos.
  if (!process.env.GUARDIA_E2E_URL) {
    const s = spawnSync("python", ["manage.py", "seed_guardia"], {
      cwd: "../backend",
      encoding: "utf-8",
      env: { ...process.env, SEED_DEMO: "0", SEED_GUARDIA: "0" },
    });
    if (s.status !== 0) {
      fallar("`manage.py seed_guardia` falló.", `${s.stdout || ""}\n${s.stderr || ""}\n  ¿Corriste \`manage.py migrate\` antes?`);
    }
  }

  const salud = await json(`${API_BASE}/api/health/`).catch((e) => ({ ok: false, status: e.message }));
  if (!salud.ok) fallar(`El backend no responde en ${API_BASE} (${salud.status}).`);

  // Todos los actores del recorrido pueden ingresar con la clave del escenario.
  let tokenMedico = null;
  for (const [rol, email] of Object.entries(ACTORES)) {
    const t = await json(`${API_BASE}/api/auth/token/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password: CLAVE }),
    });
    if (!t.ok) fallar(`No se pudo ingresar como ${rol} (${email}): HTTP ${t.status}.`, "¿Corrió seed_guardia con la misma DEMO_PASSWORD?");
    if (rol === "medico") tokenMedico = t.cuerpo.access;
  }

  // El flujo central tiene que estar publicado, y la cola vacía: si alguien
  // quedó esperando, el «siguiente» de la fila no sería el paciente de la prueba.
  const cab = { Authorization: `Bearer ${tokenMedico}` };
  const flujos = await json(`${API_BASE}/api/flujos/?page_size=100`, { headers: cab });
  const titulos = (flujos.cuerpo?.results || [])
    .filter((f) => (f.versiones || []).some((v) => v.estado === "publicada"))
    .map((f) => f.titulo);
  for (const esperado of ["Ingreso a Guardia", "Atención cardiológica", "Procesamiento de laboratorio", "Internación"]) {
    if (!titulos.includes(esperado)) {
      fallar(`El flujo «${esperado}» no está publicado.`, `Publicados: ${titulos.join(", ") || "ninguno"}. Revisá la salida de seed_guardia.`);
    }
  }
  const cola = await json(`${API_BASE}/api/items-fila/?atendido=false&page_size=200`, { headers: cab });
  if (cola.cuerpo?.count) {
    fallar(`La cola no está vacía (${cola.cuerpo.count} en espera) después de sembrar.`, "La base no es la que recién sembró seed_guardia.");
  }
}
