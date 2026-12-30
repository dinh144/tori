FROM node:24-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS build
WORKDIR /app
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN npm install --global pnpm@12.30.1 && pnpm install --frozen-lockfile --prod

FROM node:24-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202
WORKDIR /app
ENV NODE_ENV=production COPILOTKIT_TELEMETRY_DISABLED=true DO_NOT_TRACK=1
COPY --from=build /app/node_modules node_modules
COPY package.json server.mjs ./
USER 10001:10001
CMD ["node", "--max-old-space-size=160", "server.mjs"]
