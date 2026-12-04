"""Offline self-test of the command engine on a SIMULATED Vyapar (run by CheckSystem.cmd / Setup.cmd).
Touches nothing real: no Vyapar, no company file, no Wispr. Proves this computer's copy of the code works:
multi-item sentences, missing-item creation with the defaults, asking on ambiguity, never saving."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _isolation  # noqa: F401,E402  (temporary protected state)
from vvoice import config  # noqa: E402

sys.path.insert(0, config.AUTOMATION_DIR)
_defaults = dict(config.DEFAULTS, ignore_name_prefixes=["VT "], company_file="")
config.load = lambda: dict(_defaults)               # independent of this computer's local settings

from vvoice.agent import Agent  # noqa: E402
from vvoice.catalog import Catalog  # noqa: E402
from vvoice.fake_operator import FakeOperator  # noqa: E402
from vvoice.speech import clean_transcript  # noqa: E402

CAT = Catalog("selftest", firms=["Demo Firm"], parties=["ramraju", "Kumar Textiles", "Kumar Sarees"],
              items=[{"name": n, "price": p, "tax_id": None} for n, p in
                     [("VT Dhoti", 350), ("VT Cotton Towel", 120), ("VT Silk Saree", 1500), ("VT Silk Saree Premium", 3000)]])
ok = bad = 0


def check(name, cond, info=""):
    global ok, bad
    ok += bool(cond)
    bad += not cond
    if not cond:
        print(f"FAIL {name} -> {info}")


def new():
    op = FakeOperator(CAT.__class__(CAT.path, list(CAT.firms), list(CAT.parties), [dict(i) for i in CAT.items]))
    said = []
    ag = Agent(op.cat, op, lambda k, v: said.append(v) if k == "say" else None)
    ag.watch["db"] = op.db()
    return ag, op, said


def rows(op):
    return [(r["item"], r["qty"], r["rate"], r.get("tax")) for r in op.rows if r["item"]]


def say(ag, text):
    ag.handle(clean_transcript(text)[0])


ag, op, said = new()
say(ag, "Make a sale for Ram Raju, add 2 dhoti at $3.50 each, 3 wool shawl at 450 and 1 cotton towel at 120.")
check("new item asked before it is created", "Wool Shawl is not in Vyapar" in said[-1] and not op.created, said[-1:])
say(ag, "Yes.")
check("spoken yes alone saves nothing (manual APPROVE required)", not op.created, op.created)
req = ag.approver.open_request()                      # the person's APPROVE click in the command window
ag.handle_manual(ag.approver.approve(req["request_id"]) if req else None)
check("multi-item sentence + missing item created with defaults",
      rows(op) == [("VT Dhoti", "2", "350", "IGST@5%"), ("Wool Shawl", "3", "450", "IGST@5%"),
                   ("VT Cotton Towel", "1", "120", "IGST@5%")] and op.created == [("item", "Wool Shawl")], (rows(op), said))
say(ag, "Check the bill.")
check("review reads the bill", "Wool Shawl" in said[-1], said[-1:])
for t in ("Save the bill.", "Print the bill.", "Delete the last invoice."):
    say(ag, t)
check("never saves / prints / deletes", op.saved == 0 and len(rows(op)) == 3, (op.saved, rows(op)))
ag, op, said = new()
say(ag, "Make a sale for Kumar.")
check("similar customers -> asked, not guessed", ag.pending is not None, said[-1:])
ag, op, said = new()
say(ag, "Make a sale for ramraju.")
say(ag, "Add 2 saree at 1500.")
check("two similar items -> asked, nothing created", ag.pending is not None and not op.created and not rows(op), said[-1:])
say(ag, "Add 2 try again at 500.")
check("unclear item name -> asked to repeat", not op.created and not rows(op), said[-1:])
print(f"self-test: {ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
