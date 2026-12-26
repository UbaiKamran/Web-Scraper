"""Everything else that can be pulled from a page without AI."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from urllib.parse import unquote

import pandas as pd
from bs4 import BeautifulSoup, Tag
from soupsieve import SelectorSyntaxError

from .detect import _unique
from .html import squash, visible_text
from .urls import absolute, host_of

EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9][\w.+-]*@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,24}(?![\w-])")
PHONE = re.compile(r"(?<![\w/.-])(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)[\s.-]?)?\d{2,4}[\s.-]\d{3,4}(?:[\s.-]?\d{3,4})?(?![\w/-])")
SOCIAL = {"facebook.com": "Facebook", "instagram.com": "Instagram", "x.com": "X", "twitter.com": "X",
          "linkedin.com": "LinkedIn", "youtube.com": "YouTube", "tiktok.com": "TikTok", "github.com": "GitHub",
          "wa.me": "WhatsApp", "t.me": "Telegram", "pinterest.com": "Pinterest", "threads.net": "Threads"}

Pages = list[tuple[str, BeautifulSoup]]


def tables(pages: Pages) -> list[tuple[str, pd.DataFrame]]:
    """HTML tables, honouring merged cells. The same table on several pages becomes one."""
    found: list[tuple[str, pd.DataFrame]] = []
    for url, soup in pages:
        for table in soup.find_all("table"):
            if table.find("table"):
                continue  # layout table
            frame = _table_frame(table)
            if frame is None:
                continue
            caption = table.find("caption")
            heading = caption or table.find_previous(["h1", "h2", "h3", "h4"])
            title = squash(heading.get_text(" ")) if heading else ""
            title = (title or host_of(url))[:70]
            for i, (name, earlier) in enumerate(found):
                if name == title and len(pages) > 1 and list(earlier.columns) == list(frame.columns):
                    found[i] = (name, pd.concat([earlier, frame], ignore_index=True).drop_duplicates(ignore_index=True))
                    break
            else:
                found.append((title, frame))
    return found


def _span(cell: Tag, name: str) -> int:
    try:
        return max(1, min(int(cell.get(name, 1)), 200))
    except (TypeError, ValueError):
        return 1


def _table_frame(table: Tag) -> pd.DataFrame | None:
    grid: list[list[str]] = []
    header_rows = 0
    carried: dict[int, tuple[int, str]] = {}  # column -> (rows left, text) from rowspan
    for tr in table.find_all("tr"):
        cells = tr.find_all(["td", "th"], recursive=False)
        if not cells:
            continue
        row: list[str] = []

        def fill() -> None:
            while len(row) in carried:
                column = len(row)
                left, text = carried[column]
                row.append(text)
                if left > 1:
                    carried[column] = (left - 1, text)
                else:
                    del carried[column]

        for cell in cells:
            fill()
            text = squash(visible_text(cell).replace("\n", " "))
            rows = _span(cell, "rowspan")
            for _ in range(_span(cell, "colspan")):
                if rows > 1:
                    carried[len(row)] = (rows - 1, text)
                row.append(text)
        fill()
        if len(grid) == header_rows and (tr.find_parent("thead") or all(c.name == "th" for c in cells)):
            header_rows += 1
        grid.append(row)
    width = max((len(r) for r in grid), default=0)
    if width < 2 or len(grid) - header_rows < 1 or len(grid) < 2:
        return None
    grid = [r + [""] * (width - len(r)) for r in grid]
    if header_rows and header_rows < len(grid):
        header = [" ".join(dict.fromkeys(p for p in parts if p)) for parts in zip(*grid[:header_rows])]
    else:
        header, header_rows = [""] * width, 0
    names = _unique([h or f"column {i}" for i, h in enumerate(header, 1)])
    return pd.DataFrame(grid[header_rows:], columns=names, dtype=object)


def links(pages: Pages) -> pd.DataFrame:
    rows, seen = [], set()
    for url, soup in pages:
        for a in soup.find_all("a", href=True):
            target = absolute(url, a["href"])
            if not target or target in seen:
                continue
            seen.add(target)
            image = a.find("img", alt=True)
            text = squash(a.get_text(" ")) or squash(a.get("aria-label") or a.get("title") or (image["alt"] if image else ""))
            rows.append({"text": text, "link": target,
                         "type": "Same site" if host_of(target) == host_of(url) else "Other site", "found on": url})
    return pd.DataFrame(rows, columns=["text", "link", "type", "found on"], dtype=object)


def images(pages: Pages) -> pd.DataFrame:
    rows, seen = [], set()
    for url, soup in pages:
        for img in soup.find_all("img"):
            srcset = (img.get("srcset") or img.get("data-srcset") or "").strip().split(" ")[0].rstrip(",")
            options = [img.get("data-src"), img.get("data-original"), img.get("src"), srcset]
            source = next((absolute(url, o) for o in options if o and not o.startswith("data:")), "")
            if source and source not in seen:
                seen.add(source)
                rows.append({"image": source, "description": squash(img.get("alt") or ""), "link": source, "found on": url})
    return pd.DataFrame(rows, columns=["image", "description", "link", "found on"], dtype=object)


def contacts(pages: Pages) -> pd.DataFrame:
    rows: dict[tuple[str, str], str] = {}
    for url, soup in pages:
        text = visible_text(soup)
        for email in EMAIL.findall(text):
            rows.setdefault(("Email", email.lower()), url)
        for number in PHONE.findall(text):
            digits = re.sub(r"\D", "", number)
            dated = re.fullmatch(r"(19|20)\d\d[\s.-]\d{3,4}|\d{4}-\d{4}", number.strip())
            if 9 <= len(digits) <= 15 and not dated:
                rows.setdefault(("Phone", squash(number)), url)
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if href.lower().startswith("mailto:"):
                for email in EMAIL.findall(unquote(href[7:].split("?")[0])):
                    rows.setdefault(("Email", email.lower()), url)
            elif href.lower().startswith("tel:"):
                rows.setdefault(("Phone", squash(unquote(href[4:]))), url)
            else:
                target = absolute(url, href)
                name = SOCIAL.get(host_of(target)) if target else None
                if name and not re.search(r"/(share|sharer|intent|dialog)\b", target):
                    rows.setdefault((name, target), url)
    return pd.DataFrame([{"type": k, "contact": v, "found on": u} for (k, v), u in rows.items()],
                        columns=["type", "contact", "found on"], dtype=object)


def page_info(pages: Pages) -> pd.DataFrame:
    """Title, description, sharing tags and embedded schema.org data for each page."""
    rows = []

    def meta(soup: BeautifulSoup, *names: str) -> str:
        for name in names:
            tag = soup.find("meta", attrs={"name": name}) or soup.find("meta", attrs={"property": name})
            if tag and tag.get("content"):
                return squash(tag["content"])
        return ""

    for url, soup in pages:
        canonical = soup.find("link", rel="canonical")
        h1 = soup.find("h1")
        rows.append({
            "page": url,
            "title": title_of(soup),
            "main heading": squash(h1.get_text(" ")) if h1 else "",
            "description": meta(soup, "description", "og:description"),
            "author": meta(soup, "author", "article:author"),
            "published": meta(soup, "article:published_time", "date"),
            "language": (soup.html.get("lang") or "") if soup.html else "",
            "canonical link": absolute(url, canonical.get("href")) if canonical else "",
            "share image": absolute(url, meta(soup, "og:image", "twitter:image")),
            "words": len(visible_text(soup).split()),
        })
    return pd.DataFrame(rows, dtype=object)


def structured(pages: Pages) -> pd.DataFrame:
    """schema.org JSON-LD that sites publish for search engines. Often the cleanest data there is."""
    rows = []

    def flat(value, prefix: str, into: dict) -> None:
        if isinstance(value, dict):
            for key, inner in value.items():
                if key not in {"@context", "@id"}:
                    flat(inner, f"{prefix} {key.lstrip('@')}".strip(), into)
        elif isinstance(value, list):
            if all(not isinstance(v, (dict, list)) for v in value):
                into[prefix] = ", ".join(map(str, value))
            elif len(value) == 1:
                flat(value[0], prefix, into)
            else:
                into[prefix] = json.dumps(value, ensure_ascii=False)[:2000]
        elif value is not None:
            into[prefix] = squash(str(value))

    def collect(item, url: str) -> None:
        if isinstance(item, list):
            for inner in item:
                collect(inner, url)
        elif isinstance(item, dict):
            if isinstance(item.get("@graph"), list):
                collect(item["@graph"], url)
                return
            if item.get("@type") == "ItemList" and isinstance(item.get("itemListElement"), list):
                for entry in item["itemListElement"]:
                    collect(entry.get("item", entry) if isinstance(entry, dict) else entry, url)
                return
            row: dict = {}
            flat(item, "", row)
            if row:
                rows.append({**row, "found on": url})

    for url, soup in pages:
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                collect(json.loads(script.string or ""), url)
            except (json.JSONDecodeError, RecursionError):
                continue
    return pd.DataFrame(rows, dtype=object).fillna("") if rows else pd.DataFrame()


def title_of(soup: BeautifulSoup) -> str:
    tag = soup.find("title")
    return squash(tag.get_text()) if tag else ""


# -- custom fields ---------------------------------------------------------------


@dataclass
class Field:
    name: str
    selector: str
    take: str = "text"  # "text", "link", "image", "html" or any attribute name


def custom(pages: Pages, row_selector: str, fields: list[Field]) -> pd.DataFrame:
    """One row per element matching ``row_selector`` (or per page if it is empty)."""
    fields = [f for f in fields if f.name.strip() and (f.selector.strip() or row_selector.strip())]
    if not fields:
        raise ValueError("Add at least one column with a name and a CSS selector.")
    names = _unique([f.name.strip() for f in fields])
    rows = []
    for url, soup in pages:
        try:
            scopes = soup.select(row_selector) if row_selector.strip() else [soup]
        except SelectorSyntaxError:
            raise ValueError(f"“{row_selector}” is not a valid CSS selector.") from None
        for scope in scopes:
            row = {}
            for name, spec in zip(names, fields):
                try:
                    hits = scope.select(spec.selector) if spec.selector.strip() else [scope]
                except SelectorSyntaxError:
                    raise ValueError(f"“{spec.selector}” is not a valid CSS selector.") from None
                values = [_take(el, spec.take, url) for el in hits]
                row[name] = ", ".join(dict.fromkeys(v for v in values if v))
            if any(row.values()):
                rows.append(row)
    return pd.DataFrame(rows, columns=names, dtype=object)


def _take(el: Tag, what: str, base: str) -> str:
    if what == "text":
        return squash(visible_text(el).replace("\n", " "))
    if what == "html":
        return str(el)
    if what in {"link", "image"}:
        tag, attribute = ("a", "href") if what == "link" else ("img", "src")
        source = el if el.has_attr(attribute) else el.find(tag, attrs={attribute: True}) or (
            el.find_parent("a", href=True) if what == "link" else None)
        return absolute(base, source.get(attribute)) if source else ""
    value = el.get(what, "")
    return " ".join(value) if isinstance(value, list) else squash(str(value))
