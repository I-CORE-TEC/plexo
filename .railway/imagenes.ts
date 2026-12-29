// Railway Infrastructure as Code for medical imaging (#516): PACS, viewer and gateway.
//
// Named partial: this file owns ONLY the three imaging services and the PACS
// volume of the target environment. The API side (IMAGENES_*) is in app.ts.
// It mirrors docker-compose.yml; apps/imagenes/test_railway.py fails if they drift.
//
//   cd .railway && npm ci && cd ..
//   railway link --project <PLEXO> --environment QA
//   railway config plan --file .railway/imagenes.ts
//   railway config apply --file .railway/imagenes.ts   # only after reviewing the plan
//
// See docs/entornos/imagenes-railway.md for the runbook.
import { readFileSync } from "node:fs";
import { defineRailway, github, image, preserve, project, service, volume } from "railway/iac";

export const partial = "imagenes";

// Railway environment name -> service prefix and git branch it deploys.
const ENTORNOS: Record<string, { prefijo: string; rama: string }> = {
  QA: { prefijo: "plexo-qa", rama: "qa" },
};

const MiB = 1024 * 1024;
// Railway bills the space used, not this size.
const VOLUMEN_MB = 5 * 1024;
const REGION = "ams"; // same as the QA database
const limite = (memoria: number) => ({ containers: { cpu: 1, memoryBytes: memoria * MiB } });

export default defineRailway((ctx) => {
  const entorno = ENTORNOS[ctx.environment];
  if (!entorno) {
    throw new Error(`Environment ${ctx.environment} is not mapped in .railway/imagenes.ts.`);
  }
  const nombre = (servicio: string) => `${entorno.prefijo}-${servicio}`;
  const interno = (servicio: string, puerto: number) =>
    `http://${nombre(servicio)}.railway.internal:${puerto}`;

  // No domain on purpose: only the API and the gateway reach the PACS.
  const orthanc = service(nombre("orthanc"), {
    source: image("orthancteam/orthanc:26.12.0"),
    deploy: { restartPolicyType: "ON_FAILURE", restartPolicyMaxRetries: 10, numReplicas: 1, limitOverride: limite(2048) },
    env: {
      IMAGENES_PACS_CLAVE: preserve(), // the value lives only in Railway
      ORTHANC__NAME: "PLEXO",
      ORTHANC__REMOTE_ACCESS_ALLOWED: "true",
      ORTHANC__AUTHENTICATION_ENABLED: "true",
      ORTHANC__REGISTERED_USERS: '{"plexo": "${{IMAGENES_PACS_CLAVE}}"}',
      DICOM_WEB_PLUGIN_ENABLED: "true",
      ORTHANC__DICOM_WEB__STUDIES_METADATA: "MainDicomTags",
      ORTHANC__DICOM_WEB__SERIES_METADATA: "Full",
      ORTHANC__DICOM_WEB__ENABLE_WADO: "false",
    },
    volumeMounts: {
      "/var/lib/orthanc/db": volume(nombre("orthanc-volumen"), { sizeMB: VOLUMEN_MB, region: REGION }),
    },
  });

  // Public code, no data. The image writes APP_CONFIG to app-config.js on start.
  const visor = service(nombre("visor"), {
    source: image("ohif/app:v3.14.0"),
    deploy: { restartPolicyType: "ON_FAILURE", restartPolicyMaxRetries: 10, numReplicas: 1, limitOverride: limite(256) },
    env: {
      PORT: "80",
      APP_CONFIG: readFileSync(new URL("../infra/imagenes/ohif-config.js", import.meta.url), "utf8"),
    },
  });

  // The only service with a public domain (created once with `railway domain`).
  const pasarela = service(nombre("pasarela-imagenes"), {
    source: github("I-CORE-TEC/plexo", { branch: entorno.rama, rootDirectory: "/infra/imagenes" }),
    build: { builder: "DOCKERFILE", dockerfilePath: "Dockerfile", watchPatterns: ["/infra/imagenes/**"] },
    deploy: {
      healthcheckPath: "/",
      healthcheckTimeout: 120,
      restartPolicyType: "ON_FAILURE",
      restartPolicyMaxRetries: 10,
      numReplicas: 1,
      limitOverride: limite(256),
    },
    env: {
      PORT: "8090",
      IMAGENES_PACS_CLAVE: `\${{${nombre("orthanc")}.IMAGENES_PACS_CLAVE}}`,
      PLEXO_URL: interno("api", 8000),
      PLEXO_HOST: `\${{${nombre("api")}.RAILWAY_PUBLIC_DOMAIN}}`,
      PACS_URL: interno("orthanc", 8042),
      VISOR_URL: interno("visor", 80),
    },
  });

  return project("PLEXO", { resources: [orthanc, visor, pasarela] });
});
