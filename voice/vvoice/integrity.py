"""Transaction integrity for persistent writes (Phase 2.5, 2026-12-01).

* Persistent operation journal  voice\\runs\\operations-journal.jsonl  (append-only, fsync'd):
    PREPARED -> EXECUTING -> SUCCEEDED | FAILED | UNKNOWN_OUTCOME  (-> RECONCILED, only by a person)
  An EXECUTING record without an end (crash, restart, power loss) is UNKNOWN_OUTCOME on the next start.
* While ANY operation is UNKNOWN_OUTCOME and not reconciled, every persistent write is BLOCKED. An uncertain write is
  never retried automatically.
* A cross-process write lock (voice\\runs\\write.lock, exclusive OS lock) - one persistent write at a time, even with
  two command windows or a stray script.
* Company identity: the configured company file + its firm names, re-read read-only right before a write. A write
  approved for one company / firm cannot run against another.
* Isolated test company guard: Phase 2/3 mutation operations (payments, delete, cancel) may only run against a
  company registered in config "mutation_test_company" whose identity matches exactly. The real company is never
  a test target.
* C01 (2026-12-01): the journal is anchored (protected_state.Anchor: record count + rolling hash, MAC'd with a
  DPAPI-protected per-user key, stored outside the project folder). A deleted, truncated, edited or replaced
  journal - or a journal whose anchor is missing - is reported as an unresolved INTEGRITY problem, so writes stay
  BLOCKED. Nothing re-initializes it automatically: only a person (the window's reconcile button, or
  `python -m vvoice.integrity adopt`) can accept the journal as it is now, and that is audited.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import secrets
import sqlite3
import threading

from . import config
from . import protected_state as PS

JOURNAL = os.path.join(config.RUNS_DIR, "operations-journal.jsonl")
LOCK_FILE = os.path.join(config.RUNS_DIR, "write.lock")
_tlock = threading.Lock()
INTEGRITY_OP = "?journal-integrity"


def new_op_id() -> str:
    return datetime.datetime.now().strftime("%Y%m%d%H%M%S") + "-" + secrets.token_hex(4)


# ---------------------------------------------------------------- journal
class Journal:
    def __init__(self, path: str | None = None):
        self.path = os.path.abspath(path or JOURNAL)
        self.anchor = PS.Anchor(self.path, "operation journal")

    def _append(self, rec: dict):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        rec = dict(rec, time=datetime.datetime.now().isoformat(timespec="milliseconds"))
        line = json.dumps(rec, default=str, ensure_ascii=False)
        written = []

        def write():
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
                f.flush()
                os.fsync(f.fileno())
            written.append(True)
        with _tlock:
            try:
                self.anchor.append(line, write)
            except Exception:
                if not written:              # the record is never lost; the anchor mismatch then blocks writes
                    write()

    def integrity(self) -> tuple[bool, str]:
        """(True, '') when the journal is complete and unchanged according to its protected anchor."""
        return self.anchor.check()

    def adopt(self, note: str) -> tuple[int, str]:
        """A PERSON accepts the journal exactly as it is now (after checking Vyapar). Never called automatically.
        The problem that was accepted is recorded in the journal itself."""
        ok, why = self.anchor.check()
        if not ok:
            self.anchor.adopt()
            self._append({"op_id": INTEGRITY_OP, "state": "ADOPTED", "detail": f"{why}; {note}"[:400]})
        return scan_or_adopt(self.anchor)

    def records(self) -> list:
        if not os.path.exists(self.path):
            return []
        out = []
        with open(self.path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        out.append({"op_id": "?", "state": "CORRUPT_LINE"})
        return out

    def begin(self, op_id, operation, command, target, fingerprint):
        self._append({"op_id": op_id, "state": "EXECUTING", "operation": operation, "command": command,
                      "target": target, "fingerprint": fingerprint})

    def end(self, op_id, state, detail=""):
        assert state in ("SUCCEEDED", "FAILED", "UNKNOWN_OUTCOME")
        self._append({"op_id": op_id, "state": state, "detail": str(detail)[:400]})

    def reconcile(self, op_id, note):
        self._append({"op_id": op_id, "state": "RECONCILED", "detail": str(note)[:400]})

    def unresolved(self) -> list:
        """Operations whose outcome is not known: EXECUTING without an end, or UNKNOWN_OUTCOME not reconciled.
        A journal whose integrity can't be established is itself unresolved (fail closed)."""
        ok, why = self.integrity()
        if not ok:
            return [{"op_id": INTEGRITY_OP, "operation": "operation journal integrity", "state": "UNKNOWN_OUTCOME",
                     "detail": why}]
        last, info = {}, {}
        for r in self.records():
            if r.get("state") == "CORRUPT_LINE":
                last["?corrupt"] = "UNKNOWN_OUTCOME"
                info["?corrupt"] = {"operation": "?", "detail": "journal line unreadable"}
                continue
            if r.get("op_id") == INTEGRITY_OP:
                continue
            last[r["op_id"]] = r["state"]
            if r["state"] == "EXECUTING":
                info[r["op_id"]] = r
        return [dict(info.get(k, {"op_id": k}), op_id=k, state=s) for k, s in last.items()
                if s in ("EXECUTING", "UNKNOWN_OUTCOME")]

    def seen_op_id(self, op_id: str) -> bool:
        """Persistent operation identity: an op id that ever began can never begin again (no replay, no retry)."""
        return any(r.get("op_id") == op_id and r.get("state") == "EXECUTING" for r in self.records())

    def succeeded_with(self, fingerprint: str) -> bool:
        ok = {r["op_id"] for r in self.records() if r.get("state") == "SUCCEEDED"}
        return any(r.get("fingerprint") == fingerprint and r["op_id"] in ok for r in self.records()
                   if r.get("state") == "EXECUTING")


