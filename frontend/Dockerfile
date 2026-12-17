FROM node:24-alpine AS web
RUN npm install --global pnpm@12
WORKDIR /web
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
RUN pnpm build

# Caddy sirve la web, pasa /api a la API y, con un dominio propio, obtiene y renueva el certificado HTTPS.
FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=web /web/dist /srv
