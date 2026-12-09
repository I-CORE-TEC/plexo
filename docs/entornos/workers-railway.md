# Background workers on Railway

PLEXO needs five long-running background processes besides the API. They were
defined only in `docker-compose.yml` and never existed in Railway, so in QA
Finanzas showed «Sin repartos procesados» and «El servicio de repartos no
registra actividad reciente» (#37), and expired authorizations stayed
«Pendiente» because `correr_tiempos` never ran (#17). Since 09/12/2026 they are
versioned in [`.railway/workers.ts`](../../.railway/workers.ts) and run in QA.

## Quick path

```bash
cd .railway && npm ci && cd ..
railway link --project 5c9e06ca-364f-423f-9ef1-cd41c815b35b --environment QA
railway config plan --file .railway/workers.ts    # must only touch plexo-qa-<worker>
railway config apply --file .railway/workers.ts   # only after reviewing the plan
```

On Windows with Git Bash, if `plan` says the CLI is too old, call the real
binary as explained in [Georef en Railway](geografia-railway.md).

Then check that each service's latest deployment is `SUCCESS` and that the
heartbeats move (see [Verify](#verify)).

## What each worker does

| Service (QA) | Command | Why it matters |
|---|---|---|
| `plexo-qa-tiempos` | `correr_periodicas correr_tiempos revisar_boxes recordar_turnos alertar_saturacion --intervalo 120` | Engine clock: expires waits and authorizations, boxes, reminders, saturation alerts. |
| `plexo-qa-repartos` | `escuchar_repartos` | Event-driven repartos (LISTEN/NOTIFY plus a durable queue). Feeds Finanzas. |
| `plexo-qa-costos` | `correr_periodicas procesar_costos --intervalo 120` (`COSTOS_LOTE=100`) | Economic cost recovery, kept apart from the clinical clock. |
| `plexo-qa-integraciones` | `procesar_integraciones` | Dispatches queued integration POSTs with `Idempotency-Key` and bounded retries. |
| `plexo-qa-monitor` | `vigilar_estado --intervalo 60` | Evaluates `/api/estado/` and the API `/api/health/`; logs alerts. |

All run `python manage.py …` through `/entrypoint.sh`, which waits for the
database and drops root before the command.

## How it is configured

| Topic | Decision |
|---|---|
| Ownership | Named partial `workers`: a plan/apply from this file cannot change or delete the API, web, database, bucket or `geografia`. |
| Source and build | Same as the API: repo `I-CORE-TEC/plexo`, branch `qa`, root `/backend`, `Dockerfile`. `watchPatterns: /backend/**`, so every backend push to `qa` redeploys them. |
| Secrets | `DATABASE_URL`, `DATABASE_SSL`, `DJANGO_SECRET_KEY` and `ENTORNO` are references to `plexo-qa-api` (`${{plexo-qa-api.VAR}}`). No secret is written in the file. |
| Safety literals | `DJANGO_DEBUG=0`, `EJECUTAR_MIGRACIONES=0`, `SEED_DEMO=0`, `SEED_GUARDIA=0`: workers never migrate or seed, and they pass the `ENTORNO=produccion` startup check. The API migrates. |
| integraciones | `SALUD_INTEGRACIONES_PERMITIDAS` references the API value; the egress defaults (`SALUD_EGRESO_*`) are the same as the API's. |
| monitor | `MONITOR_HEALTH_URL=https://${{plexo-qa-api.RAILWAY_PUBLIC_DOMAIN}}/api/health/`. No `ALERTA_ESTADO_CORREOS` or webhook (owner decision pending): alerts are only `ERROR` lines in its log. |
| Restart and size | `ON_FAILURE` (10 retries), 1 replica, cap of 1 vCPU and 1 GiB (`tiempos`, `costos`, which start one child process per task) or 512 MiB (the rest). Railway bills actual usage, not the cap. |
| Shutdown | `tiempos` and `costos` get 60 s of draining, like `stop_grace_period` in compose. |

`apps/auditoria/test_workers_railway.py` fails when the commands drift from
`docker-compose.yml`, when a command or task does not exist, or when the
safety literals or secret references disappear.

## Verify

```bash
P=5c9e06ca-364f-423f-9ef1-cd41c815b35b
E=99fa9ab6-f0d7-4cc7-813e-60fd5a86d3e4
railway deployment list -p $P -e $E -s plexo-qa-repartos --json   # newest must be SUCCESS
railway logs -p $P -e $E -s plexo-qa-tiempos --lines 50
```

- `tiempos` logs `[correr_tiempos] inicio` and `fin ok` every 2 minutes.
- In the app, Finanzas no longer shows the repartos warning, and
  `/api/estado/` (administrators and operations) lists `repartos_eventos`, `correr_tiempos`,
  `procesar_costos` and `integraciones` as up to date.

## Known limitations

- `respaldos` is not deployed: on Railway it needs a volume and an owner
  decision. Until then `/api/estado/` and the monitor report `respaldar` as
  overdue.
- Alerts have no recipient (owner decision pending).
- On a deploy, the workers and the API build in parallel. A worker can start
  on the old schema for a moment; if it crashes, `ON_FAILURE` restarts it after
  the API has migrated.
- AGC is not mapped. Add it to `ENTORNOS` once AGC deploys from the `agc`
  branch and the analyst validated QA.

## Rollback

- Stop one worker without deleting it: scale it to 0 replicas in the Railway
  dashboard. The next `apply` restores it.
- Remove workers: delete their entries from `WORKERS` in `.railway/workers.ts`,
  run `railway config plan --file .railway/workers.ts` (it must show only those
  deletions) and `railway config apply --file .railway/workers.ts
  --confirm-destructive`. Removing a worker deletes only its service; the
  queues live in the database and are processed when the worker comes back.
