# syntax=docker/dockerfile:1
#
# The FRIIS web client as a container, for hosts that run containers (docker compose,
# AWS, Azure). GitHub Pages serves the same build without it. Build from the repository
# root, because the client's types are checked against docs/openapi.json:
#   docker build -f frontend/Dockerfile -t friis-web .

FROM node:24-slim AS build
WORKDIR /repo/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

# nginx as a non-root user, listening on 8080.
FROM nginxinc/nginx-unprivileged:1.29-alpine AS run
COPY frontend/nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /repo/frontend/dist /usr/share/nginx/html
ENV FRIIS_API_URL=http://localhost:8000
EXPOSE 8080
