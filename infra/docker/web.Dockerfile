# -----------------------------------------------------------------------------
# Next.js (apps/web) — build de producción servido con `next start`.
# Build context: raíz del monorepo (workspace pnpm con packages/ui y icons).
# NEXT_PUBLIC_API_URL se inyecta en build: es la URL que usa el NAVEGADOR.
# -----------------------------------------------------------------------------
FROM node:22-alpine AS base
RUN corepack enable && corepack prepare pnpm@9.15.0 --activate
WORKDIR /repo

FROM base AS deps
COPY pnpm-lock.yaml pnpm-workspace.yaml package.json ./
COPY apps/web/package.json apps/web/
COPY packages/ui/package.json packages/ui/
COPY packages/icons/package.json packages/icons/
RUN pnpm install --frozen-lockfile

FROM deps AS build
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL} \
    NEXT_TELEMETRY_DISABLED=1
COPY tsconfig.base.json ./
COPY packages/ui packages/ui
COPY packages/icons packages/icons
COPY apps/web apps/web
RUN pnpm --filter @civilcode/web build

FROM build AS runtime
ENV NODE_ENV=production
WORKDIR /repo/apps/web
EXPOSE 3000
CMD ["pnpm", "start", "--hostname", "0.0.0.0", "--port", "3000"]
