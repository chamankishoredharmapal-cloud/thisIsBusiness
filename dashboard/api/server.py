"""Local READ-ONLY dashboard API (Python standard library only) + static file server for the built React app.

    python -m api.server                      # real Vyapar snapshot, http://127.0.0.1:8765
    python -m api.server --fixture            # TEST FIXTURE snapshot (flagged as fixture in every response)

Only GET endpoints + POST /api/sync (which re-reads Vyapar read-only and builds a new local snapshot).
There is no endpoint that can create/edit/delete invoices, payments, parties, items, firms or settings, and the
snapshot itself is opened read-only (mode=ro). Bound to 127.0.0.1 only.

Every request needs the exact loopback Host and a same-origin Origin when a browser sends one. Every /api/*
request also needs the per-launch token delivered in the HTML meta tag; POST /api/sync additionally needs a JSON
body. Sync status never returns the company-file path or fingerprint.

C05 (2026-12-01): GET /api/voice shows what the voice command window is doing (its own sanitized status file:
transcript, understood operation, preview, approval / password state, verification, uncertain results, disabled
features). It is display only: approvals and passwords exist ONLY in the command window. POST /api/estop
(JSON {"confirm": "STOP"}) can only STOP: it creates the engine's STOP file; it can never resume, approve or run.
"""
from __future__ import annotations

import argparse
import hmac
import html
import json
import mimetypes
import os
import secrets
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
PROJECT_DIR = os.path.dirname(DASH_DIR)
STATE = {"data_dir": syncmod.REAL_DATA_DIR, "kind": "vyapar", "fixture_source": None, "today": None,
         "voice_status": os.path.join(PROJECT_DIR, "voice", "runs", "voice-status.json"),
         "stop_file": os.path.join(PROJECT_DIR, "automation", "STOP")}
VOICE_STALE_S = 15
VOICE_KEYS = {"updated_at", "state", "heard", "reply", "company", "firm", "operation", "pending", "emergency_stop",
              "unresolved", "disabled"}
SECRETISH = ("pass", "secret", "token", "credential", "sig", "nonce", "pin")
SYNC_LOCK = threading.Lock()
TOKEN_HEADER = "X-Dashboard-Token"
TOKEN_META = "dashboard-token"
MAX_DAYS = 3650
MAX_ROWS = 5000
MAX_QUERY_TEXT = 200
MAX_BODY = 1024
SYNC_ERROR_TEXT = {
    "SOURCE_NOT_FOUND": "the company file was not found",
    "SOURCE_NOT_SQLITE": "the company file is not a readable database",
    "SOURCE_LOCKED": "the company file is busy; Vyapar may be saving",
    "SCHEMA_MISMATCH": "the company file schema is not supported",
    "UNKNOWN_FIRM": "the company file has an unknown firm",
    "REFUSED": "the sync was refused",
}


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


def bounded_int(q, name, default, low, high):
    raw = (q.get(name) or [str(default)])[0]
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ApiError(400, "BAD_QUERY", f"{name} must be an integer")
    if not low <= value <= high:
        raise ApiError(400, "BAD_QUERY", f"{name} must be between {low} and {high}")
    return value


def bounded_text(q, name, default=""):
    raw = (q.get(name) or [default])[0]
    if len(raw) > MAX_QUERY_TEXT:
        raise ApiError(400, "BAD_QUERY", f"{name} is too long")
    return raw


def limit_clause(q):
    return bounded_int(q, "limit", MAX_ROWS, 1, MAX_ROWS)


def firm_clause(q, alias="s"):
    """firm filter: a firm_id, or 'all'. Always explicit so firms are never mixed by accident."""
    f = (q.get("firm") or ["all"])[0]
    if f == "all":
        return "1=1", ()
    try:
        fid = int(f)
    except (TypeError, ValueError):
        raise ApiError(400, "BAD_FIRM", "firm must be a firm id or 'all'")
    if fid < 1:
        raise ApiError(400, "BAD_FIRM", "firm must be a positive firm id or 'all'")
    return f"{alias}.firm_id = ?", (fid,)


def meta(db):
    m = {r["key"]: json.loads(r["value"]) for r in db.execute("SELECT key, value FROM sync_metadata")}
    return {"synced_at": m.get("synced_at"), "source_kind": m.get("source_kind"), "warnings": m.get("warnings", [])}


