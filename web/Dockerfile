# PlanWise web UI. Build context = the REPO ROOT (see docker-compose.yml), because the UI
# compiles in docs/example-queries.sql and tests/fixtures/plans/*.json.

# ---- Stage 1: build the static files with Node ----
FROM node:24-alpine AS build
WORKDIR /repo/web

COPY web/package.json web/package-lock.json ./
# `npm ci` installs exactly what the lock file says (and fails if it is out of date).
RUN npm ci --no-fund --no-audit

COPY docs/example-queries.sql /repo/docs/example-queries.sql
COPY tests/fixtures/plans /repo/tests/fixtures/plans
COPY web ./
RUN npm run build

# ---- Stage 2: serve them with nginx. Node and node_modules are not in the final image ----
# The "unprivileged" image runs as a non-root user and listens on 8080.
FROM nginxinc/nginx-unprivileged:alpine
COPY web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /repo/web/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/"]
