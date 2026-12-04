"""The dashboard's own normalized SQLite snapshot (independent of Vyapar's internal schema).

Layout under <data_dir> (default E:\\vyaparDOC\\dashboard\\data):
  snapshots\\snap_<UTC time>.db   one complete snapshot per successful sync (last 5 kept)
  current.json                   pointer to the snapshot in use (switched atomically after a successful build)
  sync_log.jsonl                 every attempt, success or failure (time, source, counts, error)
A failed sync never touches current.json, so the dashboard keeps showing the last good snapshot AND says that the
latest attempt failed.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from datetime import datetime, timezone

SCHEMA_VERSION = 1
DDL = """
CREATE TABLE firms (firm_id INTEGER PRIMARY KEY, name TEXT NOT NULL, state TEXT);
CREATE TABLE customers (customer_id INTEGER PRIMARY KEY, name TEXT NOT NULL, has_gstin INTEGER NOT NULL, state TEXT,
  created_at TEXT, is_active INTEGER NOT NULL, vyapar_party_balance REAL NOT NULL);
CREATE TABLE items (item_id INTEGER PRIMARY KEY, name TEXT NOT NULL, hsn TEXT, unit TEXT, default_price REAL,
  tax_rate REAL, is_active INTEGER NOT NULL);
CREATE TABLE sales (sale_id INTEGER PRIMARY KEY, firm_id INTEGER NOT NULL REFERENCES firms(firm_id),
  invoice_no TEXT NOT NULL, invoice_date TEXT NOT NULL, due_date TEXT, customer_id INTEGER, customer_name TEXT,
  subtotal REAL NOT NULL, discount REAL NOT NULL, tax REAL NOT NULL, round_off REAL NOT NULL, extra_charges REAL NOT NULL,
  total REAL NOT NULL, received REAL NOT NULL, received_at_sale REAL NOT NULL, outstanding REAL NOT NULL,
  payment_type TEXT, created_at TEXT, line_count INTEGER NOT NULL);
CREATE TABLE sale_items (line_id INTEGER PRIMARY KEY, sale_id INTEGER NOT NULL REFERENCES sales(sale_id),
  firm_id INTEGER NOT NULL REFERENCES firms(firm_id), item_id INTEGER, item_name TEXT, qty REAL NOT NULL,
  rate REAL NOT NULL, discount REAL NOT NULL, tax_rate REAL NOT NULL, tax_amount REAL NOT NULL, amount REAL NOT NULL,
  unit TEXT);
CREATE TABLE sync_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX ix_sales_firm_date ON sales(firm_id, invoice_date);
CREATE INDEX ix_sales_customer ON sales(customer_id);
CREATE INDEX ix_lines_item ON sale_items(item_id, firm_id);
"""
TABLES = ("firms", "customers", "items", "sales", "sale_items")


def _now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def write_snapshot(data_dir: str, data: dict, meta: dict) -> str:
    snap_dir = os.path.join(data_dir, "snapshots")
    os.makedirs(snap_dir, exist_ok=True)
    name = f"snap_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}.db"
    tmp = os.path.join(snap_dir, name + ".tmp")
    db = sqlite3.connect(tmp)
    try:
        db.executescript(DDL)
        for t in TABLES:
            rows = data[t]
            if rows:
                cols = list(rows[0].keys())
                db.executemany(f"INSERT INTO {t} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                               [tuple(r[c] for c in cols) for r in rows])
        bad = db.execute("SELECT count(*) FROM sales WHERE firm_id NOT IN (SELECT firm_id FROM firms)").fetchone()[0] + \
            db.execute("SELECT count(*) FROM sale_items l JOIN sales s USING(sale_id) WHERE l.firm_id != s.firm_id").fetchone()[0]
        if bad:
            raise RuntimeError(f"firm integrity check failed ({bad} rows)")
        for k, v in meta.items():
            db.execute("INSERT INTO sync_metadata VALUES (?, ?)", (k, json.dumps(v)))
        db.execute("INSERT INTO sync_metadata VALUES ('schema_version', ?)", (json.dumps(SCHEMA_VERSION),))
        db.commit()
    finally:
        db.close()
    final = os.path.join(snap_dir, name)
    os.replace(tmp, final)
    ptr_tmp = os.path.join(data_dir, "current.json.tmp")
    with open(ptr_tmp, "w", encoding="utf-8") as f:
        json.dump({"snapshot": name, "synced_at": meta["synced_at"], "source_kind": meta["source_kind"]}, f)
    os.replace(ptr_tmp, os.path.join(data_dir, "current.json"))
    _prune(snap_dir, keep=5)
    return final


def _prune(snap_dir, keep):
    snaps = sorted(f for f in os.listdir(snap_dir) if f.endswith(".db"))
    for f in snaps[:-keep]:
        try:
            os.remove(os.path.join(snap_dir, f))
        except OSError:
            pass                      # still open by a reader; removed next time


def log_attempt(data_dir: str, entry: dict):
    os.makedirs(data_dir, exist_ok=True)
    with open(os.path.join(data_dir, "sync_log.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def current_snapshot(data_dir: str) -> str | None:
    p = os.path.join(data_dir, "current.json")
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            name = json.load(f)["snapshot"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(name, str) or name != os.path.basename(name) or not name.startswith("snap_") \
            or not name.endswith(".db"):
        return None
    base = os.path.realpath(os.path.join(data_dir, "snapshots"))
    path = os.path.realpath(os.path.join(base, name))
    try:
        if os.path.commonpath([base, path]) != base:
            return None
    except ValueError:
        return None
    return path if os.path.isfile(path) else None


def last_attempts(data_dir: str, n=10) -> list:
    p = os.path.join(data_dir, "sync_log.jsonl")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        lines = f.read().splitlines()[-n:]
    out = []
    for x in lines:
        if not x.strip():
            continue
        try:
            entry = json.loads(x)
        except ValueError:
            continue
        if isinstance(entry, dict):
            out.append(entry)
    return out[::-1]


def now_iso():
    return _now()


def monotonic_ms(t0):
    return round((time.perf_counter() - t0) * 1000, 1)
