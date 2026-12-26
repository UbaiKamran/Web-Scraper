"""Finds the repeating items on a page (products, posts, listings) and turns them into a table.

No AI and no configuration: elements that share a tag path and classes are grouped, groups are
scored by how many items they hold and how much each item says, and each item is flattened
into columns named after its own markup.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from statistics import median

import pandas as pd
from bs4 import BeautifulSoup, NavigableString, Tag

from .html import INVISIBLE, squash
from .urls import absolute

INLINE = {"b", "i", "em", "strong", "br", "sup", "sub", "u", "mark", "wbr", "code", "abbr", "s", "bdi"}
STATE = {"first", "last", "active", "odd", "even", "selected", "current", "hidden", "visible", "clearfix"}
CHROME = {"nav", "footer", "header", "aside", "form", "select"}
SKIP = INVISIBLE | {"button", "input", "select", "textarea", "label", "option"}
NOISE = {"text", "content", "wrapper", "container", "inner", "outer", "item", "block", "box", "row", "col", "column",
         "flex", "grid", "relative", "absolute", "body", "main", "left", "right", "group", "link", "span", "div",
         "small", "large", "bold", "color", "colour", "icon", "label", "truncate", "list", "card", "info", "details", "wrap", "field", "value"}
MONEY = re.compile(r"^\W{0,3}(?:[$€£¥₹₽₩₨]|USD|EUR|GBP|PKR|INR|Rs\.?)\s?\d|\d\s?(?:[$€£¥₹₽₩₨]|USD|EUR|GBP|PKR|INR|kr|zł)$", re.I)
STARS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5"}
MAX_ELEMENTS = 60_000


@dataclass
class RecordSet:
    frame: pd.DataFrame
    score: float

    @property
    def label(self) -> str:
        columns = ", ".join(str(c) for c in self.frame.columns[:3])
        return f"{len(self.frame)} rows: {columns}"


def _classes(el: Tag) -> list[str]:
    raw = el.get("class") or []
    raw = raw.split() if isinstance(raw, str) else raw
    return [c for c in raw if c.lower() not in STATE and not re.search(r"\d", c)]


def _token(el: Tag, depth_classes: int | None = None) -> str:
    classes = sorted(_classes(el)) if depth_classes is None else _classes(el)[:depth_classes]
    if any("rating" in c.lower() for c in classes):
        classes = [c for c in classes if c.lower() not in STARS]  # the value, not the kind of element
    return ".".join([el.name, *classes])


def find_records(pages: list[tuple[str, BeautifulSoup]], limit: int = 5) -> list[RecordSet]:
    """Best record sets across ``(url, soup)`` pages, strongest first."""
    groups: dict[tuple, list[tuple[int, Tag]]] = defaultdict(list)
    for index, (_url, soup) in enumerate(pages):
        if soup.body is None:
            continue
        for el in soup.body.find_all(True, limit=MAX_ELEMENTS):
            if el.name in SKIP or el.name in INLINE or el.name in {"td", "th", "thead", "tbody", "body"}:
                continue
            if el.name == "tr":
                table = el.find_parent("table")
                if table is not None and table.find("th") is not None:
                    continue  # real data tables have their own view
            trail = tuple(p.name for p in el.parents if p.name not in {"[document]", "html"})
            groups[(trail, _token(el))].append((index, el))
            if len(_classes(el)) > 1:
                groups[(trail, "~" + _token(el, 1))].append((index, el))

    ranked: list[tuple[float, list[tuple[int, Tag]]]] = []
    for members in groups.values():
        if max(Counter(i for i, _ in members).values()) < 3:
            continue
        score = _score([el for _, el in members])
        if score > 0:
            ranked.append((score, members))
    ranked.sort(key=lambda pair: -pair[0])

    results: list[RecordSet] = []
    taken: list[set[int]] = []
    for score, members in ranked[:40]:
        ids = {id(el) for _, el in members}
        family = ids | {id(a) for _, el in members for a in el.parents} | {id(d) for _, el in members for d in el.find_all(True)}
        if any(len(ids & seen) > len(ids) * 0.5 for seen in taken):
            continue  # a wrapper or a fragment of something already found
        frame = to_frame([_flatten(el, pages[i][0]) for i, el in members])
        if len(frame) < 3 or frame.shape[1] == 0:
            continue
        taken.append(family)
        results.append(RecordSet(frame, score))
        if len(results) == limit:
            break
    return results


def _score(elements: list[Tag]) -> float:
    sample = elements[:: max(1, len(elements) // 12)][:12]
    kinds, lengths = [], []
    for el in sample:
        found = set()
        for node in el.descendants:
            if isinstance(node, NavigableString):
                if type(node) is NavigableString and node.strip() and node.parent.name not in SKIP:
                    found.add(_token(node.parent) if node.parent is not el else "self")
            elif node.name == "a" and node.get("href"):
                found.add("link")
            elif node.name == "img":
                found.add("image")
        kinds.append(len(found))
        lengths.append(len(squash(el.get_text(" "))))
    fields, length = median(kinds), median(lengths)
    if fields < 1 or length < 3 or (fields < 2 and length < 25):
        return 0
    score = math.sqrt(min(len(elements), 400)) * min(fields, 12) * math.log(1 + min(length, 600))
    if length > 4000:
        score *= 0.3  # page sections, not items
    if any(p.name in CHROME for p in elements[0].parents):
        score *= 0.25
    return score


# -- one item to one row ---------------------------------------------------------


def _flatten(root: Tag, base: str) -> dict[str, list[tuple[str, str]]]:
    """Map a path inside the item to its values, each tagged with a suggested column name."""
    row: dict[str, list[tuple[str, str]]] = defaultdict(list)

    def add(path: str, name: str, value: str) -> None:
        if value:
            row[path].append((name, value))

    def visit(el: Tag, path: str, link: bool) -> None:
        if el.name in SKIP:
            return
        name = _name(el)
        if el.name == "a":
            href = absolute(base, el.get("href"))
            add(path + "@href", "link" if not row else f"{name} link", href)
            link = True
        elif el.name == "img":
            source = el.get("data-src") or el.get("src") or (el.get("srcset") or "").split(" ")[0]
            if source.startswith("data:"):
                source = ""
            add(path + "@src", "image", absolute(base, source))
            add(path + "@alt", "image text", squash(el.get("alt") or ""))
            return
        elif el.name == "time" and el.get("datetime"):
            add(path + "@datetime", "date", squash(el["datetime"]))
        rating = _rating(el)
        if rating:
            add(path + "@rating", "rating", rating)

        children = [c for c in el.children if isinstance(c, Tag)]
        if all((c.name in INLINE and not _classes(c) or not c.get_text(strip=True) and not _rating(c))
               and c.name not in {"a", "img"} and not c.find(["a", "img"]) for c in children):
            text = squash(el.get_text("" if not el.find("br") else " "))
            title = squash(el.get("title") or "")
            if text.endswith(("...", "…")) and title.lower().startswith(text.rstrip(".… ").lower()):
                text = title  # the page shortened it, but kept the full version
            add(path, name, text)
            return
        own = squash(" ".join(c for c in el.children if type(c) is NavigableString))
        if len(own) > 1:
            add(path + "@own", name, own)
        seen: Counter = Counter()
        for child in children:
            token = _token(child)
            if child.name in {"td", "dd", "dt"} or not _classes(child) and child.name in {"div", "span", "p"}:
                seen[token] += 1
                token += f"[{seen[token]}]"
            visit(child, f"{path}>{token}", link)

    try:
        visit(root, "", False)
    except RecursionError:
        add("", "text", squash(root.get_text(" ")))
    return row


def _rating(el: Tag) -> str:
    """Star ratings are often only in a class name: <p class="star-rating Three">."""
    classes = el.get("class") or []
    if isinstance(classes, str) or not any("rating" in c.lower() for c in classes) or el.get_text(strip=True):
        return ""
    return next((STARS[c.lower()] for c in classes if c.lower() in STARS), "") or squash(el.get("aria-label") or "")


def _name(el: Tag) -> str:
    prop = el.get("itemprop")
    if prop:
        return _words(prop if isinstance(prop, str) else prop[0])
    node: Tag | None = el
    for _ in range(3):
        if node is None or node.name in {"body", "[document]"}:
            break
        if re.fullmatch(r"h[1-6]", node.name):
            return "title"
        for cls in _classes(node):
            words = [w for w in re.split(r"[-_]+", _words(cls).replace(" ", "-")) if w and w not in NOISE]
            if words and len(cls) < 40 and not re.search(r"[:\[\]/]", cls) and len("".join(words)) > 2:
                return " ".join(words[-2:])
        node = node.parent
    return "text"


def _words(raw: str) -> str:
    return re.sub(r"[-_\s]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", raw)).strip().lower()


def to_frame(rows: list[dict[str, list[tuple[str, str]]]]) -> pd.DataFrame:
    """Merge flattened items into a table, dropping columns that carry no information."""
    rows = [row for row in rows if row]
    order: dict[str, None] = {}
    for row in rows:
        order.update(dict.fromkeys(row))
    total, columns, seen = len(rows), [], {}
    for path in order:
        cells = [row.get(path, []) for row in rows]
        values = [", ".join(dict.fromkeys(v for _, v in cell)) for cell in cells]
        filled = [v for v in values if v]
        if not filled or (total >= 10 and len(filled) < total * 0.05):
            continue
        constant = len(set(filled)) == 1 and total > 2
        if constant and (path.endswith("@own") or len(filled[0]) <= 3 or filled[0].endswith(":")
                         or path + "@href" in order):
            continue  # labels such as “by”, “Tags:” and “(about)”
        name = Counter(n for cell in cells for n, _ in cell).most_common(1)[0][0]
        fingerprint = tuple(values)
        if fingerprint in seen:  # same values twice: keep one, under the clearer name
            if name == "title" and all(n != "title" for n, _ in columns):
                columns[seen[fingerprint]] = (name, values)
            continue
        seen[fingerprint] = len(columns)
        if sum(bool(MONEY.search(v)) and len(v) < 25 for v in filled) > len(filled) * 0.7:
            name = "price" if "price" not in name else name
        columns.append((name, values))
    names = _unique([name for name, _ in columns])
    frame = pd.DataFrame({n: v for n, (_, v) in zip(names, columns)}, dtype=object)
    if frame.empty:
        return frame
    # People look for the title first; images and long links read better at the end.
    rank = {"title": 0, "name": 0}
    late = [c for c in frame.columns if re.search(r"\b(link|image)\b", c)]
    ordered = sorted((c for c in frame.columns if c not in late), key=lambda c: rank.get(c, 1)) + late
    return frame[ordered].drop_duplicates().reset_index(drop=True)


def _unique(names: list[str]) -> list[str]:
    counts: Counter = Counter()
    out: list[str] = []
    for name in names:
        name = name or "text"
        candidate = name
        while candidate in out:
            counts[name] += 1
            candidate = f"{name} {counts[name] + 1}"
        out.append(candidate)
    return out
