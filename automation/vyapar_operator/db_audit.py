"""Read-only audit of the Vyapar company file: counts of transactions, parties and items.
The engine snapshots these before and after every run; any change means something was SAVED during the run
(by anyone) and is reported. Opened with SQLite mode=ro - never written."""
from __future__ import annotations

import sqlite3

QUERIES = {
    "transactions": "select count(*), coalesce(max(txn_id), 0) from kb_transactions",
    "parties": "select count(*), coalesce(max(name_id), 0) from kb_names",
    "items": "select count(*), coalesce(max(item_id), 0) from kb_items",
}


def snapshot(path: str | None) -> dict | None:
    if not path:
        return None
    try:
        con = sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True, timeout=2)
        try:
            return {k: list(con.execute(q).fetchone()) for k, q in QUERIES.items()}
        finally:
            con.close()
    except Exception as e:  # audit must never break a run
        return {"error": f"{type(e).__name__}: {e}"}


def diff(before: dict | None, after: dict | None) -> dict:
    if not before or not after or "error" in before or "error" in after:
        return {"checked": False}
    ch = {k: {"before": before[k], "after": after[k]} for k in QUERIES if before[k] != after[k]}
    return {"checked": True, "changed": ch}
