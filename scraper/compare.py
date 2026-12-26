"""What changed between two scrapes of the same page."""

from __future__ import annotations

import pandas as pd


def _key(old: pd.DataFrame, new: pd.DataFrame, shared: list[str]) -> str | None:
    """A column that identifies each row in both tables, such as a title or link."""
    usable = [c for c in shared if all(f[c].astype(bool).all() and f[c].is_unique for f in (old, new))]
    overlap = {c: len(set(old[c]) & set(new[c])) for c in usable}
    return max(usable, key=lambda c: overlap[c]) if usable and max(overlap.values()) else None


def compare(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """Rows that are new, gone or changed, with a plain description of each change."""
    shared = [c for c in new.columns if c in old.columns]
    columns = ["change", "what changed", *new.columns]
    if not shared:
        return pd.DataFrame(columns=columns, dtype=object)
    rows = []
    key = _key(old, new, shared)
    if key is None:
        before, after = ({tuple(r) for r in f[shared].itertuples(index=False)} for f in (old, new))
        for frame, other, label in ((new, before, "New"), (old, after, "Gone")):
            for record in frame.to_dict("records"):
                if tuple(record[c] for c in shared) not in other:
                    rows.append({"change": label, "what changed": "", **record})
    else:
        before = {r[key]: r for r in old.to_dict("records")}
        current = new.to_dict("records")
        for record in current:
            past = before.pop(record[key], None)
            if past is None:
                rows.append({"change": "New", "what changed": "", **record})
                continue
            changes = [f"{c}: {past[c] or '(empty)'} → {record[c] or '(empty)'}" for c in shared if past[c] != record[c]]
            if changes:
                rows.append({"change": "Changed", "what changed": "; ".join(changes), **record})
        rows += [{"change": "Gone", "what changed": "", **record} for record in before.values()]
    return pd.DataFrame(rows, columns=columns, dtype=object).fillna("")
