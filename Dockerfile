# ---- Build stage: install the app and its dependencies into a virtualenv with uv ----
FROM python:3.15-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies first, so this layer stays cached until pyproject.toml or uv.lock change.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

# Then the app itself, installed non-editable so the runtime stage only needs .venv.
COPY README.md ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

# ---- Runtime stage: Python plus the virtualenv, running as a non-root user ----
FROM python:3.15-slim

RUN useradd --create-home --uid 1000 app
COPY --from=builder --chown=app:app /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

USER app
EXPOSE 8000
CMD ["uvicorn", "ski_avalanche_warning_app.main:app", "--host", "0.0.0.0", "--port", "8000"]
