FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --extra ui --no-install-project

COPY src ./src
COPY ui ./ui
COPY evals ./evals
RUN uv sync --frozen --extra ui

RUN useradd --create-home app && mkdir -p /app/data /app/reports && chown app /app/data /app/reports
USER app

EXPOSE 8000 8501
CMD ["uvicorn", "claim_validator.api.main:create_default_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
