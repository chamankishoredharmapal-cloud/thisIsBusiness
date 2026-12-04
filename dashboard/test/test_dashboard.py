"""Validation suite for the read-only Vyapar dashboard.   python -m unittest test.test_dashboard -v  (from dashboard\\)

Real-Vyapar tests only READ the company file (and build the dashboard's own snapshot). Everything else uses the
TEST FIXTURES from test/make_fixtures.py in separate temporary data dirs.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

from connector import normalize, snapshot, source
from connector import sync as syncmod
from test import make_fixtures

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.dirname(HERE)
FIX = make_fixtures.build_all()


def sha256(path):
    """Plain read of the file bytes (Python opens with read+write sharing, so Vyapar's open handle is respected)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def direct_counts(path):
    con = source.open_readonly(path)
    try:
        return {"sales": con.execute("select count(*) from kb_transactions where txn_type=1").fetchone()[0],
                "parties": con.execute("select count(*) from kb_names where name_type=1").fetchone()[0],
                "items": con.execute("select count(*) from kb_items").fetchone()[0],
                "firms": con.execute("select count(*) from kb_firms").fetchone()[0],
                "transactions": con.execute("select count(*) from kb_transactions").fetchone()[0],
                "total": con.execute("select coalesce(sum(txn_cash_amount+txn_balance_amount),0) from kb_transactions "
                                     "where txn_type=1").fetchone()[0]}
    finally:
        con.close()


def snap_db(data_dir):
    p = snapshot.current_snapshot(data_dir)
    db = sqlite3.connect("file:" + p.replace("\\", "/") + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


class Api:
    """Runs api.server in a thread against a chosen data dir."""

    def __init__(self, data_dir, kind="fixture", fixture_source=None, today="2026-11-26"):
        from api import server
        self.server_mod = server
        self.srv = server.make_server(0, fixture=(kind == "fixture"), today_override=today)
        server.STATE.update(data_dir=data_dir, kind=kind, fixture_source=fixture_source)
        self.token = self.srv.token
        self.port = self.srv.server_address[1]
        self.t = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.t.start()

    def raw(self, path, method="GET", headers=None, data=None, token=True):
        h = {"Accept": "application/json"}
        if token:
            h["X-Dashboard-Token"] = self.token
        if method != "GET":
            h.setdefault("Content-Type", "application/json")
            data = b"{}" if data is None else data
        h.update(headers or {})
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method, data=data, headers=h)
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def req(self, path, method="GET", headers=None, data=None, token=True):
        status, _headers, body = self.raw(path, method, headers, data, token)
        return status, json.loads(body or b"{}")

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@unittest.skipUnless(os.environ.get("VV_ALLOW_REAL_DASHBOARD_READ") == "1",
                     "real-company read is opt-in; set VV_ALLOW_REAL_DASHBOARD_READ=1 to run T1")
class T1_RealVyaparReadOnly(unittest.TestCase):
    """1, 2, 7: real company file stays unchanged; snapshot holds the real records; works with Vyapar open."""

    def test_real_sync_reads_real_records_and_changes_nothing(self):
        path = source.locate_company_file()
        st0, h0, c0 = os.stat(path), sha256(path), direct_counts(path)
        side0 = [s for s in ("-journal", "-wal", "-shm") if os.path.exists(path + s)]
        r = syncmod.run_sync(None)
        st1, h1, c1 = os.stat(path), sha256(path), direct_counts(path)
        self.assertTrue(r["ok"], r)
        self.assertEqual((st0.st_size, st0.st_mtime_ns, h0), (st1.st_size, st1.st_mtime_ns, h1), "company file changed")
        self.assertEqual(c0, c1)
        self.assertEqual(side0, [s for s in ("-journal", "-wal", "-shm") if os.path.exists(path + s)], "sidecar files appeared")
        db = snap_db(syncmod.REAL_DATA_DIR)
        self.assertEqual(db.execute("select count(*) from sales").fetchone()[0], c0["sales"])
        self.assertEqual(db.execute("select count(*) from customers").fetchone()[0], c0["parties"])
        self.assertEqual(db.execute("select count(*) from items").fetchone()[0], c0["items"])
        self.assertEqual(db.execute("select count(*) from firms").fetchone()[0], c0["firms"])
        self.assertAlmostEqual(db.execute("select sum(total) from sales").fetchone()[0] or 0, c0["total"], places=2)
        m = json.loads(db.execute("select value from sync_metadata where key='source_kind'").fetchone()[0])
        self.assertEqual(m, "vyapar")
        db.close()
        print(f"\n   real: {c0}  hash {h0[:12]} unchanged; sync {r['duration_ms']} ms; Vyapar running: "
              f"{bool(os.popen('tasklist /FI \"IMAGENAME eq VyaparApp.exe\"').read().count('VyaparApp'))}")

    def test_source_connection_refuses_writes(self):
        con = source.open_readonly(source.locate_company_file())
        try:
            for sql in ("insert into kb_items(item_name) values ('x')", "update kb_transactions set txn_balance_amount=0",
                        "delete from kb_transactions", "create table x(a)"):
                with self.assertRaises(sqlite3.Error, msg=sql):
                    con.execute(sql)
        finally:
            con.close()


class T2_FirmSeparation(unittest.TestCase):
    """3, 9: two firms, same invoice numbers, a shared customer - never mixed."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="fixture_multi_")
        cls.r = syncmod.run_sync(FIX["fixture_company"], cls.dir, "fixture")
        cls.api = Api(cls.dir, fixture_source=FIX["fixture_company"])

    @classmethod
    def tearDownClass(cls):
        cls.api.close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_per_firm_totals_exact(self):
        self.assertTrue(self.r["ok"], self.r)
        db = snap_db(self.dir)
        for fid, e in make_fixtures.EXPECTED_MULTI.items():
            row = db.execute("select count(*), sum(total), sum(received), sum(outstanding) from sales where firm_id=?", (fid,)).fetchone()
            self.assertEqual(row[0], e["sales"])
            for got, want in zip(row[1:], (e["total"], e["received"], e["outstanding"])):
                self.assertAlmostEqual(got, want, places=2)
        self.assertEqual(db.execute("select count(*) from sales where invoice_no='1'").fetchone()[0], 2)
        self.assertEqual(db.execute("select count(*) from sale_items l join sales s using(sale_id) where l.firm_id != s.firm_id").fetchone()[0], 0)
        self.assertEqual(json.loads(db.execute("select value from sync_metadata where key='other_transactions_by_type'").fetchone()[0]), {"3": 1})

    def test_api_firm_filter_never_mixes(self):
        for fid, e in make_fixtures.EXPECTED_MULTI.items():
            s, body = self.api.req(f"/api/sales?firm={fid}")
            self.assertEqual(s, 200)
            self.assertEqual({x["firm_id"] for x in body["sales"]}, {fid})
            self.assertAlmostEqual(body["totals"]["total"], e["total"], places=2)
            s, ov = self.api.req(f"/api/overview?firm={fid}")
            self.assertAlmostEqual(ov["kpis"]["outstanding"], e["outstanding"], places=2)
            s, out = self.api.req(f"/api/outstanding?firm={fid}")
            self.assertEqual({x["firm_id"] for x in out["invoices"]}, {fid})
        s, firms = self.api.req("/api/firms")
        self.assertEqual([(f["name"], f["invoice_count"]) for f in firms["firms"]], [("FIXTURE Alpha", 2), ("FIXTURE Beta", 2)])
        s, cust = self.api.req("/api/customers/2")       # shared customer: per-firm breakdown kept apart
        self.assertEqual(sorted((b["name"], round(b["total_sales"], 2)) for b in cust["by_firm"]),
                         [("FIXTURE Alpha", 1050.0), ("FIXTURE Beta", 2100.0)])
        s, bad = self.api.req("/api/sales?firm=abc")
        self.assertEqual(s, 400)

    def test_ageing_and_fixture_flag(self):
        s, out = self.api.req("/api/outstanding")
        ages = {(x["firm_id"], x["invoice_no"]): (x["age_days"], x["bucket"], x["overdue_days"]) for x in out["invoices"]}
        self.assertEqual(ages[(1, "2")], (45, "31-60", 30))
        self.assertEqual(ages[(2, "2")], (100, "90+", 70))
        self.assertEqual(ages[(2, "1")], (3, "0-30", 3))
        self.assertNotIn((1, "1"), ages)                  # fully paid
        self.assertEqual(out["source_kind"], "fixture")
        s, st = self.api.req("/api/sync/status")
        self.assertEqual(st["snapshot"]["source_kind"], "fixture")
        self.assertEqual(st["source_kind"], "fixture")

    def test_customers_exclude_expense_categories(self):
        s, c = self.api.req("/api/customers")
        self.assertNotIn("FIXTURE Expense Tea", [x["name"] for x in c["customers"]])
        self.assertEqual(len(c["customers"]), 4)


class T3_ReadOnlyApi(unittest.TestCase):
    """4, 5: no endpoint can change anything; source code has no write path to Vyapar."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="fixture_ro_")
        syncmod.run_sync(FIX["fixture_company"], cls.dir, "fixture")
        cls.api = Api(cls.dir, fixture_source=FIX["fixture_company"])

    @classmethod
    def tearDownClass(cls):
        cls.api.close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_mutation_methods_rejected(self):
        for path in ("/api/sales", "/api/sales/1", "/api/customers/2", "/api/items/1", "/api/outstanding", "/api/firms",
                     "/api/payments", "/api/sales/1/received"):
            for m in ("PUT", "PATCH", "DELETE"):
                self.assertEqual(self.api.req(path, m)[0], 405, (m, path))
            if path != "/api/sync":
                self.assertEqual(self.api.req(path, "POST")[0], 405, ("POST", path))

    def test_received_outstanding_identical_after_requests(self):
        before = self.api.req("/api/sales")[1]["sales"]
        for m in ("PUT", "PATCH", "DELETE", "POST"):
            self.api.req("/api/sales/1", m)
        after = self.api.req("/api/sales")[1]["sales"]
        self.assertEqual([(x["received"], x["outstanding"]) for x in before], [(x["received"], x["outstanding"]) for x in after])

    def test_no_write_sql_against_vyapar_in_code(self):
        """Only snapshot.py may write SQL, and only to the dashboard's own file. Vyapar is opened via open_readonly only."""
        offenders = []
        for root in ("connector", "api"):
            for f in os.listdir(os.path.join(DASH, root)):
                if not f.endswith(".py"):
                    continue
                with open(os.path.join(DASH, root, f), encoding="utf-8") as fh:
                    txt = fh.read()
                if f != "snapshot.py" and re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|REPLACE)\s+(INTO|FROM|TABLE|\w+\s+SET)", txt, re.I):
                    offenders.append(f)
                if f not in ("source.py",) and "mode=ro" not in txt and "sqlite3.connect(" in txt and f != "snapshot.py":
                    offenders.append(f + " (connect without mode=ro)")
                if re.search(r"immutable=1|nolock=1", txt):
                    offenders.append(f + " (lock bypass flag)")
        self.assertEqual(offenders, [])