def public_meta(m):
    keys = ("synced_at", "source_kind", "warnings", "source_counts", "other_transactions_by_type", "copy_ms",
            "schema_version")
    return {k: m[k] for k in keys if k in m}


def public_attempt(a):
    if not isinstance(a, dict):
        return None
    out = {"attempted_at": a.get("attempted_at"), "source_kind": a.get("source_kind"), "ok": bool(a.get("ok"))}
    if "snapshot" in a and a["snapshot"]:
        out["snapshot"] = os.path.basename(str(a["snapshot"]))
    for key in ("counts", "warnings", "duration_ms"):
        if key in a:
            out[key] = a[key]
    if a.get("error_code"):
        out["error_code"] = a["error_code"]
        out["error"] = SYNC_ERROR_TEXT.get(a["error_code"], "the sync failed; see the local log")
    elif not out["ok"]:
        out["error"] = "the sync failed; see the local log"
    return out


def public_sync_result(r):
    return public_attempt(r) or {"ok": False, "error_code": "UNKNOWN", "error": "the sync failed"}


# ------------------------------------------------------------------ endpoints
def ep_firms(db, q):
    limit = limit_clause(q)
    out = rows(db, """SELECT f.firm_id, f.name, f.state,
        COUNT(s.sale_id) AS invoice_count, COALESCE(SUM(s.total),0) AS total_sales,
        COALESCE(SUM(s.received),0) AS received, COALESCE(SUM(s.outstanding),0) AS outstanding,
        COALESCE(SUM(s.tax),0) AS tax, COUNT(DISTINCT s.customer_id) AS customers,
        MIN(s.invoice_date) AS first_sale, MAX(s.invoice_date) AS last_sale
        FROM firms f LEFT JOIN sales s ON s.firm_id = f.firm_id GROUP BY f.firm_id ORDER BY f.firm_id
        LIMIT ?""", (limit,))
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
    days = bounded_int(q, "days", 30, 1, MAX_DAYS)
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
        where.append("s.invoice_date >= ?"); args.append(bounded_text(q, "from"))  # noqa: E702
    if q.get("to"):
        where.append("s.invoice_date <= ?"); args.append(bounded_text(q, "to"))  # noqa: E702
    if q.get("customer"):
        where.append("s.customer_id = ?"); args.append(bounded_int(q, "customer", 1, 1, 2**63 - 1))  # noqa: E702
    if q.get("q"):
        like = f"%{bounded_text(q, 'q').strip()}%"
        where.append("(s.invoice_no LIKE ? OR s.customer_name LIKE ? OR EXISTS (SELECT 1 FROM sale_items l "
                     "WHERE l.sale_id = s.sale_id AND l.item_name LIKE ?))")
        args += [like, like, like]
    limit = limit_clause(q)
    out = rows(db, f"""SELECT s.*, f.name AS firm_name FROM sales s JOIN firms f USING(firm_id)
        WHERE {' AND '.join(where)} ORDER BY s.invoice_date DESC, s.sale_id DESC LIMIT ?""", args + [limit])
    tot = {k: round(sum(r[k] for r in out), 2) for k in ("total", "received", "outstanding", "tax")}
    return {"sales": out, "totals": tot, "count": len(out), "limit": limit}


def ep_sale(db, q, sid):
    s = rows(db, "SELECT s.*, f.name AS firm_name FROM sales s JOIN firms f USING(firm_id) WHERE sale_id=?", (sid,))
    if not s:
        raise ApiError(404, "NOT_FOUND", f"sale {sid}")
    s[0]["lines"] = rows(db, "SELECT * FROM sale_items WHERE sale_id=? ORDER BY line_id LIMIT ?", (sid, limit_clause(q)))
    return s[0]


def ep_customers(db, q):
    fc, fa = firm_clause(q)
    limit = limit_clause(q)
    return {"customers": rows(db, f"""SELECT c.customer_id, c.name, c.has_gstin, c.is_active,
        COUNT(s.sale_id) AS invoices, COALESCE(SUM(s.total),0) AS total_sales, COALESCE(SUM(s.received),0) AS received,
        COALESCE(SUM(s.outstanding),0) AS outstanding, MAX(s.invoice_date) AS last_purchase
        FROM customers c LEFT JOIN sales s ON s.customer_id = c.customer_id AND {fc}
        GROUP BY c.customer_id ORDER BY total_sales DESC, c.name LIMIT ?""", fa + (limit,)), "limit": limit}


