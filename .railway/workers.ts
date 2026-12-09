// Railway Infrastructure as Code for the PLEXO background workers (#37, #17).
//
// Named partial: this file owns ONLY the six worker services of the target
// environment. The API, web, database, bucket and geografia cron are declared
// elsewhere (app.ts, railway.ts) or not at all, so a plan/apply from this file
// can never change or delete them. Removing a worker from WORKERS plans its
// deletion: that is the rollback path.
//
// The commands mirror docker-compose.yml; apps/auditoria/test_workers_railway.py
// fails if they drift.
//
//   cd .railway && npm ci && cd ..
//   railway link --project <PLEXO> --environment QA
//   railway config plan --file .railway/workers.ts
//   railway config apply --file .railway/workers.ts   # only after reviewing the plan
//
// See docs/entornos/workers-railway.md for the runbook.
import { defineRailway, github, project, service, volume } from "railway/iac";

export const partial = "workers";

// Railway environment name -> service prefix and git branch it deploys.
// Only QA: AGC still deploys from manual uploads (see app.ts) and gets the
// workers when it is connected to the `agc` branch and the analyst validates QA.
const ENTORNOS: Record<string, { prefijo: string; rama: string }> = {
  QA: { prefijo: "plexo-qa", rama: "qa" },
};

const MiB = 1024 * 1024;

// Same commands as docker-compose.yml. `correr_periodicas` runs each task in its
// own child process with a timeout, so one slow pass does not delay the others.
const WORKERS = {
  // Engine clock: expired waits (e.g. authorizations, #17), boxes, reminders, saturation.
  tiempos: { comando: "python manage.py correr_periodicas correr_tiempos revisar_boxes recordar_turnos alertar_saturacion --intervalo 120", memoria: 1024, drenaje: 60 },
  // Event-driven repartos (LISTEN/NOTIFY + durable queue); feeds Finanzas (#37).
  repartos: { comando: "python manage.py escuchar_repartos", memoria: 512 },
  // Economic cost recovery, separated from the clinical clock.
  costos: { comando: "python manage.py correr_periodicas procesar_costos --intervalo 120", memoria: 1024, drenaje: 60 },
  // Outbound integration POSTs with Idempotency-Key and bounded retries.
  integraciones: { comando: "python manage.py procesar_integraciones", memoria: 512 },
  // Watches /api/estado/ and /api/health/. No recipients configured (owner
  // decision pending): it only writes ERROR lines to its log.
  monitor: { comando: "python manage.py vigilar_estado --intervalo 60", memoria: 512 },
  // Daily pg_dump, restored into a throwaway database to verify it, keeping the
  // newest RESPALDOS_CONSERVAR files. Writes to its own volume at /respaldos.
  respaldos: { comando: "python manage.py correr_periodicas respaldar --intervalo 86400", memoria: 1024, drenaje: 60, volumen: "/respaldos" },
} satisfies Record<string, { comando: string; memoria: number; drenaje?: number; volumen?: string }>;

// Volume size for the backups. Railway bills the space used, not this size.
const VOLUMEN_RESPALDOS_MB = 5 * 1024;
// Region Railway gave the volume on creation (same as the QA database). Without
// it every plan proposes clearing the region, flagged as destructive.
const VOLUMEN_RESPALDOS_REGION = "ams";

export default defineRailway((ctx) => {
  const entorno = ENTORNOS[ctx.environment];
  if (!entorno) {
    throw new Error(`Environment ${ctx.environment} is not mapped in .railway/workers.ts.`);
  }
  // Reference the API service variables instead of copying secrets. The API
  // service is owned by app.ts; a reference string does not claim it.
  const api = (nombre: string) => `\${{${entorno.prefijo}-api.${nombre}}}`;

  // Same variables as the geografia cron: the worker never migrates nor seeds,
  // and DJANGO_DEBUG=0 keeps the ENTORNO=produccion startup check satisfied.
  const base = {
    DATABASE_URL: api("DATABASE_URL"),
    DATABASE_SSL: api("DATABASE_SSL"),
    DJANGO_SECRET_KEY: api("DJANGO_SECRET_KEY"),
    ENTORNO: api("ENTORNO"),
    DJANGO_DEBUG: "0",
    DJANGO_ALLOWED_HOSTS: "localhost,127.0.0.1",
    EJECUTAR_MIGRACIONES: "0",
    SEED_DEMO: "0",
    SEED_GUARDIA: "0",
    PYTHONUNBUFFERED: "1",
  };
  const extra: Partial<Record<keyof typeof WORKERS, Record<string, string>>> = {
    // Read by correr_periodicas when it builds the procesar_costos call.
    costos: { COSTOS_LOTE: "100" },
    // Same allow-list as the API: the POST leaves from this process.
    integraciones: { SALUD_INTEGRACIONES_PERMITIDAS: api("SALUD_INTEGRACIONES_PERMITIDAS") },
    // Public API domain: always reachable, unlike the IPv4/IPv6 private network.
    monitor: { MONITOR_HEALTH_URL: `https://${api("RAILWAY_PUBLIC_DOMAIN")}/api/health/` },
    // Read by correr_periodicas when it builds the respaldar call (rotation).
    respaldos: { RESPALDOS_CONSERVAR: "14" },
  };

  const servicios = Object.entries(WORKERS).map(([nombre, worker]) => {
    const { comando, memoria } = worker;
    const drenaje = "drenaje" in worker ? worker.drenaje : undefined;
    const montaje = "volumen" in worker ? worker.volumen : undefined;
    return service(`${entorno.prefijo}-${nombre}`, {
      source: github("I-CORE-TEC/plexo", { branch: entorno.rama, rootDirectory: "/backend" }),
      // Same image as the API: redeploys on every backend change of the branch.
      build: { builder: "DOCKERFILE", dockerfilePath: "Dockerfile", watchPatterns: ["/backend/**"] },
      deploy: {
        // entrypoint.sh waits for the database and drops root before the command.
        startCommand: `/entrypoint.sh ${comando}`,
        restartPolicyType: "ON_FAILURE",
        restartPolicyMaxRetries: 10,
        numReplicas: 1,
        // correr_periodicas gives its children 10 s; compose allows 60 s.
        ...(drenaje ? { drainingSeconds: drenaje } : {}),
        limitOverride: { containers: { cpu: 1, memoryBytes: memoria * MiB } },
      },
      env: { ...base, ...(extra[nombre as keyof typeof WORKERS] ?? {}) },
      // entrypoint.sh hands the mounted volume (root-owned) to the app user.
      ...(montaje
        ? { volumeMounts: { [montaje]: volume(`${entorno.prefijo}-${nombre}-volumen`, { sizeMB: VOLUMEN_RESPALDOS_MB, region: VOLUMEN_RESPALDOS_REGION }) } }
        : {}),
    });
  });

  return project("PLEXO", { resources: servicios });
});
