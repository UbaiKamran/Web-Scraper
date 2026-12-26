"""Turning “£1,234.50” into 1234.5 so that spreadsheets can sort and add it."""

from __future__ import annotations

import re

import pandas as pd

_CURRENCY = r"(?:[$€£¥₹₽₩₨%]|USD|EUR|GBP|PKR|INR|Rs\.?|kr|zł)"
_NUMBER = re.compile(rf"^{_CURRENCY}?\s*(-?)\s*{_CURRENCY}?\s*(\d[\d.,\s]*)\s*{_CURRENCY}?$", re.I)


def to_number(text: str) -> float | None:
    match = _NUMBER.match(text.strip())
    if not match:
        return None
    digits = re.sub(r"\s", "", match[2]).rstrip(".,")
    if re.match(r"0\d", digits):
        return None  # codes such as 007
    comma, dot = digits.rfind(","), digits.rfind(".")
    if comma >= 0 and dot >= 0:
        thousands = "." if comma > dot else ","
        digits = digits.replace(thousands, "").replace(",", ".")
    elif comma >= 0:
        digits = digits.replace(",", "" if re.fullmatch(r"\d{1,3}(,\d{3})+", digits) else ".")
    elif digits.count(".") > 1:
        digits = digits.replace(".", "")
    try:
        return float(match[1] + digits)
    except ValueError:
        return None


def convert(frame: pd.DataFrame) -> pd.DataFrame:
    """Convert columns where every filled cell is a number. Others are left alone."""
    result = frame.copy()
    for column in result.columns:
        filled = [v for v in result[column] if v not in ("", None)]
        if not filled or not all(isinstance(v, str) for v in filled):
            continue
        parsed = [to_number(v) for v in filled]
        if any(n is None for n in parsed):
            continue
        values = pd.to_numeric(result[column].map(lambda v: to_number(v) if v else None), errors="coerce")
        whole = all(n.is_integer() for n in parsed)
        result[column] = values.astype("Int64") if whole else values.astype(float)
    return result
