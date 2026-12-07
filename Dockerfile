# --- React app ---------------------------------------------------------------
FROM node:26-trixie-slim AS frontend-source
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./

FROM frontend-source AS frontend-lint
CMD ["npm", "run", "lint"]

FROM frontend-source AS frontend
RUN npm run build

# --- Claude Code and Codex, unmodified and pinned ----------------------------
# Check the flags in app/scout/runners/ before changing a version. Claude Code plans
# to make --bare the default for `claude -p`, and --bare ignores subscription logins.
FROM node:26-trixie-slim AS ai-tools
RUN npm install -g --prefix /opt/ai-tools --allow-scripts=@anthropic-ai/claude-code \
    @anthropic-ai/claude-code@2.1.336 \
    @openai/codex@0.174.0

# --- Python app --------------------------------------------------------------
FROM python:3.15-slim-trixie AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH
RUN useradd --create-home --uid 1000 app
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev
COPY backend/ LICENSE ./

# WeasyPrint, which renders CVs, needs Pango, and cv-gen's styles use DejaVu fonts.
FROM base AS pdf
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

FROM pdf AS tests
RUN uv sync --locked
CMD ["pytest", "-q", "-p", "no:cacheprovider"]

FROM base AS worker
# Node needs libatomic, which the Python image doesn't have.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ai-tools /usr/local/bin/node /usr/local/bin/node
COPY --from=ai-tools /opt/ai-tools /opt/ai-tools
ENV PATH=/opt/ai-tools/bin:$PATH CODEX_HOME=/home/app/.codex
RUN install -d -o app -g app /home/app/.codex
USER app
CMD ["python", "-m", "app.scout.worker"]

FROM pdf AS api
COPY --from=frontend /frontend/dist /app/static
USER app
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
