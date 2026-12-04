"""Read-only business data for voice queries - straight from the Vyapar company file, every time.

Reuses the dashboard's verified read-only connector (dashboard\\connector): the company file is opened with
mode=ro + query_only, copied with SQLite's online backup (normal SHARED lock, never bypassed) and checked to be
unchanged during the copy; normalize.extract() applies the field meanings verified on 2026-11-26
(total = cash + balance, outstanding = txn_current_balance, received = total - outstanding).
Nothing here can write. The Business Index is NOT used for amounts (it is only a name cache).
"""
from __future__ import annotations

import datetime
import os
import re
import sys
from dataclasses import dataclass

from . import config, validate

_DASH = os.path.join(config.PROJECT_DIR, "dashboard")
if _DASH not in sys.path:
    sys.path.insert(0, _DASH)
from connector import normalize as _norm  # noqa: E402
from connector import source as _src  # noqa: E402

EPS = 0.005


class QueryError(Exception):
    def __init__(self, code: str, say: str, detail: str = "", spoken: str | None = None, options=None):
        super().__init__(f"{code}: {detail or say}")
        self.code, self.say, self.detail = code, say, detail
        self.spoken, self.options = spoken, list(options or [])     # 'Did you mean X?' -> a yes may use X (reads)


@dataclass
class Data:
    firms: list
    customers: list
    items: list
    sales: list
    sale_items: list
    read_at: str
    source: dict


def read(company_file: str) -> Data:
    """One fresh, consistent read of the company file. Raises QueryError with a human sentence."""
    if not company_file or not os.path.exists(company_file):
        raise QueryError("SOURCE_NOT_FOUND", "I can't find the Vyapar company file. Run Setup.cmd.", str(company_file))
    try:
        mem, meta = _src.snapshot_copy(company_file)
    except _src.SourceError as e:
        say = "Vyapar is saving right now. Ask again in a moment." if e.code in ("SOURCE_LOCKED",
                                                                                  "SOURCE_CHANGED_DURING_READ") \
            else "I couldn't read Vyapar's data."
        raise QueryError(e.code, say, e.detail) from e
    try:
        d = _norm.extract(mem)
    except _norm.ValidationError as e:
        raise QueryError(e.code, "Vyapar's data doesn't look as expected, so I won't answer from it.", e.detail) from e
    finally:
        mem.close()
    return Data(d["firms"], d["customers"], d["items"], d["sales"], d["sale_items"],
                datetime.datetime.now().strftime("%H:%M:%S"), {k: meta[k] for k in ("journal_mode", "copy_ms")})


# ---------------------------------------------------------------- formatting
def inr(v) -> str:
    """Indian grouping: 152000 -> '₹1,52,000'; 10.5 -> '₹10.50'."""
    neg = v < 0
    v = abs(round(float(v), 2))
    whole = int(v)
    frac = round(v - whole, 2)
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = ",".join(re.findall(r"\d{1,2}(?=(?:\d{2})*$)", head))
        s = head + "," + tail
    out = "₹" + s + (f".{int(round(frac * 100)):02d}" if frac >= 0.005 else "")
    return ("-" if neg else "") + out


def status_of(sale: dict) -> str:
    if sale["outstanding"] <= EPS:
        return "PAID"
    if sale["received"] <= EPS:
        return "UNPAID"
    return "PARTIAL"


STATUS_SAY = {"PAID": "fully paid", "PARTIAL": "partly paid", "UNPAID": "unpaid"}


def firm_name(data: Data, firm_id) -> str:
    return next((f["name"] for f in data.firms if f["firm_id"] == firm_id), f"firm {firm_id}")


# ---------------------------------------------------------------- resolution (exact / alias only - never guessed)
def resolve(spoken: str, names: list, aliases: dict | None = None):
    """-> (canonical or None, status, options). status: exact | alias | similar | not_found | ambiguous."""
    if not spoken:
        return None, "not_found", []
    if aliases:
        canon = aliases.get(validate.key_norm(spoken))
        if canon in names:
            return canon, "alias", []
    r = validate.match(spoken, names)
    if r["status"] in ("EXACT", "NORMALIZED"):
        return r["match"], "exact", []
    prefixes = [p.lower() for p in config.load().get("ignore_name_prefixes", [])]
    hits = [n for n in names for p in prefixes
            if n.lower().startswith(p) and validate.key_norm(n[len(p):]) == validate.key_norm(spoken)]
    if len(hits) == 1:
        return hits[0], "alias", []
    if r["status"] == "AMBIGUOUS":
        return None, "ambiguous", list(r.get("options") or [])[:4]
    if r["status"] == "CONFIRM" and r.get("options"):
        return None, "similar", list(r["options"])[:3]
    return None, "not_found", []


def resolve_firm(data: Data, spoken: str | None, aliases: dict | None = None):
    """-> firm dict or None (= all firms). Raises QueryError for a firm that is not exactly known."""
    if not spoken:
        return None
    names = [f["name"] for f in data.firms]
    canon, st, opts = resolve(spoken, names, aliases)
    if canon:
        return next(f for f in data.firms if f["name"] == canon)
    if opts:
        raise QueryError("AMBIGUOUS", f"Firm {spoken} isn't an exact match. Did you mean {' or '.join(opts)}?",
                         spoken=spoken, options=opts)
    raise QueryError("NOT_FOUND", f"{spoken.title()} was not found. Firms: {', '.join(names)}.")