def ep_customer(db, q, cid):
    c = rows(db, "SELECT * FROM customers WHERE customer_id=?", (cid,))
    if not c:
        raise ApiError(404, "NOT_FOUND", f"customer {cid}")
    fc, fa = firm_clause(q)
    limit = limit_clause(q)
    c = c[0]
    c["sales"] = rows(db, f"""SELECT s.*, f.name AS firm_name FROM sales s JOIN firms f USING(firm_id)
        WHERE s.customer_id=? AND {fc} ORDER BY s.invoice_date DESC, s.sale_id DESC LIMIT ?""", (cid,) + fa + (limit,))
    c["by_firm"] = rows(db, f"""SELECT f.firm_id, f.name, COUNT(*) AS invoices, SUM(s.total) AS total_sales,
        SUM(s.outstanding) AS outstanding FROM sales s JOIN firms f USING(firm_id)
        WHERE s.customer_id=? AND {fc} GROUP BY f.firm_id""", (cid,) + fa)
    c["items"] = rows(db, f"""SELECT l.item_id, l.item_name AS name, SUM(l.qty) AS qty, SUM(l.amount) AS value
        FROM sale_items l JOIN sales s USING(sale_id) WHERE s.customer_id=? AND {fc} GROUP BY l.item_id
        ORDER BY value DESC LIMIT ?""", (cid,) + fa + (limit,))
    return c


def ep_items(db, q):
    fc, fa = firm_clause(q, "l")
    limit = limit_clause(q)
    return {"items": rows(db, f"""SELECT i.item_id, i.name, i.hsn, i.unit, i.default_price, i.tax_rate,
        COALESCE(SUM(l.qty),0) AS qty_sold, COALESCE(SUM(l.amount),0) AS sales_value,
        CASE WHEN SUM(l.qty) > 0 THEN SUM(l.qty * l.rate) / SUM(l.qty) END AS avg_rate,
        COUNT(DISTINCT l.sale_id) AS invoices
        FROM items i LEFT JOIN sale_items l ON l.item_id = i.item_id AND {fc}
        GROUP BY i.item_id ORDER BY sales_value DESC, i.name LIMIT ?""", fa + (limit,)), "limit": limit}


def ep_item(db, q, iid):
    it = rows(db, "SELECT * FROM items WHERE item_id=?", (iid,))
    if not it:
        raise ApiError(404, "NOT_FOUND", f"item {iid}")
    fc, fa = firm_clause(q, "s")
    limit = limit_clause(q)
    it = it[0]
    it["lines"] = rows(db, f"""SELECT l.*, s.invoice_no, s.invoice_date, s.customer_id, s.customer_name,
        f.name AS firm_name FROM sale_items l JOIN sales s USING(sale_id) JOIN firms f ON f.firm_id = s.firm_id
        WHERE l.item_id=? AND {fc} ORDER BY s.invoice_date DESC, l.line_id DESC LIMIT ?""", (iid,) + fa + (limit,))
    return it


def ep_outstanding(db, q):
    fc, fa = firm_clause(q)
    limit = limit_clause(q)
    t = today()
    out = rows(db, f"""SELECT s.sale_id, s.firm_id, f.name AS firm_name, s.invoice_no, s.invoice_date, s.due_date,
        s.customer_id, s.customer_name, s.total, s.received, s.outstanding
        FROM sales s JOIN firms f USING(firm_id) WHERE {fc} AND s.outstanding > 0.005
        ORDER BY s.invoice_date ASC LIMIT ?""", fa + (limit,))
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
            "total": round(sum(r["outstanding"] for r in out), 2), "today": t.isoformat(), "limit": limit}


