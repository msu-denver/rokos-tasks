# File: Makefile
# Description: One command per task, used the same way by humans, AI
#     agents, and CI. Targets that need Docker, the database, or campaigns
#     are added when those pieces exist (see docs/roadmap.md §5.3).
# Author(s): Tyler Black, Richard Hall, Steph Rivera

PYTHON ?= python3
LINT_PATHS = src tests scripts deploy
# Extra pytest arguments for `make coverage-run`, for example
# PYTEST_ARGS=tests/unit. CI uses it to run the suite as parallel jobs.
PYTEST_ARGS ?=
# What `make coverage-run` starts first. A CI job whose tests never reach
# the Docker runner passes COVERAGE_DEPS=db and skips building it.
COVERAGE_DEPS ?= db runner

.PHONY: setup lint fmt test coverage coverage-run coverage-report check dev up down db runner migrate seed validate-campaigns \
	validate-dialogue generate-campaigns generate-local stock-local \
	generate-campaigns-and-play llm-smoke llm-spend refill

## Install pinned dependencies.
setup:
	$(PYTHON) -m pip install -r requirements.txt

## Ruff lint + format check, pycodestyle, and the header check.
lint:
	$(PYTHON) -m ruff check $(LINT_PATHS)
	$(PYTHON) -m ruff format --check $(LINT_PATHS)
	$(PYTHON) -m pycodestyle --max-line-length=79 --ignore=E203,W503 \
		$(LINT_PATHS)
	$(PYTHON) scripts/check_headers.py

## Apply safe lint fixes, then auto-format. In that order, because a fix
## can leave code the formatter would lay out differently.
fmt:
	$(PYTHON) -m ruff check --fix $(LINT_PATHS)
	$(PYTHON) -m ruff format $(LINT_PATHS)

## Start Postgres db container for local testing if not running in CI.
db:
	@if [ "$$CI" != "true" ]; then \
		docker compose up -d --wait db; \
	fi

## Build and start the sandbox runner container (also in CI: the
## hostile-code suite in tests/runner/ runs against it).
runner:
	docker compose up -d --build --wait runner

## Run database migrations up to head revision.
migrate:
	$(PYTHON) -m alembic upgrade head

## All tests, Selenium included. LLM_MODE is forced to fake.
test: db runner
	LLM_MODE=fake $(PYTHON) -m pytest

## Tests under coverage; fails under 90%. HTML report in htmlcov/.
coverage: coverage-run coverage-report

## The test run alone. It writes coverage data to COVERAGE_FILE
## (.coverage by default). CI runs it once per job with its own
## PYTEST_ARGS, then combines the data files before reporting.
coverage-run: $(COVERAGE_DEPS)
	LLM_MODE=fake $(PYTHON) -m coverage run -m pytest $(PYTEST_ARGS)

## The HTML and terminal reports from the coverage data on disk.
## (The leading "-" keeps going if html trips fail_under, so the report
## below still prints the missing lines before failing.)
coverage-report:
	-$(PYTHON) -m coverage html
	$(PYTHON) -m coverage report

## Seed the committed campaigns into the database. It runs only the checks
## that don't play a program: CI (`make validate-campaigns`) already played
## every committed file in full, so it needs no runner and takes seconds.
seed: db
	$(PYTHON) scripts/seed.py

## Validate every committed campaign file (seeds and generated).
## Generated campaigns play in the runner, so it starts first.
validate-campaigns: runner
	$(PYTHON) scripts/validate_campaigns.py

## ---- LLM (US11). Settings: config/llm.toml and config/README.md. ----
## Generate campaigns with Azure. HUMANS ONLY: spends real credit, and
## needs CONFIRM_LIVE, AZURE_OPENAI_ENDPOINT, and AZURE_OPENAI_API_KEY in
## your shell. Needs `make runner db`. Writes to content/campaigns/generated/.
## Example: make generate-campaigns TIER=hard COUNT=1
generate-campaigns:
	LLM_MODE=live $(PYTHON) scripts/generate_campaigns.py \
		--tier $(TIER) --count $(or $(COUNT),1) \
		$(if $(RECORD),--record "$(RECORD)")

