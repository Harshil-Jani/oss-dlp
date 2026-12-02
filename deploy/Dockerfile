# Admin UI: built once here, served as static files by `ossdlp serve`. No Node at runtime.
FROM node:22-slim AS admin
WORKDIR /admin
COPY admin/package.json admin/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY admin/ ./
RUN npm run build

FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.10 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Dependencies first, so code changes do not reinstall them.
COPY pyproject.toml uv.lock README.md NOTICE ./
RUN uv sync --frozen --no-dev --no-install-project

COPY ossdlp ./ossdlp
COPY --from=admin /admin/dist ./admin/dist
RUN uv sync --frozen --no-dev

RUN useradd --system --uid 10001 --no-create-home ossdlp \
    && mkdir -p /data /config \
    && chown ossdlp /data

USER ossdlp
ENV PATH=/app/.venv/bin:$PATH \
    OSSDLP_DB_PATH=/data/ossdlp.db \
    OSSDLP_CONFIG=/config/ossdlp.yaml \
    PYTHONUNBUFFERED=1

VOLUME ["/data"]
ENTRYPOINT ["ossdlp"]
CMD ["slack"]
