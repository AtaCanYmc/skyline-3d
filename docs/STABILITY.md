# Stability and Deprecation

This page says which parts of `skyline-3d` you can build on, and what happens before one of them changes.

## What Is Public

| Interface | Public |
| :--- | :--- |
| Command line | Commands, options with their values and defaults, recipe keys, [exit codes](CLI.md#scripts-and-exit-codes) and the JSON of `inspect --json`. |
| Python | Everything in `skyline_3d.core.__all__`, with its parameters, defaults and fields. |
| HTTP API | Endpoints, request and response fields, and status codes. |
| MCP server | Tools, their parameters and defaults. |
| Files | Data files of `--data`. A later version can read them. |

## What Can Change in Any Release

- **The exact shape of a model.** Better geometry changes volumes and triangles. To repeat a model exactly, keep its [data file](CLI.md#saved-data) and install the same version again.
- Text for people: reports, progress, warnings, error messages and the pages of the previews.
- Colors of the built-in palettes.
- Files in the cache. A new version may download map data again.
- Python modules and names outside `skyline_3d.core.__all__`.
- New options, fields, endpoints and values. Programs should ignore fields they do not know.

## How Something Is Removed

1. A release marks it as deprecated. It keeps working, and the changelog and the guide name the replacement.
2. Using it gives a warning. The command line and the MCP server write it to the error stream, Python raises a `DeprecationWarning`, and the HTTP API marks the field or endpoint as deprecated in its OpenAPI description.
3. A later release removes it. How late depends on the version:

| Version | Earliest removal |
| :--- | :--- |
| Before `1.0` | The next minor version, such as `0.2.0` after `0.1.x`, and at least one release after the warning. |
| From `1.0` on | The next major version, and at least six months after the warning. |

Another default or another meaning of an option counts as a removal. A fix for a security problem or for a model that cannot be printed may skip these steps. The changelog then says so.

## Python Versions

Dropping a Python version needs a new minor version. It does not happen before that Python version has reached its [end of life](https://devguide.python.org/versions/).

## How It Is Checked

`tests/public_interface.py` lists the public names, defaults and values. A test compares them with [the recorded list](../tests/fixtures/public_interface.json), so none of them changes unnoticed. The test does not cover exit codes, status codes and data files. They have their own tests.
