import pytest

from scraper import fetch
from scraper.crawl import Options, run
from scraper.detect import find_records
from scraper.fetch import FetchError, Fetcher
from scraper.urls import BadURL


@pytest.fixture
def fast():
    with Fetcher("fast", allow_private=True) as fetcher:
        yield fetcher


def test_retries_then_succeeds(site, fast):
    assert "Recovered" in fast.get(site + "/flaky").html


def test_utf8_without_declared_charset(site, fast):
    assert "£5 café" in fast.get(site + "/no-charset").html


@pytest.mark.parametrize("path, words", [("/missing", "404"), ("/file", "application/pdf"), ("/loop", "loop"),
                                         ("/huge", "larger than"), ("/to-file", "not a web page"),
                                         ("/private/page", "robots.txt")])
def test_clear_errors(site, fast, path, words):
    with pytest.raises(FetchError, match=words):
        fast.get(site + path)


def test_robots_can_be_turned_off(site):
    with Fetcher("fast", allow_private=True, respect_robots=False) as fetcher:
        assert "secret" in fetcher.get(site + "/private/page").html


def test_redirect_to_private_address_is_blocked(site, monkeypatch):
    checked = []

    def guard(url, _allow):
        checked.append(url)
        if len(checked) > 1:
            raise BadURL("private")

    monkeypatch.setattr(fetch, "check_public", guard)
    with Fetcher("fast", respect_robots=False) as fetcher, pytest.raises(BadURL):
        fetcher._download(site + "/loop", 5)


def test_follows_next_links_up_to_the_limit(site):
    seen = []
    result = run([site + "/shop?page=1"], Options("fast", follow_next=True, max_pages=2, delay=0),
                 allow_private=True, progress=lambda *a: seen.append(a))
    assert [p.url[-1] for p in result.pages] == ["1", "2"] and len(seen) == 2
    assert len(find_records(result.soups)[0].frame) == 10


def test_stops_when_there_is_no_next_page(site):
    result = run([site + "/shop?page=1"], Options("fast", follow_next=True, max_pages=9, delay=0), allow_private=True)
    assert len(result.pages) == 3


def test_one_bad_page_does_not_stop_the_rest(site):
    result = run([site + "/missing", site + "/shop?page=1"], Options("fast", delay=0), allow_private=True)
    assert len(result.pages) == 1 and "404" in result.errors[0][1]


@pytest.mark.browser
def test_auto_switches_to_a_browser_for_javascript_pages(site):
    with Fetcher("auto", allow_private=True) as fetcher:
        page = fetcher.get(site + "/app")
        assert page.engine == "browser" and "Post 4" in page.html
        fetcher.engine = "browser"
        with pytest.raises(FetchError, match="404"):
            fetcher.get(site + "/missing")
