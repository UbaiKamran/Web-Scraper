"""One function per kind of data that can be taken from a scrape."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from scraper import ai, extract
from scraper.compare import compare
from scraper.crawl import Scrape
from scraper.detect import find_records
from scraper.extract import Field
from scraper.html import strip_boilerplate, visible_text
from scraper.store import History

from . import panel
from .sidebar import key_links


def cached(name: str, make):
    """Keep a result for as long as the current scrape is on screen."""
    store = st.session_state.setdefault("results", {})
    if name not in store:
        store[name] = make()
    return store[name]


def items_of(scrape: Scrape) -> list:
    return cached("items", lambda: find_records(scrape.soups))


def tables_of(scrape: Scrape) -> list:
    return cached("tables", lambda: extract.tables(scrape.soups))


def frame_of(scrape: Scrape, kind: str) -> pd.DataFrame:
    return cached(kind, lambda: getattr(extract, kind)(scrape.soups))


def text_of(scrape: Scrape) -> str:
    return cached("text", lambda: "\n\n".join(visible_text(soup) for _, soup in scrape.soups))


def text_for_ai(scrape: Scrape) -> str:
    return cached("ai text", lambda: "\n\n".join(
        strip_boilerplate([visible_text(soup, url, links=True) for url, soup in scrape.soups])))


def changes_of(scrape: Scrape, history: History) -> tuple | None:
    def make():
        past = history.previous(scrape)
        if past is None:
            return None
        best = [found[0].frame if found else None for found in (find_records(past.soups, 1), items_of(scrape))]
        if any(f is None for f in best):
            return None
        return past.created, compare(*best)
    return cached("changes", make)


def all_tables(scrape: Scrape) -> dict[str, pd.DataFrame]:
    """Everything worth saving, for the download-all file."""
    sheets = {f"items {i}" if i > 1 else "items": r.frame for i, r in enumerate(items_of(scrape), 1)}
    sheets |= {f"table {i} {title}": frame for i, (title, frame) in enumerate(tables_of(scrape), 1)}
    for kind, name in (("links", "links"), ("images", "images"), ("contacts", "contacts"),
                       ("page_info", "pages"), ("structured", "structured data")):
        sheets[name] = frame_of(scrape, kind)
    for name in ("ai table", "custom table"):
        if isinstance(st.session_state.get("results", {}).get(name), pd.DataFrame):
            sheets[name] = st.session_state.results[name]
    return {name: frame for name, frame in sheets.items() if not frame.empty}


# -- views -----------------------------------------------------------------------


def items(scrape: Scrape, _history: History) -> None:
    found = items_of(scrape)
    if not found:
        st.info("No repeating items on this page. Pick another kind of data above, or try Options, then "
                "“Always use a browser” if the page looked empty.")
        return
    choice = 0
    if len(found) > 1:
        choice = st.selectbox("Which list?", range(len(found)), format_func=lambda i: found[i].label)
    panel.show(found[choice].frame, "items" if choice == 0 else f"items {choice + 1}", scrape.host)


def tables(scrape: Scrape, _history: History) -> None:
    found = tables_of(scrape)
    choice = 0
    if len(found) > 1:
        choice = st.selectbox("Which table?", range(len(found)),
                              format_func=lambda i: f"{i + 1}. {found[i][0]} ({len(found[i][1])} rows)")
    title, frame = found[choice]
    panel.show(frame, title, scrape.host)


def simple(kind: str, name: str):
    def view(scrape: Scrape, _history: History) -> None:
        panel.show(frame_of(scrape, kind), name, scrape.host)
    return view


def pages(scrape: Scrape, _history: History) -> None:
    panel.show(frame_of(scrape, "page_info"), "pages", scrape.host)
    data = frame_of(scrape, "structured")
    if not data.empty:
        st.subheader("Structured data")
        st.caption("Facts the site publishes for search engines.")
        panel.show(data, "structured data", scrape.host)


def text(scrape: Scrape, _history: History) -> None:
    body = text_of(scrape)
    st.text_area("Page text", body[:200_000], height=460, label_visibility="collapsed")
    if len(body) > 200_000:
        st.caption("Showing the first 200,000 characters. The file has all of it.")
    st.download_button("Save text", body, f"{scrape.host}.txt", "text/plain", on_click="ignore",
                       icon=":material/download:")


def changes(scrape: Scrape, history: History) -> None:
    when, frame = changes_of(scrape, history)
    st.caption(f"Compared with your scrape on {when:%d %B %Y at %H:%M}.")
    if frame.empty:
        st.success("Nothing has changed.")
    else:
        panel.show(frame, "changes", scrape.host)


def custom(scrape: Scrape, history: History) -> None:
    st.caption("Name each column and point it at the page with a CSS selector. "
               "In Chrome, right-click something, choose Inspect, then Copy selector.")
    saved = cached("recipe", lambda: history.recipe(scrape.host)) or {}
    blank = [{"name": "title", "selector": "", "take": "text"}]
    row = st.text_input("Each row is", saved.get("row", ""), placeholder="article.product_pod", key=f"row-{scrape.id}",
                        help="Selector for one item. Leave empty to get one row per page.")
    grid = st.data_editor(
        pd.DataFrame(cached("recipe grid", lambda: saved.get("fields") or blank)),
        num_rows="dynamic", hide_index=True, width="stretch", key=f"fields-{scrape.id}",
        column_config={
            "name": st.column_config.TextColumn("Column name"),
            "selector": st.column_config.TextColumn("Selector inside the row", width="large"),
            "take": st.column_config.SelectboxColumn("Take", options=["text", "link", "image", "html", "title", "content", "value", "datetime"],
                                                     default="text"),
        })
    fields = [Field(str(r["name"] or ""), str(r["selector"] or ""), str(r["take"] or "text"))
              for r in grid.fillna("").to_dict("records")]
    with st.container(horizontal=True):
        build = st.button("Build table", type="primary")
        remember = st.button(f"Remember for {scrape.host}")
    if remember:
        history.save_recipe(scrape.host, {"row": row, "fields": [vars(f) for f in fields if f.name]})
        st.toast(f"Remembered. These columns will be ready next time you scrape {scrape.host}.")
    if build:
        st.session_state.results.pop("custom table", None)
        try:
            st.session_state.results["custom table"] = extract.custom(scrape.soups, row, fields)
        except ValueError as error:
            st.error(str(error))
    result = st.session_state.results.get("custom table")
    if result is not None:
        if result.empty:
            st.warning("Those selectors match nothing on this page. Check them for typos.")
        else:
            panel.show(result, "custom", scrape.host)


def ask_ai(scrape: Scrape, _history: History) -> None:
    client: ai.Client | None = st.session_state.get("ai_client")
    if client is None:
        st.markdown("Get a free API key from any of these, then paste it in the sidebar under **AI connection**. "
                    "Every other view works without one.")
        key_links()
        return
    source = text_for_ai(scrape)
    mode = st.radio("What do you want?", ["Make a table", "Ask a question"], horizontal=True, key="ai_mode",
                    label_visibility="collapsed")
    table = mode == "Make a table"
    with st.form("ai", border=False):
        request = st.text_area("What should the table hold?" if table else "Your question", key=f"ai-request-{table}",
                               placeholder="Every book with its price and star rating" if table else "Which book is cheapest?")
        wanted = st.text_input("Columns (optional)", placeholder="title, price, rating",
                               help="Separate with commas. Leave empty to let the model choose.") if table else ""
        go = st.form_submit_button("Make table" if table else "Ask", type="primary")
    parts = len(ai.split_text(source, client.provider.chunk * (1 if table else 2)))
    st.caption(f"The page text is sent to {client.provider.name} in {parts} part{'s' if parts != 1 else ''}, using {client.model}. "
               "Models make mistakes, so check anything important.")
    if go and request.strip():
        slot = "ai table" if table else "ai answer"
        for stale in (slot, "ai notes"):
            st.session_state.results.pop(stale, None)
        bar = st.progress(0.0, "Reading the page")
        step = lambda i, n: bar.progress((i - 1) / n, f"Reading part {i} of {n}")  # noqa: E731
        try:
            if table:
                columns = [c.strip() for c in wanted.split(",") if c.strip()]
                result = ai.extract(client, source, request, columns, step)
                notes = list(result.failed)
                if result.skipped:
                    notes.append(f"The last {result.skipped} parts were not read because the text is too long.")
                st.session_state.results |= {"ai table": result.frame, "ai notes": notes}
            else:
                st.session_state.results[slot] = ai.answer(client, source, request, step)
                if parts > ai.MAX_CHUNKS:
                    st.warning(f"Only the first {ai.MAX_CHUNKS} parts were read because the text is too long.")
        except ai.AIError as error:
            st.error(str(error))
        finally:
            bar.empty()
    elif go:
        st.warning("Describe what you want first.")
    results = st.session_state.results
    if table and "ai table" in results:
        for note in results.get("ai notes", []):
            st.warning(note)
        if results["ai table"].empty:
            st.info("The model found nothing that matches. Try describing it another way.")
        else:
            panel.show(results["ai table"], "ai", scrape.host)
    elif not table and "ai answer" in results:
        # A page could trick the model into writing an image tag that phones home.
        st.markdown(results["ai answer"].replace("![", r"\!["))
