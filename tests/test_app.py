"""Drives the real interface without a browser."""

from dataclasses import replace
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from scraper.ai import PROVIDERS

MAIN = str(Path(__file__).parent.parent / "main.py")


@pytest.fixture
def app(site, tmp_path, monkeypatch):
    monkeypatch.setenv("ALLOW_PRIVATE_HOSTS", "true")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    for name, provider in list(PROVIDERS.items()):
        monkeypatch.setenv(f"{provider.env}_API_KEY", "")
        monkeypatch.setenv(f"{provider.env}_MODEL", "")
        monkeypatch.setitem(PROVIDERS, name, replace(provider, base_url=site + "/v1"))
    monkeypatch.setattr("ui.visitor.read_cookie", lambda: "")
    return AppTest.from_file(MAIN, default_timeout=40).run()


def scrape(app, url):
    app.text_input(key="address").set_value(url)
    return next(b for b in app.button if b.label == "Scrape page").click().run()


def show(app, name):
    app.button_group(key="view").set_value(name).run()


def test_scrape_then_open_every_view(app, site):
    assert not app.exception
    scrape(app, site + "/shop?page=1")
    assert not app.exception and not app.error
    assert "Lamp number 11" in app.dataframe[-1].value.to_string()
    scrape(app, site + "/shop?page=1")  # the second time there is something to compare with
    options = app.button_group(key="view").options
    assert any(o.startswith("Changes") for o in options)
    for name in ("Changes", "Ask AI", "Custom", "Links", "Images", "Page details", "Text", "Items"):
        show(app, name)
        assert not app.exception, name


@pytest.mark.parametrize("address, words", [("", "Enter a web address"), ("nonsense", "not a valid"),
                                            ("file:///C:/x", "Only http"), ("/missing", "404")])
def test_errors_are_shown(app, site, address, words):
    scrape(app, site + address if address.startswith("/") else address)
    assert not app.exception and words in app.error[0].value


@pytest.mark.parametrize("service", PROVIDERS)
def test_ai_table_with_each_service(app, site, ai, service):
    app.selectbox(key="ai_service").set_value(service).run()
    app.text_input(key=f"key-{service}").set_value("good").run()
    assert app.success[0].value == "Key accepted"
    scrape(app, site + "/shop?page=1")
    show(app, "Ask AI")
    ai.ai_replies.append((200, '{"rows": [{"lamp": "Lamp number 10", "price": "£10.50"}]}'))
    app.text_area(key="ai-request-True").set_value("lamps")
    next(b for b in app.button if b.label == "Make table").click().run()
    assert not app.exception and app.dataframe[-1].value["lamp"].tolist() == ["Lamp number 10"]


def test_keys_are_checked_and_kept_apart(app, site):
    app.text_input(key="key-OpenRouter").set_value("bad").run()
    assert "OpenRouter rejected this key" in app.error[0].value
    app.selectbox(key="ai_service").set_value("Groq").run()
    assert app.text_input(key="key-Groq").value == "" and not app.error
    app.selectbox(key="ai_service").set_value("OpenRouter").run()
    assert app.text_input(key="key-OpenRouter").value == "bad"


def test_past_scrape_can_be_reopened_and_deleted(app, site):
    scrape(app, site + "/shop?page=1")
    scrape(app, site + "/shop?page=2")
    app.button(key="open-1").click().run()
    assert "Lamp number 11" in app.dataframe[-1].value.to_string()
    app.button(key="del-1").click().run()
    assert not app.exception and [b.key for b in app.button if (b.key or "").startswith("open-")] == ["open-2"]


def test_another_visitor_sees_nothing_of_mine(app, site):
    scrape(app, site + "/shop?page=1")
    other = AppTest.from_file(MAIN, default_timeout=40).run()
    assert any(b.key == "open-1" for b in app.button) and not any(b.key == "open-1" for b in other.button)


def test_returning_browser_gets_its_list_back(app, site, monkeypatch):
    scrape(app, site + "/shop?page=1")
    monkeypatch.setattr("ui.visitor.read_cookie", lambda: app.session_state["visitor"])
    assert any(b.key == "open-1" for b in AppTest.from_file(MAIN, default_timeout=40).run().button)
    monkeypatch.setattr("ui.visitor.read_cookie", lambda: "forged'; <script>")
    assert not any(b.key == "open-1" for b in AppTest.from_file(MAIN, default_timeout=40).run().button)


def test_free_key_links_are_on_the_first_screen(app):
    links = {e.proto.url for e in app.get("link_button")}
    assert links == {p.key_page for p in PROVIDERS.values()}


def test_public_mode_hides_the_robots_switch(app, monkeypatch):
    assert any("robots" in t.label for t in app.toggle)
    monkeypatch.setenv("PUBLIC_MODE", "true")
    assert not any("robots" in t.label for t in app.run().toggle) and not app.exception
