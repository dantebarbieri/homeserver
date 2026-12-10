# Skyjo's frontend, served by nginx, from the static build inside the pinned
# skyjo server image (the repository's root Dockerfile). Skyjo's own
# docker/frontend.Dockerfile can't build its current main: it omits the
# vendored accounts packages and the skyjo-calibrate workspace stub. Taking the
# static files from the server image also keeps the pair on one build.
# Built by scripts/deploy-games.sh; never by Compose.
ARG SKYJO_SERVER_IMAGE=skyjo-server:candidate
FROM ${SKYJO_SERVER_IMAGE} AS app

FROM nginx:alpine
ARG SKYJO_REF
# The repository's nginx config: SPA fallback, asset caching, /api/ to backend:8080.
ADD https://raw.githubusercontent.com/dantebarbieri/skyjo/${SKYJO_REF}/docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=app /var/www/static/ /usr/share/nginx/html/
RUN chmod 0644 /etc/nginx/conf.d/default.conf
EXPOSE 80
# 127.0.0.1: nginx listens on IPv4 only and busybox wget tries ::1 first.
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD wget --quiet --spider http://127.0.0.1/ || exit 1
