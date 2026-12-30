SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help
.DELETE_ON_ERROR:

VENV ?= .venv
PYTHON3 ?= python3
# Use the project environment when it exists, otherwise whatever is on PATH (as in CI).
BIN := $(if $(wildcard $(VENV)/bin/python),$(VENV)/bin/,)
PYTHON := $(if $(BIN),$(BIN)python,$(PYTHON3))
SKYLINE := $(BIN)skyline-3d

OUT_DIR ?= out
CACHE_DIR ?= $(HOME)/.cache/skyline-3d
COV_MIN ?= 85
PORT ?= 8000
API_TEST_PORT ?= 8765
IMAGE ?= skyline-3d-api
SMOKE_DIR := build/dist-check

# Build parameters, e.g. `make build LAT=41.0256 LON=28.9742 LAYERS=1 OUT=out/galata.3mf`
LAT ?= 38.4237
LON ?= 27.1428
RADIUS ?= 300
WIDTH ?= 160
BASE ?= 2.5
Z_SCALE ?= 1.0
OUT ?= $(OUT_DIR)/city.stl
LAYERS ?= 0
PREVIEW ?=
# Extra arguments for `make build` and `make test`
ARGS ?=

FIXTURE := --lat 38.4237 --lon 27.1428 --radius 200 --input-osm tests/fixtures/sample_overpass.json

.PHONY: help setup hooks install install-dev install-mcp install-all \
        lint format format-check fix typecheck check test test-cov pre-commit ci \
        demo demo-layers build inspect izmir-konak izmir-bayrakli istanbul-galata \
        site site-build site-models mcp api api-test docker docker-test version dist dist-check clean clean-out clean-cache

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*## "} \
		/^## --- / {gsub(/^## --- | ---$$/, ""); printf "\n\033[1m%s\033[0m\n", $$0} \
		/^[a-zA-Z0-9_-]+:.*## / {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}' $(firstword $(MAKEFILE_LIST))

## --- Environment ---

setup: ## Create .venv and install the package with development tools
	@$(PYTHON3) -c 'import sys; sys.exit(sys.version_info < (3, 11))' || \
		{ echo "Python 3.11+ is required. Try: make setup PYTHON3=python3.13" >&2; exit 1; }
	$(PYTHON3) -m venv "$(VENV)"
	"$(VENV)/bin/python" -m pip install --upgrade pip
	"$(VENV)/bin/python" -m pip install -e ".[dev]"

hooks: ## Install the Git pre-commit hooks
	$(BIN)pre-commit install

install: ## Install the package in editable mode
	$(PYTHON) -m pip install -e .

install-dev: ## Install with development tools
	$(PYTHON) -m pip install -e ".[dev]"

install-mcp: ## Install with the optional MCP server
	$(PYTHON) -m pip install -e ".[mcp]"

install-all: ## Install with development tools, the MCP server and the HTTP API
	$(PYTHON) -m pip install -e ".[dev,mcp,api]"

## --- Quality ---

lint: ## Run the Ruff linter
	$(BIN)ruff check .

format: ## Format the code with Ruff
	$(BIN)ruff format .

format-check: ## Check formatting without changing files
	$(BIN)ruff format --check .

fix: ## Apply automatic lint fixes, then format
	$(BIN)ruff check --fix .
	$(BIN)ruff format .

typecheck: ## Check the type annotations with mypy
	$(BIN)mypy

check: lint format-check typecheck ## Run lint, format and type checks

test: ## Run the tests (ARGS="-k cache" to filter)
	$(BIN)pytest $(ARGS)

test-cov: ## Run the tests with the coverage threshold (COV_MIN)
	$(BIN)pytest --cov=skyline_3d --cov-report=term-missing --cov-fail-under=$(COV_MIN)

pre-commit: ## Run every pre-commit hook on all files
	$(BIN)pre-commit run --all-files

ci: check test-cov ## Run the same lint, format and test gate as CI

## --- Models ---

demo: ## Build and inspect a sample STL offline
	@mkdir -p "$(OUT_DIR)"
	$(SKYLINE) build $(FIXTURE) --preview "$(OUT_DIR)/demo-preview.svg" --out "$(OUT_DIR)/demo.stl"
	$(SKYLINE) inspect "$(OUT_DIR)/demo.stl"

demo-layers: ## Build and inspect a layered sample 3MF offline
	@mkdir -p "$(OUT_DIR)"
	$(SKYLINE) build $(FIXTURE) --layers \
		--preview "$(OUT_DIR)/demo-layers-preview.svg" --out "$(OUT_DIR)/demo-layers.3mf"
	$(SKYLINE) inspect "$(OUT_DIR)/demo-layers.3mf"

build: ## Build any place (LAT, LON, RADIUS, WIDTH, BASE, Z_SCALE, LAYERS=1, PREVIEW, OUT, ARGS)
	@mkdir -p "$$(dirname "$(OUT)")"
	$(SKYLINE) build \
		--lat $(LAT) --lon $(LON) --radius $(RADIUS) \
		--width-mm $(WIDTH) --base-mm $(BASE) --z-scale $(Z_SCALE) \
		$(if $(filter 1 true yes,$(LAYERS)),--layers) \
		$(if $(PREVIEW),--preview "$(PREVIEW)") \
		$(ARGS) --out "$(OUT)"
	$(SKYLINE) inspect "$(OUT)"

