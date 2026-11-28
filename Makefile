# One definition of every check, for people and for CI (ADR-009). The GitHub Actions
# workflows call these targets, so moving to another CI system means calling them from
# there; nothing about a check lives only in a pipeline file.
#
#   make check      everything a merge needs: lint, tests, security, web client, Auth0's Action
#   make help       every target

SHELL := /bin/sh
EVAL_DB ?= $(FRIIS_EVAL_DATABASE_URL)
IMAGE_TAG ?= local
PROMTOOL ?= promtool

.PHONY: help install lint test security eval frontend action check monitoring-check image image-scan web-image single-image up

help: ## List the targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | sort

install: ## Install the backend (uv) and the web client (npm)
	uv sync --frozen --extra observability
	cd frontend && npm ci

lint: ## Ruff (lint and format) and mypy, strict
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy

test: ## Every backend test in random order, with the 95% branch-coverage gate
	uv run pytest -n auto --cov --cov-report=term --cov-report=xml:coverage.xml --junitxml=report.xml

security: ## Static analysis of our code, and known vulnerabilities in every dependency
	uv run bandit -q -r src
	uvx --from semgrep==1.183.0 semgrep scan --config p/python --error --metrics=off --quiet src
	uv run pip-audit --skip-editable --progress-spinner off
	cd frontend && npm audit --omit=dev --audit-level=high

eval: ## The golden dev split and the 40 attacks, offline, against their baselines
	@test -n "$(EVAL_DB)" || { echo "set FRIIS_EVAL_DATABASE_URL (never Neon production)"; exit 2; }
	FRIIS_DATABASE_URL="$(EVAL_DB)" uv run python -m friis.db migrate load-data
	FRIIS_DATABASE_URL="$(EVAL_DB)" uv run python -m friis.retrieval ingest
	uv run python -m friis.evaluation run --items eval/golden_v1.jsonl --system graph \
		--database-url "$(EVAL_DB)" --split dev --gate eval/baseline-dev.json
	uv run python -m friis.evaluation run --items eval/adversarial_v1.jsonl --system graph \
		--database-url "$(EVAL_DB)" --gate eval/baseline-adversarial.json

frontend: ## The web client: contract types, lint, types, tests, build
	cd frontend && npm run check

action: ## Auth0's post-login Action, against stand-ins for Auth0 and for FRIIS (needs node)
	node --test deploy/auth0/post-login.test.js

check: lint test security frontend action ## Everything a merge needs

monitoring-check: ## Validate Prometheus configuration and firing/healthy rule fixtures
	cd deploy/monitoring && $(PROMTOOL) check config prometheus.yml
	cd deploy/monitoring && $(PROMTOOL) test rules alerts.test.yml

image: ## Build the API image (the one image every host runs)
	docker build -t friis-api:$(IMAGE_TAG) .

image-scan: ## Known HIGH/CRITICAL vulnerabilities with a fix, in the built API image (needs trivy)
	trivy image --exit-code 1 --severity HIGH,CRITICAL --ignore-unfixed friis-api:$(IMAGE_TAG)

web-image: ## Build the web client image (nginx, static files)
	docker build -f frontend/Dockerfile -t friis-web:$(IMAGE_TAG) .

single-image: ## Build the one-container image: the web client and the API at one address
	docker build -f deploy/single/Dockerfile -t friis:$(IMAGE_TAG) .

up: ## The whole stack locally: web client :8080, API :8000, PostgreSQL :5432
	docker compose up --build
