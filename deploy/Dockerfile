# The worker core talks to: `telegram-mcp serve-http` (docs/worker-api.md).
# Build from the repository root: docker build -f deploy/Dockerfile .
FROM python:3.12-slim

RUN pip install --no-cache-dir uv==0.11.32

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /app
# Dependencies first, so a code change does not reinstall them.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev

RUN useradd --system --uid 10001 --user-group --home-dir /data --no-create-home worker \
    && mkdir -p /data && chown worker:worker /data && chmod 700 /data

ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    TELEGRAM_MCP_DATA_DIR=/data \
    TELEGRAM_MCP_HTTP_HOST=0.0.0.0 \
    TELEGRAM_MCP_HTTP_PORT=8080 \
    TELEGRAM_MCP_ARCHIVE_MODE=off \
    TELEGRAM_MCP_AUTO_SYNC=false

USER worker
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4)"]
CMD ["telegram-mcp", "serve-http"]
