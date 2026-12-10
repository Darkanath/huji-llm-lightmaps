# The workspace screen (specs/002-ui-workspace/plan.md): built with Vite, served by nginx,
# which also passes /api/ to the backend. Nothing in the bundle is a limit or a setting; the
# screen fetches them from the backend at startup.
FROM node:26.15.0-alpine AS build

WORKDIR /app

# Dependencies first, so a source change does not reinstall them.
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY tsconfig.json vite.config.ts index.html gallery.html ./
COPY src ./src
RUN npx vite build

FROM nginx:1.30.9-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

# Fail the build if the configuration cannot be read.
RUN nginx -t

EXPOSE 80
