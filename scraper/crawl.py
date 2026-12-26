"""Runs a scrape over one or many pages."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urldefrag

from bs4 import BeautifulSoup

from .extract import title_of
from .fetch import AUTO, FetchError, Fetcher, Page
from .html import make_soup, squash
from .urls import BadURL, absolute, host_of

NEXT_TEXT = re.compile(r"^(next|next page|older|older posts|more|load more|›|»|→|>|>>)\s*[›»→>]*$", re.I)


@dataclass
class Options:
    engine: str = AUTO
    follow_next: bool = False
    max_pages: int = 5
    delay: float = 1.0
    wait: float = 0.0
    scroll: bool = False
    respect_robots: bool = True


@dataclass
class Scrape:
    urls: list[str]
    pages: list[Page]
    errors: list[tuple[str, str]] = field(default_factory=list)
    created: datetime = field(default_factory=datetime.now)
    id: int | None = None

    def __post_init__(self) -> None:
        self._soups: list[tuple[str, BeautifulSoup]] | None = None

    @property
    def soups(self) -> list[tuple[str, BeautifulSoup]]:
        if self._soups is None:
            self._soups = [(p.url, make_soup(p.html)) for p in self.pages]
        return self._soups

    @property
    def title(self) -> str:
        return (title_of(self.soups[0][1]) if self.pages else "") or host_of(self.urls[0])

    @property
    def host(self) -> str:
        return host_of(self.urls[0])


def next_link(url: str, soup: BeautifulSoup) -> str:
    """Address of the following page, if this one has a “next” link on the same site."""
    candidates = soup.select('link[rel~="next"], a[rel~="next"]')
    candidates += [a for a in soup.select("a[href]")
                   if NEXT_TEXT.match(squash(a.get_text(" "))) or NEXT_TEXT.match(squash(a.get("aria-label") or ""))]
    candidates += soup.select("li.next > a[href], a.next[href], .pagination-next a[href], a.pagination-next[href]")
    for tag in candidates:
        target = urldefrag(absolute(url, tag.get("href")))[0]
        if target and target != urldefrag(url)[0] and host_of(target) == host_of(url):
            return target
    return ""


def run(urls: list[str], options: Options, *, allow_private: bool = False,
        progress: Callable[[int, int, str], None] | None = None) -> Scrape:
    """Scrape every address. One bad page is recorded in ``errors`` and does not stop the rest."""
    result = Scrape(urls, [])
    queue, seen = list(urls), set()
    limit = max(len(urls), options.max_pages) if options.follow_next else len(urls)
    with Fetcher(options.engine, wait=options.wait, scroll=options.scroll,
                 respect_robots=options.respect_robots, allow_private=allow_private) as fetcher:
        while queue and len(seen) < limit:
            url = queue.pop(0)
            if url in seen:
                continue
            if seen:
                time.sleep(max(options.delay, min(fetcher.crawl_delay(url), 30)))
            if progress:
                progress(len(seen), limit if options.follow_next else len(urls), url)
            seen.add(url)
            try:
                page = fetcher.get(url)
            except (FetchError, BadURL) as error:
                result.errors.append((url, str(error)))
                continue
            result.pages.append(page)
            if options.follow_next:
                following = next_link(page.url, make_soup(page.html))
                if following and following not in seen and following not in queue:
                    queue.append(following)
    return result
