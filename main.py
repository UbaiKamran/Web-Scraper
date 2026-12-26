"""Web Scraper 2.0. Start it with: streamlit run main.py"""

from __future__ import annotations

import threading
from functools import partial
from html import escape
from pathlib import Path

import streamlit as st

from scraper import export
from scraper.config import PARALLEL_SCRAPES, Settings
from scraper.crawl import Options, Scrape, run
from scraper.store import History
from scraper.urls import BadURL, expand_all
from ui import hero, sidebar, views, visitor

ENGINES = {"Choose for me": "auto", "Always fast (no browser)": "fast", "Always use a browser": "browser"}
SAMPLES = {"Books and prices": "https://books.toscrape.com", "Quotes loaded by JavaScript": "https://quotes.toscrape.com/js/",
           "250 countries": "https://www.scrapethissite.com/pages/simple/"}


@st.cache_resource
def scrape_slots() -> threading.BoundedSemaphore:
    return threading.BoundedSemaphore(PARALLEL_SCRAPES)


def show_scrape(scrape: Scrape | None) -> None:
    """Put a scrape on screen and forget results from the one before."""
    st.session_state.scrape = scrape
    st.session_state.results = {}
    st.session_state.pop("view", None)


def open_past(history: History, scrape_id: int) -> None:
    scrape = history.load(scrape_id)
    show_scrape(scrape)
    if scrape:
        st.session_state.address = scrape.urls[0]


def use_sample(address: str) -> None:
    st.session_state.address = address
    st.session_state.go = True


def address_bar() -> bool:
    with st.container(key="bar"), st.form("address-form", border=False):
        field, button = st.columns([5, 1.3], vertical_alignment="bottom")
        field.text_input("Web address", key="address", placeholder="https://example.com/products",
                         label_visibility="collapsed")
        return button.form_submit_button("Scrape page", width="stretch")


def options(settings: Settings) -> tuple[Options, str]:
    with st.expander("Options", icon=":material/tune:"):
        left, middle, right = st.columns(3, gap="large")
        with left:
            follow = st.toggle("Follow “next page” links", help="Keeps going through a list that spans several pages.")
            most = st.number_input("Stop after this many pages", 2, settings.max_pages, 5, disabled=not follow)
            delay = st.number_input("Seconds between pages", 0.0, 60.0, 1.0, 0.5,
                                    help="A short pause keeps you from overloading the site.")
        with middle:
            engine = st.selectbox("How to load pages", list(ENGINES),
                                  help="“Choose for me” starts fast and opens a hidden Chrome only when the page needs JavaScript.")
            wait = st.number_input("Extra seconds for the browser to wait", 0, 30, 0)
            scroll = st.toggle("Scroll to the bottom", help="For feeds that load more as you scroll. Uses the browser.")
        with right:
            more = st.text_area("More addresses", placeholder="One per line", height=112,
                                help="Use {1-5} for numbered pages, such as example.com/page/{1-5}.")
            robots = settings.public or st.toggle(
                "Follow robots.txt", True, help="Turn off only if the site’s owner gave you permission.")
    return Options(ENGINES[engine], follow, int(most), delay, wait, scroll, robots), more


def scrape_now(chosen: Options, more: str, settings: Settings, history: History) -> None:
    try:
        urls = expand_all(f"{st.session_state.get('address', '')}\n{more}", settings.max_pages)
    except BadURL as error:
        st.error(str(error))
        return
    bar = st.progress(0.0, "Starting")
    try:
        bar.progress(0.0, "Waiting for a free place, if others are scraping too")
        with scrape_slots():
            result = run(urls, chosen, allow_private=settings.allow_private_hosts,
                         progress=lambda i, n, url: bar.progress(min(i / n, 1.0), f"Loading page {i + 1}: {url[:90]}"))
    finally:
        bar.empty()
    if result.pages:
        history.save(result)
        show_scrape(result)
        st.rerun()
    for url, message in result.errors[:5]:
        st.error(message if len(urls) == 1 else f"{url}: {message}")


def result(scrape: Scrape, history: History) -> None:
    count = len(scrape.pages)
    how = "a browser" if any(p.engine == "browser" for p in scrape.pages) else "the fast loader"
    seconds = sum(p.seconds for p in scrape.pages)
    heading, everything = st.columns([4, 1.2], vertical_alignment="center")
    heading.html(f"""<div class="found"><h2>{escape(scrape.title[:140])}</h2>
      <p>{count} page{'s' if count != 1 else ''} from {escape(scrape.host)}, loaded with {how} in {seconds:.1f} seconds</p></div>""")
    everything.download_button(
        "Save everything", lambda: export.to_zip(views.all_tables(scrape), views.text_of(scrape)),
        f"{export.filename(scrape.host)}.zip", "application/zip", icon=":material/folder_zip:", on_click="ignore",
        width="stretch", help="Every table as CSV and Excel, plus the page text, in one zip.")
    if scrape.errors:
        with st.expander(f"{len(scrape.errors)} page{'s' if len(scrape.errors) != 1 else ''} could not be loaded"):
            for url, message in scrape.errors:
                st.text(f"{url}\n{message}")

    with st.spinner("Sorting the page into tables"):
        found = views.items_of(scrape)
        counts = {"Items": len(found[0].frame) if found else 0, "Tables": len(views.tables_of(scrape)),
                  "Links": len(views.frame_of(scrape, "links")), "Images": len(views.frame_of(scrape, "images")),
                  "Contacts": len(views.frame_of(scrape, "contacts"))}
        changed = views.changes_of(scrape, history)
    screens = {"Items": views.items, "Tables": views.tables, "Changes": views.changes, "Ask AI": views.ask_ai,
               "Custom": views.custom, "Links": views.simple("links", "links"), "Images": views.simple("images", "images"),
               "Contacts": views.simple("contacts", "contacts"), "Page details": views.pages, "Text": views.text}
    shown = [n for n in screens if counts.get(n, 1) and (n != "Changes" or changed)]
    first = "Tables" if counts["Tables"] and not counts["Items"] else shown[0] if counts["Items"] else "Text"
    with st.container(key="views"):
        view = st.segmented_control("What to take", shown, default=first, key="view", label_visibility="collapsed",
                                    format_func=lambda n: f"{n} {counts[n]:,}" if n in counts else n) or first
    screens[view](scrape, history)


def main() -> None:
    st.set_page_config("Web Scraper 2.0", ":material/table_chart:", "wide")
    st.html(Path(__file__).parent / "ui" / "style.css")
    settings = Settings()
    history = History(settings.data_dir, settings.history_limit, visitor.identify(), settings.keep_days)
    scrape: Scrape | None = st.session_state.get("scrape")

    with st.sidebar:
        sidebar.connection(settings)
        sidebar.past(history, partial(open_past, history))

    if scrape:
        hero.compact()
    else:
        hero.full()
    pressed = address_bar()
    chosen, more = options(settings)
    if pressed or st.session_state.pop("go", False):
        scrape_now(chosen, more, settings, history)
    if scrape:
        result(scrape, history)
    else:
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown("Try a practice site:")
            for label, address in SAMPLES.items():
                st.button(label, on_click=use_sample, args=(address,))
        st.subheader("Free API keys for Ask AI")
        st.markdown("Scraping and saving work without a key. To ask AI about a page, get a free key from any of "
                    "these and paste it in the sidebar.")
        sidebar.key_links()
    visitor.remember()


main()
