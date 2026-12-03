# syntax=docker/dockerfile:1
# Two stages: the builder installs dependencies and builds the station database;
# the final image gets only the result, without uv or its download cache.

# --- Build stage -------------------------------------------------------------------
FROM python:3.14-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.11.6 /uv /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_DEV=1 \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# Dependencies first, so a code change does not reinstall them (Docker layer cache).
# The cache mount keeps uv's downloads between builds without putting them in a layer.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project

COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked

# Build the station database now, fully offline: the Census places and the Nominatim
# answers are committed under data/, so no network is needed here.
ENV PATH="/app/.venv/bin:$PATH"
RUN python manage.py migrate --noinput \
    && python manage.py load_places \
    && python manage.py load_stations

# --- Final stage -------------------------------------------------------------------
# Same base image as the builder, so the virtual environment's Python path matches.
FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --system --gid 999 app \
    && useradd --system --gid 999 --uid 999 --create-home app

COPY --from=builder --chown=app:app /app /app

WORKDIR /app
USER app

EXPOSE 8000
# --preload builds the station index once in the master, before workers fork.
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--preload", "--access-logfile", "-"]
