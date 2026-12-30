"""Lets MkDocs publish the files in docs/ as they are, without a second copy for the website."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from mkdocs.exceptions import PluginError
from mkdocs.structure.files import File

ROOT = Path(__file__).parent.parent
SITE_ASSETS = ("icon.svg", *(f.name for f in (ROOT / "site/assets/fonts").glob("*.woff2")))
OUTSIDE_LINK = re.compile(r"\]\((?:\.\./)+([^)]+)\)")
CONTENTS = re.compile(r"(?:^- \[[^\]]+\]\(#[^)]+\)\n)+\n", re.MULTILINE)


def on_files(files: Any, config: Any) -> Any:
    """Give pages lowercase addresses and take the icon and fonts from the landing page."""
    for file in files.documentation_pages():
        file.dest_uri = file.dest_uri.lower().replace("_", "-")
    for name in SITE_ASSETS:
        folder = "fonts/" if name.endswith(".woff2") else ""
        source = ROOT / "site/assets" / folder / name
        files.append(File.generated(config, f"assets/{folder}{name}", abs_src_path=str(source)))
    return files


def on_page_markdown(markdown: str, page: Any, config: Any, files: Any) -> str:
    """Send links that leave docs/ to GitHub. The theme already shows a table of contents."""
    source = page.file.src_uri
    if source not in config.extra["descriptions"]:
        raise PluginError(f"Add a description for {source} to mkdocs.yml.")
    page.meta["description"] = config.extra["descriptions"][source]
    if "/" not in source:
        markdown = OUTSIDE_LINK.sub(rf"]({config.repo_url}/blob/main/\1)", markdown)
    return CONTENTS.sub("", markdown, count=1)
