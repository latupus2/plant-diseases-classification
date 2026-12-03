# syntax=docker/dockerfile:1

# ---- build: compile the SPA into /app/dist ----
FROM node:24-alpine AS build
WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts

COPY . .
# VITE_* values are baked in at build time.
ARG VITE_POLL_INTERVAL_MS=1000
ARG VITE_POLL_TIMEOUT_MS=60000
ENV VITE_POLL_INTERVAL_MS=$VITE_POLL_INTERVAL_MS \
    VITE_POLL_TIMEOUT_MS=$VITE_POLL_TIMEOUT_MS \
    VITE_API_MOCKING=false
RUN npm run build

# ---- runtime: nginx serves the SPA and proxies /api to ld-srv ----
FROM nginx:1.29-alpine AS runtime

# Rendered by the nginx image's entrypoint (envsubst) on container start.
ENV BACKEND_URL=http://host.docker.internal:8081
ENV NGINX_ENVSUBST_FILTER=^BACKEND_URL$
COPY docker/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1/healthz || exit 1
