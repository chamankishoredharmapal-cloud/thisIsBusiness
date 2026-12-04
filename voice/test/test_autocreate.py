"""Missing items: created only after a YES, only from a clean name, with the defaults (simulated Vyapar only).

  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_autocreate.py

Defaults: IGST 5%, PIECES (Pcs), HSN 5407, the dictated name, selling price = dictated rate.
Rules (2026-11-27, after the real Wispr logs): a new item is NEVER created from a malformed result; the user hears
name + rate + defaults and says yes first; a whole new sentence is never taken as the answer to 'what is the rate?'.
"""
import copy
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

BASE = Catalog("fake", firms=["rajulu", "ranilu"],
               parties=["ramraju", "VT Lakshmi Silks", "VT Kumar Textiles"],
               items=[{"name": n, "price": p, "tax_id": None} for n, p in
                      [("Sample Item", 100), ("VT Cotton Towel", 120), ("VT Dhoti", 350), ("VT Silk Saree", 1500),
                       ("VT Silk Saree Premium", 3000)]])
ok = bad = 0


def check(name, cond, info=""):
    global ok, bad
    ok += bool(cond)
    bad += not cond
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"   -> {info}"))


class Op(FakeOperator):
    def master_prepare(self, kind, spec, row=None):
        self.last_spec = dict(spec)
        return super().master_prepare(kind, spec, row)


def new(auto=True, op_cls=Op):
    cat = copy.deepcopy(BASE)
    op = op_cls(cat)
    op.last_spec = {}
    said, traces = [], []
    ag = Agent(cat, op, lambda k, v: said.append(v) if k == "say" else (traces.append(v) if k == "pipeline" else None))
    ag.auto_create_items = auto
    ag.watch["db"] = op.db()
    return ag, op, said, traces


def rows(op):
    return [(r["item"], r["qty"], r["rate"], r.get("tax")) for r in op.rows if r["item"]]


def say(ag, said, text):
    n = len(said)
    ag.handle(clean_transcript(text)[0])
    return " | ".join(said[n:])


def click(ag, said):
    """Phase 2.5: the person's APPROVE click in the command window (tests run on the main thread = Tk thread)."""
    n = len(said)
    req = ag.approver.open_request()
    ag.handle_manual(ag.approver.approve(req["request_id"]) if req else None)
    return " | ".join(said[n:])


START = "Make a sale for Ram Raju."
ASK = "Silk Shawl is not in Vyapar. Create it as a new item: rate 900, IGST 5%, Pieces, HSN 5407? Yes or no."

print("--- 1 missing item -> asked first, created only after yes")
ag, op, said, tr = new()
say(ag, said, START)
r = say(ag, said, "Add 2 silk shawl at 900.")
check("asks with name, rate and defaults", ASK in r, r)
check("nothing created before yes", op.created == [] and rows(op) == [], (op.created, rows(op)))
r = say(ag, said, "Yes.")
check("spoken yes only PREPARES the form (Phase 2.5): nothing saved yet", op.created == [] and "click APPROVE" in r, r)
r = click(ag, said)
sp = op.last_spec
check("after yes: Add Item form with IGST@5%, PIECES (Pcs), HSN 5407, price 900 without tax",
      (sp.get("name"), sp.get("tax"), sp.get("unit"), sp.get("hsn"), sp.get("price"), sp.get("price_includes_tax")) ==
      ("Silk Shawl", "IGST@5%", "PIECES (Pcs)", "5407", 900.0, False), sp)
check("created once and added 2 x 900 IGST 5%", op.created == [("item", "Silk Shawl")] and
      rows(op) == [("Silk Shawl", "2", "900", "IGST@5%")], (op.created, rows(op)))
check("reported with its defaults", "Created new item Silk Shawl: IGST 5%, Pcs, HSN 5407." in r, r)
check("nothing saved", op.saved == 0)

print("--- 2 no -> not created")
ag, op, said, tr = new()
say(ag, said, START)
say(ag, said, "Add 2 silk shawl at 900.")
r = say(ag, said, "No.")
check("not created, asks choose / skip", op.created == [] and rows(op) == [] and "Not created" in r, r)

print("--- 3 several items, one missing")
ag, op, said, tr = new()
say(ag, said, START)
r1 = say(ag, said, "2 dhoti at 350, 3 silk shawl at 900 and 1 cotton towel at 120.")
check("first item added, then the question", [x[:3] for x in rows(op)] == [("VT Dhoti", "2", "350")] and
      "Silk Shawl is not in Vyapar" in r1, (rows(op), r1))
say(ag, said, "Yes.")
r2 = click(ag, said)
check("after yes + APPROVE click: all three in order, one creation",
      [x[:3] for x in rows(op)] == [("VT Dhoti", "2", "350"), ("Silk Shawl", "3", "900"), ("VT Cotton Towel", "1", "120")]
      and op.created == [("item", "Silk Shawl")], (rows(op), op.created, r2))

print("--- 4 missing rate -> asks the rate, then confirms")
ag, op, said, tr = new()
say(ag, said, START)
r1 = say(ag, said, "Add 2 silk shawl and 1 dhoti at 350.")
check("asks the rate", "Silk Shawl is a new item. What is the rate per piece?" in r1, r1)
r2 = say(ag, said, "900")
check("then asks yes/no (nothing created yet)", ASK in r2 and op.created == [], (r2, op.created))
say(ag, said, "Yes.")
click(ag, said)
check("created, then the rest of the sentence continues",
      [x[:3] for x in rows(op)] == [("Silk Shawl", "2", "900"), ("VT Dhoti", "1", "350")], rows(op))