# ---------------------------------------------------------------- cross-process write lock
class WriteLock:
    """Exclusive, non-blocking OS lock on a file. acquire() -> False if another write holds it."""

    def __init__(self, path: str | None = None):
        self.path = path or LOCK_FILE
        self.fh = None

    def acquire(self) -> bool:
        import msvcrt
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        fh = open(self.path, "a+")
        try:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            fh.close()
            return False
        self.fh = fh
        return True

    def release(self):
        import msvcrt
        if self.fh:
            try:
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
            finally:
                self.fh.close()
                self.fh = None


# ---------------------------------------------------------------- company identity (read-only)
def company_identity(company_file: str | None) -> dict:
    """{'path', 'firms', 'id'}; id = sha256 of the normalised path + sorted firm names. Never writes."""
    if not company_file or not os.path.exists(company_file):
        return {"path": company_file, "firms": [], "id": None}
    con = sqlite3.connect("file:" + company_file.replace("\\", "/") + "?mode=ro", uri=True, timeout=2)
    try:
        con.execute("PRAGMA query_only = 1")
        firms = sorted(r[0] for r in con.execute("select firm_name from kb_firms") if r[0])
    finally:
        con.close()
    norm = os.path.normcase(os.path.abspath(company_file))
    cid = hashlib.sha256(json.dumps([norm, firms]).encode()).hexdigest()[:16]
    return {"path": norm, "firms": firms, "id": cid}


def running_company(vyapar_dir: str | None = None) -> str | None:
    """The company file Vyapar itself says is open (BusinessNames\\currentDB.txt), if Vyapar wrote one."""
    d = vyapar_dir or os.path.join(os.environ.get("APPDATA", ""), "Vyaparapp", "BusinessNames")
    p = os.path.join(d, "currentDB.txt")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.read().strip() or None


