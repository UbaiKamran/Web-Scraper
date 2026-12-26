"""Turning tables into files."""

from __future__ import annotations

import io
import json
import re
import zipfile

import pandas as pd

# A cell starting with one of these can run as a formula when a CSV is opened in Excel.
_RISKY = re.compile(r"^[=+\-@\t\r]")
_HARMLESS = re.compile(r"^[+-]?[\d\s().,:/%-]+$")  # negative numbers and phone numbers
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _safe(value):
    if isinstance(value, str) and _RISKY.match(value) and not _HARMLESS.match(value):
        return "'" + value
    return value


def _plain(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.map(lambda v: _CONTROL.sub("", v) if isinstance(v, str) else v)


def to_csv(frame: pd.DataFrame) -> bytes:
    """UTF-8 with a byte-order mark, so Excel shows £ and accents correctly."""
    safe = _plain(frame).map(_safe)
    safe.columns = [_safe(str(c)) for c in safe.columns]
    return safe.to_csv(index=False, lineterminator="\r\n").encode("utf-8-sig")


def to_json(frame: pd.DataFrame) -> bytes:
    frame = frame.astype(object).where(frame.notna(), None)
    return json.dumps(frame.to_dict("records"), ensure_ascii=False, indent=2, default=str).encode()


def to_markdown(frame: pd.DataFrame) -> bytes:
    def cell(value) -> str:
        return re.sub(r"\s+", " ", "" if value is None or value is pd.NA or value != value else str(value)).replace("|", "\\|")

    lines = ["| " + " | ".join(cell(c) for c in frame.columns) + " |", "|" + " --- |" * frame.shape[1]]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in frame.itertuples(index=False)]
    return ("\n".join(lines) + "\n").encode()


def to_excel(sheets: dict[str, pd.DataFrame]) -> bytes:
    """One formatted sheet per table. Text is never treated as a formula."""
    buffer = io.BytesIO()
    options = {"strings_to_formulas": False, "strings_to_urls": False, "strings_to_numbers": False}
    with pd.ExcelWriter(buffer, engine="xlsxwriter", engine_kwargs={"options": options}) as writer:
        used: set[str] = set()
        for name, frame in sheets.items():
            sheet = _sheet_name(name, used)
            frame = _plain(frame).map(lambda v: v[:32_767] if isinstance(v, str) else v).iloc[:1_048_575]
            frame.to_excel(writer, sheet_name=sheet, index=False)
            page = writer.sheets[sheet]
            page.freeze_panes(1, 0)
            if frame.shape[1]:
                page.autofilter(0, 0, len(frame), frame.shape[1] - 1)
            for i, column in enumerate(frame.columns):
                longest = frame.iloc[:200, i].astype(str).str.len().max() if len(frame) else 0
                page.set_column(i, i, min(max(int(longest or 0), len(str(column))) + 2, 60))
    return buffer.getvalue()


def _sheet_name(name: str, used: set[str]) -> str:
    base = re.sub(r"[\[\]:*?/\\']", " ", name).strip()[:31] or "Sheet"
    candidate, n = base, 2
    while candidate.lower() in used:
        candidate = f"{base[:27]} {n}"
        n += 1
    used.add(candidate.lower())
    return candidate


def to_zip(sheets: dict[str, pd.DataFrame], text: str) -> bytes:
    """Every table as CSV, one Excel workbook with all of them, and the page text."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        used: set[str] = set()
        for name, frame in sheets.items():
            archive.writestr(f"{filename(_sheet_name(name, used))}.csv", to_csv(frame))
        if sheets:
            archive.writestr("all-tables.xlsx", to_excel(sheets))
        archive.writestr("page-text.txt", text)
    return buffer.getvalue()


def filename(*parts: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", " ".join(parts)).strip("-").lower()[:80] or "scrape"