print("--- 5 real log: a new sentence while 'what is the rate?' is open never becomes the price")
ag, op, said, tr = new()
r1 = say(ag, said, "50 pieces of sam")
check("'50 pieces of sam' with no sale active -> NO_ACTION (Phase 2.5: a fragment never starts a creation)",
      "didn't understand" in r1 and op.created == [] and ag.pending is None and not op.sale_open, r1)
r2 = say(ag, said, "Create a sale for Ramaraju: 50 sample pieces, sample item, ₹500 each.")
check("NOT created 'Sam' at 50; 'Ramaraju' is only similar to ramraju -> asked, not guessed",
      op.created == [] and "ramraju?" in r2, (op.created, rows(op), r2))
r3 = say(ag, said, "ramraju")
check("after choosing the customer: 50 x Sample Item at 500 (one item, not two broken ones)",
      op.created == [] and [x[:3] for x in rows(op)] == [("Sample Item", "50", "500")], (op.created, rows(op), r3))

print("--- 6 the name can be corrected before it is created")
ag, op, said, tr = new()
say(ag, said, START)
say(ag, said, "Add 2 silk shawl at 900.")
r = say(ag, said, "Call it silk stole.")
check("asks again with the new name", "Silk Stole is not in Vyapar" in r, r)
say(ag, said, "Yes.")
click(ag, said)
check("created under the corrected name", op.created == [("item", "Silk Stole")], op.created)

print("--- 7 existing / similar / misspelled / unclear -> never created, never asked to create")
for text, why in [("Add 2 dhoti at 350.", "exact (VT prefix alias)"), ("Add 2 VT Dhoti at 350.", "exact"),
                  ("Add 2 saree at 1500.", "two similar items"), ("Add 2 silk sare at 1500.", "misspelled"),
                  ("Add 2 cotton towl at 120.", "misspelled"), ("Add 2 try again at 500.", "unclear name"),
                  ("Add 2 um at 500.", "unclear name"), ("Add 2 the thing at 500.", "unclear name")]:
    ag, op, said, tr = new()
    say(ag, said, START)
    r = say(ag, said, text)
    exact = why.startswith("exact")
    check(f"{text!r} ({why})", op.created == [] and "Create it as a new item" not in r and
          (bool(rows(op)) if exact else rows(op) == []), (op.created, rows(op), r))

print("--- 8 no duplicates; existing masters unchanged")
ag, op, said, tr = new()
say(ag, said, START)
say(ag, said, "Add 2 silk shawl at 900.")
say(ag, said, "Yes.")
click(ag, said)
say(ag, said, "Next bill.")
say(ag, said, "Make a sale for VT Lakshmi Silks.")
r = say(ag, said, "Add 1 silk shawl at 900.")
check("second bill reuses it without asking", op.created == [("item", "Silk Shawl")] and
      "Create it" not in r and [x[:3] for x in rows(op)] == [("Silk Shawl", "1", "900")], (op.created, rows(op), r))
before = {i["name"]: dict(i) for i in BASE.items}
check("existing item masters unchanged", {i["name"]: i for i in ag.cat.items if i["name"] in before} == before)

print("--- 9 the form shows something else after yes -> not saved")


class BadForm(Op):
    def master_prepare(self, kind, spec, row=None):
        r = super().master_prepare(kind, spec, row)
        r["preview"]["tax"] = "GST@5%"
        return r


ag, op, said, tr = new(op_cls=BadForm)
say(ag, said, START)
say(ag, said, "Add 2 silk shawl at 900.")
r = say(ag, said, "Yes.")
check("form mismatch -> not created, discarded, told", op.created == [] and op.master is None and
      "Couldn't create Silk Shawl" in r, (op.created, r))

print("--- 10 auto_create_items off -> the old question")
ag, op, said, tr = new(auto=False)
say(ag, said, START)
r = say(ag, said, "Add 2 silk shawl at 900.")
check("asks (not found -> create / skip)", "not found" in r and op.created == [], r)

print("--- 11 the real failing session, replayed: nothing malformed is ever created or added")
ag, op, said, tr = new()
for t in ["50 pieces of sam",
          "Create a sale for Ramaraju: 50 sample pieces, sample item, ₹500 each.",
          "Add a new sale for Sita Mahalakshmi series DOD sarees: 500 pieces, ₹2 each.",
          "Okay add a bill for Ram Raju, Devori sarees, 500 pieces, ₹2 per piece.",
          "Add a new sale: Ramraju, DOD sarees, ₹500 each, 20 pieces.",
          "Create the item Devoti sarees and then create the sale: Ramraju Devoti sarees, ₹500 per piece, 20 pieces.",
          "Create sale: Ramraju brocade lot sarees, 50 pieces, 650 pieces, ₹650 per piece."]:
    say(ag, said, t)
names = {r[0] for r in rows(op)} | {n for _k, n in op.created}
check("no item named sam / at / per / with digits; nothing created without a yes",
      op.created == [] and not any(n.lower() in ("sam",) or " at" in n.lower() or "per" in n.lower().split()
                                   or any(ch.isdigit() for ch in n) for n in names), (op.created, names))
print(f"\n{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
