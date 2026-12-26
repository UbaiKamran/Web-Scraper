"""Turning what someone typed into safe, absolute web addresses."""

from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

RANGE = re.compile(r"\{(\d+)-(\d+)(?::(\d+))?\}")


class BadURL(ValueError):
    """The address cannot be scraped. The message is written for the user."""


def normalise(raw: str) -> str:
    url = raw.strip()
    if not url:
        raise BadURL("Enter a web address first.")
    if "://" not in url:
        if re.match(r"^(javascript|data|file|mailto|about|ftp|tel):", url, re.I):
            raise BadURL("Only http and https addresses can be scraped.")
        url = "https://" + url
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port
    except ValueError:
        raise BadURL(f"“{raw.strip()}” is not a valid web address.") from None
    if parts.scheme.lower() not in {"http", "https"}:
        raise BadURL("Only http and https addresses can be scraped.")
    if not host or re.search(r"[\s<>\"]", host) or ("." not in host and ":" not in host and host != "localhost"):
        raise BadURL(f"“{raw.strip()}” is not a valid web address.")
    if parts.username or parts.password:
        raise BadURL("Remove the username and password from the address.")
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=~-._")
    query = quote(parts.query, safe="/%:@!$&'()*+,;=~-._?")
    return urlunsplit((parts.scheme.lower(), parts.netloc, path, query, ""))


def expand(raw: str, limit: int = 100) -> list[str]:
    """Expand ``?page={1-5}`` (or ``{0-100:20}`` for steps) into one address per page."""
    match = RANGE.search(raw)
    if not match:
        return [normalise(raw)]
    start, stop, step = int(match[1]), int(match[2]), int(match[3] or 1)
    if stop < start or step < 1:
        raise BadURL(f"The range {match[0]} should go from a low number to a high one.")
    if (stop - start) // step + 1 > limit:
        raise BadURL(f"The range {match[0]} covers more than {limit} pages.")
    width = len(match[1]) if match[1].startswith("0") else 0
    found: list[str] = []
    for number in range(start, stop + 1, step):
        found += expand(raw[: match.start()] + str(number).zfill(width) + raw[match.end():], limit)
        if len(found) > limit:
            raise BadURL(f"That pattern covers more than {limit} pages.")
    return found


def expand_all(text: str, limit: int = 100) -> list[str]:
    urls: list[str] = []
    for line in text.splitlines():
        if line.strip():
            urls += expand(line, limit)
    urls = list(dict.fromkeys(urls))
    if not urls:
        raise BadURL("Enter a web address first.")
    if len(urls) > limit:
        raise BadURL(f"That is {len(urls)} pages. The limit is {limit} per run.")
    return urls


def check_public(url: str, allow_private: bool = False) -> None:
    """Refuse addresses that resolve to this machine or a private network."""
    if allow_private:
        return
    host = urlsplit(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise BadURL(f"No website found at {host}. Check the spelling.") from None
    for info in infos:
        if not ipaddress.ip_address(info[4][0].split("%")[0]).is_global:
            raise BadURL(
                f"{host} is on a private network. Set ALLOW_PRIVATE_HOSTS=true in .env to scrape it."
            )


def absolute(base: str, href: str | None) -> str:
    """Absolute http(s) address, or '' for anything unsafe or meaningless."""
    href = (href or "").strip()
    if not href or href.startswith("#"):
        return ""
    try:
        url = urljoin(base, href)
        return url if urlsplit(url).scheme in {"http", "https"} else ""
    except ValueError:
        return ""


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")
