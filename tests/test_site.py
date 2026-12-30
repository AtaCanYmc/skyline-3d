"""Checks that search engines get consistent information from both website pages."""

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

SITE = Path(__file__).parent.parent / "site"
BASE = "https://atacanymc.com.tr/skyline-3d/"
PAGES = {BASE: SITE / "index.html", BASE + "en/": SITE / "en" / "index.html"}
ALTERNATES = {"tr": BASE, "en": BASE + "en/", "x-default": BASE + "en/"}

pytestmark = pytest.mark.skipif(not SITE.exists(), reason="the package has no website")


def _content(text: str, name: str) -> str:
    found = re.findall(rf'<meta (?:name|property)="{name}" content="([^"]*)">', text)
    assert len(found) == 1, name
    return found[0]


@pytest.mark.parametrize("url", PAGES)
def test_page_head_is_complete(url: str) -> None:
    text = PAGES[url].read_text(encoding="utf-8")
    title = re.findall(r"<title>(.*?)</title>", text)[0]
    assert f'<link rel="canonical" href="{url}">' in text
    assert dict(re.findall(r'hreflang="([\w-]+)" href="(https[^"]+)"', text)) == ALTERNATES
    assert len(title) <= 65
    assert 110 <= len(_content(text, "description")) <= 160
    assert _content(text, "og:title") == title
    assert _content(text, "og:description") == _content(text, "description")
    assert _content(text, "og:url") == url
    assert text.count("<h1>") == 1

    data = json.loads(text.split('<script type="application/ld+json">')[1].split("</script>")[0])
    assert data["url"] == url
    assert data["description"] == _content(text, "description")


@pytest.mark.parametrize("url", PAGES)
def test_local_files_of_the_page_exist(url: str) -> None:
    page = PAGES[url]
    text = page.read_text(encoding="utf-8")
    links = re.findall(r'(?:src|href)="(?!https?:|#|data:)([^"#]+)', text)
    for sizes in re.findall(r'srcset="([^"]+)"', text):
        links += [part.split()[0] for part in sizes.split(",")]
    guides = {path.stem.lower().replace("_", "-") for path in (SITE.parent / "docs").glob("*.md")}
    for link in links:
        # MkDocs publishes docs/CLI.md as docs/cli/, see scripts/mkdocs_hooks.py.
        if guide := re.fullmatch(r"(?:\.\./)?docs/(?:([\w-]+)/)?", link):
            assert (guide[1] or "readme") in guides, link
        else:
            assert (page.parent / link).exists(), link


def test_sitemap_lists_both_pages_with_their_languages() -> None:
    spaces = {
        "s": "http://www.sitemaps.org/schemas/sitemap/0.9",
        "x": "http://www.w3.org/1999/xhtml",
    }
    root = ET.parse(SITE / "sitemap.xml").getroot()
    entries = root.findall("s:url", spaces)
    assert [entry.findtext("s:loc", None, spaces) for entry in entries] == list(PAGES)
    for entry in entries:
        links = {link.get("hreflang"): link.get("href") for link in entry.findall("x:link", spaces)}
        assert links == ALTERNATES


def test_every_guide_is_on_the_documentation_website() -> None:
    config = (SITE.parent / "mkdocs.yml").read_text(encoding="utf-8")
    navigation = config.split("\nnav:\n")[1]
    docs = SITE.parent / "docs"
    for path in docs.rglob("*.md"):
        name = path.relative_to(docs).as_posix()
        assert f": {name}\n" in navigation, name
        description = re.findall(rf"^    {re.escape(name)}: (.+)$", config, re.MULTILINE)
        assert len(description) == 1, name
        assert len(description[0]) <= 160, name