def main(argv=None):
    """python -m vvoice.integrity status | register <path-to-test.vyp> | journal | adopt
       | register-declared <path-to-company.vyp> --mutation-firm <firm>   (owner-declared development company)"""
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "status"
    cfg = config.load()
    if cmd == "journal":
        for u in Journal().unresolved():
            print("UNRESOLVED", u.get("op_id"), u.get("operation"), u.get("state"), u.get("detail") or "")
        return 0
    if cmd == "adopt":
        return _adopt_cli()
    if cmd == "register-declared" and len(argv) > 1:
        firm = argv[argv.index("--mutation-firm") + 1] if "--mutation-firm" in argv else None
        path = cfg.get("company_file") if argv[1] == "configured" else argv[1]
        return _register_declared_cli(path, firm)
    if cmd == "status":
        ok, why = mutation_company_ok(cfg, cfg.get("company_file"))
        print("configured company:", company_identity(cfg.get("company_file")))
        print("registered test company:", cfg.get("mutation_test_company") or "none")
        print("mutation tests allowed:", "YES" if ok else f"NO - {why}")
        return 0
    if cmd == "register" and len(argv) > 1:
        path = argv[1]
        ident = company_identity(path)
        if ident["id"] is None:
            print("Not found:", path)
            return 2
        if os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(cfg.get("company_file") or "")) \
                and not all(("TEST" in f.upper()) for f in ident["firms"]):
            print("Refused: that is the configured business company, not an isolated test company.")
            return 2
        if not ident["firms"] or not all("TEST" in f.upper() for f in ident["firms"]):
            print("Refused: every firm of the test company must have 'TEST' in its name. Firms:", ident["firms"])
            return 2
        local = {}
        if os.path.exists(config.LOCAL_CONFIG):
            with open(config.LOCAL_CONFIG, encoding="utf-8-sig") as f:
                local = json.load(f)
        local["mutation_test_company"] = {"path": path, "id": ident["id"], "firms": ident["firms"]}
        config.save(local)
        print("Registered isolated test company:", path, ident)
        return 0
    print(main.__doc__)
    return 2


def scan_or_adopt(anchor) -> tuple[int, str]:
    ok, _ = anchor.check()
    return PS.scan(anchor.log_path) if ok else anchor.adopt()


def _adopt_cli() -> int:
    """First run after the C01 upgrade, or after a reported integrity problem was checked by a person: accept the
    journal and audit log exactly as they are now. Refuses without a typed YES on the console."""
    from . import audit as A
    j = Journal()
    jok, jwhy = j.integrity()
    aok, awhy = PS.Anchor(A.AUDIT_FILE, "audit log").check()
    print("operation journal:", "OK" if jok else jwhy)
    print("audit log:        ", "OK" if aok else awhy)
    if jok and aok:
        print("Nothing to adopt.")
        return 0
    print("Adopting accepts these files as they are now. Check Vyapar first: anything a missing or UNKNOWN record")
    print("might have changed must be checked by hand. Type YES to adopt:")
    try:
        if input().strip() != "YES":
            print("Not adopted.")
            return 2
    except EOFError:
        print("Not adopted (no console input).")
        return 2
    note = "adopted by a person with python -m vvoice.integrity adopt"
    if not aok:
        PS.Anchor(A.AUDIT_FILE, "audit log").adopt()
    if not jok:
        j.adopt(note)
    A.AuditLog().record("integrity_adopted", journal=jwhy or "ok", audit=awhy or "ok", note=note)
    print("Adopted. Unresolved operations still need to be reconciled in the window.")
    return 0


DECLARED_FIELDS = ("path", "id", "firms", "owner_declared", "mutation_firms", "protected_sale_ids", "registered_at")


def _declared_body(reg: dict) -> dict:
    return {k: reg.get(k) for k in DECLARED_FIELDS}


def declared_registration(company_file: str, mutation_firm: str, typed_name: str, protected_sale_ids: list) -> dict:
    """An OWNER-DECLARED development company (firms need not contain 'TEST'). Created only from the console after
    the owner types the company's exact name. Bound to the exact identity (path + firm names), MAC'd with the
    protected key (a hand-edited config.json cannot create or widen it), limited to ONE mutation firm, and every
    sale that exists at registration is PROTECTED: payments, deletion and cancellation refuse it forever."""
    ident = company_identity(company_file)
    if ident["id"] is None:
        raise ValueError("company file not found")
    expect = os.path.splitext(os.path.basename(company_file))[0]
    if typed_name.strip() != expect:
        raise ValueError("the typed name does not match the company file")
    if mutation_firm not in ident["firms"]:
        raise ValueError(f"firm {mutation_firm!r} is not a firm of this company: {ident['firms']}")
    reg = {"path": company_file, "id": ident["id"], "firms": ident["firms"], "owner_declared": True,
           "mutation_firms": [mutation_firm], "protected_sale_ids": sorted(int(x) for x in protected_sale_ids),
           "registered_at": datetime.datetime.now().isoformat(timespec="seconds")}
    reg["mac"] = PS.mac("test-company-registration", _declared_body(reg))
    return reg


