# ---- build
FROM node:22-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npx ng build --configuration production

# ---- serve (non-root nginx on 8080, runtime env.js generated at start-up)
FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --chmod=755 docker-entrypoint-env.sh /docker-entrypoint.d/40-env-js.sh
COPY --from=build --chown=101:101 /src/dist/frontend/browser /usr/share/nginx/html
EXPOSE 8080
