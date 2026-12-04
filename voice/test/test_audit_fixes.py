"""Regression tests for the 2026-11-27 readiness-audit fixes (simulated Vyapar only; nothing touches real Vyapar).
  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_audit_fixes.py
S1 discard confirmation needs a standalone yes · S3 a manual save is reported as a save · S4 the agent loop survives
errors. (Microphone / push-to-talk checks were removed with the local Whisper input, 2026-11-27.)"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _isolation  # noqa: F401,E402  (temporary protected state)
from vvoice import config  # noqa: E402

sys.path.insert(0, config.AUTOMATION_DIR)
from vvoice.agent import Agent  # noqa: E402
from vvoice.catalog import Catalog  # noqa: E402
from vvoice.fake_operator import FakeOperator  # noqa: E402

CAT = Catalog("fake", firms=["rajulu", "ranilu"], parties=["Kumar Textiles", "ramraju", "Lakshmi Silks"],
              items=[{"name": "Dhoti", "price": 350, "tax_id": None}, {"name": "Cotton Towel", "price": 120, "tax_id": None}])
ok = bad = 0


def check(name, cond, info=""):
    global ok, bad
    ok += bool(cond)
    bad += not cond
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"   -> {info}"))


def new():
    op = FakeOperator(CAT)
    said = []
    ag = Agent(CAT, op, lambda k, v: said.append(v) if k == "say" else None)
    ag.watch["db"] = op.db()
    return ag, op, said


def rows(op):
    return [(r["item"], r["qty"]) for r in op.screen().get("filled", [])]


START = "Create a sale for Kumar Textiles. Two Dhoti at 350 each."

print("--- S1 discard confirmation")
for ans in ["Ha ha, no wait.", "Yes, add one more towel.", "Haan but first add one dhoti.", "Right.", "Okay.", "Yes but wait.",
            "Okay so the rate is 400."]:
    ag, op, said = new()
    for u in (START, "Cancel this bill.", ans):
        ag.handle(u)
    check(f"{ans!r} does NOT discard (asks again)", rows(op) == [("Dhoti", "2")] and "yes or no" in said[-1].lower(), said[-1])
for ans, kept in [("Yes.", False), ("Yes, cancel it.", False), ("Haan.", False), ("Cancel it.", False),
                  ("No.", True), ("No, keep it.", True), ("Keep the bill.", True)]:
    ag, op, said = new()
    for u in (START, "Cancel this bill.", ans):
        ag.handle(u)
    check(f"{ans!r} -> {'kept' if kept else 'discarded'}", (rows(op) == [("Dhoti", "2")]) == kept, (rows(op), said[-1]))
ag, op, said = new()
for u in (START, "Cancel this bill.", "Ha ha.", "Hmm what."):
    ag.handle(u)
check("two unclear answers -> treated as no, bill kept", rows(op) == [("Dhoti", "2")] and "not cancelled" in said[-1].lower(), said[-2:])
ag, op, said = new()
for u in (START, "Cancel this bill.", "Ha ha.", "Yes."):
    ag.handle(u)
check("unclear, then a clear yes -> discarded", rows(op) == [], said[-2:])
ag, op, said = new()
for u in (START, "Cancel this bill.", "Remove the dhoti."):
    ag.handle(u)
check("a real command instead of an answer -> bill kept AND the command runs", rows(op) == [] and op.customer == "Kumar Textiles"
      and "kept" in " ".join(said[-2:]).lower(), (rows(op), said[-2:]))

print("--- S3 a bill saved in Vyapar is reported as saved")
ag, op, said = new()
ag.handle(START)
ag._tick()
n = len(said)
op.human_save()
ag._tick()
ag._tick()
check("saved while BUILDING -> 'Saved in Vyapar as invoice 3.'", said[n:] == ["Saved in Vyapar as invoice 3."], said[n:])
check("... and never 'closed without saving'", not any("without saving" in s for s in said), said)
ag, op, said = new()
ag.handle(START)
ag._tick()
n = len(said)
op.sale_open = False
ag._tick()
first = list(said[n:])
op.saved += 1
ag._tick()
check("form closes, save lands a moment later -> no false 'not saved'", first == [] and said[n:] == ["A bill was saved in Vyapar."], (first, said[n:]))
ag, op, said = new()
ag.handle(START)
ag._tick()
n = len(said)
op.sale_open = False
ag._tick()
ag.watch["closed_at"] -= 1.1
ag._tick()
check("closed with no new transaction -> 'Bill closed without saving.' after confirmation", said[n:] == ["Bill closed without saving."], said[n:])
ag, op, said = new()
for u in ("Bill for ramraju, two Dhoti at 350.", "Next bill.", "Bill for Kumar Textiles, one Dhoti at 350."):
    ag.handle(u)
ag._tick()
n = len(said)
op.human_save()
ag._tick()
check("two tabs: saved one reported, the remaining bill becomes active", said[n:] == ["Saved in Vyapar as invoice 3. Now ramraju."]
      and ag.bill.customer == "ramraju" and not ag.other_tabs, (said[n:], ag.bill.label()))
ag, op, said = new()
ag.handle(START)
ag._tick()
ag.handle("Items complete.")            # finish -> READY
n = len(said)
op.human_save()
op.last_saved = None                   # company file unreadable at that moment
ag._tick()
check("READY bill, company file unreadable -> no crash, no false claim", ag.state != "EXECUTING" and
      not any("without saving" in s for s in said[n:]), said[n:])

print("--- S4 the agent survives unexpected errors")
ag, op, said = new()
ag.start()
time.sleep(0.3)
orig = op.set_customer
op.set_customer = lambda *a: (_ for _ in ()).throw(KeyError("boom"))
ag.submit("Bill for ramraju.")
time.sleep(1.0)
check("error inside a command -> 'Something went wrong. Check Vyapar.'", "Something went wrong. Check Vyapar." in said, said)
op.set_customer = orig
w = op.watch
op.watch = lambda: (_ for _ in ()).throw(RuntimeError("watch boom"))
time.sleep(1.3)
op.watch = w
ag.submit("Bill for ramraju, two Dhoti at 350.")
time.sleep(1.2)
check("loop still alive after command + watcher errors, next command works", ag.t.is_alive() and rows(op) == [("Dhoti", "2")], (ag.t.is_alive(), rows(op), said))
ag.stop()

print(f"\n{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
