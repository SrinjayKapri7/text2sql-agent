# Web UI image (Next.js standalone server).
FROM node:24-slim AS builder
WORKDIR /web
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# Placeholders only for this build step. The real values come from the environment at run time.
RUN BUILD_STANDALONE=1 \
    BETTER_AUTH_URL=http://localhost:3000 \
    BETTER_AUTH_SECRET=build-step-placeholder-not-a-real-secret \
    npm run build


FROM node:24-slim
WORKDIR /web
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=builder --chown=node:node /web/.next/standalone ./
COPY --from=builder --chown=node:node /web/.next/static ./.next/static
COPY --from=builder --chown=node:node /web/public ./public

USER node
EXPOSE 3000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:3000/api/me').then(r => process.exit(r.status === 401 ? 0 : 1), () => process.exit(1))"]
CMD ["node", "server.js"]
