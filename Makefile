SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help

VENV ?= .venv
PYTHON := $(if $(wildcard $(VENV)/bin/python),$(VENV)/bin/python,python3)
PIP := $(if $(wildcard $(VENV)/bin/pip),$(VENV)/bin/pip,pip)
RUFF := $(if $(wildcard $(VENV)/bin/ruff),$(VENV)/bin/ruff,ruff)
PYTEST := $(if $(wildcard $(VENV)/bin/pytest),$(VENV)/bin/pytest,pytest)
SKYLINE := $(if $(wildcard $(VENV)/bin/skyline-3d),$(VENV)/bin/skyline-3d,skyline-3d)
SKYLINE_MCP := $(if $(wildcard $(VENV)/bin/skyline-3d-mcp),$(VENV)/bin/skyline-3d-mcp,skyline-3d-mcp)

OUT_DIR ?= out
CACHE_DIR ?= $(HOME)/.cache/skyline-3d
COV_MIN ?= 80

# Parameterized build defaults (override via `make build LAT=... LON=... OUT=...`)
LAT ?= 38.4237
LON ?= 27.1428
RADIUS ?= 300
WIDTH ?= 160
BASE ?= 2.5
Z_SCALE ?= 1.0
OUT ?= $(OUT_DIR)/city.stl
LAYERS ?= 0
PREVIEW ?=

.PHONY: help setup install install-dev install-mcp install-all \
        lint format format-check check test test-cov ci \
        demo demo-layers build inspect izmir-konak izmir-bayrakli \
        mcp clean clean-cache

help: ## Show available targets and usage
	@printf "skyline-3d Makefile targets:\n\n"
	@awk 'BEGIN {FS = ":.*##"} /^[a-zA-Z0-9_-]+:.*##/ {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

## --- Environment ---

setup: ## Create .venv and install editable package with dev dependencies
	python3 -m venv $(VENV)
	$(VENV)/bin/python -m pip install --upgrade pip
	$(VENV)/bin/pip install -e ".[dev]"

install: ## Install package in editable mode
	$(PIP) install -e .

install-dev: ## Install package with dev dependencies (pytest, pytest-cov, ruff)
	$(PIP) install -e ".[dev]"

install-mcp: ## Install package with optional MCP server dependencies
	$(PIP) install -e ".[mcp]"

install-all: ## Install package with dev and MCP dependencies
	$(PIP) install -e ".[dev,mcp]"

## --- Quality & Tests ---

lint: ## Run Ruff linter
	$(RUFF) check .

format: ## Format code with Ruff
	$(RUFF) format .

format-check: ## Verify Ruff formatting without modifying files
	$(RUFF) format --check .

check: lint format-check ## Run lint and format checks

test: ## Run pytest suite
	$(PYTEST) -v

test-cov: ## Run pytest with coverage report and >= $(COV_MIN)% threshold
	$(PYTEST) --cov=skyline_3d --cov-report=term-missing --cov-fail-under=$(COV_MIN)

ci: check test-cov ## Run full CI gate locally (lint + format-check + coverage tests)

## --- Build & Examples ---

demo: ## Offline smoke build + inspect using sample Overpass fixture (STL)
	@mkdir -p $(OUT_DIR)
	$(SKYLINE) build \
		--lat 38.4237 --lon 27.1428 --radius 200 \
		--width-mm 160 --base-mm 2.5 \
		--input-osm tests/fixtures/sample_overpass.json \
		--preview $(OUT_DIR)/demo-preview.svg \
		--out $(OUT_DIR)/demo.stl
	$(SKYLINE) inspect $(OUT_DIR)/demo.stl

demo-layers: ## Offline build + inspect with --layers (3MF multi-object)
	@mkdir -p $(OUT_DIR)
	$(SKYLINE) build \
		--lat 38.4237 --lon 27.1428 --radius 200 \
		--width-mm 160 --base-mm 2.5 --layers \
		--input-osm tests/fixtures/sample_overpass.json \
		--preview $(OUT_DIR)/demo-layers-preview.svg \
		--out $(OUT_DIR)/demo-layers.3mf
	$(SKYLINE) inspect $(OUT_DIR)/demo-layers.3mf

build: ## Parameterized build (override LAT, LON, RADIUS, WIDTH, BASE, Z_SCALE, LAYERS=1, PREVIEW, OUT)
	@mkdir -p $(dir $(OUT))
	$(SKYLINE) build \
		--lat $(LAT) --lon $(LON) --radius $(RADIUS) \
		--width-mm $(WIDTH) --base-mm $(BASE) --z-scale $(Z_SCALE) \
		$(if $(filter 1 true yes,$(LAYERS)),--layers,) \
		$(if $(PREVIEW),--preview $(PREVIEW),) \
		--out $(OUT)
	$(SKYLINE) inspect $(OUT)

inspect: ## Inspect an STL or 3MF file (usage: make inspect FILE=out/demo.stl)
	@test -n "$(FILE)" || (echo "Usage: make inspect FILE=path/to/model.stl" >&2; exit 2)
	$(SKYLINE) inspect $(FILE)

izmir-konak: ## Live Overpass build for Izmir Clock Tower (Konak) STL + 3MF + SVG preview
	@mkdir -p $(OUT_DIR)
	$(SKYLINE) build \
		--lat 38.4189 --lon 27.1286 --radius 300 \
		--width-mm 160 --base-mm 2.5 --layers \
		--preview $(OUT_DIR)/izmir-konak.svg \
		--out $(OUT_DIR)/izmir-konak.stl
	$(SKYLINE) inspect $(OUT_DIR)/izmir-konak.stl
	$(SKYLINE) build \
		--lat 38.4189 --lon 27.1286 --radius 300 \
		--width-mm 160 --base-mm 2.5 --layers \
		--out $(OUT_DIR)/izmir-konak.3mf
	$(SKYLINE) inspect $(OUT_DIR)/izmir-konak.3mf

izmir-bayrakli: ## Live Overpass build for Izmir Bayrakli (38.455364, 27.189021) STL + 3MF + SVG preview
	@mkdir -p $(OUT_DIR)
	$(SKYLINE) build \
		--lat 38.455364 --lon 27.189021 --radius 300 \
		--width-mm 160 --base-mm 2.5 --layers \
		--preview $(OUT_DIR)/izmir-bayrakli.svg \
		--out $(OUT_DIR)/izmir-bayrakli.stl
	$(SKYLINE) inspect $(OUT_DIR)/izmir-bayrakli.stl
	$(SKYLINE) build \
		--lat 38.455364 --lon 27.189021 --radius 300 \
		--width-mm 160 --base-mm 2.5 --layers \
		--out $(OUT_DIR)/izmir-bayrakli.3mf
	$(SKYLINE) inspect $(OUT_DIR)/izmir-bayrakli.3mf

## --- MCP & Cleanup ---

mcp: ## Start the skyline-3d MCP server over stdio
	$(SKYLINE_MCP)

clean: ## Remove build artifacts, caches, and generated out/ directory
	rm -rf $(OUT_DIR) build dist .pytest_cache .ruff_cache .mypy_cache htmlcov .coverage *.egg-info src/*.egg-info
	find . -type d -name "__pycache__" -not -path "./$(VENV)/*" -exec rm -rf {} +

clean-cache: ## Remove local Overpass API disk cache (~/.cache/skyline-3d)
	rm -rf $(CACHE_DIR)
