# syntax=docker/dockerfile:1.7
#
# One image for every part of OSS-DLP: the admin dashboard (default), the Slack and
# Telegram connectors, the demo and the CLI. Build from the repo root:
#   docker build -f deploy/Dockerfile -t oss-dlp:local .
#
# Base images are pinned by version and digest. To update one, change the tag, then
#   docker buildx imagetools inspect <image:tag>   (copy the top-level Digest)

ARG PYTHON_IMAGE=python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ARG NODE_IMAGE=node:22.23.5-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.10.12@sha256:72ab0aeb448090480ccabb99fb5f52b0dc3c71923bffb5e2e26517a1c27b7fec

FROM ${UV_IMAGE} AS uv

# Admin UI: plain static files, so build it once on the build machine's own arch.
FROM --platform=$BUILDPLATFORM ${NODE_IMAGE} AS admin
WORKDIR /admin
COPY admin/package.json admin/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY admin/ ./
RUN npm run build

# Python dependencies and the package, installed into /app/.venv (not editable).
FROM ${PYTHON_IMAGE} AS build
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /src
COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project --no-editable
COPY README.md LICENSE NOTICE ./
COPY ossdlp ./ossdlp
# No cache mount here, and --reinstall-package: uv keys a local project's built wheel on
# pyproject.toml, so a cached wheel would otherwise ship stale code after a code change.
RUN --mount=from=uv,source=/uv,target=/bin/uv \
    uv sync --frozen --no-dev --no-editable --reinstall-package oss-dlp

# Runtime: no uv, no Node, no build tools.
FROM ${PYTHON_IMAGE}
ARG VERSION=dev
LABEL org.opencontainers.image.title="OSS-DLP" \
      org.opencontainers.image.description="Self-hosted guard that finds secrets and Indian ID numbers in Slack and Telegram, removes them and keeps proof." \
      org.opencontainers.image.source="https://github.com/Harshil-Jani/oss-dlp" \
      org.opencontainers.image.licenses="AGPL-3.0-only" \
      org.opencontainers.image.version="${VERSION}"

RUN useradd --system --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin ossdlp \
    && mkdir -p /data /config \
    && chown 10001:10001 /data

COPY --from=build /app/.venv /app/.venv
COPY --from=admin /admin/dist /app/admin/dist

ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    OSSDLP_IN_CONTAINER=1 \
    OSSDLP_DB_PATH=/data/ossdlp.db \
    OSSDLP_CONFIG=/config/ossdlp.yaml \
    OSSDLP_ADMIN_DIST=/app/admin/dist \
    OSSDLP_HEARTBEAT_FILE=/tmp/ossdlp.heartbeat

USER 10001:10001
WORKDIR /data
VOLUME ["/data"]
EXPOSE 8787

# serve/demo: GET /api/health. slack/telegram: heartbeat file age. Picked from PID 1.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["ossdlp", "healthcheck", "--auto"]

ENTRYPOINT ["ossdlp"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8787"]
