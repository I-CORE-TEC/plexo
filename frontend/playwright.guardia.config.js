import { defineConfig, devices } from "@playwright/test";
import { tmpdir } from "node:os";
import { join } from "node:path";

/**
 * Aceptación E2E del recorrido clínico de Guardia (#5).
 *
 * Camina UN paciente por la interfaz, contra el backend REAL y sin interceptar
 * nada: admisión → triage → fila/box → conducta → estudio → retorno →
 * internación. Ver docs/PRUEBAS.md, «Guardia E2E en CI (#5)».
 *
 * Aislamiento. A diferencia de `playwright.config.js` (una demo compartida,
 * mutable y en serie), esta config exige una base DESCARTABLE y la deja en un
 * estado conocido antes de cada corrida (e2e/guardia/setup.js corre
 * `seed_guardia`, que borra los casos y recrea flujos, boxes y camas). Por eso
 * dos corridas seguidas no dependen de lo que dejó la anterior.
 *
 * Desde `backend/`, con una base vacía y descartable:
 *   python manage.py migrate --noinput
 * y después, desde `frontend/`:
 *   GUARDIA_E2E_BASE_DESCARTABLE=1 npx playwright test -c playwright.guardia.config.js
 *
 * Levanta su propio Django y su propio Vite. Con GUARDIA_E2E_URL usa un stack ya
 * levantado (hay que pasar también GUARDIA_E2E_API).
 */
const API = Number(process.env.GUARDIA_E2E_API_PORT || 8192);
const WEB = Number(process.env.GUARDIA_E2E_WEB_PORT || 5193);
const externo = Boolean(process.env.GUARDIA_E2E_URL);

export default defineConfig({
  testDir: "./e2e",
  testMatch: ["guardia-aceptacion.spec.js"],
  workers: 1,
  fullyParallel: false,
  retries: 0,
  reporter: [["list"]],
  // El recorrido completo mueve cinco usuarios y ocho pantallas: un minuto no alcanza.
  timeout: 240_000,
  expect: { timeout: 10_000 },
  outputDir: join(tmpdir(), "salud-guardia-e2e"),
  globalSetup: "./e2e/guardia/setup.js",
  use: {
    baseURL: process.env.GUARDIA_E2E_URL || `http://127.0.0.1:${WEB}`,
    // Sin esto una acción que nunca responde espera hasta el timeout del test
    // entero (4 minutos) y el rojo no dice cuál fue.
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    locale: "es-AR",
    timezoneId: "America/Argentina/Buenos_Aires",
  },
  webServer: externo ? undefined : [
    {
      command: `python manage.py runserver 127.0.0.1:${API} --noreload`,
      cwd: "../backend",
      url: `http://127.0.0.1:${API}/api/health/`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${WEB} --strictPort`,
      env: { VITE_PROXY_TARGET: `http://127.0.0.1:${API}` },
      url: `http://127.0.0.1:${WEB}`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
  projects: [
    { name: "escritorio", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
  ],
});
