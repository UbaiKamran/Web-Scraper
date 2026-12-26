"""Small HTML helpers shared by the other modules."""

from __future__ import annotations

import re
from collections import Counter

from bs4 import BeautifulSoup, NavigableString, Tag

from .urls import absolute

INVISIBLE = {"script", "style", "noscript", "template", "svg", "head", "iframe", "canvas", "object"}
BLOCK = {"p", "div", "li", "tr", "section", "article", "header", "footer", "h1", "h2", "h3", "h4", "h5", "h6",
         "br", "table", "ul", "ol", "dt", "dd", "blockquote", "pre", "figure", "main", "nav", "aside", "form",
         "option", "button", "hr"}
_SPACE = re.compile(r"\s+")


def make_soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def squash(text: str) -> str:
    return _SPACE.sub(" ", text).strip()


def visible_text(root: Tag, base_url: str = "", links: bool = False) -> str:
    """Readable text, one line per block. With ``links``, anchors become ``[text](address)``."""
    out: list[str] = []

    def walk(node) -> None:
        if isinstance(node, NavigableString):
            if type(node) is NavigableString:  # skips comments, doctypes and CDATA
                out.append(_SPACE.sub(" ", node))
            return
        if node.name in INVISIBLE:
            return
        block = node.name in BLOCK
        if block:
            out.append("\n")
        elif node.name in {"td", "th"} and node is not root:
            out.append(" | " if node.find_previous_sibling(["td", "th"]) else "")
        href = absolute(base_url, node.get("href")) if links and node.name == "a" else ""
        if href:
            out.append("[")
        for child in node.children:
            walk(child)
        if href:
            out.append(f"]({href})")
        if block:
            out.append("\n")

    try:
        walk(root)
    except RecursionError:  # absurdly nested markup
        return "\n".join(filter(None, (squash(s) for s in root.stripped_strings)))
    lines = (squash(line) for line in "".join(out).split("\n"))
    return "\n".join(line for line in lines if line and line != "[")


def strip_boilerplate(pages: list[str]) -> list[str]:
    """Across several pages, drop lines that repeat on nearly all of them (menus, footers)."""
    if len(pages) < 3:
        return pages
    counts = Counter(line for text in pages for line in set(text.splitlines()))
    limit = len(pages) * 0.8
    return ["\n".join(line for line in text.splitlines() if counts[line] < limit) for text in pages]