def sync_status():
    cur = snap.current_snapshot(STATE["data_dir"])
    attempts = snap.last_attempts(STATE["data_dir"], 10)
    last_ok = next((a for a in attempts if a.get("ok")), None)
    m = None
    if cur:
        db = sqlite3.connect("file:" + cur.replace("\\", "/") + "?mode=ro", uri=True)
        try:
            db.execute("PRAGMA query_only = 1")
            m = public_meta({r[0]: json.loads(r[1]) for r in db.execute("SELECT key, value FROM sync_metadata")})
        finally:
            db.close()
    public_attempts = [public_attempt(a) for a in attempts]
    public_attempts = [a for a in public_attempts if a is not None]
    latest = public_attempts[0] if public_attempts else None
    return {"source_kind": STATE["kind"], "has_snapshot": bool(cur), "snapshot": m,
            "last_attempt": latest, "last_success": public_attempt(last_ok),
            "stale": bool(latest and not latest.get("ok") and cur),
            "history": public_attempts}


def do_sync():
    if not SYNC_LOCK.acquire(blocking=False):
        raise ApiError(409, "SYNC_IN_PROGRESS", "a sync is already running")
    try:
        if STATE["kind"] == "fixture":
            return public_sync_result(syncmod.run_sync(STATE["fixture_source"], STATE["data_dir"], "fixture"))
        return public_sync_result(syncmod.run_sync(None))
    finally:
        SYNC_LOCK.release()


def _scrub(v, depth=0):
    """Defence in depth on top of the window's own sanitizing: drop credential-like keys, cap sizes."""
    if depth > 4:
        return None
    if isinstance(v, dict):
        return {str(k)[:60]: _scrub(x, depth + 1) for k, x in list(v.items())[:40]
                if not any(w in str(k).lower() for w in SECRETISH)}
    if isinstance(v, list):
        return [_scrub(x, depth + 1) for x in v[:40]]
    if isinstance(v, str):
        return v[:400]
    if isinstance(v, (int, float, bool)) or v is None:
        return v
    return str(v)[:400]


