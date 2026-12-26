"""The table every view ends in: filter, tidy, look, save."""

from __future__ import annotations

import hashlib
from functools import partial

import pandas as pd
import streamlit as st

from scraper import export
from scraper.detect import _unique
from scraper.numbers import convert

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _is_links(values: pd.Series) -> bool:
    filled = [v for v in values.head(200) if v]
    return bool(filled) and all(isinstance(v, str) and v.startswith(("http://", "https://")) and ", " not in v for v in filled)


def _column_config(frame: pd.DataFrame) -> dict:
    config: dict = {}
    for column in frame.columns:
        if _is_links(frame[column]):
            picture = str(column).startswith("image") or str(column) == "share image"
            config[column] = st.column_config.ImageColumn(width="small") if picture else st.column_config.LinkColumn()
    return config


def _tidy(frame: pd.DataFrame, key: str) -> pd.DataFrame:
    """Controls above the table. Returns the table as the user shaped it."""
    with st.container(horizontal=True, vertical_alignment="bottom"):
        query = st.text_input("Filter rows", key=f"filter-{key}", placeholder="Filter rows",
                              label_visibility="collapsed", icon=":material/search:")
        numbers = st.toggle("Prices as numbers", key=f"numbers-{key}",
                            help="Turns £1,234.50 into 1234.5 so you can sort and add it up.")
        with st.popover("Columns", icon=":material/view_column:"):
            st.caption("Untick a column to leave it out. Type a new name to rename it.")
            plan = st.data_editor(
                pd.DataFrame({"keep": True, "column": [str(c) for c in frame.columns], "name": [str(c) for c in frame.columns]}),
                key=f"columns-{key}", hide_index=True, disabled=["column"],
                column_config={"keep": st.column_config.CheckboxColumn("Keep", width="small"),
                               "column": "Found as", "name": "Save as"})
    kept = [i for i, keep in enumerate(plan["keep"]) if keep]
    names = [str(plan["name"].iloc[i] or frame.columns[i]).strip() for i in kept]
    frame = frame.iloc[:, kept].copy()
    frame.columns = _unique(names)
    if query.strip():
        needle = query.strip().casefold()
        hit = frame.map(lambda v: needle in str(v).casefold()).any(axis=1) if frame.shape[1] else []
        frame = frame[hit].reset_index(drop=True)
    return convert(frame) if numbers else frame


def show(frame: pd.DataFrame, name: str, source: str) -> None:
    """Show ``frame`` with its tools. ``name`` and ``source`` build the file name."""
    if frame.empty:
        st.info("No rows to show.")
        return
    total = len(frame)
    shape = "|".join(map(str, frame.columns)) + str(total)
    key = hashlib.md5(f"{source}{name}{shape}".encode()).hexdigest()[:10]
    frame = _tidy(frame, key)
    if frame.empty:
        st.info("Nothing matches. Clear the filter or tick more columns.")
        return
    st.dataframe(frame, hide_index=True, width="stretch", height=min(38 + 35 * len(frame), 520),
                 column_config=_column_config(frame), key=f"table-{key}")
    stem = export.filename(source, name)
    with st.container(horizontal=True, vertical_alignment="center"):
        for label, ext, mime, make in (
            ("Save CSV", "csv", "text/csv", export.to_csv),
            ("Excel", "xlsx", XLSX, lambda f: export.to_excel({name: f})),
            ("JSON", "json", "application/json", export.to_json),
            ("Markdown", "md", "text/markdown", export.to_markdown),
        ):
            st.download_button(label, partial(make, frame), f"{stem}.{ext}", mime, key=f"{ext}-{key}",
                               on_click="ignore", icon=":material/download:" if ext == "csv" else None)
        count = f"{total:,} rows" if len(frame) == total else f"{len(frame):,} of {total:,} rows"
        st.caption(f"{count}, {frame.shape[1]} columns")
