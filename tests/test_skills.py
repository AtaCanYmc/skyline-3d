"""Skills for AI assistants must only name commands, options and files that exist."""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

import pytest

from skyline_3d import cli

ROOT = Path(__file__).parent.parent
PLUGIN = ROOT / "plugins/skyline-3d"
USER_SKILLS = sorted(PLUGIN.glob("skills/*/SKILL.md"))
PROJECT_SKILLS = sorted(ROOT.glob(".claude/skills/*/SKILL.md"))
SKILLS = USER_SKILLS + PROJECT_SKILLS

pytestmark = pytest.mark.skipif(not PLUGIN.exists(), reason="the package has no skills")

each_skill = pytest.mark.parametrize("path", SKILLS, ids=lambda path: path.parent.name)


def test_both_groups_are_found() -> None:
    assert USER_SKILLS
    assert PROJECT_SKILLS


@each_skill
def test_header_names_the_folder(path: Path) -> None:
    header = path.read_text(encoding="utf-8").split("---\n")[1]
    fields = dict(line.split(": ", 1) for line in header.splitlines())
    assert set(fields) == {"name", "description"}
    assert fields["name"] == path.parent.name
    assert 0 < len(fields["description"]) <= 1024


@each_skill
def test_commands_are_read_by_the_cli(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    for block in re.findall(r"```bash\n(.*?)```", text, re.DOTALL):
        for line in block.replace("\\\n", " ").splitlines():
            words = shlex.split(line.split(" > ")[0])
            if words[0] == "skyline-3d" and words[1:] != ["--version"]:
                cli._build_parser().parse_args(words[1:])


@pytest.mark.parametrize("path", USER_SKILLS, ids=lambda path: path.parent.name)
def test_options_exist(path: Path) -> None:
    named = set(re.findall(r"--[a-z][a-z0-9-]+", path.read_text(encoding="utf-8")))
    recorded = (ROOT / "tests/fixtures/public_interface.json").read_text(encoding="utf-8")
    known = set(re.findall(r"--[a-z][a-z0-9-]+", recorded)) | {"--help", "--version"}
    assert named <= known


@pytest.mark.parametrize("path", PROJECT_SKILLS, ids=lambda path: path.parent.name)
def test_files_and_targets_exist(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    for name in re.findall(r"\b(?:src|tests|docs|site|scripts)/[\w./-]*\w", text):
        assert (ROOT / name).exists(), name
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    for target in re.findall(r"(?:`|^)make ([\w-]+)", text, re.MULTILINE):
        assert re.search(rf"^{target}:", makefile, re.MULTILINE), target


def test_marketplace_points_to_the_plugin() -> None:
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    manifest = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    (entry,) = market["plugins"]
    assert (ROOT / entry["source"]).resolve() == PLUGIN.resolve()
    assert entry["name"] == manifest["name"]
    assert entry["description"] == manifest["description"]
