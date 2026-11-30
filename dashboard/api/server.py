"""Local READ-ONLY dashboard API (Python standard library only) + static file server for the built React app.

    python -m api.server                      # real Vyapar snapshot, http://127.0.0.1:8765
    python -m api.server --fixture            # TEST FIXTURE snapshot (flagged as fixture in every response)

Only GET endpoints + POST /api/sync (which re-reads Vyapar read-only and builds a new local snapshot).
There is no endpoint that can create/edit/delete invoices, payments, parties, items, firms or settings, and the
snapshot itself is opened read-only (mode=ro). Bound to 127.0.0.1 only.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sqlite3
import sys
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DASH_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, DASH_DIR)
from connector import snapshot as snap  # noqa: E402
from connector import sync as syncmod  # noqa: E402

WEB_DIST = os.path.join(DASH_DIR, "web", "dist")
STATE = {"data_dir": syncmod.REAL_DATA_DIR, "kind": "vyapar", "fixture_source": None, "today": None}
SYNC_LOCK = threading.Lock()


class ApiError(Exception):
    def __init__(self, status, code, detail):
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


def today() -> date:
    return date.fromisoformat(STATE["today"]) if STATE["today"] else date.today()


def open_snapshot():
    path = snap.current_snapshot(STATE["data_dir"])
    if not path:
        raise ApiError(503, "NO_SNAPSHOT", "No snapshot yet. Run Sync now.")
    db = sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True)
    db.execute("PRAGMA query_only = 1")
    db.row_factory = sqlite3.Row
    return db


def rows(db, sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]


def firm_clause(q, alias="s"):
    """firm filter: a firm_id, or 'all'. Always explicit so firms are never mixed by accident."""
    f = (q.get("firm") or ["all"])[0]
    if f == "all":
        return "1=1", ()
    try:
        return f"{alias}.firm_id = ?", (int(f),)
    except ValueError:
        raise ApiError(400, "BAD_FIRM", f"firm must be a firm id or 'all', got {f!r}")


def meta(db):
    m = {r["key"]: json.loads(r["value"]) for r in db.execute("SELECT key, value FROM sync_metadata")}
    return {"synced_at": m.get("synced_at"), "source_kind": m.get("source_kind"), "warnings": m.get("warnings", [])}


# ------------------------------------------------------------------ endpoints
def ep_firms(db, q):
    out = rows(db, """SELECT f.firm_id, f.name, f.state,
        COUNT(s.sale_id) AS invoice_count, COALESCE(SUM(s.total),0) AS total_sales,
        COALESCE(SUM(s.received),0) AS received, COALESCE(SUM(s.outstanding),0) AS outstanding,
        COALESCE(SUM(s.tax),0) AS tax, COUNT(DISTINCT s.customer_id) AS customers,
        MIN(s.invoice_date) AS first_sale, MAX(s.invoice_date) AS last_sale
        FROM firms f LEFT JOIN sales s ON s.firm_id = f.firm_id GROUP BY f.firm_id ORDER BY f.firm_id""")
    for f in out:
        f["top_customers"] = rows(db, """SELECT customer_id, customer_name AS name, SUM(total) AS total
            FROM sales WHERE firm_id=? GROUP BY customer_id ORDER BY total DESC LIMIT 5""", (f["firm_id"],))
        f["top_items"] = rows(db, """SELECT item_id, item_name AS name, SUM(qty) AS qty, SUM(amount) AS value
            FROM sale_items WHERE firm_id=? GROUP BY item_id ORDER BY value DESC LIMIT 5""", (f["firm_id"],))
    return {"firms": out}


def ep_overview(db, q):
    fc, fa = firm_clause(q)
    t = today()
    month0 = t.replace(day=1).isoformat()
    k = dict(db.execute(f"""SELECT
        COALESCE(SUM(CASE WHEN invoice_date = ? THEN total END),0) AS today_sales,
        COUNT(CASE WHEN invoice_date = ? THEN 1 END) AS today_invoices,
        COALESCE(SUM(CASE WHEN invoice_date >= ? AND invoice_date <= ? THEN total END),0) AS month_sales,
        COUNT(CASE WHEN invoice_date >= ? AND invoice_date <= ? THEN 1 END) AS month_invoices,
        COUNT(*) AS invoice_count, COALESCE(SUM(total),0) AS total_sales, COALESCE(SUM(received),0) AS received,
        COALESCE(SUM(outstanding),0) AS outstanding, COALESCE(SUM(tax),0) AS tax,
        COUNT(DISTINCT customer_id) AS active_customers
        FROM sales s WHERE {fc}""", (t.isoformat(), t.isoformat(), month0, t.isoformat(), month0, t.isoformat()) + fa).fetchone())
    k["customer_count"] = db.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    k["item_count"] = db.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    days = int((q.get("days") or ["30"])[0])
    start = t - timedelta(days=days - 1)
    by_day = {r["d"]: r for r in rows(db, f"""SELECT invoice_date AS d, SUM(total) AS total, COUNT(*) AS n
        FROM sales s WHERE {fc} AND invoice_date >= ? AND invoice_date <= ? GROUP BY invoice_date""",
                                      fa + (start.isoformat(), t.isoformat()))}
    trend = []
    for i in range(days):
        d = (start + timedelta(days=i)).isoformat()
        trend.append({"date": d, "total": by_day.get(d, {}).get("total", 0) or 0, "invoices": by_day.get(d, {}).get("n", 0) or 0})
    top_c = rows(db, f"""SELECT customer_id, customer_name AS name, SUM(total) AS total, COUNT(*) AS invoices,
        SUM(outstanding) AS outstanding FROM sales s WHERE {fc} GROUP BY customer_id ORDER BY total DESC LIMIT 5""", fa)
    top_i = rows(db, f"""SELECT l.item_id, l.item_name AS name, SUM(l.qty) AS qty, SUM(l.amount) AS value
        FROM sale_items l JOIN sales s USING(sale_id) WHERE {fc} GROUP BY l.item_id ORDER BY value DESC LIMIT 5""", fa)
    by_firm = rows(db, """SELECT f.firm_id, f.name, COALESCE(SUM(s.total),0) AS total_sales,
        COALESCE(SUM(s.outstanding),0) AS outstanding, COUNT(s.sale_id) AS invoices
        FROM firms f LEFT JOIN sales s ON s.firm_id=f.firm_id GROUP BY f.firm_id ORDER BY f.firm_id""")
    return {"kpis": k, "trend": trend, "top_customers": top_c, "top_items": top_i, "by_firm": by_firm,
            "today": t.isoformat(), "month_start": month0}


def ep_sales(db, q):
    fc, fa = firm_clause(q)
    where, args = [fc], list(fa)
    if q.get("from"):
        where.append("s.invoice_date >= ?"); args.append(q["from"][0])  # noqa: E702
    if q.get("to"):
        where.append("s.invoice_date <= ?"); args.append(q["to"][0])  # noqa: E702
    if q.get("customer"):
        where.append("s.customer_id = ?"); args.append(int(q["customer"][0]))  # noqa: E702
    if q.get("q"):
        like = f"%{q['q'][0].strip()}%"
        where.append("(s.invoice_no LIKE ? OR s.customer_name LIKE ? OR EXISTS (SELECT 1 FROM sale_items l "
                     "WHERE l.sale_id = s.sale_id AND l.item_name LIKE ?))")
        args += [like, like, like]
    out = rows(db, f"""SELECT s.*, f.name AS firm_name FROM sales s JOIN firms f USING(firm_id)
        WHERE {' AND '.join(where)} ORDER BY s.invoice_date DESC, s.sale_id DESC""", args)
    tot = {k: round(sum(r[k] for r in out), 2) for k in ("total", "received", "outstanding", "tax")}
    return {"sales": out, "totals": tot, "count": len(out)}


def ep_sale(db, q, sid):
    s = rows(db, "SELECT s.*, f.name AS firm_name FROM sales s JOIN firms f USING(firm_id) WHERE sale_id=?", (sid,))
    if not s:
        raise ApiError(404, "NOT_FOUND", f"sale {sid}")
    s[0]["lines"] = rows(db, "SELECT * FROM sale_items WHERE sale_id=? ORDER BY line_id", (sid,))
    return s[0]


def ep_customers(db, q):
    fc, fa = firm_clause(q)
    return {"customers": rows(db, f"""SELECT c.customer_id, c.name, c.has_gstin, c.is_active,
        COUNT(s.sale_id) AS invoices, COALESCE(SUM(s.total),0) AS total_sales, COALESCE(SUM(s.received),0) AS received,
        COALESCE(SUM(s.outstanding),0) AS outstanding, MAX(s.invoice_date) AS last_purchase
        FROM customers c LEFT JOIN sales s ON s.customer_id = c.customer_id AND {fc}
        GROUP BY c.customer_id ORDER BY total_sales DESC, c.name""", fa)}


def ep_customer(db, q, cid):
    c = rows(db, "SELECT * FROM customers WHERE customer_id=?", (cid,))
    if not c:
        raise ApiError(404, "NOT_FOUND", f"customer {cid}")
    fc, fa = firm_clause(q)
    c = c[0]
    c["sales"] = rows(db, f"""SELECT s.*, f.name AS firm_name FROM sales s JOIN firms f USING(firm_id)
        WHERE s.customer_id=? AND {fc} ORDER BY s.invoice_date DESC, s.sale_id DESC""", (cid,) + fa)
    c["by_firm"] = rows(db, f"""SELECT f.firm_id, f.name, COUNT(*) AS invoices, SUM(s.total) AS total_sales,
        SUM(s.outstanding) AS outstanding FROM sales s JOIN firms f USING(firm_id)
        WHERE s.customer_id=? AND {fc} GROUP BY f.firm_id""", (cid,) + fa)
    c["items"] = rows(db, f"""SELECT l.item_id, l.item_name AS name, SUM(l.qty) AS qty, SUM(l.amount) AS value
        FROM sale_items l JOIN sales s USING(sale_id) WHERE s.customer_id=? AND {fc} GROUP BY l.item_id
        ORDER BY value DESC""", (cid,) + fa)
    return c


def ep_items(db, q):
    fc, fa = firm_clause(q, "l")
    return {"items": rows(db, f"""SELECT i.item_id, i.name, i.hsn, i.unit, i.default_price, i.tax_rate,
        COALESCE(SUM(l.qty),0) AS qty_sold, COALESCE(SUM(l.amount),0) AS sales_value,
        CASE WHEN SUM(l.qty) > 0 THEN SUM(l.qty * l.rate) / SUM(l.qty) END AS avg_rate,
        COUNT(DISTINCT l.sale_id) AS invoices
        FROM items i LEFT JOIN sale_items l ON l.item_id = i.item_id AND {fc}
        GROUP BY i.item_id ORDER BY sales_value DESC, i.name""", fa)}


def ep_item(db, q, iid):
    it = rows(db, "SELECT * FROM items WHERE item_id=?", (iid,))
    if not it:
        raise ApiError(404, "NOT_FOUND", f"item {iid}")
    fc, fa = firm_clause(q, "s")
    it = it[0]
    it["lines"] = rows(db, f"""SELECT l.*, s.invoice_no, s.invoice_date, s.customer_id, s.customer_name,
        f.name AS firm_name FROM sale_items l JOIN sales s USING(sale_id) JOIN firms f ON f.firm_id = s.firm_id
        WHERE l.item_id=? AND {fc} ORDER BY s.invoice_date DESC, l.line_id DESC""", (iid,) + fa)
    return it


def ep_outstanding(db, q):
    fc, fa = firm_clause(q)
    t = today()
    out = rows(db, f"""SELECT s.sale_id, s.firm_id, f.name AS firm_name, s.invoice_no, s.invoice_date, s.due_date,
        s.customer_id, s.customer_name, s.total, s.received, s.outstanding
        FROM sales s JOIN firms f USING(firm_id) WHERE {fc} AND s.outstanding > 0.005
        ORDER BY s.invoice_date ASC""", fa)
    buckets = {"0-30": 0.0, "31-60": 0.0, "61-90": 0.0, "90+": 0.0}
    for r in out:
        r["age_days"] = (t - date.fromisoformat(r["invoice_date"])).days
        due = date.fromisoformat(r["due_date"]) if r["due_date"] else None
        r["overdue_days"] = max(0, (t - due).days) if due else None
        a = r["age_days"]
        b = "0-30" if a <= 30 else "31-60" if a <= 60 else "61-90" if a <= 90 else "90+"
        r["bucket"] = b
        buckets[b] += r["outstanding"]
    return {"invoices": out, "buckets": [{"bucket": k, "amount": round(v, 2)} for k, v in buckets.items()],
            "total": round(sum(r["outstanding"] for r in out), 2), "today": t.isoformat()}


def sync_status():
    cur = snap.current_snapshot(STATE["data_dir"])
    attempts = snap.last_attempts(STATE["data_dir"], 10)
    last_ok = next((a for a in attempts if a.get("ok")), None)
    m = None
    if cur:
        db = sqlite3.connect("file:" + cur.replace("\\", "/") + "?mode=ro", uri=True)
        try:
            m = {r[0]: json.loads(r[1]) for r in db.execute("SELECT key, value FROM sync_metadata")}
        finally:
            db.close()
    latest = attempts[0] if attempts else None
    return {"source_kind": STATE["kind"], "has_snapshot": bool(cur), "snapshot": m,
            "last_attempt": latest, "last_success": last_ok,
            "stale": bool(latest and not latest.get("ok") and cur),
            "history": attempts}


def do_sync():
    if not SYNC_LOCK.acquire(blocking=False):
        raise ApiError(409, "SYNC_IN_PROGRESS", "a sync is already running")
    try:
        if STATE["kind"] == "fixture":
            return syncmod.run_sync(STATE["fixture_source"], STATE["data_dir"], "fixture")
        return syncmod.run_sync(None)
    finally:
        SYNC_LOCK.release()


ROUTES = {"/api/overview": ep_overview, "/api/sales": ep_sales, "/api/customers": ep_customers,
          "/api/items": ep_items, "/api/outstanding": ep_outstanding, "/api/firms": ep_firms}
DETAIL = {"/api/sales/": ep_sale, "/api/customers/": ep_customer, "/api/items/": ep_item}


class Handler(BaseHTTPRequestHandler):
    server_version = "VyaparDashboard/1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _api(self, fn):
        try:
            body = fn()
            if isinstance(body, dict):
                body.setdefault("source_kind", STATE["kind"])
            self._send(200, body)
        except ApiError as e:
            self._send(e.status, {"error": e.code, "detail": e.detail, "source_kind": STATE["kind"]})
        except (ValueError, sqlite3.Error) as e:
            self._send(400, {"error": "BAD_REQUEST", "detail": str(e), "source_kind": STATE["kind"]})

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        p = u.path.rstrip("/") or "/"
        if p == "/api/sync/status":
            return self._api(sync_status)
        if p in ROUTES:
            def run():
                db = open_snapshot()
                try:
                    r = ROUTES[p](db, q)
                    r["meta"] = meta(db)
                    return r
                finally:
                    db.close()
            return self._api(run)
        for pre, fn in DETAIL.items():
            if p.startswith(pre) and p[len(pre):].isdigit():
                def run(fn=fn, ident=int(p[len(pre):])):
                    db = open_snapshot()
                    try:
                        return fn(db, q, ident)
                    finally:
                        db.close()
                return self._api(run)
        if p.startswith("/api/"):
            return self._send(404, {"error": "NOT_FOUND", "detail": p})
        return self._static(u.path)

    def do_POST(self):
        if urlparse(self.path).path.rstrip("/") == "/api/sync":
            return self._api(do_sync)
        self._send(405, {"error": "METHOD_NOT_ALLOWED", "detail": "read-only API"})

    def _deny(self):
        self._send(405, {"error": "METHOD_NOT_ALLOWED", "detail": "read-only API"})

    do_PUT = do_PATCH = do_DELETE = _deny

    def _static(self, path):
        rel = path.lstrip("/") or "index.html"
        full = os.path.normpath(os.path.join(WEB_DIST, rel))
        if not full.startswith(os.path.normpath(WEB_DIST)) or not os.path.isfile(full):
            full = os.path.join(WEB_DIST, "index.html")     # SPA routes
        if not os.path.isfile(full):
            return self._send(404, b"Dashboard not built. Run: npm run build (in web)", "text/plain")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        self._send(200, open(full, "rb").read(), ctype)


def make_server(port=8765, fixture=False, today_override=None):
    if fixture:
        STATE.update(data_dir=syncmod.FIXTURE_DATA_DIR, kind="fixture",
                     fixture_source=os.path.join(DASH_DIR, "test", "fixtures", "fixture_company.vyp.sqlite"))
    else:
        STATE.update(data_dir=syncmod.REAL_DATA_DIR, kind="vyapar", fixture_source=None)
    STATE["today"] = today_override
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--fixture", action="store_true", help="serve the TEST FIXTURE snapshot instead of real data")
    a = ap.parse_args()
    srv = make_server(a.port, a.fixture)
    print(f"yes pani-leedu dashboard ({STATE['kind']} data) on http://127.0.0.1:{a.port}  - Ctrl+C to stop", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