class T4_FailureHandling(unittest.TestCase):
    """6, 7, 8: failures are reported, nothing is replaced, lock is respected, empty data works."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="fixture_fail_")
        self.ok = syncmod.run_sync(FIX["fixture_company"], self.dir, "fixture")
        self.cur = snapshot.current_snapshot(self.dir)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _fails(self, src, code):
        r = syncmod.run_sync(src, self.dir, "fixture")
        self.assertFalse(r["ok"])
        self.assertEqual(r["error_code"], code, r)
        self.assertEqual(snapshot.current_snapshot(self.dir), self.cur, "a failed sync replaced the snapshot")
        self.assertEqual(snapshot.last_attempts(self.dir, 1)[0]["error_code"], code)
        return r

    def test_missing_file(self):
        self._fails(os.path.join(HERE, "fixtures", "nope.vyp.sqlite"), "SOURCE_NOT_FOUND")

    def test_not_sqlite(self):
        p = os.path.join(self.dir, "garbage_fixture.vyp")
        with open(p, "wb") as fh:
            fh.write(b"this is not a database" * 100)
        self._fails(p, "SOURCE_NOT_SQLITE")

    def test_schema_drift(self):
        self._fails(FIX["fixture_schema_drift"], "SCHEMA_MISMATCH")

    def test_unknown_firm(self):
        self._fails(FIX["fixture_unknown_firm"], "UNKNOWN_FIRM")

    def test_locked_source_is_respected(self):
        """Another process/connection holds an EXCLUSIVE write lock (as Vyapar would mid-save): we wait, then report."""
        copy = os.path.join(self.dir, "locked_fixture.vyp.sqlite")
        shutil.copy(FIX["fixture_company"], copy)
        holder = sqlite3.connect(copy, isolation_level=None)
        holder.execute("BEGIN EXCLUSIVE")
        try:
            t0 = time.perf_counter()
            orig = source.snapshot_copy
            source.snapshot_copy = lambda p, busy_timeout_s=3.0: orig(p, 1.0)
            try:
                r = self._fails(copy, "SOURCE_LOCKED")
            finally:
                source.snapshot_copy = orig
            self.assertLess(time.perf_counter() - t0, 10)
        finally:
            holder.execute("ROLLBACK")
            holder.close()
        r2 = syncmod.run_sync(copy, self.dir, "fixture")      # lock released -> works
        self.assertTrue(r2["ok"], r2)

    def test_status_reports_stale_after_failure(self):
        syncmod.run_sync(FIX["fixture_schema_drift"], self.dir, "fixture")
        api = Api(self.dir, fixture_source=FIX["fixture_company"])
        try:
            s, st = api.req("/api/sync/status")
            self.assertTrue(st["stale"])
            self.assertEqual(st["last_attempt"]["error_code"], "SCHEMA_MISMATCH")
            self.assertTrue(st["last_success"]["ok"])
        finally:
            api.close()

    def test_fixture_can_never_land_in_designated_real_data_dir(self):
        real = tempfile.mkdtemp(prefix="designated_real_")
        old = syncmod.REAL_DATA_DIR
        syncmod.REAL_DATA_DIR = real
        try:
            r = syncmod.run_sync(FIX["fixture_company"], real, "fixture")
            self.assertFalse(r["ok"])
            self.assertEqual(r["error_code"], "REFUSED")
            self.assertIsNone(snapshot.current_snapshot(real))
            self.assertFalse(os.path.exists(os.path.join(real, "current.json")))
        finally:
            syncmod.REAL_DATA_DIR = old
            shutil.rmtree(real, ignore_errors=True)

    def test_empty_company(self):
        d = tempfile.mkdtemp(prefix="fixture_empty_")
        try:
            r = syncmod.run_sync(FIX["fixture_empty"], d, "fixture")
            self.assertTrue(r["ok"], r)
            api = Api(d, fixture_source=FIX["fixture_empty"])
            try:
                s, ov = api.req("/api/overview")
                self.assertEqual(s, 200)
                self.assertEqual((ov["kpis"]["invoice_count"], ov["kpis"]["total_sales"], ov["kpis"]["outstanding"]), (0, 0, 0))
                self.assertEqual(api.req("/api/outstanding")[1]["invoices"], [])
                self.assertEqual(len(api.req("/api/firms")[1]["firms"]), 2)
            finally:
                api.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_no_snapshot_yet(self):
        d = tempfile.mkdtemp(prefix="fixture_none_")
        api = Api(d)
        try:
            s, body = api.req("/api/overview")
            self.assertEqual((s, body["error"]), (503, "NO_SNAPSHOT"))
            self.assertFalse(api.req("/api/sync/status")[1]["has_snapshot"])
        finally:
            api.close()
            shutil.rmtree(d, ignore_errors=True)


class T0_TestIsolation(unittest.TestCase):
    def test_real_company_test_is_opt_in(self):
        if os.environ.get("VV_ALLOW_REAL_DASHBOARD_READ") == "1":
            self.skipTest("real read opted in for this run")
        self.assertTrue(getattr(T1_RealVyaparReadOnly, "__unittest_skip__", False))


class T5_ApiSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="fixture_api_sec_")
        syncmod.run_sync(FIX["fixture_company"], cls.dir, "fixture")
        cls.api = Api(cls.dir, fixture_source=FIX["fixture_company"])

    @classmethod
    def tearDownClass(cls):
        cls.api.close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_api_token_is_required(self):
        self.assertEqual(self.api.req("/api/firms", token=False)[0], 401)
        self.assertEqual(self.api.req("/api/firms", headers={"X-Dashboard-Token": "wrong"})[0], 401)
        self.assertEqual(self.api.req("/api/firms")[0], 200)

    def test_host_allowlist(self):
        self.assertEqual(self.api.req("/api/firms", headers={"Host": "evil.example"})[0], 421)
        self.assertEqual(self.api.req("/api/firms", headers={"Host": f"127.0.0.1:{self.api.port}"})[0], 200)

    def test_origin_and_fetch_metadata(self):
        self.assertEqual(self.api.req("/api/firms", headers={"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.api.req("/api/firms", headers={"Origin": f"http://127.0.0.1:{self.api.port}"})[0], 200)
        self.assertEqual(self.api.req("/api/firms", headers={"Sec-Fetch-Site": "cross-site"})[0], 403)

    def test_sync_post_requires_token_json_and_same_origin(self):
        self.assertEqual(self.api.req("/api/sync", "POST", token=False)[0], 401)
        self.assertEqual(self.api.req("/api/sync", "POST", headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.api.req("/api/sync", "POST", headers={"Origin": "http://evil.example"})[0], 403)
        s, body = self.api.req("/api/sync", "POST", headers={"Origin": f"http://127.0.0.1:{self.api.port}"})
        self.assertEqual(s, 200)
        self.assertTrue(body["ok"])
        self.assertNotIn("source", body)

    def test_status_does_not_expose_source_path_or_fingerprint(self):
        s, body = self.api.req("/api/sync/status")
        self.assertEqual(s, 200)
        text = json.dumps(body)
        self.assertNotIn("source_path", text)
        self.assertNotIn("source_fingerprint", text)
        self.assertNotIn("sync_log.jsonl", text)
        if body["last_attempt"]:
            self.assertNotIn("source", body["last_attempt"])

    def test_query_bounds(self):
        self.assertEqual(self.api.req("/api/overview?days=0")[0], 400)
        self.assertEqual(self.api.req("/api/overview?days=99999")[0], 400)
        self.assertEqual(self.api.req("/api/sales?limit=0")[0], 400)
        self.assertEqual(self.api.req("/api/sales?q=" + "x" * 201)[0], 400)

    def test_security_headers(self):
        status, headers, _ = self.api.raw("/api/firms")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("X-Frame-Options"), "DENY")
        self.assertIn("default-src 'self'", headers.get("Content-Security-Policy", ""))
        self.assertEqual(headers.get("Referrer-Policy"), "no-referrer")

    def test_html_has_bootstrap_token_and_static_escape_is_contained(self):
        status, _headers, body = self.api.raw("/", token=False)
        if status != 200:
            self.skipTest("web/dist not built")
        text = body.decode("utf-8")
        self.assertIn('name="dashboard-token"', text)
        self.assertIn(self.api.token, text)
        target = self.api.server_mod.static_target("/../server.py")
        if target:
            self.assertEqual(os.path.commonpath([os.path.realpath(self.api.server_mod.WEB_DIST),
                                                  os.path.realpath(target)]),
                             os.path.realpath(self.api.server_mod.WEB_DIST))

    def test_snapshot_pointer_rejects_traversal(self):
        d = tempfile.mkdtemp(prefix="fixture_pointer_")
        try:
            with open(os.path.join(d, "outside.db"), "wb") as f:
                f.write(b"not a snapshot")
            with open(os.path.join(d, "current.json"), "w", encoding="utf-8") as f:
                json.dump({"snapshot": "../outside.db"}, f)
            self.assertIsNone(snapshot.current_snapshot(d))
            os.makedirs(os.path.join(d, "snapshots"), exist_ok=True)
            with open(os.path.join(d, "snapshots", "snap_ok.db"), "wb") as f:
                f.write(b"not a snapshot")
            with open(os.path.join(d, "current.json"), "w", encoding="utf-8") as f:
                json.dump({"snapshot": "snap_ok.db"}, f)
            self.assertEqual(snapshot.current_snapshot(d), os.path.realpath(os.path.join(d, "snapshots", "snap_ok.db")))
        finally:
            shutil.rmtree(d, ignore_errors=True)


class T6_VoicePanel(unittest.TestCase):
    """C05: the voice panel is display-only; the emergency stop can only stop. Temp paths only."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="fixture_voice_")
        syncmod.run_sync(FIX["fixture_company"], cls.dir, "fixture")
        cls.api = Api(cls.dir, fixture_source=FIX["fixture_company"])
        cls.status = os.path.join(cls.dir, "voice-status.json")
        cls.stop = os.path.join(cls.dir, "STOP")
        cls.api.server_mod.STATE.update(voice_status=cls.status, stop_file=cls.stop)

    @classmethod
    def tearDownClass(cls):
        cls.api.close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_no_status_yet(self):
        if os.path.exists(self.status):
            os.remove(self.status)
        s, body = self.api.req("/api/voice")
        self.assertEqual(s, 200)
        self.assertFalse(body["available"])

    def test_status_is_scrubbed_and_marked(self):
        from datetime import datetime
        with open(self.status, "w", encoding="utf-8") as f:
            json.dump({"updated_at": datetime.now().isoformat(timespec="seconds"), "state": "WAITING_FOR_HUMAN",
                       "heard": "mark bill 2 paid in cash", "operation": {"name": "MARK_PAID", "status": "APPROVAL_REQUIRED",
                       "password": "leak", "approval_sig": "leak", "nonce": "leak"},
                       "pending": {"stage": "APPROVAL_REQUIRED", "token": "leak"}, "extra_field": "dropped"}, f)
        s, body = self.api.req("/api/voice")
        self.assertEqual(s, 200)
        self.assertTrue(body["available"])
        self.assertFalse(body["stale"])
        self.assertEqual(body["approve_where"], "command window only")
        self.assertNotIn("leak", json.dumps(body))
        self.assertNotIn("extra_field", body)
        self.assertEqual(body["operation"]["name"], "MARK_PAID")

    def test_voice_needs_token_and_same_origin(self):
        self.assertEqual(self.api.req("/api/voice", token=False)[0], 401)
        self.assertEqual(self.api.req("/api/voice", headers={"Origin": "http://evil.example"})[0], 403)

    def test_estop_only_stops_and_is_guarded(self):
        if os.path.exists(self.stop):
            os.remove(self.stop)
        self.assertEqual(self.api.req("/api/estop", "POST", token=False, data=b'{"confirm": "STOP"}')[0], 401)
        self.assertEqual(self.api.req("/api/estop", "POST", headers={"Origin": "http://evil.example"},
                                      data=b'{"confirm": "STOP"}')[0], 403)
        self.assertEqual(self.api.req("/api/estop", "POST", headers={"Content-Type": "text/plain"},
                                      data=b'{"confirm": "STOP"}')[0], 415)
        self.assertEqual(self.api.req("/api/estop", "POST", data=b"{}")[0], 400)
        self.assertFalse(os.path.exists(self.stop))
        s, body = self.api.req("/api/estop", "POST", data=b'{"confirm": "STOP"}')
        self.assertEqual(s, 200)
        self.assertTrue(body["stopped"] and os.path.exists(self.stop))
        self.assertEqual(self.api.req("/api/estop", "DELETE")[0], 405)
        self.assertTrue(os.path.exists(self.stop), "nothing over HTTP can clear the stop")
        for path in ("/api/approve", "/api/resume", "/api/password", "/api/execute"):
            self.assertEqual(self.api.req(path, "POST", data=b'{"confirm": "STOP"}')[0], 405)


if __name__ == "__main__":
    unittest.main(verbosity=2)