def voice_status():
    p = STATE["voice_status"]
    if not p or not os.path.exists(p):
        return {"available": False, "detail": "the voice command window has not published a status"}
    try:
        if os.path.getsize(p) > 200_000:
            raise ValueError("too large")
        with open(p, encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            raise ValueError("not an object")
    except (OSError, ValueError):
        return {"available": False, "detail": "the voice status could not be read"}
    out = {k: _scrub(raw.get(k)) for k in VOICE_KEYS}
    try:
        from datetime import datetime
        age = (datetime.now() - datetime.fromisoformat(str(raw.get("updated_at")))).total_seconds()
    except (TypeError, ValueError):
        age = None
    out.update(available=True, age_seconds=None if age is None else round(age),
               stale=age is None or age > VOICE_STALE_S, stop_file=os.path.exists(STATE["stop_file"]),
               approve_where="command window only")
    return out


def request_stop():
    p = STATE["stop_file"]
    if not os.path.exists(p):
        from datetime import datetime
        tmp = f"{p}.tmp-{os.getpid()}-{secrets.token_hex(4)}"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("requested by: dashboard emergency stop at " + datetime.now().isoformat(timespec="seconds") + "\n")
        os.replace(tmp, p)
    return {"stopped": True, "detail": "STOP file present. The command window voids every pending approval and "
                                      "waits for a person to click RESUME there."}


ROUTES = {"/api/overview": ep_overview, "/api/sales": ep_sales, "/api/customers": ep_customers,
          "/api/items": ep_items, "/api/outstanding": ep_outstanding, "/api/firms": ep_firms}
DETAIL = {"/api/sales/": ep_sale, "/api/customers/": ep_customer, "/api/items/": ep_item}


def static_target(path):
    rel = path.lstrip("/") or "index.html"
    base = os.path.realpath(WEB_DIST)
    full = os.path.realpath(os.path.join(base, rel))
    try:
        inside = os.path.commonpath([base, full]) == base
    except ValueError:
        inside = False
    if inside and os.path.isfile(full):
        return full
    index = os.path.realpath(os.path.join(base, "index.html"))
    return index if os.path.isfile(index) else None


class Handler(BaseHTTPRequestHandler):
    server_version = "VyaparDashboard/1"
    sys_version = ""

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' "
                                                   "'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
                                                   "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self):
        host = (self.headers.get("Host") or "").strip().lower()
        port = self.server.server_address[1]
        return host in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _origin_ok(self):
        origin = (self.headers.get("Origin") or "").strip().rstrip("/").lower()
        if not origin:
            return True
        port = self.server.server_address[1]
        return origin in {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}

    def _site_ok(self):
        site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        return not site or site in {"same-origin", "none"}

    def _token_ok(self):
        got = self.headers.get(TOKEN_HEADER) or ""
        return bool(got) and hmac.compare_digest(got, getattr(self.server, "token", ""))

    def _guard(self, need_token):
        if not self._host_ok():
            self._drain_body()
            self._send(421, {"error": "BAD_HOST", "detail": "request Host is not the local dashboard"})
            return False
        if not self._origin_ok() or not self._site_ok():
            self._drain_body()
            self._send(403, {"error": "BAD_ORIGIN", "detail": "request origin is not allowed"})
            return False
        if need_token and not self._token_ok():
            self._drain_body()
            self._send(401, {"error": "UNAUTHORIZED", "detail": "missing or invalid dashboard token"})
            return False
        return True

    def _api(self, fn):
        try:
            body = fn()
            if isinstance(body, dict):
                body.setdefault("source_kind", STATE["kind"])
            self._send(200, body)
        except ApiError as e:
            self._send(e.status, {"error": e.code, "detail": e.detail, "source_kind": STATE["kind"]})
        except (ValueError, sqlite3.Error):
            self._send(400, {"error": "BAD_REQUEST", "detail": "the request could not be processed",
                             "source_kind": STATE["kind"]})

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        p = u.path.rstrip("/") or "/"
        if p.startswith("/api/"):
            if not self._guard(need_token=True):
                return
        elif not self._guard(need_token=False):
            return
        if p == "/api/sync/status":
            return self._api(sync_status)
        if p == "/api/voice":
            return self._api(voice_status)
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
        path = urlparse(self.path).path.rstrip("/")
        if path not in ("/api/sync", "/api/estop"):
            return self._deny()
        if not self._guard(need_token=True):
            return
        if (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower() != "application/json":
            self._drain_body()
            return self._send(415, {"error": "BAD_CONTENT_TYPE", "detail": "POST /api/sync requires application/json"})
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            return self._send(413, {"error": "BODY_TOO_LARGE", "detail": "request body is too large"})
        if length:
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, UnicodeDecodeError):
                return self._send(400, {"error": "BAD_JSON", "detail": "request body is not valid JSON"})
            if not isinstance(body, dict):
                return self._send(400, {"error": "BAD_JSON", "detail": "request body must be a JSON object"})
        else:
            body = {}
        if path == "/api/estop":
            if body.get("confirm") != "STOP":
                return self._send(400, {"error": "CONFIRM_REQUIRED", "detail": 'send {"confirm": "STOP"}'})
            return self._api(request_stop)
        return self._api(do_sync)

    def _drain_body(self):
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if 0 < length <= MAX_BODY:
            try:
                self.rfile.read(length)
            except OSError:
                pass

    def _deny(self):
        self._drain_body()
        self._send(405, {"error": "METHOD_NOT_ALLOWED", "detail": "read-only API"})

    do_PUT = do_PATCH = do_DELETE = _deny

    def _static(self, path):
        full = static_target(path)
        if not full:
            return self._send(404, b"Dashboard not built. Run: npm run build (in web)", "text/plain")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        with open(full, "rb") as f:
            data = f.read()
        if ctype.startswith("text/html"):
            marker = f'<meta name="{TOKEN_META}" content="{html.escape(self.server.token, quote=True)}">'
            text = data.decode("utf-8")
            if marker not in text:
                text = text.replace("</head>", marker + "</head>", 1) if "</head>" in text else marker + text
            data = text.encode("utf-8")
        self._send(200, data, ctype)


def make_server(port=8765, fixture=False, today_override=None, token=None):
    if fixture:
        STATE.update(data_dir=syncmod.FIXTURE_DATA_DIR, kind="fixture",
                     fixture_source=os.path.join(DASH_DIR, "test", "fixtures", "fixture_company.vyp.sqlite"))
    else:
        STATE.update(data_dir=syncmod.REAL_DATA_DIR, kind="vyapar", fixture_source=None)
    STATE["today"] = today_override
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.token = token or secrets.token_urlsafe(32)
    return srv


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
