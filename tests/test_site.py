"""Check the published site at its real GitHub Pages project prefix."""

from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote, urljoin, urlsplit
import xml.etree.ElementTree as ET

import pytest


PROJECT = Path(__file__).resolve().parents[1]
ORIGIN = "https://2-mo.github.io"
BASE = "/pimux/"


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.anchors = []
        self.links = []
        self.translations = {}
        self.meta = {}
        self.headings = []
        self.scripts = []
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        if "id" in attrs:
            self.anchors.append(attrs["id"])
        for key in ("href", "src", "srcset", "data-index"):
            if key in attrs:
                self.links.append(attrs[key])
        if tag == "html":
            self.language = attrs["lang"]
        if tag == "link" and attrs.get("rel") == "alternate":
            self.translations[attrs["hreflang"]] = attrs["href"]
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonical = attrs["href"]
        if tag == "meta" and "name" in attrs:
            self.meta[attrs["name"]] = attrs["content"]
        if tag == "h1":
            self.headings.append(attrs)
        if tag == "script":
            self.scripts.append(attrs["src"])
        if tag == "img":
            assert "alt" in attrs and "width" in attrs and "height" in attrs
        # app.js assigns role=tabpanel. Keep figures and captions inside it.
        if "stage" in attrs.get("class", "").split():
            assert tag == "div"


@pytest.fixture(scope="module")
def website(tmp_path_factory):
    directory = tmp_path_factory.mktemp("www") / "pimux"
    subprocess.run([sys.executable, PROJECT / "site/build.py", "--out", directory], check=True)
    pages = {}
    for path in directory.rglob("index.html"):
        name = path.parent.relative_to(directory).as_posix()
        url = BASE if name == "." else BASE + name + "/"
        pages[url] = Page(path)
    return directory, pages


def test_translation_pairs_and_canonical_urls(website):
    output, pages = website
    assert len(pages) == 22
    for url, page in pages.items():
        assert len(page.headings) == 1 and page.meta["description"], url
        assert len(set(page.anchors)) == len(page.anchors), url
        assert page.canonical == ORIGIN + url
        assert page.language == ("zh-CN" if url.startswith(BASE + "zh/") else "en")
        for code in ("en", "zh-CN"):
            translation = pages[urlsplit(page.translations[code]).path]
            assert translation.language == code and translation.translations == page.translations
        assert page.translations["x-default"] == page.translations["en"]
        assert len(page.scripts) == 1 and page.scripts[0].startswith(BASE + "assets/")
    entries = ET.parse(output / "sitemap.xml").findall(".//{*}loc")
    assert {item.text for item in entries} == {ORIGIN + path for path in pages}


def test_page_links_assets_and_search_targets(website):
    output, pages = website
    links = [(url, target) for url, page in pages.items() for target in page.links]
    for code in ("en", "zh"):
        entries = json.loads((output / f"assets/search-{code}.json").read_text())
        prefix = BASE + ("zh/" if code == "zh" else "") + "docs/"
        assert len({row["page"] for row in entries}) == 10
        assert all(row["url"].startswith(prefix) for row in entries)
        assert any("ProxyJump" in row["text"] for row in entries)
        assert any("pimux ls --json" in row["text"] for row in entries)
        assert any("pimux motion off" in row["text"] for row in entries)
        assert any(("会话卡片" if code == "zh" else "session card") in row["title"] for row in entries)
        assert any(("连接时间线" if code == "zh" else "connection timeline") in row["title"] for row in entries)
        links += [(prefix, row["url"]) for row in entries]
    for source, href in links:
        parsed = urlsplit(urljoin(ORIGIN + source, href))
        if parsed.hostname != "2-mo.github.io":
            assert parsed.scheme == "https", (source, href)
            continue
        path = unquote(parsed.path)
        assert path.startswith(BASE), (source, href)
        if path in pages:
            if parsed.fragment:
                assert unquote(parsed.fragment) in pages[path].anchors, (source, href)
        else:
            assert (output / path.removeprefix(BASE)).is_file(), (source, href)
    for asset in re.findall(r"url\(([^)]+)\)", (output / "assets/style.css").read_text()):
        assert (output / "assets" / asset).is_file()


def test_landing_installers_and_real_dashboard_previews(website):
    output, pages = website
    for language, prefix, readme in (("en", "", PROJECT / "README.md"),
                                    ("zh", "zh/", PROJECT / "docs/README.zh-CN.md")):
        home = (output / prefix / "index.html").read_text()
        workspace = "workspace-zh.png" if language == "zh" else "workspace.png"
        assert f'assets/{workspace}' in home
        assert (output / 'assets' / workspace).read_bytes() == (PROJECT / 'docs/screenshots' / workspace).read_bytes()
        assert home.count('class="cue" aria-hidden="true"') == 5
        translated = (output / prefix / "docs/install/index.html").read_text()
        assert {"install", "mac", "linux", "memory", "sessions", "panes", "route", "servers"} <= set(pages[BASE + prefix].anchors)
        for text in (home, translated, readme.read_text()):
            assert "main/install-macos.sh" in text and "main/install.sh" in text
            assert "bash install-pimux.sh --main" in text
        for match in re.findall(r"\]\(([^):]+)\)", readme.read_text()):
            target = urlsplit(match)
            path = readme.parent / target.path
            assert path.is_file(), match
            if target.fragment:
                assert unquote(target.fragment) in pages[BASE + prefix + "docs/" + path.name.split(".")[0] + "/"].anchors
        for width in ("wide", "small"):
            for view, content in (("servers", "studio"), ("sessions", "evaluation"), ("panes", "tail"),
                                  ("memory", "A100"), ("route", "gateway.example.com")):
                svg = output / f"assets/{language}-{view}-{width}.svg"
                text = "".join(ET.parse(svg).getroot().itertext())
                words = " ".join(text.split())
                assert content in text and str(Path.home()) not in text
                if view == "servers":
                    assert text.count("●") == 2 and text.count("▌") == 1
                    assert "researcher" in text
                if view == "sessions":
                    assert "/workspace/metrics" in text
                    assert "1.16 s" in words
                if view == "route":
                    assert "1.16 s" in words and "940 ms" in words
                    assert ("读取会话" if language == "zh" else "Read sessions") in words
                    assert "━" in text and "›" in text
                if view in ("sessions", "panes"):
                    assert "studio" not in text and text.count("▌") == 1
                    assert "Ctrl-a" in text  # Same PiMux workspace as the training example.
                if view == "panes":
                    assert "evaluation" not in text
                assert "script" not in svg.read_text().lower()
