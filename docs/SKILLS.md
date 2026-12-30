# Skills for AI Assistants

Skills are short instructions that an AI assistant reads when a task needs them. The skills of `skyline-3d` teach it to choose a good area and scale, to check a model before it is printed, and to be open about heights that are only guesses.

- [Install the Plugin](#install-the-plugin)
- [What to Ask For](#what-to-ask-for)
- [Skills or MCP Server](#skills-or-mcp-server)
- [Skills for Contributors](#skills-for-contributors)

## Install the Plugin

In [Claude Code](https://code.claude.com/docs/), run these commands in a terminal:

```bash
claude plugin marketplace add AtaCanYmc/skyline-3d
claude plugin install skyline-3d@skyline-3d
```

The plugin contains two text files and starts no program of its own. The assistant runs the [command line](CLI.md), so `skyline-3d` must be installed. It asks before it installs anything.

| Skill | What it covers |
| :--- | :--- |
| [`city-model`](../plugins/skyline-3d/skills/city-model/SKILL.md) | Place, area, scale, options, recipes, and how to read the report |
| [`city-print`](../plugins/skyline-3d/skills/city-print/SKILL.md) | Printer size, slicer settings, colors, tiles, inlays, and causes of failed prints |

Other assistants that support the `SKILL.md` format can use copies of these folders. Only Claude Code has been tried.

## What to Ask For

The assistant picks the skill by itself:

- "Make a wall piece of the old town of Porto with hills."
- "I ran the Istanbul marathon. Put my GPX track on a city model."
- "Will `galata.3mf` fit my 180x180x180 printer, and can I print it in two colors without a color unit?"
- "Here is a photo of my print. Why are there gaps in the small houses?"

## Skills or MCP Server

Both work on their own and together.

| | Skills | [MCP server](MCP.md) |
| :--- | :--- | :--- |
| Contains | Knowledge about good models and prints | Tools that look up, build and check |
| Needs | An assistant that can run commands | Any MCP client |
| Options | All of the command line | Most of them |

## Skills for Contributors

Three more skills are in `.claude/skills/`. Claude Code finds them when it runs in a clone of the repository.

| Skill | What it covers |
| :--- | :--- |
| [`add-build-option`](../.claude/skills/add-build-option/SKILL.md) | Every interface, guide and record that a new option touches |
| [`change-geometry`](../.claude/skills/change-geometry/SKILL.md) | Rules and proof for changes to the mesh |
| [`release`](../.claude/skills/release/SKILL.md) | Checks before and after a version is published |

`tests/test_skills.py` fails when a skill names an option, a file or a `make` target that does not exist.
