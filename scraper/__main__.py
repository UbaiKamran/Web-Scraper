"""Command line: python -m scraper https://example.com -o items.csv"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import export, extract
from .config import MAX_PAGES, Settings
from .crawl import Options, run
from .detect import find_records
from .urls import BadURL, expand_all

VIEWS = ("items", "tables", "links", "images", "contacts", "info")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scraper", description="Scrape web pages into a table.")
    parser.add_argument("url", nargs="+", help="address; {1-5} expands to several pages")
    parser.add_argument("-o", "--output", type=Path, default=Path("scrape.csv"), help=".csv, .xlsx, .json or .md")
    parser.add_argument("-w", "--what", choices=VIEWS, default="items", help="what to take (default: items)")
    parser.add_argument("-n", "--follow", type=int, default=1, metavar="PAGES", help="follow “next” links up to PAGES")
    parser.add_argument("--engine", choices=("auto", "fast", "browser"), default="auto")
    parser.add_argument("--delay", type=float, default=1.0, help="seconds between pages (default: 1)")
    parser.add_argument("--ignore-robots", action="store_true", help="only if you have the site's permission")
    args = parser.parse_args(argv)

    writers = {".csv": export.to_csv, ".json": export.to_json, ".md": export.to_markdown,
               ".xlsx": lambda f: export.to_excel({args.what: f})}
    writer = writers.get(args.output.suffix.lower())
    if writer is None:
        parser.error("the output file must end in .csv, .xlsx, .json or .md")
    try:
        urls = expand_all("\n".join(args.url), MAX_PAGES)
    except BadURL as error:
        parser.error(str(error))
    options = Options(args.engine, args.follow > 1, min(args.follow, MAX_PAGES), args.delay,
                      respect_robots=not args.ignore_robots)
    result = run(urls, options, allow_private=Settings().allow_private_hosts,
                 progress=lambda i, _n, url: print(f"[{i + 1}] {url}", file=sys.stderr))
    for url, message in result.errors:
        print(f"Failed: {url}: {message}", file=sys.stderr)
    if not result.pages:
        return 1
    if args.what == "items":
        found = find_records(result.soups, 1)
        frame = found[0].frame if found else None
    elif args.what == "tables":
        found = extract.tables(result.soups)
        frame = max((f for _, f in found), key=len, default=None)
    else:
        frame = {"links": extract.links, "images": extract.images, "contacts": extract.contacts,
                 "info": extract.page_info}[args.what](result.soups)
    if frame is None or frame.empty:
        print(f"No {args.what} found.", file=sys.stderr)
        return 1
    args.output.write_bytes(writer(frame))
    print(f"Saved {len(frame)} rows to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
