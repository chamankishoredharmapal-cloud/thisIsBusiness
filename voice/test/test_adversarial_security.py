"""Independent adversarial security tests (offline only: temporary fixture company files, no Vyapar input).

  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_adversarial_security.py

These tests do not duplicate the acceptance suite. They attack the boundaries directly: signed approvals,
audit sanitisation/chain, password lockout, the isolated-test-company guard, the journal, the write lock,
the read-only connector, and the executor's ticket check. Known unfixed gaps are printed as explicit
EXPECTED FAILURE entries; unexpected failures still make the suite exit non-zero. The seven gaps reported by A02
were fixed in C01 (2026-12-01) and are now strict checks: a regression fails the suite. Nothing here opens a real
company file, starts Vyapar, sends input, or writes outside a temporary folder.
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _isolation  # noqa: F401,E402  (temporary protected state)
from vvoice import config  # noqa: E402

sys.path.insert(0, config.AUTOMATION_DIR)
sys.path.insert(0, os.path.join(config.PROJECT_DIR, "dashboard"))
sys.path.insert(0, os.path.join(config.PROJECT_DIR, "dashboard", "test"))
import make_fixtures as MF  # noqa: E402
from connector import source  # noqa: E402
from vyapar_operator import approval as APPR  # noqa: E402
from vyapar_operator.safety_guard import AutomationStop  # noqa: E402
from vvoice import audit as A  # noqa: E402
from vvoice import auth as AU  # noqa: E402
from vvoice import executor as EX  # noqa: E402
from vvoice import integrity as IG  # noqa: E402
from vvoice import operations as O  # noqa: E402
from vvoice.catalog import Catalog  # noqa: E402
from vvoice.fake_operator import FakeOperator  # noqa: E402

TMP = tempfile.mkdtemp(prefix="vv_adversarial_")
NO_VYAPAR = os.path.join(TMP, "no_vyapar")
os.makedirs(NO_VYAPAR, exist_ok=True)
ok = bad = 0
expected = []


def check(name, cond, info=""):
    global ok, bad
    ok += bool(cond)
    bad += not cond
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"   -> {info}"))


def expected_failure(name, vulnerable, reason):
    """A known, unfixed vulnerability: reported, not counted as an unexpected failure."""
    if vulnerable:
        expected.append((name, reason))
        print(f"EXPECTED FAILURE  {name} - {reason}")
    else:
        check(name + " is refused", True)


def stop_code(fn):
    try:
        fn()
    except AutomationStop as e:
        return e.code
    except Exception as e:  # noqa: BLE001
        return type(e).__name__
    return "NO_STOP"


def nonce():
    return os.urandom(16).hex()


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)


def fixture():
    path = os.path.join(TMP, f"adv{len(os.listdir(TMP))}.vyp.sqlite")
    MF.make_multi_firm(path)
    return path


def catalog():
    return Catalog("fixture", firms=["FIXTURE Alpha", "FIXTURE Beta"],
                   parties=["FIXTURE Shared Customer", "FIXTURE Alpha Only"],
                   items=[{"name": "FIXTURE Shirt", "price": 500, "tax_id": None}])


def make_executor(journal_path, clock=None):
    return EX.OpExecutor(operator=FakeOperator(catalog()), get_catalog=catalog, reload_catalog=catalog,
                         company_file=None, cfg={}, out=lambda k, v: None,
                         audit=A.AuditLog(journal_path + ".audit"),
                         journal=IG.Journal(journal_path),
                         write_lock=IG.WriteLock(journal_path + ".lock"),
                         estop_active=lambda: None, clock=clock or time.monotonic)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


print("--- signed master-data approvals")
APPR.set_session_key(b"adversarial-test-key-32-bytes!!")
request = {"name": "Adv Party", "no_gst": True}
good = APPR.sign({"kind": "party", "request_fp": APPR.fingerprint(request), "preview_fp": "p1",
                  "approved_at": time.time(), "source": "adversarial", "nonce": nonce()})
path = os.path.join(TMP, "approval.json")
write_json(path, good)
ap = APPR.verify(path, "party", request)
check("valid signed approval is accepted", ap.kind == "party" and ap.preview_fp == "p1")
used_code = stop_code(lambda: (APPR.consume(path), APPR.verify(path, "party", request)))
check("a consumed approval path is refused", used_code in ("APPROVAL_USED", "APPROVAL_MISSING"), used_code)

# C01 gap 1 (fixed): a byte-for-byte copy made before the commit has the same nonce, which verify() reserved.
fresh = APPR.sign(dict({k: v for k, v in good.items() if k != "sig"}, nonce=nonce()))
replay_src = os.path.join(TMP, "replay-src.json")
replay_copy = os.path.join(TMP, "replay-copy.json")
write_json(replay_src, fresh)
shutil.copyfile(replay_src, replay_copy)
check("the original approval is accepted once", stop_code(lambda: APPR.verify(replay_src, "party", request)) == "NO_STOP")
APPR.consume(replay_src)
replay_code = stop_code(lambda: APPR.verify(replay_copy, "party", request))
check("a copied approval file cannot be replayed", replay_code == "APPROVAL_USED", replay_code)
copy2 = os.path.join(TMP, "replay-copy-2.json")
write_json(copy2, fresh)
check("a re-written copy in another folder cannot be replayed",
      stop_code(lambda: APPR.verify(copy2, "party", request)) == "APPROVAL_USED")
renamed = os.path.join(TMP, "renamed-back.json")
os.replace(replay_src + ".used", renamed)
check("renaming the consumed file back does not revive it",
      stop_code(lambda: APPR.verify(renamed, "party", request)) == "APPROVAL_USED")
nonceless = APPR.sign(dict({k: v for k, v in good.items() if k not in ("sig", "nonce")}))
path = os.path.join(TMP, "nonceless.json")
write_json(path, nonceless)
check("a signed approval without a nonce is refused",
      stop_code(lambda: APPR.verify(path, "party", request)) == "APPROVAL_INVALID")
traversal = APPR.sign(dict({k: v for k, v in good.items() if k != "sig"}, nonce="..\\..\\x"))
path = os.path.join(TMP, "traversal.json")
write_json(path, traversal)
check("a nonce that is not plain hex (path traversal) is refused",
      stop_code(lambda: APPR.verify(path, "party", request)) == "APPROVAL_INVALID")

tampered = dict(good, preview_fp="p2")
path = os.path.join(TMP, "tampered.json")
write_json(path, tampered)
check("tampered approval signature is refused", stop_code(lambda: APPR.verify(path, "party", request)) == "APPROVAL_UNSIGNED")

path = os.path.join(TMP, "wrong-kind.json")
write_json(path, good)
check("approval for another kind is refused", stop_code(lambda: APPR.verify(path, "item", request)) == "APPROVAL_INVALID")

path = os.path.join(TMP, "wrong-request.json")
write_json(path, good)
check("approval for other details is refused",
      stop_code(lambda: APPR.verify(path, "party", {"name": "Other", "no_gst": True})) == "APPROVAL_INVALID")

old = APPR.sign({"kind": "party", "request_fp": APPR.fingerprint(request), "preview_fp": "p1",
                 "approved_at": time.time() - APPR.MAX_AGE_S - 5, "source": "adversarial", "nonce": nonce()})
path = os.path.join(TMP, "old.json")
write_json(path, old)
check("expired approval is refused", stop_code(lambda: APPR.verify(path, "party", request)) == "APPROVAL_EXPIRED")

future = APPR.sign({"kind": "party", "request_fp": APPR.fingerprint(request), "preview_fp": "p1",
                    "approved_at": time.time() + 60, "source": "adversarial", "nonce": nonce()})
path = os.path.join(TMP, "future.json")
write_json(path, future)
check("future-dated approval is refused", stop_code(lambda: APPR.verify(path, "party", request)) == "APPROVAL_EXPIRED")

session_path = os.path.join(TMP, "session.json")
write_json(session_path, good)
APPR.set_session_key(None)
check("approvals cannot be signed without the in-memory session key",
      stop_code(lambda: APPR.sign({"kind": "party"})) == "APPROVAL_UNSIGNED")
APPR.set_session_key(b"another-key-32-bytes-long-000000")
check("approval from a different session key is refused",
      stop_code(lambda: APPR.verify(session_path, "party", request)) == "APPROVAL_UNSIGNED")
restart_path = os.path.join(TMP, "restart.json")
write_json(restart_path, good)
APPR.set_session_key(b"restart-session-key-32-bytes-000")
check("an approval cannot be replayed after a restart",
      stop_code(lambda: APPR.verify(restart_path, "party", request)) == "APPROVAL_UNSIGNED")
APPR.set_session_key(b"adversarial-test-key-32-bytes!!")
APPR.consume(restart_path)
APPR.set_session_key(b"restart-session-key-32-bytes-000")
check("a consumed approval stays consumed after a restart",
      stop_code(lambda: APPR.verify(restart_path, "party", request)) in ("APPROVAL_USED", "APPROVAL_MISSING"))
APPR.set_session_key(b"adversarial-test-key-32-bytes!!")
check("MasterApproval cannot be constructed directly",
      stop_code(lambda: APPR.MasterApproval("party", "a", "b", "forged")) == "APPROVAL_INVALID")
check("fingerprints are order-independent",
      APPR.fingerprint({"a": 1, "b": 2}) == APPR.fingerprint({"b": 2, "a": 1}))

concurrent_path = os.path.join(TMP, "concurrent.json")
write_json(concurrent_path, APPR.sign(dict({k: v for k, v in good.items() if k != "sig"}, nonce=nonce())))
barrier = threading.Barrier(2)
verified = []
consumed = []


def concurrent_worker():
    barrier.wait()
    try:
        APPR.verify(concurrent_path, "party", request)
        verified.append("accepted")
    except AutomationStop as e:
        verified.append(e.code)
    time.sleep(0.05)
    try:
        APPR.consume(concurrent_path)
        consumed.append("accepted")
    except Exception:  # noqa: BLE001
        consumed.append("refused")


threads = [threading.Thread(target=concurrent_worker) for _ in range(2)]
for t in threads:
    t.start()
for t in threads:
    t.join()
check("two concurrent verifies: exactly one obtains the approval (C01 gap 2)",
      verified.count("accepted") == 1 and verified.count("APPROVAL_USED") == 1, verified)
many_path = os.path.join(TMP, "concurrent-many.json")
write_json(many_path, APPR.sign(dict({k: v for k, v in good.items() if k != "sig"}, nonce=nonce())))
many, gate = [], threading.Barrier(8)


def many_worker(i):
    cp = os.path.join(TMP, f"concurrent-many-{i}.json")
    shutil.copyfile(many_path, cp)
    gate.wait()
    many.append(stop_code(lambda: APPR.verify(cp, "party", request)))


ts = [threading.Thread(target=many_worker, args=(i,)) for i in range(8)]
for t in ts:
    t.start()
for t in ts:
    t.join()
check("eight concurrent copies: exactly one accepted", many.count("NO_STOP") == 1 and
      many.count("APPROVAL_USED") == 7, many)
check("the approval path is marked used after concurrent consume",
      os.path.exists(concurrent_path + ".used") and not os.path.exists(concurrent_path), consumed)

print("--- audit sanitisation and chain")
audit_path = os.path.join(TMP, "audit.jsonl")
al = A.AuditLog(audit_path, session="adversarial")
al.record("probe", password="never-log-me", nested={"pin": "1234", "token": "tok", "safe": "kept"},
          items=[{"secret": "hidden"}, {"value": 7}])
raw = open(audit_path, encoding="utf-8").read()
check("password-like keys are dropped at every depth",
      all(s not in raw for s in ("never-log-me", "1234", "tok", "hidden")) and "kept" in raw and '"value": 7' in raw)
check("audit chain verifies", A.verify_chain(audit_path)[0])
lines = [json.loads(x) for x in raw.splitlines() if x.strip()]
edited = dict(lines[0], event="edited")
open(audit_path, "w", encoding="utf-8").write(json.dumps(edited) + "\n")
check("an edited audit record breaks the chain", not A.verify_chain(audit_path)[0])
open(audit_path, "w", encoding="utf-8").write("")
al.record("one")
al.record("two")
lines = open(audit_path, encoding="utf-8").read().splitlines()
open(audit_path, "w", encoding="utf-8").write(lines[1] + "\n")
check("removing a record before the last is detected", not A.verify_chain(audit_path)[0])

tail_path = os.path.join(TMP, "audit-tail.jsonl")
al_tail = A.AuditLog(tail_path, session="adversarial")
al_tail.record("one")
al_tail.record("two")
al_tail.record("three")
tail_lines = open(tail_path, encoding="utf-8").read().splitlines()
check("the intact audit log verifies against its anchor", A.verify_chain(tail_path)[0], A.verify_chain(tail_path))
open(tail_path, "w", encoding="utf-8").write("\n".join(tail_lines[:-1]) + "\n")
check("truncating the last audit record is detected (C01 gap 3)", not A.verify_chain(tail_path)[0],
      A.verify_chain(tail_path))
os.remove(tail_path)
check("deleting the audit log is detected", not A.verify_chain(tail_path)[0], A.verify_chain(tail_path))
open(tail_path, "w", encoding="utf-8").write("\n".join(tail_lines) + "\n")
check("restoring the exact lines verifies again", A.verify_chain(tail_path)[0], A.verify_chain(tail_path))
from vvoice import protected_state as PS  # noqa: E402
anchor_file = PS.Anchor(tail_path, "audit log").path
anchor_saved = open(anchor_file, encoding="utf-8").read()
forged = json.loads(anchor_saved)
forged["count"] = 2
open(anchor_file, "w", encoding="utf-8").write(json.dumps(forged))
check("an edited anchor is refused", not A.verify_chain(tail_path)[0])
open(anchor_file, "w", encoding="utf-8").write(anchor_saved)
fresh_log = os.path.join(TMP, "audit-no-anchor.jsonl")
shutil.copyfile(tail_path, fresh_log)
check("a log copied to a new place has no anchor and is refused", not A.verify_chain(fresh_log)[0])
blocked_ex = make_executor(os.path.join(TMP, "audit-gate-journal.jsonl"))
blocked_ex.audit = A.AuditLog(tail_path)
check("an intact audit log lets the write gate pass", blocked_ex._write_blocker() is None, blocked_ex._write_blocker())
open(tail_path, "w", encoding="utf-8").write("\n".join(tail_lines[:-1]) + "\n")
check("a truncated audit log BLOCKS persistent writes", blocked_ex._write_blocker() is not None)
blocked_ex.audit.record("after-truncation")
check("records written after tampering are kept but do not hide it", not A.verify_chain(tail_path)[0]
      and "after-truncation" in open(tail_path, encoding="utf-8").read())

print("--- password lockout")
auth_path = os.path.join(TMP, "auth.json")
AU.set_password("RightPass1", auth_path, iterations=1000)
clock = Clock()
au = AU.Authenticator(auth_path, clock=clock)
for i in range(AU.MAX_FAILURES):
    au.verify(f"wrong{i}")
check("lockout after the configured number of failures", au.locked())
check("the right password is refused while locked", au.verify("RightPass1") == (False, "LOCKED"))
clock.t += AU.LOCK_SECONDS + 1
check("lockout expires", au.verify("RightPass1")[0] and not au.locked())
raw = open(auth_path, encoding="utf-8").read()
check("the auth file never contains the plaintext password", "RightPass1" not in raw)

tamper_path = os.path.join(TMP, "auth-tamper.json")
AU.set_password("RightPass1", tamper_path, iterations=1000)
tamper_clock = Clock()
au_tamper = AU.Authenticator(tamper_path, clock=tamper_clock)
for i in range(AU.MAX_FAILURES):
    au_tamper.verify(f"wrong{i}")
check("the lockout survives a new Authenticator", au_tamper.locked())
state_path = tamper_path[:-len(".json")] + "_state.json"
write_json(state_path, {"failures": 0, "locked_until": 0})
au_reset = AU.Authenticator(tamper_path, clock=tamper_clock)
check("editing auth_state.json does not clear the lockout (C01 gap 4)",
      au_reset.verify("RightPass1") == (False, "LOCKED"))
os.remove(state_path)
au_reset2 = AU.Authenticator(tamper_path, clock=tamper_clock)
check("deleting auth_state.json does not clear the lockout", au_reset2.verify("RightPass1") == (False, "LOCKED"))
tamper_clock.t += AU.LOCK_SECONDS + 1
check("after the lock time the right password works again", AU.Authenticator(tamper_path, clock=tamper_clock)
      .verify("RightPass1") == (True, "OK"))

try:
    AU.set_password("NewPass123", tamper_path, iterations=1000)
    replaced = True
except PermissionError:
    replaced = False
check("an existing password cannot be replaced without the current one (C01 gap 5)", not replaced)
try:
    AU.set_password("NewPass123", tamper_path, iterations=1000, current="WrongOld1")
    replaced = True
except PermissionError:
    replaced = False
check("... nor with a wrong current password", not replaced)
au_same = AU.Authenticator(tamper_path, clock=tamper_clock)
check("the original password still works", au_same.verify("RightPass1") == (True, "OK"))
saved_auth = open(tamper_path, encoding="utf-8").read()
forged_auth = json.loads(saved_auth)
other = os.path.join(TMP, "auth-other.json")
AU.set_password("Attacker99", other, iterations=1000)
fa = json.loads(open(other, encoding="utf-8").read())
forged_auth.update(salt=fa["salt"], hash=fa["hash"])
write_json(tamper_path, forged_auth)
check("an auth file whose hash was swapped is TAMPERED", AU.Authenticator(tamper_path, clock=tamper_clock)
      .verify("Attacker99") == (False, "TAMPERED"))
shutil.copyfile(other, tamper_path)
check("an auth file copied from another path is TAMPERED", AU.Authenticator(tamper_path, clock=tamper_clock)
      .verify("Attacker99") == (False, "TAMPERED"))
legacy = {k: fa[k] for k in ("algorithm", "iterations", "salt", "hash")}
write_json(tamper_path, legacy)
check("a hand-written auth file without the MAC is not accepted", AU.Authenticator(tamper_path, clock=tamper_clock)
      .verify("Attacker99")[0] is False)
real_state = os.environ["VV_STATE_DIR"]
os.environ["VV_STATE_DIR"] = os.path.join(TMP, "other-pc-state")
foreign = os.path.join(TMP, "auth-foreign.json")
AU.set_password("Foreign123", foreign, iterations=1000)
foreign_raw = open(foreign, encoding="utf-8").read()
os.environ["VV_STATE_DIR"] = real_state
open(foreign, "w", encoding="utf-8").write(foreign_raw)
check("an auth file made on another account/PC (other key) is TAMPERED",
      AU.Authenticator(foreign, clock=tamper_clock).verify("Foreign123") == (False, "TAMPERED"))
try:
    AU.set_password("NewPass123", foreign, iterations=1000)
    over = True
except PermissionError:
    over = False
check("a tampered auth file is never silently overwritten", not over)
open(tamper_path, "w", encoding="utf-8").write(saved_auth)

os.remove(tamper_path)
au_missing = AU.Authenticator(tamper_path, clock=tamper_clock)
check("a missing auth file does not authenticate", not au_missing.configured()
      and au_missing.verify("NewPass123") == (False, "NOT_CONFIGURED"))

print("--- isolated test-company guard")
fx = fixture()
ident = IG.company_identity(fx)
reg = {"mutation_test_company": {"path": fx, "id": ident["id"]}}
check("a registered FIXTURE company is allowed", IG.mutation_company_ok(reg, fx, NO_VYAPAR)[0])
check("an unregistered company is refused", not IG.mutation_company_ok({}, fx, NO_VYAPAR)[0])
check("a changed identity is refused",
      not IG.mutation_company_ok({"mutation_test_company": {"path": fx, "id": "wrong"}}, fx, NO_VYAPAR)[0])
check("a missing company file is refused",
      not IG.mutation_company_ok(reg, os.path.join(TMP, "missing.vyp"), NO_VYAPAR)[0])
cur = os.path.join(TMP, "vyapar")
os.makedirs(cur, exist_ok=True)
open(os.path.join(cur, "currentDB.txt"), "w", encoding="utf-8").write(os.path.join(TMP, "other.vyp"))
check("Vyapar showing another company is refused", not IG.mutation_company_ok(reg, fx, cur)[0])
db = sqlite3.connect(fx)
db.execute("update kb_firms set firm_name = 'Real Shop' where firm_id = 1")
db.commit()
db.close()
check("a test company whose firm name no longer looks like a test is refused",
      not IG.mutation_company_ok(reg, fx, NO_VYAPAR)[0])

print("--- journal and write lock")
journal_path = os.path.join(TMP, "journal.jsonl")
j = IG.Journal(journal_path)
j.begin("op-1", "DELETE_BILL", {"bill_number": 2}, {"sale_id": 2}, "fp-1")
check("an EXECUTING operation is unresolved", len(j.unresolved()) == 1)
j.end("op-1", "SUCCEEDED", "verified gone")
check("a finished operation is resolved", j.unresolved() == [])
j.begin("op-2", "UPDATE_PAYMENT", {"bill_number": 2}, {"sale_id": 2}, "fp-2")
j.end("op-2", "UNKNOWN_OUTCOME", "could not read back")
check("an UNKNOWN_OUTCOME blocks until reconciled", len(j.unresolved()) == 1)
j.reconcile("op-2", "checked by the person")
check("reconciliation clears the block", j.unresolved() == [])

lock_path = os.path.join(TMP, "write.lock")
lock1, lock2 = IG.WriteLock(lock_path), IG.WriteLock(lock_path)
check("the first writer takes the lock", lock1.acquire())
check("a second writer is refused", not lock2.acquire())
lock1.release()
check("the lock is released", lock2.acquire())
lock2.release()

print("--- journal deletion, truncation and corruption")
jdel_path = os.path.join(TMP, "journal-delete.jsonl")
jdel = IG.Journal(jdel_path)
jdel.begin("op-del", "UPDATE_PAYMENT", {"bill_number": 3}, {"sale_id": 3}, "fp-del")
jdel.end("op-del", "UNKNOWN_OUTCOME", "could not read back")
exdel = make_executor(jdel_path)
check("an UNKNOWN_OUTCOME blocks the executor", exdel._write_blocker() is not None)
os.remove(jdel_path)
check("deleting the operation journal keeps writes BLOCKED (C01 gap 6)", exdel._write_blocker() is not None)
check("... and reports it as an integrity problem", IG.Journal(jdel_path).unresolved()[0]["op_id"] == IG.INTEGRITY_OP)

jtr_path = os.path.join(TMP, "journal-truncate.jsonl")
jtr = IG.Journal(jtr_path)
jtr.begin("op-tr", "UPDATE_PAYMENT", {"bill_number": 4}, {"sale_id": 4}, "fp-tr")
jtr.end("op-tr", "UNKNOWN_OUTCOME", "could not read back")
extr = make_executor(jtr_path)
open(jtr_path, "w", encoding="utf-8").close()
check("truncating the operation journal keeps writes BLOCKED (C01 gap 7)", extr._write_blocker() is not None)
jl = open(jdel_path if os.path.exists(jdel_path) else jtr_path, "a", encoding="utf-8")
jl.close()
jcut_path = os.path.join(TMP, "journal-cut.jsonl")
jcut = IG.Journal(jcut_path)
jcut.begin("op-a", "UPDATE_PAYMENT", {}, {}, "fp-a")
jcut.end("op-a", "UNKNOWN_OUTCOME", "x")
jcut.reconcile("op-a", "checked")
cut_lines = open(jcut_path, encoding="utf-8").read().splitlines()
open(jcut_path, "w", encoding="utf-8").write("\n".join(cut_lines[:-1]) + "\n")
check("removing only the RECONCILED line is detected", not IG.Journal(jcut_path).integrity()[0])
edited_lines = list(cut_lines)
edited_lines[1] = edited_lines[1].replace("UNKNOWN_OUTCOME", "SUCCEEDED")
open(jcut_path, "w", encoding="utf-8").write("\n".join(edited_lines) + "\n")
check("editing a journal line (UNKNOWN -> SUCCEEDED) is detected", not IG.Journal(jcut_path).integrity()[0]
      and IG.Journal(jcut_path).unresolved()[0]["op_id"] == IG.INTEGRITY_OP)
existing = os.path.join(TMP, "journal-pre-c01.jsonl")
open(existing, "w", encoding="utf-8").write(json.dumps({"op_id": "old", "state": "SUCCEEDED"}) + "\n")
check("a pre-existing journal without an anchor is NOT trusted automatically",
      IG.Journal(existing).unresolved()[0]["op_id"] == IG.INTEGRITY_OP)
check("a fresh install (no journal, no anchor) is consistent", IG.Journal(os.path.join(TMP, "fresh.jsonl")).unresolved() == [])
exad = make_executor(jtr_path)
exad.approver._main = threading.current_thread()
exad.reconcile(IG.INTEGRITY_OP, "person accepted after checking Vyapar")
check("only the person's explicit accept clears an integrity block", exad._write_blocker() is None, exad._write_blocker())
check("the accepted problem is recorded in the journal", any(r.get("state") == "ADOPTED" for r in exad.journal.records()))
jrep = os.path.join(TMP, "journal-replay.jsonl")
jr = IG.Journal(jrep)
jr.begin("op-same", "MARK_PAID", {}, {}, "fp")
jr.end("op-same", "FAILED", "x")
check("a journal remembers every op id that began (persistent identity)", jr.seen_op_id("op-same")
      and not jr.seen_op_id("op-other"))

jcor_path = os.path.join(TMP, "journal-corrupt.jsonl")
jcor = IG.Journal(jcor_path)
jcor.begin("op-cor", "UPDATE_PAYMENT", {"bill_number": 5}, {"sale_id": 5}, "fp-cor")
jcor.end("op-cor", "UNKNOWN_OUTCOME", "could not read back")
with open(jcor_path, "a", encoding="utf-8") as f:
    f.write("not-json\n")
excor = make_executor(jcor_path)
check("a corrupt journal line blocks the executor", excor._write_blocker() is not None)

print("--- executor refuses a forged ticket")
ex = EX.OpExecutor(operator=FakeOperator(catalog()), get_catalog=catalog, reload_catalog=catalog,
                   company_file=None, cfg={}, out=lambda k, v: None,
                   audit=A.AuditLog(os.path.join(TMP, "exec-audit.jsonl")),
                   journal=IG.Journal(os.path.join(TMP, "exec-journal.jsonl")),
                   write_lock=IG.WriteLock(os.path.join(TMP, "exec.lock")),
                   estop_active=lambda: None)
cmd = {"operation": "CREATE_ITEM", "name": "Adv Item", "price": 100}
forged = EX._Ticket("CREATE_ITEM", O.fingerprint(cmd), O.CONFIRM, 1000.0)
forged.confirmed = forged.approved = True
r = ex._execute(cmd, EX._Prep(), forged)
check("a ticket not issued by this executor is refused", r.status == "INVALID_COMMAND", r.status)
issued = ex.start(cmd)
check("the real request only asks for confirmation", issued.status == "CONFIRMATION_REQUIRED", issued.status)
t = ex.pending["ticket"]
t.confirmed = True
t.approved = True
other = {"operation": "CREATE_ITEM", "name": "Different Item", "price": 100}
r = ex._execute(other, EX._Prep(), t)
check("a ticket cannot be moved to a different command", r.status == "INVALID_COMMAND", r.status)

expiry_clock = Clock()
ex_exp = make_executor(os.path.join(TMP, "expiry-journal.jsonl"), clock=expiry_clock)
issued = ex_exp.start(cmd)
t_exp = ex_exp.pending["ticket"]
t_exp.confirmed = True
t_exp.approved = True
expiry_clock.t += EX.TICKET_SECONDS + 1
r = ex_exp._execute(ex_exp.pending["cmd"], EX._Prep(), t_exp)
check("an expired executor authorization is refused", r.status == "CONFIRMATION_CANCELLED", r.status)

print("--- read-only connector")
con = source.open_readonly(fx)
try:
    for sql in ("insert into kb_items(item_name) values ('x')",
                "update kb_transactions set txn_balance_amount = 0",
                "delete from kb_transactions",
                "create table adv_probe(a)"):
        try:
            con.execute(sql)
            con.commit()
            refused = False
        except sqlite3.Error:
            refused = True
        check(f"read-only connector refuses: {sql.split()[0]}", refused)
finally:
    con.close()

print(f"\n{ok} passed, {bad} failed, {len(expected)} expected failures")
for name, reason in expected:
    print(f"EXPECTED FAILURE  {name} - {reason}")
sys.exit(1 if bad else 0)
