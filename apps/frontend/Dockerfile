# Frontend image — build with node, serve with nginx that also proxies /api.
# Same-origin in production means zero CORS configuration in the browser.

FROM node:20-alpine AS builder
WORKDIR /app
COPY package.json package-lock.json* ./
COPY apps/frontend/package.json ./apps/frontend/
COPY packages/shared-interfaces/package.json ./packages/shared-interfaces/
RUN npm install --workspace @baseplate/frontend --include-workspace-root

COPY packages ./packages
COPY apps/frontend ./apps/frontend
RUN npm run build --workspace @baseplate/frontend

FROM nginx:alpine
COPY --from=builder /app/apps/frontend/dist /usr/share/nginx/html
COPY apps/frontend/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
