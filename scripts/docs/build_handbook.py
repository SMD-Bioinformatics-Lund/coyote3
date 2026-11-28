#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Typeset the service handbook and its individual chapters from the web guides."""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from copy import deepcopy
from dataclasses import dataclass
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

import markdown
import tinyhtml5
from weasyprint import CSS, HTML
from weasyprint.urls import URLFetcher

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from docs.hooks.callouts import NativeCalloutExtension  # noqa: E402

CONTENTS = ROOT / "docs/handbook.md"
LOGO = ROOT / "api/src/coyote_api/config/assets/coyote4-email-logo.png"
STYLE = Path(__file__).with_name("handbook.css")
HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")


def read_page(path: Path) -> ET.Element:
    """Read a maintained Markdown page and generate the same heading IDs as MkDocs."""
    source = re.sub(
        r"<!-- badges:start -->.*?<!-- badges:end -->",
        "",
        path.read_text(encoding="utf-8"),
        flags=re.S,
    )
    markup = markdown.markdown(
        source,
        extensions=[
            "toc",
            "tables",
            "fenced_code",
            "attr_list",
            "sane_lists",
            "md_in_html",
            NativeCalloutExtension(),
        ],
    )
    return tinyhtml5.parse(markup, namespace_html_elements=False).find("body")


@dataclass
class Article:
    title: str
    source: Path
    fragment: str
    anchor: str
    elements: list[ET.Element]


@dataclass
class Chapter:
    title: str
    anchor: str
    introduction: list[ET.Element]
    articles: list[Article]


def read_chapters() -> list[Chapter]:
    """Use the handbook's reading order and links as the single print contents list."""
    chapters = []
    for node in read_page(CONTENTS):
        if node.tag == "h2":
            chapters.append(Chapter("".join(node.itertext()), node.attrib["id"], [], []))
        elif chapters and node.tag == "p":
            chapters[-1].introduction.append(node)
        elif chapters and node.tag == "ul":
            chapter = chapters[-1]
            for link in node.iter("a"):
                url = urlsplit(link.attrib["href"])
                path = (CONTENTS.parent / unquote(url.path)).resolve()
                if (
                    url.scheme
                    or url.netloc
                    or not path.is_relative_to(ROOT)
                    or path.suffix != ".md"
                ):
                    raise ValueError(f"Expected a workspace guide in the chapter {chapter.title}")
                elements = list(read_page(path))
                fragment = unquote(url.fragment)
                if fragment:
                    start = next(
                        (
                            i
                            for i, elem in enumerate(elements)
                            if elem.get("id") == fragment and elem.tag in HEADINGS
                        ),
                        None,
                    )
                    if start is None:
                        raise ValueError(f"Missing section {fragment} in {path.relative_to(ROOT)}")
                    level = HEADINGS.index(elements[start].tag)
                    end = next(
                        (
                            i
                            for i in range(start + 1, len(elements))
                            if elements[i].tag in HEADINGS[: level + 1]
                        ),
                        len(elements),
                    )
                    elements = elements[start:end]
                if elements and elements[0].tag in HEADINGS:
                    elements = elements[1:]
                chapter.articles.append(
                    Article(
                        "".join(link.itertext()),
                        path,
                        fragment,
                        f"{chapter.anchor}-{len(chapter.articles) + 1}",
                        elements,
                    )
                )
    if not chapters or any(not chapter.articles for chapter in chapters):
        raise ValueError("Every printed chapter needs at least one local guide")
    return chapters


