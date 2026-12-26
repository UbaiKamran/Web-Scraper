"""Downloading pages: a fast HTTP client, a real browser, and a way to choose between them."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests
from bs4 import UnicodeDammit

from .config import MAX_PAGE_BYTES, ROBOTS_AGENT, USER_AGENT
from .html import make_soup, visible_text
from .urls import BadURL, check_public

FAST, BROWSER, AUTO = "fast", "browser", "auto"
RETRY_STATUS = {429, 500, 502, 503, 504}
HTML_TYPES = ("text/html", "application/xhtml", "text/plain", "application/xml", "text/xml")


class FetchError(RuntimeError):
    """A page could not be downloaded. The message is written for the user."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass
class Page:
    url: str
    html: str
    engine: str
    status: int = 200
    seconds: float = 0.0


def _status_message(status: int, host: str) -> str:
    reasons = {
        401: f"{host} needs a login to show this page.",
        403: f"{host} refused the request (403).",
        404: "That page does not exist (404).",
        410: "That page was removed (410).",
        429: f"{host} says it is getting too many requests (429). Wait a while, or use a longer delay.",
    }
    return reasons.get(status, f"{host} returned an error ({status}).")


def retry_after(headers, fallback: float, ceiling: float = 20.0) -> float:
    """Seconds to wait, from a Retry-After header given as a number or a date."""
    raw = (headers.get("Retry-After") or "").strip()
    try:
        wait = float(raw)
    except ValueError:
        try:
            wait = parsedate_to_datetime(raw).timestamp() - time.time()
        except (TypeError, ValueError):
            wait = fallback
    return max(0.0, min(wait, ceiling))


def looks_unrendered(html: str) -> bool:
    """True when the HTML is an empty shell that JavaScript was meant to fill."""
    soup = make_soup(html)
    has_scripts = soup.find("script") is not None
    return has_scripts and len(visible_text(soup)) < 250


