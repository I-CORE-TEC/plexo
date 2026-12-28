import { defineConfig, devices } from "@playwright/test";
import { tmpdir } from "node:os";
import { join } from "node:path";

// Mesa de entradas (#345): servidor local de UI con la API totalmente interceptada.
// El proyecto móvil sólo corre las pruebas marcadas con @movil.
export default defineConfig({
  testDir: "./e2e", testMatch: ["ticketera.spec.js", "ticketera-autorizaciones.spec.js"], workers: 1,
  reporter: "list", timeout: 30000, expect: { timeout: 7000 },
  outputDir: join(tmpdir(), "salud-ticketera-ui"),
  use: { baseURL: "http://127.0.0.1:5193", trace: "retain-on-failure", screenshot: "only-on-failure", locale: "es-AR", timezoneId: "America/Argentina/Buenos_Aires" },
  webServer: { command: "npm run dev -- --host 127.0.0.1 --port 5193 --strictPort", url: "http://127.0.0.1:5193", reuseExistingServer: false, timeout: 30000 },
  projects: [
    { name: "escritorio", grepInvert: /@movil/, use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "movil", grep: /@movil/, use: { ...devices["Pixel 7"] } },
  ],
});
