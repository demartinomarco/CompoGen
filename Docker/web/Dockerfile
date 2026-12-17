# syntax=docker/dockerfile:1
#
# web: SvelteKit app (adapter-node), the UI and BFF (PLAN §3.1, M6).
# Build context: frontend/.
#
# The app reads its configuration at run time through `$env/dynamic/*` (API_URL, PLANTUML_SERVER_URL,
# MOCK_API, PUBLIC_* links, SESSION_COOKIE_SECURE, ORIGIN, PORT), so the image has no build args and one
# image works for every deployment.
ARG NODE_VERSION=24

# --- dependencies ----------------------------------------------------------------------------------------
FROM node:${NODE_VERSION}-slim AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

# --- build -----------------------------------------------------------------------------------------------
FROM deps AS build
COPY . .
RUN npm run build \
 && npm prune --omit=dev --no-audit --no-fund

# --- runtime ---------------------------------------------------------------------------------------------
FROM node:${NODE_VERSION}-slim
ENV NODE_ENV=production \
    HOST=0.0.0.0 \
    PORT=3000
WORKDIR /app
COPY --from=build --chown=node:node /app/package.json ./
COPY --from=build --chown=node:node /app/node_modules ./node_modules
COPY --from=build --chown=node:node /app/build ./build
USER node
EXPOSE 3000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:' + (process.env.PORT || 3000) + '/health').then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"]
CMD ["node", "build"]
