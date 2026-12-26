"""Settings, read from the environment or a local .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    return default if raw is None else raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, ""))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    # For a copy that other people use: see the README.
    public: bool = field(default_factory=lambda: _flag("PUBLIC_MODE", False))
    # Off by default: otherwise a hosted copy could be used to read the server's own network.
    allow_private_hosts: bool = field(default_factory=lambda: _flag("ALLOW_PRIVATE_HOSTS", False))
    history_limit: int = field(default_factory=lambda: _int("HISTORY_LIMIT", 50))
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR") or ROOT / "data"))

    def __post_init__(self) -> None:
        if self.public:
            object.__setattr__(self, "allow_private_hosts", False)

    @property
    def max_pages(self) -> int:
        return 20 if self.public else MAX_PAGES

    @property
    def keep_days(self) -> int:
        return 30 if self.public else 0

    def ai_key(self, prefix: str) -> str:
        """The owner's key from .env. Never lent to visitors of a public copy."""
        return "" if self.public else os.getenv(f"{prefix}_API_KEY", "").strip()

    @staticmethod
    def ai_model(prefix: str, default: str) -> str:
        return os.getenv(f"{prefix}_MODEL", "").strip() or default


USER_AGENT = "Mozilla/5.0 (compatible; WebScraper2/2.0)"
ROBOTS_AGENT = "WebScraper2"
MAX_PAGE_BYTES = 15 * 1024 * 1024
MAX_PAGES = 100
PARALLEL_SCRAPES = 3  # across all visitors; each one can hold a Chrome open
