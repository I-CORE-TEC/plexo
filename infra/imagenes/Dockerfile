# Pasarela del visor para plataformas sin montaje de archivos (Railway).
# Docker Compose usa la misma imagen base y monta estos mismos archivos.
FROM nginx:1.29-alpine
ENV NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
COPY pasarela.conf.template /etc/nginx/templates/default.conf.template
COPY pacs.inc.template /etc/nginx/templates/pacs.inc.template
COPY --chmod=755 credencial.envsh /docker-entrypoint.d/10-credencial.envsh
EXPOSE 8090
