"""Past scrapes, kept in a small SQLite file. Every read and write is limited to one owner."""

from __future__ import annotations

import json
import sqlite3
import zlib
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from .crawl import Scrape
from .fetch import Page


class History:
    def __init__(self, folder: Path, limit: int = 50, owner: str = "", keep_days: int = 0):
        folder.mkdir(parents=True, exist_ok=True)
        self.path, self.limit, self.owner, self.keep_days = folder / "history.db", limit, owner, keep_days
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS scrapes (
                id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, title TEXT NOT NULL,
                host TEXT NOT NULL, urls TEXT NOT NULL, page_count INTEGER NOT NULL, body BLOB NOT NULL)""")
            if "owner" not in {row[1] for row in db.execute("PRAGMA table_info(scrapes)")}:  # made by an older version
                db.execute("ALTER TABLE scrapes ADD COLUMN owner TEXT NOT NULL DEFAULT ''")
            db.execute("CREATE INDEX IF NOT EXISTS by_owner ON scrapes (owner, id)")
            db.execute("""CREATE TABLE IF NOT EXISTS fields (
                owner TEXT NOT NULL, host TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY (owner, host))""")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    def save(self, scrape: Scrape) -> int:
        body = zlib.compress(json.dumps({
            "pages": [vars(p) for p in scrape.pages], "errors": scrape.errors}).encode())
        with closing(self._connect()) as db, db:
            scrape.id = db.execute(
                "INSERT INTO scrapes (created, title, host, urls, page_count, body, owner) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (scrape.created.isoformat(timespec="seconds"), scrape.title, scrape.host,
                 json.dumps(scrape.urls), len(scrape.pages), body, self.owner)).lastrowid
            db.execute("""DELETE FROM scrapes WHERE owner = ? AND id NOT IN
                (SELECT id FROM scrapes WHERE owner = ? ORDER BY id DESC LIMIT ?)""",
                       (self.owner, self.owner, max(self.limit, 1)))
            if self.keep_days > 0:  # for every owner, so an online copy does not grow forever
                oldest = datetime.now() - timedelta(days=self.keep_days)
                db.execute("DELETE FROM scrapes WHERE created < ?", (oldest.isoformat(timespec="seconds"),))
        return scrape.id

    def recent(self, count: int = 50) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT id, created, title, host, page_count FROM scrapes WHERE owner = ? "
                              "ORDER BY id DESC LIMIT ?", (self.owner, count)).fetchall()
        return [dict(zip(("id", "created", "title", "host", "pages"), row)) for row in rows]

    def load(self, scrape_id: int) -> Scrape | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT urls, created, body FROM scrapes WHERE id = ? AND owner = ?",
                             (scrape_id, self.owner)).fetchone()
        if row is None:
            return None
        data = json.loads(zlib.decompress(row[2]))
        return Scrape(json.loads(row[0]), [Page(**p) for p in data["pages"]],
                      [tuple(e) for e in data["errors"]], datetime.fromisoformat(row[1]), scrape_id)

    def previous(self, scrape: Scrape) -> Scrape | None:
        """The last earlier scrape of exactly the same addresses."""
        with closing(self._connect()) as db:
            row = db.execute("SELECT id FROM scrapes WHERE owner = ? AND urls = ? AND id < ? "
                             "ORDER BY id DESC LIMIT 1",
                             (self.owner, json.dumps(scrape.urls), scrape.id or 1 << 60)).fetchone()
        return self.load(row[0]) if row else None

    def delete(self, scrape_id: int) -> None:
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM scrapes WHERE id = ? AND owner = ?", (scrape_id, self.owner))

    # Custom fields, remembered per website.

    def save_recipe(self, host: str, recipe: dict) -> None:
        with closing(self._connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO fields VALUES (?, ?, ?)", (self.owner, host, json.dumps(recipe)))

    def recipe(self, host: str) -> dict | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT body FROM fields WHERE owner = ? AND host = ?", (self.owner, host)).fetchone()
        return json.loads(row[0]) if row else None