class Fetcher:
    """Reuses one HTTP session and at most one browser. Use as a context manager."""

    def __init__(self, engine: str = AUTO, *, timeout: float = 25, wait: float = 0, scroll: bool = False,
                 respect_robots: bool = True, allow_private: bool = False, retries: int = 2):
        self.engine, self.timeout, self.wait, self.scroll = engine, timeout, wait, scroll
        self.respect_robots, self.allow_private, self.retries = respect_robots, allow_private, retries
        self._driver = None
        self._robots: dict[str, RobotFileParser | None] = {}
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.5",
            "Accept-Language": "en-US,en;q=0.8",
        })

    def __enter__(self) -> "Fetcher":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def close(self) -> None:
        self.session.close()
        if self._driver is not None:
            try:
                self._driver.quit()
            except Exception:  # the browser may already be gone
                pass
            self._driver = None

    # -- public -----------------------------------------------------------------

    def get(self, url: str) -> Page:
        check_public(url, self.allow_private)
        if self.respect_robots and not self.allowed(url):
            raise FetchError(
                "This site’s robots.txt asks scrapers to stay off that page. "
                "If you have permission, turn off “Follow robots.txt” in Options."
            )
        started = time.perf_counter()
        page = self._choose(url)
        page.seconds = time.perf_counter() - started
        return page

    def allowed(self, url: str) -> bool:
        rules = self._rules(url)
        return rules is None or rules.can_fetch(ROBOTS_AGENT, url)

    def crawl_delay(self, url: str) -> float:
        rules = self._rules(url) if self.respect_robots else None
        try:
            return float((rules.crawl_delay(ROBOTS_AGENT) if rules else 0) or 0)
        except (TypeError, ValueError):
            return 0.0

    # -- internals --------------------------------------------------------------

    def _choose(self, url: str) -> Page:
        if self.engine == BROWSER:
            return self._browser(url)
        if self.engine == FAST:
            return self._http(url)
        try:
            page = self._http(url)
        except FetchError as error:
            if error.status not in {403, 406}:
                raise
            return self._browser(url)
        if not (self.scroll or looks_unrendered(page.html)):
            return page
        try:
            return self._browser(url)
        except FetchError:
            return page  # a thin page is still better than none

    def _rules(self, url: str) -> RobotFileParser | None:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            rules = None
            try:
                response, body = self._download(origin + "/robots.txt", timeout=8)
                if response.status_code == 200:
                    rules = RobotFileParser()
                    rules.parse(body.decode("utf-8", "replace").splitlines())
            except (requests.RequestException, FetchError, BadURL):
                pass  # no readable rules means no restrictions
            self._robots[origin] = rules
        return self._robots[origin]

    def _download(self, url: str, timeout: float) -> tuple[requests.Response, bytes]:
        """GET with every redirect hop checked and the body size capped."""
        for _hop in range(10):
            check_public(url, self.allow_private)
            response = self.session.get(url, timeout=(10, timeout), stream=True, allow_redirects=False)
            if not response.is_redirect:
                break
            target = urljoin(url, response.headers["Location"])
            response.close()
            if urlsplit(target).scheme not in {"http", "https"}:
                raise FetchError("The page redirects to something that is not a web page.")
            url = target
        else:
            raise FetchError("The page redirects in a loop.")
        with response:
            body = bytearray()
            deadline = time.monotonic() + timeout * 3
            for part in response.iter_content(65536):
                body += part
                if len(body) > MAX_PAGE_BYTES:
                    raise FetchError(f"The page is larger than {MAX_PAGE_BYTES // 1024 // 1024} MB.")
                if time.monotonic() > deadline:
                    raise FetchError("The page took too long to download.")
        return response, bytes(body)

    def _http(self, url: str) -> Page:
        host = urlsplit(url).hostname or url
        for attempt in range(self.retries + 1):
            last = attempt == self.retries
            try:
                response, body = self._download(url, self.timeout)
            except requests.exceptions.SSLError:
                raise FetchError(f"{host} has an invalid security certificate.") from None
            except requests.Timeout:
                if last:
                    raise FetchError(f"{host} did not answer in time.") from None
            except requests.RequestException:
                if last:
                    raise FetchError(f"Could not connect to {host}.") from None
            else:
                status = response.status_code
                if status < 400:
                    break
                if last or status not in RETRY_STATUS:
                    raise FetchError(_status_message(status, host), status)
                time.sleep(retry_after(response.headers, 1.5 * 2**attempt))
                continue
            time.sleep(1.5 * 2**attempt)

        kind = response.headers.get("Content-Type", "text/html").split(";")[0].strip().lower()
        if kind and not kind.startswith(HTML_TYPES):
            raise FetchError(f"That address is a file ({kind}), not a web page.")
        # Only trust a declared charset; requests otherwise guesses Latin-1 and mangles “£”.
        declared = [response.encoding] if "charset" in response.headers.get("Content-Type", "").lower() else []
        decoded = UnicodeDammit(body, known_definite_encodings=[c for c in declared if c], is_html=True)
        html = decoded.unicode_markup or body.decode("utf-8", "replace")
        return Page(response.url, html, FAST, status)

    def _start_browser(self):
        from selenium import webdriver
        from selenium.common.exceptions import WebDriverException

        options = webdriver.ChromeOptions()
        for flag in ("--headless=new", "--window-size=1366,1800", "--mute-audio", "--disable-extensions",
                     "--disable-dev-shm-usage", "--log-level=3"):
            options.add_argument(flag)
        if os.getenv("CHROME_NO_SANDBOX", "").lower() in {"1", "true"}:  # needed only inside some containers
            options.add_argument("--no-sandbox")
        options.add_experimental_option("excludeSwitches", ["enable-logging"])
        options.add_experimental_option("prefs", {
            "profile.managed_default_content_settings.images": 2,
            "download_restrictions": 3,
        })
        try:
            driver = webdriver.Chrome(options=options)  # Selenium fetches a driver matching the installed Chrome
        except WebDriverException as error:
            reason = (error.msg or "unknown error").splitlines()[0]
            raise FetchError(f"Chrome could not start: {reason}") from None
        driver.set_page_load_timeout(self.timeout + 15)
        return driver

    def _browser(self, url: str) -> Page:
        from selenium.common.exceptions import TimeoutException, WebDriverException

        host = urlsplit(url).hostname or url
        if self._driver is None:
            self._driver = self._start_browser()
        driver = self._driver
        try:
            try:
                driver.get(url)
            except TimeoutException:
                driver.execute_script("window.stop()")  # keep whatever has loaded
            self._settle(driver)
            if self.wait:
                time.sleep(self.wait)
            if self.scroll:
                self._scroll(driver)
            status = driver.execute_script(
                "const n = performance.getEntriesByType('navigation')[0]; return n ? n.responseStatus : 0") or 200
            final, html = driver.current_url, driver.page_source
        except WebDriverException as error:
            self.close_browser()
            message = error.msg or ""
            if "ERR_NAME_NOT_RESOLVED" in message:
                raise FetchError(f"No website found at {host}.") from None
            if "ERR_" in message:
                raise FetchError(f"The browser could not open {host}.") from None
            raise FetchError("The browser stopped responding while loading the page.") from None
        if urlsplit(final).scheme not in {"http", "https"}:
            raise FetchError(f"{host} did not return a web page.")
        check_public(final, self.allow_private)
        if status >= 400:
            raise FetchError(_status_message(status, host), status)
        return Page(final, html, BROWSER, status)

    def close_browser(self) -> None:
        driver, self._driver = self._driver, None
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass

    @staticmethod
    def _settle(driver, limit: float = 8.0) -> None:
        """Wait until the page has text and its size stops changing."""
        deadline, previous, stable = time.monotonic() + limit, -1, 0
        while time.monotonic() < deadline and stable < 3:
            size = driver.execute_script(
                "return document.readyState === 'loading' || !document.body ? 0 : document.body.innerHTML.length")
            stable = stable + 1 if size and size == previous else 0
            previous = size
            time.sleep(0.25)

    @staticmethod
    def _scroll(driver, rounds: int = 25) -> None:
        """Scroll until the page stops growing, for feeds that load as you go."""
        height, still = 0, 0
        for _ in range(rounds):
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight)")
            time.sleep(0.8)
            current = driver.execute_script("return document.body.scrollHeight")
            still = still + 1 if current == height else 0
            if still >= 2:
                break
            height = current
