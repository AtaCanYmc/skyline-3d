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
pre-commit install
```

`make setup` followed by `make hooks` does the same. `make help` lists every target.

On Windows, run `.venv\Scripts\activate` to activate the virtual environment.

## Code Quality and Tests

These checks must pass before you open a PR:

```bash
ruff check .
ruff format --check .
mypy
pytest
```

`make ci` runs the same checks with a coverage threshold of at least `85%`. CI also runs `make dist-check`, which builds the package, installs the wheel in a clean environment and builds a sample model with it.

## Website

The GitHub Pages site is a set of static files under `site/` with no build step. Changes that reach `main` are published by `pages.yml`. To open it locally:

```bash
python -m http.server 8000 --directory site
```

The command builder is `site/assets/builder.js`. Its tests run with Node.js and are skipped without it. After changing a build option, run `skyline-3d schema > site/recipe.schema.json`.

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
- If `tests/test_reference_models.py` fails after an intended geometry change, run `python tests/reference_models.py` and explain the new measurements in the pull request.
- Do not run tests that make real network requests to the Overpass API. Use the sample responses under `tests/fixtures/`.
- When you add or change a CLI flag, update the relevant files in `docs/`. Update both READMEs only if their examples or limits change.
- A new page in `docs/` needs an entry and a description in `mkdocs.yml`. `make site` shows the result, and `make site-build` fails on broken links.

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

## Releases

Releases are automated in `.github/workflows/release-please.yml`:

1. Release Please keeps a release PR open with the next version and changelog, based on the commit messages.
2. Merging that PR creates the tag and the GitHub release.
3. The same run builds the tagged commit, runs `make dist-check` and publishes to PyPI. It also pushes the container image to `ghcr.io/atacanymc/skyline-3d`, with the version and `latest` as tags.

Publishing uses [Trusted Publishing](https://docs.pypi.org/trusted-publishers/), so no API token is stored. It needs this publisher on PyPI, set up once by the project owner:

| Field | Value |
| :--- | :--- |
| PyPI project name | `skyline-3d` |
| Owner | `AtaCanYmc` |
| Repository name | `skyline-3d` |
| Workflow name | `release-please.yml` |
| Environment name | `pypi` |

If publishing fails, fix the cause and use "Re-run failed jobs" on that workflow run. A version that is already on PyPI cannot be uploaded again.
