"""Local Business Index: a READ-ONLY lookup cache of the company's firms, customers and items.

    python -m vvoice.business_index refresh      (RefreshBusinessIndex.cmd; also done by Setup.cmd and on every start)

Source of truth stays Vyapar's company file (.vyp). It is opened with SQLite mode=ro and never modified or copied.
Files (local to this computer, never shipped - they contain business names):
    data\\firms.json  data\\customers.json  data\\items.json  data\\business-index.json (all + metadata)
    data\\aliases.json  (optional, written by YOU: extra spoken names; kept across refreshes)
        {"customers": {"Ram Raju": ["ramu", "raju garu"]}, "items": {"DOD Sarees": ["d o d sarees"]}, "firms": {}}
Fields that cannot be read safely are left out - never invented.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time

from . import config, validate

DATA_DIR = os.path.join(config.PROJECT_DIR, "data")
FILES = {"firms": "firms.json", "customers": "customers.json", "items": "items.json"}
INDEX_FILE = os.path.join(DATA_DIR, "business-index.json")
ALIASES_FILE = os.path.join(DATA_DIR, "aliases.json")
SCHEMA = 1


def _ro(path):
    return sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True, timeout=3)


def _cols(con, table):
    return {r[1] for r in con.execute(f"pragma table_info({table})")}


def _auto_aliases(name, prefixes):
    """Spoken forms that are SAFE to derive: case/spacing variants, and the name without a configured prefix."""
    out = set()
    low = " ".join(name.lower().split())
    out.add(low)
    out.add(low.replace(" ", ""))
    for p in prefixes or []:
        if low.startswith(p.lower()):
            rest = low[len(p):].strip()
            if rest:
                out.update({rest, rest.replace(" ", "")})
    out.discard("")
    return sorted(out - {low}) if len(out) > 1 else []


def build(company_file: str, prefixes=None) -> dict:
    """Read the company file READ-ONLY -> index dict. Raises on an unreadable file (nothing is written then)."""
    con = _ro(company_file)
    try:
        firms = [{"id": r[0], "name": r[1]} for r in con.execute(
            "select firm_id, firm_name from kb_firms order by firm_id") if r[1]]
        ncols = _cols(con, "kb_names")
        sel = ["full_name"] + [c for c in ("name_gstin_number", "name_customer_type", "name_state") if c in ncols]
        where = "name_type = 1" + (" and coalesce(name_is_active, 1) = 1" if "name_is_active" in ncols else "")
        customers = []
        for r in con.execute(f"select {', '.join(sel)} from kb_names where {where} order by name_id"):
            d = dict(zip(sel, r))
            c = {"name": d["full_name"]}
            if d.get("name_gstin_number"):
                c["gstin"] = d["name_gstin_number"]
            if d.get("name_state"):
                c["state"] = d["name_state"]
            if d.get("full_name"):
                customers.append(c)
        icols = _cols(con, "kb_items")
        items = []
        q = ("select i.item_name, i.item_hsn_sac_code, i.item_sale_unit_price, t.tax_code_name, t.tax_rate, "
             "u.unit_name, u.unit_short_name from kb_items i "
             "left join kb_tax_code t on t.tax_code_id = i.item_tax_id "
             "left join kb_item_units u on u.unit_id = i.base_unit_id" +
             (" where coalesce(i.item_is_active, 1) = 1" if "item_is_active" in icols else "") + " order by i.item_id")
        for name, hsn, price, tax, rate, unit, short in con.execute(q):
            if not name:
                continue
            it = {"name": name}
            if unit:
                it["unit"] = unit
            if short:
                it["unit_short"] = short
            if hsn:
                it["hsn"] = hsn
            if tax:
                it["tax"] = tax
                it["tax_rate"] = rate
            if price is not None:
                it["rate"] = price
            items.append(it)
    finally:
        con.close()
    user = load_user_aliases()
    for kind, rows in (("firms", firms), ("customers", customers), ("items", items)):
        extra = user.get(kind, {})
        for r in rows:
            r["aliases"] = sorted(set(_auto_aliases(r["name"], prefixes if kind != "firms" else []))
                                  | {a.lower().strip() for a in extra.get(r["name"], []) if a.strip()})
    return {"schema": SCHEMA, "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "company_file_name": os.path.basename(company_file), "read_only": True,
            "counts": {"firms": len(firms), "customers": len(customers), "items": len(items)},
            "firms": firms, "customers": customers, "items": items}


def load_user_aliases() -> dict:
    try:
        with open(ALIASES_FILE, encoding="utf-8-sig") as f:
            return json.load(f) or {}
    except Exception:
        return {}


def validate_index(ix: dict) -> list:
    """Problems that make the index unsafe for lookups. Colliding aliases are REMOVED (asked instead of guessed)."""
    problems = []
    if not ix.get("firms"):
        problems.append("no firms read from the company file")
    for kind in ("firms", "customers", "items"):
        seen, owner = {}, {}
        for r in ix.get(kind, []):
            k = validate.key_norm(r["name"])
            if k in seen:
                problems.append(f"{kind}: two entries named like '{r['name']}'")
            seen[k] = r["name"]
        for r in ix.get(kind, []):
            for a in r.get("aliases", []):
                owner.setdefault(validate.key_norm(a), set()).add(r["name"])
        clash = {a for a, names in owner.items() if len(names) > 1 or (a in seen and seen[a] not in names)}
        for r in ix.get(kind, []):
            before = list(r.get("aliases", []))
            r["aliases"] = [a for a in before if validate.key_norm(a) not in clash]
            for a in set(before) - set(r["aliases"]):
                problems.append(f"{kind}: alias '{a}' fits more than one name - removed (it will be asked)")
    return problems


def write(ix: dict):
    os.makedirs(DATA_DIR, exist_ok=True)
    for kind, fn in FILES.items():
        with open(os.path.join(DATA_DIR, fn), "w", encoding="utf-8") as f:
            json.dump(ix[kind], f, indent=1, ensure_ascii=False)
    with open(INDEX_FILE, "w", encoding="utf-8") as f:
        json.dump(ix, f, indent=1, ensure_ascii=False)
    if not os.path.exists(ALIASES_FILE):
        with open(ALIASES_FILE, "w", encoding="utf-8") as f:
            json.dump({"_comment": "Optional extra spoken names, e.g. {\"customers\": {\"Ram Raju\": [\"ramu\"]}}. "
                                   "Kept when the index is refreshed.", "customers": {}, "items": {}, "firms": {}},
                      f, indent=1)


def load() -> dict | None:
    try:
        with open(INDEX_FILE, encoding="utf-8-sig") as f:
            ix = json.load(f)
        return ix if ix.get("schema") == SCHEMA else None
    except Exception:
        return None


def refresh(company_file: str | None = None) -> tuple[dict | None, list]:
    """Re-read the company file (read-only) and rewrite the index. On failure the old index is kept."""
    cfg = config.load()
    cf = company_file or cfg.get("company_file")
    if not cf or not os.path.isfile(cf):
        return None, ["no company file configured - run Setup.cmd"]
    ix = build(cf, cfg.get("ignore_name_prefixes") or [])
    problems = validate_index(ix)
    ix["problems"] = problems
    write(ix)
    return ix, problems


def main():
    if (sys.argv[1] if len(sys.argv) > 1 else "refresh") != "refresh":
        print("usage: python -m vvoice.business_index refresh")
        return 2
    try:
        ix, problems = refresh()
    except Exception as e:
        print(f"[FAIL] Business Index not refreshed: {type(e).__name__}: {e} (the old index, if any, is kept)")
        return 1
    if ix is None:
        print("[FAIL] " + "; ".join(problems))
        return 1
    print(f"[OK  ] Business Index refreshed: {ix['counts']['firms']} firms, {ix['counts']['customers']} customers, "
          f"{ix['counts']['items']} items  ->  {DATA_DIR}")
    for p in problems:
        print("[WARN] " + p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
