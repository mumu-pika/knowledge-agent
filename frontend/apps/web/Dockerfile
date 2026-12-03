FROM node:24-alpine AS build
RUN corepack enable
WORKDIR /repo/frontend
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
COPY frontend/packages/api-client/package.json ./packages/api-client/package.json
COPY frontend/packages/ui/package.json ./packages/ui/package.json
COPY frontend/apps/web/package.json ./apps/web/package.json
RUN pnpm install --frozen-lockfile
COPY frontend/packages/api-client ./packages/api-client
COPY frontend/packages/ui ./packages/ui
COPY frontend/apps/web ./apps/web
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
ARG NEXT_PUBLIC_DEMO_LOGIN=false
ENV NEXT_PUBLIC_DEMO_LOGIN=$NEXT_PUBLIC_DEMO_LOGIN
RUN pnpm --filter @knowledge-agent/web build
EXPOSE 3000
CMD ["pnpm", "--filter", "@knowledge-agent/web", "start"]
