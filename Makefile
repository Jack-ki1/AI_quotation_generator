# Modern Makefile — uses uv if available, falls back to pip/venv
PYTHON ?= python3
VENV   := .venv
BIN    := $(VENV)/bin
UV     := $(shell command -v uv 2>/dev/null)

.PHONY: help setup run test lint fix seed docker clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
	| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

setup: ## Create .venv, install deps, create .env, self-check (uv preferred)
	@bash scripts/setup.sh

run: ## Start dev server on http://localhost:8000 (frontend at /frontend)
ifdef UV
	uv run uvicorn app.main:app --reload --port 8000
else
	@test -f $(BIN)/uvicorn || { echo "Run 'make setup' first."; exit 1; }
	$(BIN)/uvicorn app.main:app --reload --port 8000
endif

test: ## Run offline test suite (no API key needed)
ifdef UV
	uv run pytest -v
else
	@test -f $(BIN)/pytest || { echo "Run 'make setup' first."; exit 1; }
	$(BIN)/pytest -v
endif

lint: ## Lint and check formatting (ruff)
ifdef UV
	uv run ruff check .
	uv run ruff format --check .
else
	@test -f $(BIN)/ruff || { echo "ruff not installed. Run 'make setup'."; exit 1; }
	$(BIN)/ruff check .
	$(BIN)/ruff format --check .
endif

fix: ## Auto-fix lint and formatting
ifdef UV
	uv run ruff check . --fix
	uv run ruff format .
else
	@test -f $(BIN)/ruff || { echo "ruff not installed. Run 'make setup'."; exit 1; }
	$(BIN)/ruff check . --fix
	$(BIN)/ruff format .
endif

seed: ## Re-apply data/seed_*.json to DB (upsert)
ifdef UV
	uv run python -m app.seed
else
	@test -f $(BIN)/python || { echo "Run 'make setup' first."; exit 1; }
	$(BIN)/python -m app.seed
endif

docker: ## Build and run via docker compose (http://localhost:8001)
	docker compose up --build

clean: ## Remove caches and generated files
	rm -rf .pytest_cache .ruff_cache .mypy_cache htmlcov
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	rm -f quotations.db test_quotations.db notifications.log
	rm -f output/*.pdf
	rm -f uv.lock
