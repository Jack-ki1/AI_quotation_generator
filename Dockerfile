# syntax=docker/dockerfile:1.6
# Multi-stage, minimal runtime image — uv for fast installs
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_LINK_MODE=copy

WORKDIR /app

# System deps for WeasyPrint (native libs) — cache separately
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpango-1.0-0 libpangocairo-1.0-0 libcairo2 libgdk-pixbuf-2.0-0 \
    libffi8 shared-mime-info fonts-dejavu-core curl \
    && rm -rf /var/lib/apt/lists/*

# Dependencies first (cached)
COPY pyproject.toml README.md ./
COPY app/__init__.py app/__init__.py
# Use uv to sync without project source (fast, cached)
RUN uv sync --no-install-project --no-dev 2>&1 | tail -n 20 || pip install -e .

# Project source
COPY . .
RUN uv sync --no-dev 2>&1 | tail -n 20 || pip install -e . \
    && mkdir -p output \
    && uv run python -c "import app.main; print('import ok')" || python -c "import app.main"

# Non-root user
RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=12s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health', timeout=4).status==200 else 1)" || exit 1

CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
