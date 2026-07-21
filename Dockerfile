FROM python:3.12-slim AS builder

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY --from=ghcr.io/astral-sh/uv:0.8.2 /uv /uvx /bin/
WORKDIR /app
COPY pyproject.toml README.md ./
COPY app ./app
RUN uv sync --no-dev --no-install-project

FROM python:3.12-slim
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UVICORN_ACCESS_LOG=0
LABEL org.opencontainers.image.title="bitp-server" \
      org.opencontainers.image.description="Moderated digital traveler server"
RUN groupadd --system bitp && useradd --system --gid bitp --home-dir /app bitp
WORKDIR /app
COPY --from=builder --chown=bitp:bitp /app/.venv ./.venv
COPY --chown=bitp:bitp app ./app
COPY --chown=bitp:bitp migrations ./migrations
COPY --chown=bitp:bitp alembic.ini pyproject.toml ./
RUN mkdir -p /app/uploads && chown bitp:bitp /app/uploads
USER bitp
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--proxy-headers", "--forwarded-allow-ips", ""]