def article_html(article: Article, destinations: dict[tuple[Path, str], str]) -> str:
    """Retain local illustrations and resolve references across the selected articles."""
    body = ET.Element("div")
    body.extend(deepcopy(article.elements))
    for parent in body.iter():
        for child in list(parent):
            if child.tag == "img":
                src = urlsplit(child.get("src", ""))
                asset = (article.source.parent / unquote(src.path)).resolve()
                if (
                    src.scheme
                    or src.netloc
                    or not asset.is_relative_to(ROOT)
                    or not asset.is_file()
                ):
                    raise ValueError(
                        f"Unpublishable illustration in {article.source.relative_to(ROOT)}"
                    )
                child.set("src", asset.as_uri())
            if child.tag in HEADINGS:
                child.tag = HEADINGS[min(HEADINGS.index(child.tag) + 1, 5)]
            if original_id := child.get("id"):
                child.set("id", f"{article.anchor}-{original_id}")
            if child.tag == "a" and "href" in child.attrib:
                target = urlsplit(child.attrib["href"])
                if target.scheme in ("https", "http", "mailto"):
                    continue
                dest = (
                    (article.source.parent / unquote(target.path)).resolve()
                    if target.path
                    else article.source
                )
                anchor = destinations.get((dest, unquote(target.fragment)))
                if anchor:
                    child.set("href", f"#{anchor}")
                else:
                    child.tag = "span"
                    del child.attrib["href"]
    return ET.tostring(body, encoding="unicode", method="html")


def write_book(chapters: list[Chapter], path: Path, version: str, *, combined: bool) -> int:
    """Write a paginated PDF with chapter bookmarks, a linked contents and running folios."""
    title = "Service handbook" if combined else chapters[0].title
    destinations = {}
    for chapter in chapters:
        for item in chapter.articles:
            destinations[item.source, item.fragment] = item.anchor
            for elem in item.elements:
                for node in elem.iter():
                    if source_id := node.get("id"):
                        destinations[item.source, source_id] = f"{item.anchor}-{source_id}"

    sections = []
    for chapter in chapters:
        intro = "".join(
            ET.tostring(node, encoding="unicode", method="html") for node in chapter.introduction
        )
        articles = "".join(
            f'<article><h2 id="{item.anchor}">{escape(item.title)}</h2>{article_html(item, destinations)}</article>'
            for item in chapter.articles
        )
        sections.append(
            f'<section class="chapter"><h1 id="{chapter.anchor}">{escape(chapter.title)}</h1><div class="intro">{intro}</div>{articles}</section>'
        )
    contents = (
        "".join(
            f'<li><a href="#{chapter.anchor}">{escape(chapter.title)}</a></li>'
            for chapter in chapters
        )
        if combined
        else "".join(
            f'<li><a href="#{item.anchor}">{escape(item.title)}</a></li>'
            for item in chapters[0].articles
        )
    )
    subtitle = "Installation, clinical workflows and operations" if combined else "Service handbook"
    cover_intro = (
        "From assay configuration and pipeline submission to review, reporting and recovery."
        if combined
        else ""
    )
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Coyote4 · {escape(title)}</title>
      <meta name="author" content="Section for Molecular Diagnostics (SMD), Lund"></head><body>
      <section class="cover"><img src="{LOGO.as_uri()}" alt="Coyote4">
      <p class="edition">Coyote4 · v{escape(version)}</p><h1>{escape(title)}</h1>
      <p class="subtitle">{escape(subtitle)}</p><p>{escape(cover_intro)}</p>
      <p class="imprint">Section for Molecular Diagnostics (SMD), Lund</p></section>
      <nav><h1>Contents</h1><ol>{contents}</ol></nav>{"".join(sections)}</body></html>"""
    document = HTML(
        string=html,
        base_url=ROOT.as_uri() + "/",
        url_fetcher=URLFetcher(allowed_protocols={"file", "data"}, fail_on_errors=True),
    ).render(stylesheets=[CSS(filename=STYLE)])
    document.write_pdf(path, pdf_tags=True)
    return len(document.pages)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".design/fineprint")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(exist_ok=True, parents=True)
    chapters = read_chapters()
    version = tomllib.loads((ROOT / "release.toml").read_text())["application_version"]
    books = [(Path("coyote4-handbook.pdf"), chapters, True)]
    books.extend(
        (Path("services") / f"{i:02}-{chapter.anchor}.pdf", [chapter], False)
        for i, chapter in enumerate(chapters, 1)
    )
    with TemporaryDirectory(prefix=".typesetting-", dir=output) as temporary:
        draft = Path(temporary)
        (draft / "services").mkdir()
        for target, selected, combined in books:
            pages = write_book(selected, draft / target, version, combined=combined)
            print(f"{target.name} ({pages} pages)")
        (output / "services").mkdir(exist_ok=True)
        for target, _, _ in books:
            (draft / target).replace(output / target)


if __name__ == "__main__":
    main()
