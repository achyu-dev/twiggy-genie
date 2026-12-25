# 1. Build the web app
FROM node:22-slim AS web
WORKDIR /web
RUN npm install --global pnpm@12.28.0
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build

# 2. Install the Python dependencies
FROM ghcr.io/astral-sh/uv:0.14.0-python3.14-trixie-slim AS python
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

# 3. The image that runs
FROM python:3.14-slim-trixie
ENV PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PORT=8000
WORKDIR /srv
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin twiggy
COPY --from=python /srv/.venv .venv
COPY app app
# Used at startup to migrate and seed the database
COPY pyproject.toml ./
COPY migrations migrations
COPY scripts scripts
# Owned by the user that runs, because the files may be private to whoever cloned the repo
COPY --chown=10001 data data
COPY --from=web /web/dist frontend/dist
USER 10001
EXPOSE 8000
# If the database cannot be prepared, the container stops, and the host keeps the previous version running.
# Pages that follow an order stay connected, so shutting down does not wait for them forever.
# exec makes uvicorn the main process, so it receives the stop signal and shuts down cleanly.
CMD ["sh", "-c", "python -m scripts.prepare && exec uvicorn app.main:app --host 0.0.0.0 --port $PORT --timeout-graceful-shutdown 20"]
