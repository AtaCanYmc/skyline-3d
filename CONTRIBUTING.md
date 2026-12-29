# Contributing Guide

This document defines the development setup, code standards and pull request process of `skyline-3d`.

## Development Setup

Python `3.11+` is required.

```bash
git clone https://github.com/AtaCanYmc/skyline-3d.git
cd skyline-3d
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pip install pre-commit
pre-commit install
```

On Windows, run `.venv\Scripts\activate` to activate the virtual environment.

## Code Quality and Tests

These checks must pass before you open a PR:

```bash
ruff check .
ruff format --check .
pytest
```

`make ci` runs the same checks with a coverage threshold of at least `80%`.

## Website

The GitHub Pages site is a set of static files under `site/` with no build step. Changes that reach `main` are published by `pages.yml`. To open it locally:

```bash
python -m http.server 8000 --directory site
```

The models on the page are real output. Regenerate them when the geometry pipeline changes:

```bash
python scripts/build_site_models.py
```

## Documentation Language

Documentation is written in English. Two items also have a Turkish version, and both versions must be updated together:

| English | Turkish |
| :--- | :--- |
| `README.md` | `README.tr.md` |
| `site/en/index.html` | `site/index.html` |

## Geometry and Output Rules

- For new mesh generation or union changes, add a unit test asserting that the output is `is_watertight` and has a positive volume.
- Do not run tests that make real network requests to the Overpass API. Use the sample responses under `tests/fixtures/`.
- When you add or change a CLI flag, update both READMEs and the relevant files in `docs/`.

## Branch and Commit Standard

Branch names: `feat/...`, `fix/...`, `docs/...`, `refactor/...`.

Commit messages must follow [Conventional Commits](https://www.conventionalcommits.org/):

| Type | Purpose | Example |
| :--- | :--- | :--- |
| `feat` | New feature or mode | `feat(horizon): add bearing smoothing option` |
| `fix` | Bug fix | `fix(normalize): handle missing building:levels tag gracefully` |
| `docs` | Documentation change | `docs: update printing layer height guidelines` |
| `refactor` | Code change that keeps behavior | `refactor(osm): extract cache key builder` |
| `test` | Adding or updating tests | `test(export): verify watertight stl output` |

## Pull Request Process

- Open small PRs that focus on a single purpose.
- For changes that affect mesh output, add a slicer screenshot and `skyline-3d inspect` output to the PR description. Example slicers: Anycubic Slicer Next, PrusaSlicer, OrcaSlicer.
- Do not merge before all CI checks pass.
