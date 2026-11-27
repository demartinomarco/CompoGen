# syntax=docker/dockerfile:1
#
# web: SvelteKit app (adapter-node), the UI and BFF (PLAN §3.1, M6).
# Build context: frontend/.
#
# Variables imported from `$env/static/*` are inlined at build time, so they are build args here.
# Today that is DIAGRAM_API_URL (src/routes/api/diagrams/backend-url.ts). Variables read through
# `$env/dynamic/*` (recommended for everything deployment-specific: API_URL, PLANTUML_SERVER_URL,
# PUBLIC_* links) come from the container environment at run time instead.
ARG NODE_VERSION=24

# --- dependencies ----------------------------------------------------------------------------------------
FROM node:${NODE_VERSION}-slim AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

# --- build -----------------------------------------------------------------------------------------------
FROM deps AS build
ARG DIAGRAM_API_URL=http://api:8000
ARG PUBLIC_GITHUB_URL=""
ARG PUBLIC_PROJECT_URL=""
ARG PUBLIC_DOCS_URL=""
ENV DIAGRAM_API_URL=${DIAGRAM_API_URL} \
    PUBLIC_GITHUB_URL=${PUBLIC_GITHUB_URL} \
    PUBLIC_PROJECT_URL=${PUBLIC_PROJECT_URL} \
    PUBLIC_DOCS_URL=${PUBLIC_DOCS_URL}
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
  CMD ["node", "-e", "fetch('http://127.0.0.1:' + (process.env.PORT || 3000) + '/').then(r => process.exit(r.status < 500 ? 0 : 1)).catch(() => process.exit(1))"]
CMD ["node", "build"]