def resolve_customer(data: Data, spoken: str, aliases: dict | None = None) -> dict:
    names = [c["name"] for c in data.customers]
    canon, st, opts = resolve(spoken, names, aliases)
    if canon:
        return next(c for c in data.customers if c["name"] == canon)
    if st == "ambiguous":
        raise QueryError("AMBIGUOUS", f"More than one customer matches {spoken}: {', '.join(opts)}. Which one?")
    if opts:
        raise QueryError("AMBIGUOUS", f"{spoken.title()} isn't an exact customer name. Did you mean {' or '.join(opts)}?",
                         spoken=spoken, options=opts)
    raise QueryError("NOT_FOUND", f"Customer {spoken.title()} was not found.")


def find_bills(data: Data, number: int, firm: dict | None = None) -> list:
    """Sales whose invoice number is exactly `number` (an invoice prefix such as 'INV-' is allowed)."""
    rx = re.compile(r"\D*0*" + str(int(number)))
    return [s for s in data.sales if rx.fullmatch(str(s["invoice_no"]).strip())
            and (firm is None or s["firm_id"] == firm["firm_id"])]


def one_bill(data: Data, number: int, firm_spoken: str | None = None, aliases: dict | None = None) -> dict:
    firm = resolve_firm(data, firm_spoken, aliases)
    hits = find_bills(data, number, firm)
    if not hits:
        where = f" in {firm['name']}" if firm else ""
        raise QueryError("NOT_FOUND", f"Bill {number} was not found{where}.")
    if len(hits) > 1:
        fs = sorted({firm_name(data, s["firm_id"]) for s in hits})
        if len(fs) > 1:
            raise QueryError("AMBIGUOUS", f"Bill {number} exists in {' and '.join(fs)}. Say: bill {number} of {fs[0]}.")
        raise QueryError("AMBIGUOUS", f"I found {len(hits)} bills numbered {number}. I can't safely tell which one.")
    return hits[0]


def bill_lines(data: Data, sale: dict) -> list:
    return [x for x in data.sale_items if x["sale_id"] == sale["sale_id"]]


def describe_bill(data: Data, s: dict, lines: bool = False) -> str:
    who = s.get("customer_name") or "no customer"
    base = (f"Bill {s['invoice_no']} ({firm_name(data, s['firm_id'])}, {s['invoice_date']}), {who}: total {inr(s['total'])}, "
            f"paid {inr(s['received'])}, balance {inr(s['outstanding'])}, {STATUS_SAY[status_of(s)]}.")
    if not lines:
        return base
    ls = bill_lines(data, s)
    parts = [f"{x['qty']:g} {x['item_name'] or 'item'} at {inr(x['rate'])}" for x in ls[:4]]
    more = f", and {len(ls) - 4} more" if len(ls) > 4 else ""
    return base + (f" Items: {'; '.join(parts)}{more}." if ls else " No item lines.")


# ---------------------------------------------------------------- dashboard queries
def today_sales(data: Data, firm: dict | None, today: datetime.date | None = None) -> dict:
    day = (today or datetime.date.today()).isoformat()
    rows = [s for s in data.sales if s["invoice_date"] == day and (firm is None or s["firm_id"] == firm["firm_id"])]
    by = {}
    for s in rows:
        b = by.setdefault(s["firm_id"], {"count": 0, "total": 0.0, "received": 0.0})
        b["count"] += 1
        b["total"] += s["total"]
        b["received"] += s["received"]
    return {"date": day, "count": len(rows), "total": round(sum(s["total"] for s in rows), 2),
            "received": round(sum(s["received"] for s in rows), 2), "by_firm": by}


def outstanding(data: Data, firm: dict | None) -> dict:
    rows = [s for s in data.sales if s["outstanding"] > EPS and (firm is None or s["firm_id"] == firm["firm_id"])]
    by = {}
    for s in rows:
        by[s["firm_id"]] = round(by.get(s["firm_id"], 0.0) + s["outstanding"], 2)
    return {"count": len(rows), "amount": round(sum(s["outstanding"] for s in rows), 2), "by_firm": by}


def customer_summary(data: Data, cust: dict) -> dict:
    rows = [s for s in data.sales if s["customer_id"] == cust["customer_id"]]
    return {"bills": len(rows), "total": round(sum(s["total"] for s in rows), 2),
            "paid": round(sum(s["received"] for s in rows), 2),
            "outstanding": round(sum(s["outstanding"] for s in rows), 2),
            "unpaid_bills": sum(1 for s in rows if s["outstanding"] > EPS),
            "party_balance": cust.get("vyapar_party_balance")}


def search_bills(data: Data, customer: dict | None, status: str | None, latest: bool, firm: dict | None) -> list:
    rows = [s for s in data.sales if (customer is None or s["customer_id"] == customer["customer_id"])
            and (status is None or status_of(s) == status) and (firm is None or s["firm_id"] == firm["firm_id"])]
    rows.sort(key=lambda s: (s["invoice_date"], s["sale_id"]), reverse=True)
    return rows[:1] if latest else rows