## The same pipeline free, on an AI tool you already have: BACKEND=codex
## (the default), claude, or gemini (config/llm.toml [command]). Needs
## `make runner`. No Azure, no ledger.
## Example: make generate-local TIER=medium BACKEND=claude OUT=/tmp/campaigns
generate-local: runner
	$(PYTHON) scripts/generate_campaigns.py --local \
		--tier $(TIER) --count $(or $(COUNT),1) \
		$(if $(BACKEND),--backend $(BACKEND)) \
		$(if $(OUT),--out "$(OUT)") $(if $(RECORD),--record "$(RECORD)") \
		$(if $(SHAPE),--shape "$(SHAPE)")

## Top every tier (or TIER) up to its stock of committed generated
## campaigns ([pool] fresh_per_tier), free on a local AI tool. Review and
## commit what it writes to content/campaigns/generated/.
## Example: make stock-local BACKEND=gemini
stock-local: runner
	$(PYTHON) scripts/generate_campaigns.py --local --fill \
		--tier $(or $(TIER),all) $(if $(BACKEND),--backend $(BACKEND))

## One command to play a freshly generated campaign (HUMANS ONLY: spends
## Azure credit). Starts db and runner, updates the database, reads the
## endpoint and key from Azure (`az login` first; the key never touches a
## file), generates one campaign for TIER, then starts the game on
## http://localhost:8000. Example: make generate-campaigns-and-play TIER=easy
AZURE_GROUP ?= rokos-tasks-rg
AZURE_RESOURCE ?= rokos-tasks-openai-533e46
generate-campaigns-and-play: db runner
	$(PYTHON) -m alembic upgrade head
	AZURE_OPENAI_ENDPOINT="$$(az cognitiveservices account show \
		-g $(AZURE_GROUP) -n $(AZURE_RESOURCE) \
		--query properties.endpoint -o tsv 2>/dev/null)" \
	AZURE_OPENAI_API_KEY="$$(az cognitiveservices account keys list \
		-g $(AZURE_GROUP) -n $(AZURE_RESOURCE) \
		--query key1 -o tsv 2>/dev/null)" \
	CONFIRM_LIVE=yes LLM_MODE=live $(PYTHON) scripts/generate_campaigns.py \
		--tier $(or $(TIER),easy) --count $(or $(COUNT),1)
	docker compose up --build web

## One tiny live call that proves the Azure setup works (HUMANS ONLY).
llm-smoke:
	LLM_MODE=live $(PYTHON) scripts/llm_tools.py smoke

## Print LLM spend per model and job, and what's left under the caps.
llm-spend:
	$(PYTHON) scripts/llm_tools.py spend

## Run the background pool refill job in the foreground (HUMANS ONLY:
## live mode). Pass the same three variables as generate-campaigns
## through your shell. `make up` also starts it; it only generates when
## LLM_MODE is live.
refill:
	LLM_MODE=live docker compose up --build refill

## Validate Overlord dialogue content.
validate-dialogue:
	$(PYTHON) -m scripts.validate_dialogue

## What CI runs: lint, content validation, and coverage.
check: lint validate-dialogue validate-campaigns coverage

## Flask with auto-reload on http://localhost:8001. It runs in Compose
## (the web-dev service), so it starts db and runner first and can reach
## the internal-only runner. CI has no Compose stack, so there it runs
## Flask on the host instead.
dev:
	@if [ "$$CI" = "true" ]; then \
		$(PYTHON) -m flask --app src.app:create_dev_app run --debug \
			--port 8001; \
	else \
		docker compose --profile dev up --build web-dev; \
	fi

## Start web, db, and runner containers with Docker Compose.
up:
	docker compose up --build

## Stop and remove the Compose containers, web-dev included (plain
## `down` skips services in an inactive profile).
down:
	docker compose --profile dev down
