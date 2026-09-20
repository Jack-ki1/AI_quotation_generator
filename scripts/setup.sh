#!/usr/bin/env bash
# One-command setup — prefers uv, falls back to venv+pip.
set -euo pipefail
cd "$(dirname "$0")/.."
GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
info(){ printf "${GREEN}==>${NC} %s\n" "$1"; }
warn(){ printf "${YELLOW}warning:${NC} %s\n" "$1"; }
fail(){ printf "${RED}error:${NC} %s\n" "$1" >&2; exit 1; }

# uv path (fastest)
if command -v uv >/dev/null 2>&1; then
  info "Using uv $(uv --version)"
  if [ ! -f ".env" ]; then cp .env.example .env; info "Created .env from .env.example"; else info ".env exists — leaving untouched"; fi
  info "Installing dependencies with uv (this can take a minute on first run)"
  uv sync --group dev 2>&1 | tail -n 20 || uv pip install -e ".[all]" && uv pip install pytest pytest-cov httpx ruff
  info "Dependencies installed"
  info "Self-check: uv run python -c 'import app.main'"
  if uv run python -c "import app.main" 2>/dev/null; then info "Application imports OK"; else warn "Import failed — WeasyPrint native libs may be missing. Use Docker: docker compose up --build"; fi
  if uv run pytest -q 2>/dev/null; then info "Test suite passed (no API key needed)"; else warn "Tests did not pass — run 'uv run pytest -v' to see why"; fi
  cat <<EOF

$(info "Setup complete (uv).")

Next steps:
  1. Add API key to .env  (OPENAI_API_KEY=sk-...)
  2. Start server:  uv run uvicorn app.main:app --reload --port 8000
     → Frontend: http://localhost:8000/frontend/  (also / when Accept: text/html)
     → API docs: http://localhost:8000/docs
  3. Or Docker:  docker compose up --build  → http://localhost:8001
EOF
  exit 0
fi

# Fallback: classic venv+pip
PYTHON_BIN=""; for c in python3.12 python3.11 python3 python; do if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info>=(3,11) else 1)' 2>/dev/null; then PYTHON_BIN="$c"; break; fi; done
[ -z "$PYTHON_BIN" ] && fail "No Python 3.11+ found. Install uv (https://docs.astral.sh/uv/) or Python 3.11+."
info "Using $($PYTHON_BIN --version) ($PYTHON_BIN) — uv not found, using venv+pip"
if [ ! -f ".venv/bin/activate" ]; then
  info "Creating .venv"
  "$PYTHON_BIN" -m venv .venv || { warn "venv failed — try: sudo apt-get install -y python3-venv python3-pip"; exit 1; }
fi
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements-dev.txt || pip install --quiet -e .
[ ! -f ".env" ] && cp .env.example .env && info "Created .env from .env.example" || info ".env exists"
if python -c "import app.main" 2>/dev/null; then info "Application imports OK"; else warn "Import failed — WeasyPrint libs missing. On Debian: sudo apt-get install -y libpango-1.0-0 libpangocairo-1.0-0 libcairo2 libgdk-pixbuf-2.0-0"; fi
python -m pytest -q 2>/dev/null && info "Test suite passed" || warn "Tests failed — run 'pytest -v'"
cat <<EOF

$(info "Setup complete (venv).")
Next: source .venv/bin/activate && uvicorn app.main:app --reload --port 8000
EOF
