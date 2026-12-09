# syntax=docker/dockerfile:1
#
# The FRIIS web client as a container, for hosts that run containers (docker compose,
# AWS, Azure). GitHub Pages serves the same build without it. Next.js builds it (with
# Turbopack) into static files; nginx serves them. Build from the repository root:
#   docker build -f frontend/Dockerfile -t friis-web .

FROM node:26-slim AS build
WORKDIR /repo/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

# nginx as a non-root user, listening on 8080.
FROM nginxinc/nginx-unprivileged:1.29-alpine AS run
COPY frontend/nginx/default.conf.template /etc/nginx/templates/default.conf.template
# The static export: one folder of plain files, no Node.js at run time.
COPY --from=build /repo/frontend/out /usr/share/nginx/html
ENV FRIIS_API_URL=http://localhost:8000
EXPOSE 8080
