# Orchestration is deliberately small: compose for the services, this Makefile for the order.
# COMPOSE can be `docker compose`, `podman compose` or `podman-compose`.
COMPOSE ?= podman compose
CITIES  ?=

.PHONY: help up up-bi down clean bootstrap ingest backfill schedule transform docs test-data \
        trino-cli superset-bootstrap check lint test dbt-parse

help:
	@echo "Stack:      make up | up-bi | down | clean"
	@echo "Data:       make ingest [CITIES=dublin,toronto] | backfill | schedule | transform | docs"
	@echo "Dev:        make check   (ruff + pytest, no containers needed)"
	@echo "Inspect:    make trino-cli"

up:                ## core services: RustFS, Postgres, Polaris, catalog bootstrap, Trino
	$(COMPOSE) up -d --build --wait trino

up-bi:             ## Superset, its MCP server and the dbt-built dataset registration
	$(COMPOSE) --profile bi up -d --build --wait superset superset-mcp

down:
	$(COMPOSE) --profile bi --profile jobs --profile schedule down

clean:             ## stop everything and delete all volumes (data is lost)
	$(COMPOSE) --profile bi --profile jobs --profile schedule down --volumes

bootstrap:         ## re-run the idempotent bucket and catalog bootstrap
	$(COMPOSE) run --rm lakehouse-init

ingest:            ## one ingest pass (stations, status, history month, weather)
	$(COMPOSE) --profile jobs run --rm ingest ingest $(if $(CITIES),--cities $(CITIES),)

backfill:          ## load one more month of Dublin history per run; repeat as needed
	$(COMPOSE) --profile jobs run --rm ingest ingest --cities dublin --parts station,history,weather

schedule:          ## poll the live feeds every 5 minutes in the background
	$(COMPOSE) --profile schedule up -d --build scheduler

transform:         ## dbt deps + build (models, seeds and tests)
	$(COMPOSE) --profile jobs run --rm dbt build

docs:              ## generate dbt docs into dbt/target (open dbt/target/index.html)
	$(COMPOSE) --profile jobs run --rm dbt docs generate

superset-bootstrap: ## re-register Trino and the marts in Superset after dbt has built them
	$(COMPOSE) --profile bi run --rm superset-init

trino-cli:
	$(COMPOSE) exec trino trino --user admin

check: lint test dbt-parse

lint:
	uv run ruff check .
	uv run ruff format --check .

test:
	uv run pytest

dbt-parse:
	cd dbt && uv run dbt deps && uv run dbt parse --profiles-dir .
