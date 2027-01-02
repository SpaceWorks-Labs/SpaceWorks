FROM node:22-alpine AS deps

WORKDIR /app

COPY package*.json ./
RUN npm ci

# Development target: the Vite dev server with HMR. docker-compose.dev.yml
# bind-mounts ./frontend over /app, so the only thing this stage contributes is
# the installed node_modules (kept alive by an anonymous volume on /app/node_modules).
FROM deps AS dev

EXPOSE 5000

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]

FROM deps AS build

ARG VITE_API_URL=/api
ARG VITE_TENANT_TOKEN=
ARG VITE_PUBLIC_API_KEY=
ARG VITE_PUBLIC_CLIENT_ID=
ARG VITE_EVENT_UPLOAD_ORIGINS=
ARG BUILD_GIT_SHA=

ENV VITE_API_URL=$VITE_API_URL
ENV VITE_TENANT_TOKEN=$VITE_TENANT_TOKEN
ENV VITE_PUBLIC_API_KEY=$VITE_PUBLIC_API_KEY
ENV VITE_PUBLIC_CLIENT_ID=$VITE_PUBLIC_CLIENT_ID
ENV VITE_EVENT_UPLOAD_ORIGINS=$VITE_EVENT_UPLOAD_ORIGINS

COPY . .
RUN if [ -n "$BUILD_GIT_SHA" ]; then export SPACEWORKS_BUILD_REVISION="$BUILD_GIT_SHA"; fi \
    && npm run build

FROM nginx:1.30.9-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY docker-entrypoint.d/30-write-config.sh /docker-entrypoint.d/30-write-config.sh
COPY docker-entrypoint.d/40-web-analytics.sh /docker-entrypoint.d/40-web-analytics.sh
COPY docker/control-plane-allowlist.sh /usr/local/lib/spaceworks/control-plane-allowlist.sh
COPY docker-entrypoint.d/40-control-plane.sh /docker-entrypoint.d/40-control-plane.sh
# Strip any CRLF the host may have introduced (git autocrlf on Windows) so the
# `#!/bin/sh` shebang resolves — a trailing `\r` makes the kernel look for `/bin/sh\r` (exit 127).
RUN sed -i 's/\r$//' /docker-entrypoint.d/30-write-config.sh && chmod +x /docker-entrypoint.d/30-write-config.sh
RUN sed -i 's/\r$//' /docker-entrypoint.d/40-web-analytics.sh && chmod +x /docker-entrypoint.d/40-web-analytics.sh
RUN sed -i 's/\r$//' /usr/local/lib/spaceworks/control-plane-allowlist.sh /docker-entrypoint.d/40-control-plane.sh     && chmod +x /usr/local/lib/spaceworks/control-plane-allowlist.sh /docker-entrypoint.d/40-control-plane.sh     && mkdir -p /etc/nginx/spaceworks.d
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
