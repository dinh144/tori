FROM node:24-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS build
WORKDIR /app
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN npm install --global pnpm@12.30.1 && pnpm install --frozen-lockfile
COPY index.html tsconfig.json vite.config.ts ./
COPY public public
COPY src src
# Public by design; the storefront hides card payment when it is empty.
ARG VITE_STRIPE_PUBLISHABLE_KEY=
ARG VITE_WEBMCP_ENABLED=false
# Public host name, for the absolute addresses in the link-preview tags.
ARG TORI_SITE=
RUN pnpm build
# Brotli at its best level is too slow to run per request; Caddy serves these files.
RUN cd dist/assets && node -e 'for (const f of fs.readdirSync(".")) if (/\.(js|css)$/.test(f)) fs.writeFileSync(f + ".br", zlib.brotliCompressSync(fs.readFileSync(f)))'

FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
