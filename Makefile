# One entrypoint across both toolchains (08-REPO-STRUCTURE).
#
# Two toolchains, and nothing spans both: Python lives only in ml/, JavaScript everywhere else.
# This file delegates and does nothing itself -- if a target here starts containing logic, that
# logic belongs in a script the target calls.

.DEFAULT_GOAL := help
.PHONY: help setup lint test up down train export gate clean

help:  ## Show this help
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

setup:  ## Install dependencies for all three toolchains
	cd ml && uv sync --extra dev
	cd backend && npm ci
	cd frontend && npm ci

lint:  ## ruff + mypy, then eslint on both JavaScript trees
	cd ml && uv run ruff check . && uv run ruff format --check . && uv run mypy src/
	cd backend && npx eslint .
	cd frontend && npx eslint .

test:  ## Run every test suite
	cd ml && uv run pytest
	cd backend && npm test
	cd frontend && npm test

gate:  ## Run the current phase's gate checks; exits non-zero on failure
	cd ml && uv run admet data gate

up:  ## Local stack: backend, worker, ml-server, postgres, redis (frontend deploys separately)
	docker compose -f infra/compose/docker-compose.yml up --build

down:
	docker compose -f infra/compose/docker-compose.yml down

train:  ## Train one config, e.g. make train ARGS="data=bbb_martins model=fusion_all seed=3"
	cd ml && uv run admet train model $(ARGS)

export:  ## Assemble a servable artefact version, e.g. make export VERSION=1.2.0
	cd ml && uv run admet export --version $(VERSION)

clean:  ## Remove build and cache artefacts. Never touches data/ or ml/artifacts/
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	find . -type d -name .pytest_cache -prune -exec rm -rf {} +
	find . -type d -name .ruff_cache -prune -exec rm -rf {} +
	rm -rf frontend/.next