def protected_target(cfg: dict, target: dict | None) -> str | None:
    """For a money/record mutation of a saved bill: refuse protected (pre-existing) bills and other firms."""
    reg = (cfg or {}).get("mutation_test_company") or {}
    t = target or {}
    if not reg.get("owner_declared"):
        return None
    if t.get("sale_id") in set(reg.get("protected_sale_ids") or []):
        return (f"bill {t.get('invoice_no')} existed before testing began and is protected - only new disposable "
                f"test bills may be changed")
    firms = reg.get("mutation_firms") or []
    if firms and t.get("firm") not in firms:
        return f"only bills of {', '.join(firms)} may be changed in this development company"
    return None


def _register_declared_cli(path: str, firm: str | None) -> int:
    import sys
    if not firm:
        print("usage: python -m vvoice.integrity register-declared <company.vyp> --mutation-firm <firm>")
        return 2
    ident = company_identity(path)
    if ident["id"] is None:
        print("Not found:", path)
        return 2
    sys.path.insert(0, os.path.join(config.PROJECT_DIR, "dashboard"))
    from connector import normalize as _n, source as _s
    mem, _meta = _s.snapshot_copy(path)
    try:
        sales = _n.extract(mem)["sales"]
    finally:
        mem.close()
    print("Company file :", os.path.basename(path))
    print("Firms        :", ", ".join(ident["firms"]))
    print("Existing sale bills that will be PROTECTED (never paid, deleted or cancelled by voice):", len(sales))
    print("Only firm whose NEW bills may be paid / deleted in tests:", firm)
    print("Register this as an owner-declared DEVELOPMENT company that holds no real business records?")
    print("Type the company's exact name to confirm (" + os.path.splitext(os.path.basename(path))[0] + "):")
    try:
        typed = input()
    except EOFError:
        print("Not registered (no console input).")
        return 2
    try:
        reg = declared_registration(path, firm, typed, [x["sale_id"] for x in sales])
    except ValueError as e:
        print("Not registered:", e)
        return 2
    local = {}
    if os.path.exists(config.LOCAL_CONFIG):
        with open(config.LOCAL_CONFIG, encoding="utf-8-sig") as f:
            local = json.load(f)
    local["mutation_test_company"] = reg
    config.save(local)
    from .audit import AuditLog
    AuditLog().record("test_company_registered", kind="owner_declared", firms=ident["firms"], mutation_firms=[firm],
                      protected_bills=len(sales))
    print("Registered. Protected bills:", len(sales), "| mutation firm:", firm)
    return 0


def mutation_company_ok(cfg: dict, company_file: str | None, vyapar_dir: str | None = None) -> tuple[bool, str]:
    """Mutation tests / gated financial writes ONLY in the registered, isolated test company."""
    reg = (cfg or {}).get("mutation_test_company") or {}
    if not reg.get("path") or not reg.get("id"):
        return False, "no isolated test company is registered (config mutation_test_company)"
    ident = company_identity(company_file)
    if ident["id"] is None or ident["path"] != os.path.normcase(os.path.abspath(reg["path"])):
        return False, "the configured company is not the registered test company"
    if ident["id"] != reg["id"]:
        return False, "the test company's identity changed (firms or file) - register it again"
    if reg.get("owner_declared"):
        if not PS.mac_ok("test-company-registration", _declared_body(reg), reg.get("mac")):
            return False, "the development-company registration was changed or comes from elsewhere - register again"
        if sorted(reg.get("firms") or []) != ident["firms"]:
            return False, "the development company's firms changed - register it again"
    elif not ident["firms"] or not all(("TEST" in f.upper() or "FIXTURE" in f.upper()) for f in ident["firms"]):
        return False, "every firm of a test company must be named with 'TEST' (or 'FIXTURE' for offline fixtures)"
    run = running_company(vyapar_dir)
    if run is not None and os.path.normcase(os.path.abspath(run)) != ident["path"]:
        return False, "Vyapar has a different company open"
    return True, ""


if __name__ == "__main__":
    raise SystemExit(main())