inspect: ## Inspect a model (FILE=out/demo.stl)
	@test -n "$(FILE)" || { echo "Usage: make inspect FILE=path/to/model.stl" >&2; exit 2; }
	$(SKYLINE) inspect "$(FILE)"

# $(call city,name,lat,lon,radius): layered STL and 3MF plus an SVG preview from live OSM data
define city
	@mkdir -p "$(OUT_DIR)"
	$(SKYLINE) build --lat $(2) --lon $(3) --radius $(4) --layers \
		--preview "$(OUT_DIR)/$(1).svg" --out "$(OUT_DIR)/$(1).stl"
	$(SKYLINE) build --lat $(2) --lon $(3) --radius $(4) --layers --out "$(OUT_DIR)/$(1).3mf"
	$(SKYLINE) inspect "$(OUT_DIR)/$(1).stl"
	$(SKYLINE) inspect "$(OUT_DIR)/$(1).3mf"
endef

izmir-konak: ## Izmir Clock Tower from live OSM data (STL, 3MF, SVG)
	$(call city,izmir-konak,38.4189,27.1286,300)

izmir-bayrakli: ## Izmir Bayrakli from live OSM data (STL, 3MF, SVG)
	$(call city,izmir-bayrakli,38.455364,27.189021,300)

istanbul-galata: ## Istanbul Galata Tower from live OSM data (STL, 3MF, SVG)
	$(call city,istanbul-galata,41.0256,28.9742,250)

## --- Site and servers ---

site-build: ## Build the website with the documentation into _site/
	rm -rf _site
	cp -R site _site
	NO_MKDOCS_2_WARNING=1 $(PYTHON) -m mkdocs build --quiet --strict --site-dir _site/docs
	mv _site/docs/404.html _site/404.html

site: site-build ## Build and serve the website locally (PORT=8000)
	$(PYTHON) -m http.server $(PORT) --bind 127.0.0.1 --directory _site

site-models: ## Regenerate the models shown on the website
	$(PYTHON) scripts/build_site_models.py

mcp: ## Start the MCP server over stdio
	$(BIN)skyline-3d-mcp

api: ## Start the HTTP API (PORT=8000)
	$(BIN)skyline-3d-api --port $(PORT)

api-test: ## Run the Bruno collection against the API with sample data (needs bru)
	@$(PYTHON) tests/offline_api.py $(API_TEST_PORT) & server=$$!; \
	trap 'kill $$server' EXIT; \
	curl --silent --fail --output /dev/null --retry 30 --retry-delay 1 --retry-connrefused \
		http://localhost:$(API_TEST_PORT)/health && \
	cd bruno && bru run . -r --env local --env-var baseUrl=http://localhost:$(API_TEST_PORT)

docker: ## Build the container image of the API
	docker build --tag $(IMAGE) .

docker-test: docker ## Run the Bruno collection against the container (needs bru)
	@container=$$(docker run --rm --detach --publish 127.0.0.1:$(API_TEST_PORT):8000 \
		--volume "$(CURDIR)/tests:/tests:ro" --entrypoint python \
		$(IMAGE) /tests/offline_api.py 8000 0.0.0.0) || exit 1; \
	trap 'docker stop --time 5 $$container >/dev/null' EXIT; \
	curl --silent --fail --output /dev/null --retry 30 --retry-delay 1 --retry-all-errors \
		http://localhost:$(API_TEST_PORT)/health && \
	cd bruno && bru run . -r --env local --env-var baseUrl=http://localhost:$(API_TEST_PORT)

## --- Packaging ---

version: ## Print the package version
	@sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml

dist: ## Build the sdist and wheel into dist/
	rm -rf dist
	$(PYTHON) -m build

dist-check: dist ## Build, validate metadata and test the installed wheel
	$(PYTHON) -m twine check --strict dist/*
	rm -rf $(SMOKE_DIR)
	$(PYTHON) -m venv $(SMOKE_DIR)
	$(SMOKE_DIR)/bin/python -m pip install --quiet dist/*.whl
	test "$$($(SMOKE_DIR)/bin/skyline-3d --version)" = "skyline-3d $$($(MAKE) -s --no-print-directory version)"
	$(SMOKE_DIR)/bin/skyline-3d build $(FIXTURE) --layers --out $(SMOKE_DIR)/smoke.3mf
	$(SMOKE_DIR)/bin/skyline-3d inspect $(SMOKE_DIR)/smoke.3mf

## --- Cleanup ---

clean: ## Remove package builds and tool caches, keep generated models
	rm -rf build dist .pytest_cache .ruff_cache .mypy_cache htmlcov .coverage
	find src tests scripts -type d -name __pycache__ -prune -exec rm -rf {} +

clean-out: ## Remove generated STL, 3MF and SVG files from OUT_DIR
	@if [ -d "$(OUT_DIR)" ]; then \
		find "$(OUT_DIR)" -maxdepth 1 -type f \( -name '*.stl' -o -name '*.3mf' -o -name '*.svg' \) -print -delete; \
	fi

clean-cache: ## Remove cached Overpass responses
	@if [ -d "$(CACHE_DIR)" ]; then find "$(CACHE_DIR)" -maxdepth 1 -type f -name '*.json' -print -delete; fi
