#!/bin/sh
# Uso desde la raíz del repo. NGINX_IMAGE permite usar una imagen local equivalente.
set -eu
CONF="frontend/nginx.conf"
IMAGEN="${NGINX_IMAGE:-nginx:1.27-alpine}"
export MSYS_NO_PATHCONV=1

# Los archivos entran por stdin para evitar problemas de montajes en Windows.
tar -C frontend -cf - nginx.conf nginx.railway.conf nginx-security-headers.conf |
  docker run --rm -i --add-host backend:127.0.0.1 "$IMAGEN" sh -ec '
    tar -xf - -C /tmp
    mkdir -p /etc/nginx/snippets /usr/share/nginx/html/assets
    cp /tmp/nginx-security-headers.conf /etc/nginx/snippets/plexo-security-headers.conf
    printf "asset de prueba" > /usr/share/nginx/html/assets/prueba.js

    verificar() {
      respuesta=$(printf "HEAD %s HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n" "$1" | nc -w 3 127.0.0.1 80)
      printf "%s\n" "$respuesta" | grep -q "HTTP/1.1 $2 " ||
        { printf "Estado inesperado en %s\n%s\n" "$1" "$respuesta"; return 1; }
      for cabecera in \
        "Strict-Transport-Security: max-age=31536000; includeSubDomains; preload" \
        "X-Frame-Options: DENY" \
        "X-Content-Type-Options: nosniff" \
        "Referrer-Policy: same-origin" \
        "Content-Security-Policy: frame-ancestors \x27none\x27" \
        "Content-Security-Policy-Report-Only: default-src" \
        ${3:+"$3"}; do
        printf "%s\n" "$respuesta" | grep -iqF "$(printf "%b" "$cabecera")" ||
          { printf "Falta %s en %s\n%s\n" "$cabecera" "$1" "$respuesta"; return 1; }
      done
      printf "OK: %s %s\n" "$2" "$1"
    }

    for conf in nginx.conf nginx.railway.conf; do
      printf "\n%s\n" "$conf"
      cp "/tmp/$conf" /etc/nginx/conf.d/default.conf
      nginx -t
      nginx -g "daemon off;" &
      pid=$!
      for intento in 1 2 3 4 5; do
        wget -q -O /dev/null http://127.0.0.1/ 2>/dev/null && break
        sleep 1
      done
      verificar / 200
      verificar /finanzas/coberturas 200
      if [ "$conf" = nginx.conf ]; then
        verificar /fhir/ 404
        verificar /media/prueba 404
      else
        verificar /index.html 200 "Cache-Control: no-cache"
        verificar /assets/prueba.js 200 "Cache-Control: public, immutable"
        verificar /assets/inexistente.js 404
      fi
      kill -QUIT "$pid"
      wait "$pid"
    done
  '

grep -q 'map "\$scheme:\$http_x_forwarded_proto" \$plexo_proto' "$CONF" \
  || { echo "FALLO: falta el map de X-Forwarded-Proto"; exit 1; }
if grep -q 'X-Forwarded-Proto \$scheme' "$CONF"; then
  echo "FALLO: hay un X-Forwarded-Proto que pisa el entrante con \$scheme"; exit 1
fi
echo "OK: cabeceras, caché y X-Forwarded-Proto"
