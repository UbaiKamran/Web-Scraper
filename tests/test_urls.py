import pytest

from scraper.urls import BadURL, absolute, check_public, expand, expand_all, normalise


def test_adds_https_and_drops_fragment():
    assert normalise(" example.com/a b#top ") == "https://example.com/a%20b"


@pytest.mark.parametrize("bad", ["", "hello", "file:///etc/passwd", "javascript:alert(1)", "ftp://a.com/x",
                                 "https://user:pw@example.com", "http://", "http://[bad", "a.com:notaport"])
def test_rejects(bad):
    with pytest.raises(BadURL):
        normalise(bad)


def test_expands_ranges():
    assert expand("a.com/?p={1-3}") == [f"https://a.com/?p={n}" for n in (1, 2, 3)]
    assert expand("a.com/{08-10}")[0].endswith("/08")
    assert expand("a.com/?o={0-40:20}")[-1].endswith("o=40")
    assert len(expand("a.com/{1-2}/{1-3}")) == 6


@pytest.mark.parametrize("bad", ["a.com/{5-1}", "a.com/{1-5000}", "a.com/{1-50}/{1-50}"])
def test_rejects_bad_ranges(bad):
    with pytest.raises(BadURL):
        expand(bad)


def test_expand_all_removes_duplicates():
    assert expand_all("a.com\n\nhttps://a.com/\nb.com") == ["https://a.com/", "https://b.com/"]


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost:8501/", "http://169.254.169.254/latest",
                                 "http://192.168.1.1/", "http://[::1]/", "http://10.0.0.5/"])
def test_private_addresses_are_blocked(url):
    with pytest.raises(BadURL):
        check_public(url)
    check_public(url, allow_private=True)


def test_absolute_drops_unsafe_links():
    assert absolute("https://a.com/x/", "../y") == "https://a.com/y"
    assert [absolute("https://a.com", h) for h in ("javascript:alert(1)", "#top", "data:text/html,x", None)] == [""] * 4
