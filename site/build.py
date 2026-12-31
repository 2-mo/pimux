"""Build the static PiMux website from the same Markdown shipped in releases."""

import argparse
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
import shutil
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

import terminal
from layout import BASE, GITHUB, Language, NAV, document, landing, page


SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
MD = MarkdownIt("commonmark", {"html": False}).enable("table")


def slug(title):
    return re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")


def rewrite(url, source):
    target = urlsplit(url)
    if target.scheme or not target.path:
        return url
    path = (source.parent / unquote(target.path)).resolve()
    if not path.is_file() or not path.is_relative_to(ROOT):
        raise ValueError(f"{source.name} has an invalid link to {url}")
    fragment = "#" + unquote(target.fragment) if target.fragment else ""
    for code in ("en", "zh"):
        lang = Language(code)
        for name in NAV:
            if lang.source(name) == path.name and path.parent == ROOT / "docs":
                return lang.link(name) + fragment
    return f"{GITHUB}/blob/main/{path.relative_to(ROOT)}{fragment}"


def plain(token):
    return "".join(child.content for child in token.children or [] if child.type in ("text", "code_inline"))


def guide(lang, name, index):
    path = ROOT / "docs" / lang.source(name)
    source = path.read_text(encoding="utf-8")
    # The page header already has the language switch and navigation links.
    source = re.sub(r"^(\# [^\n]+)\n\n\[[^\n]+\n\n", r"\1\n\n", source)
    tokens = MD.parse(source)
    headings, ids = [], set()
    fragments = []
    description = ""
    for i, token in enumerate(tokens):
        if token.type == "heading_open":
            label = plain(tokens[i + 1])
            identifier = slug(label)
            if not identifier or identifier in ids:
                raise ValueError(f"Ambiguous heading {label} in {path}")
            ids.add(identifier)
            token.attrSet("id", identifier)
            headings.append((token.tag, identifier, label))
            fragments.append(dict(page=lang.label(name), title=label, text=[],
                                  url=lang.link(name) + ("" if token.tag == "h1" else "#" + identifier)))
        elif token.type == "inline":
            for child in token.children:
                if child.type == "link_open":
                    child.attrSet("href", rewrite(child.attrGet("href"), path))
            if tokens[i - 1].type != "heading_open":
                text = plain(token)
                fragments[-1]["text"].append(text)
                if not description:
                    description = text
        elif token.type == "fence":
            fragments[-1]["text"].append(token.content)
    for fragment in fragments:
        fragment["text"] = " ".join(" ".join(fragment["text"]).split())
        index.append(fragment)
    article = MD.renderer.render(tokens, MD.options, {})
    article = article.replace("<table>", '<div class="table-scroll" tabindex="0"><table>')
    article = article.replace("</table>", "</table></div>")
    body = document(lang, name, headings, article)
    return headings[0][2] + " · PiMux", description[:180], body


def build(out, update_readme=False):
    assets = out / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    for path in (SITE / "assets").iterdir():
        if path.is_file() and not path.name.startswith("."):
            shutil.copyfile(path, assets / path.name)
    for image in ("workspace.png", "workspace-zh.png"):
        shutil.copyfile(ROOT / "docs/screenshots" / image, assets / image)
    urls = []
    for code in ("en", "zh"):
        lang = Language(code)
        preview = ROOT / "docs/screenshots" / ("servers-zh.svg" if code == "zh" else "servers.svg")
        terminal.render(assets, code, preview if update_readme else None)
        index = []
        pages = {name: guide(lang, name, index) for name in NAV}
        pages[None] = landing(lang)
        (assets / f"search-{code}.json").write_text(
            json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        for name, (title, description, body) in pages.items():
            route = lang.link(name)
            directory = out / route.removeprefix(BASE)
            directory.mkdir(parents=True, exist_ok=True)
            html = page(lang, name, title, description, body)
            # Make stale Pages caches harmless after updates to guides or styles.
            def revision(found):
                path = assets / found.group(1)
                return found.group(0) + "?v=" + sha256(path.read_bytes()).hexdigest()[:10]
            html = re.sub(r"/assets/([\w.-]+\.(?:json|js|css|svg|png))", revision, html)
            (directory / "index.html").write_text(html, encoding="utf-8")
            urls.append("https://2-mo.github.io" + route)
    entries = "\n".join(f"  <url><loc>{escape(url)}</loc></url>" for url in sorted(urls))
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + entries + "\n</urlset>\n", encoding="utf-8")
    (out / ".nojekyll").touch()
    print(f"Built {len(urls)} pages at {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist/pages")
    parser.add_argument("--update-readme", action="store_true", help="Also refresh checked-in terminal previews")
    args = parser.parse_args()
    build(args.out, args.update_readme)
