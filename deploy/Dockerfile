ARG NODE_IMAGE=node:24-alpine@sha256:116b800c3754b440ee0aa3ed2f20f5bf3d99a554bfd9adeea09ea8017f6e85f5
FROM ${NODE_IMAGE} AS deps
WORKDIR /app
COPY app/game/package.json app/game/package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund && npm cache clean --force

FROM ${NODE_IMAGE}
WORKDIR /app
ENV NODE_ENV=production HOST=0.0.0.0 OPS_PORT=3100 MON_PORT=3101 \
    TRUST_PROXY=0 SP_STUDIO=off SP_PLUGIN_SCRIPTS=off \
    SP_MAX_CONNECTIONS=32 SP_MAX_ROOMS=6 SP_MAX_VERSION_HOSTS=2
COPY --from=deps /app/node_modules ./node_modules
COPY app/ ./
RUN ln -s ../node_modules game/node_modules \
    && ln -s ../node_modules game_ops/node_modules \
    && node game/tools/vendor.mjs \
    && node game_ops/tools/vendor.mjs
USER node
EXPOSE 3100 3101
HEALTHCHECK --interval=30s --timeout=4s --start-period=20s \
    CMD wget -q -O /dev/null http://127.0.0.1:3100/healthz && wget -q -O /dev/null http://127.0.0.1:3101/healthz || exit 1
CMD ["node", "start.js"]
