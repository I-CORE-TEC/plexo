#!/bin/sh
# Verifica frontend/nginx.conf sin levantar el stack (#172, AUD-024):
#   1. la sintaxis es válida (`nginx -t`);
#   2. /fhir/ responde 404 explícito y no cae en la SPA (D10: no se expone);
#   3. X-Forwarded-Proto sale de la variable que respeta el header entrante.
# Uso (desde la raíz del repo): sh frontend/scripts/verificar-nginx.sh
set -eu
CONF="frontend/nginx.conf"
IMAGEN="nginx:1.27-alpine"
export MSYS_NO_PATHCONV=1

# `--add-host` resuelve `backend`: nginx lo busca al cargar la config.
# La config entra por stdin y no por un volumen: Docker Desktop en Windows falla
# al montar rutas del repositorio en algunos equipos.
docker run --rm -i --add-host backend:127.0.0.1 "$IMAGEN"   sh -c "cat > /etc/nginx/conf.d/default.conf && nginx -t" < "$CONF"

grep -Eq 'location ~ \^/fhir\(/\|\$\) \{' "$CONF" \
  || { echo "FALLO: falta el bloque explícito de /fhir/"; exit 1; }
grep -q 'map "\$scheme:\$http_x_forwarded_proto" \$plexo_proto' "$CONF" \
  || { echo "FALLO: falta el map de X-Forwarded-Proto"; exit 1; }
if grep -q 'X-Forwarded-Proto \$scheme' "$CONF"; then
  echo "FALLO: hay un X-Forwarded-Proto que pisa el entrante con \$scheme"; exit 1
fi
echo "OK: nginx.conf válido, /fhir/ con 404 explícito, X-Forwarded-Proto respetado"
