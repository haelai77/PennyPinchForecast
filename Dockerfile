# syntax=docker/dockerfile:1
# The API image: app, migrations and the Chronos-2 model. Builds for amd64 and arm64 (Oracle VM):
#   docker build -t pennypinch .
# On start it upgrades the database to the latest migration, then serves on port 8000.

ARG PYTHON=python:3.12-slim-bookworm

# --- dependencies: installed from uv.lock only, so code changes don't reinstall them -----------
FROM ${PYTHON} AS deps
COPY --from=ghcr.io/astral-sh/uv:0.11.28 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project

# --- model: download once and check its SHA-256; only changes when the download script does ------
FROM deps AS model
COPY app/__init__.py app/__init__.py
COPY app/core/__init__.py app/core/config.py app/core/
COPY scripts/__init__.py scripts/download_chronos.py scripts/
RUN CHRONOS_MODEL_PATH=/models/chronos-2.onnx .venv/bin/python -m scripts.download_chronos

# --- runtime: no uv, no build tools, not root -----------------------------------------------------
FROM ${PYTHON}
RUN useradd --create-home --uid 1000 app
WORKDIR /app
COPY --from=deps /app/.venv .venv
COPY --from=model /models/chronos-2.onnx models/chronos-2.onnx
COPY alembic.ini ./
COPY alembic alembic
COPY app app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 CHRONOS_MODEL_PATH=/app/models/chronos-2.onnx
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
CMD ["sh", "-c", "alembic upgrade head && exec fastapi run app/main.py --host 0.0.0.0 --port 8000"]
