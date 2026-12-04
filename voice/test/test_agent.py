"""Agent conversation tests against the simulated Vyapar form (FakeOperator).
Each scenario: list of (utterance, expected reply prefix or None) and a final check on the screen (Vyapar) state.
  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_agent.py [-v]"""
import os
import sys
from decimal import Decimal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _isolation  # noqa: F401,E402  (temporary protected state)
from vvoice import config  # noqa: E402

sys.path.insert(0, config.AUTOMATION_DIR)
from vvoice.agent import Agent  # noqa: E402
from vvoice.catalog import Catalog  # noqa: E402
from vvoice.fake_operator import FakeOperator  # noqa: E402

VERBOSE = "-v" in sys.argv
CAT = Catalog("fake", firms=["rajulu", "ranilu"],
              parties=["Lakshmi Silks", "Lakshmi Sarees", "Kumar Textiles", "Kumar Sarees", "ramraju"],
              items=[{"name": "DOD sarees", "price": 1500, "tax_id": None}, {"name": "Dhoti", "price": 350, "tax_id": None},
                     {"name": "Sample Item", "price": 100, "tax_id": None}, {"name": "Silk Saree", "price": 1500, "tax_id": 16},
                     {"name": "Silk Saree Premium", "price": 3000, "tax_id": 16}, {"name": "Cotton Towel", "price": 120, "tax_id": None}])


def new():
    op = FakeOperator(CAT)
    said = []
    ag = Agent(CAT, op, lambda k, v: said.append(v) if k == "say" else None)
    return ag, op, said


ok = bad = 0
wrong_bills = 0


def converse(title, turns, final=None, ag=None, op=None, said=None):
    global ok, bad, wrong_bills
    if ag is None:
        ag, op, said = new()
    fails = []
    if VERBOSE:
        print(f"\n=== {title}")
    for utt, want in turns:
        n = len(said)
        ag.handle(utt)
        reply = " | ".join(said[n:])
        if VERBOSE:
            print(f"  U: {utt:<55} A: {reply}")
        if want is not None and not reply.startswith(want):
            fails.append(f"{utt!r}: got {reply!r}, want {want!r}")
    if final:
        got = final(ag, op)
        if got is not True:
            fails.append(f"final: {got}")
            if "BILL" in str(got):
                wrong_bills += 1
    if fails:
        bad += 1
        print(f"FAIL {title}")
        for f in fails:
            print("     " + f)
    else:
        ok += 1
        if not VERBOSE:
            print(f"ok   {title}")
    return ag, op, said


def screen_rows(op):
    return [(r["item"], Decimal(r["qty"]), Decimal(r["rate"])) for r in op.rows if r["item"]]


def expect(customer, rows, received=0, status=None):
    def f(ag, op):
        got = (op.customer, screen_rows(op), op.received)
        want = (customer, [(n, Decimal(str(q)), Decimal(str(r))) for n, q, r in rows], Decimal(str(received)))
        if got != want:
            return f"BILL on screen {got} != {want}"
        if status and ag.bill.status != status:
            return f"status {ag.bill.status} != {status}"
        return True
    return f


# 1. the human script from the request
converse("human script (Lakshmi)", [
    ("Create a bill for Lakshmi.", "Which one? One: Lakshmi Silks. Two: Lakshmi Sarees."),
    ("One.", "Got it."),
    ("Two DODs at 1500.", None),          # 'DODs' is not an exact item name -> short confirmation allowed
    ("Yes.", None),
    ("Actually three.", "Done."),
    ("No, make that four.", "Done."),
    ("And two dhotis at 350.", "Done."),
    ("Remove the second one.", "Done."),
    ("No wait, put it back.", "Done."),
    ("Receive 500.", "Done."),
    ("Actually no payment.", "Done."),
    ("Items complete.", "Ready. Total 7,035."),            # 5% default: 6000 + 300 tax, 700 + 35 tax
], expect("Lakshmi Silks", [("DOD sarees", 4, 1500), ("Dhoti", 2, 350)], 0, "READY"))

# 2. natural sentences from the request
ag, op, said = converse("Kumar natural edits", [
    ("Create a bill for Kumar Textiles.", "Got it."),
    ("Kumar Textiles, two DOD sarees at 1500 and three dhotis at 350.", "Done."),
    ("Actually make the dhotis five.", "Done."),
    ("No, rate is 400.", "Done."),
    ("Remove the second one.", "Done."),
    ("Receive 1000.", "Done."),
    ("Actually don't take any payment.", "Done."),
], expect("Kumar Textiles", [("DOD sarees", 2, 1500)], 0, "BUILDING"))
converse("next bill keeps the current bill in its tab (+), never Alt+S/discard", [
    ("Next bill.", "Ready."),
], lambda ag, op: True if [c[0] for c in op.calls[-1:]] == ["new_sale_tab"] and op.other and
   op.other[-1]["customer"] == "Kumar Textiles" and [r["item"] for r in op.other[-1]["rows"] if r["item"]] == ["DOD sarees"]
   and not op.customer and not screen_rows(op) and "discard" not in [c[0] for c in op.calls]
   else f"tabs: {op.other} calls {op.calls[-3:]}", ag, op, said)

# 3. ordinal / which-item / corrections
converse("change quantity with several rows asks which", [
    ("Bill for ramraju, two sample items at 100, one dhoti at 350 and four cotton towels at 120.", "Done."),
    ("Change quantity to six.", "Which one? One: Sample Item. Two: Dhoti. Three: Cotton Towel."),
    ("Three.", "Done."),
    ("Make the second one five.", "Done."),
    ("Make that 1,500, not 120.", "Done."),
    ("Remove the last one.", "Done."),
    ("Items complete.", "Ready."),
], expect("ramraju", [("Sample Item", 2, 100), ("Dhoti", 5, 350)], 0, "READY"))

converse("missing quantity and rate are asked, not assumed", [
    ("Bill for ramraju.", "Got it."),
    ("Dhoti at 350.", "How many pieces?"),
    ("Four.", "Done."),
    ("Two sample items.", "What is the rate per piece?"),
    ("100.", "Done."),
    ("Items complete.", "Ready. Total 1,680."),
], expect("ramraju", [("Dhoti", 4, 350), ("Sample Item", 2, 100)], 0, "READY"))

converse("similar items -> one question", [
    ("Bill for ramraju, two silk at 1500.", "Which one? One: Silk Saree. Two: Silk Saree Premium."),
    ("Two.", "Done."),
], expect("ramraju", [("Silk Saree Premium", 2, 1500)]))

converse("five-item bill with tax + partial payment", [
    ("Create a bill for Lakshmi Silks. One dhoti at 350, two sample items at 100, one silk saree premium at 3000, "
     "four cotton towels at 120, and one silk saree at 1500.", "Done."),
    ("Receive 1000.", "Done."),
    ("Items complete.", "Ready. Total 5,807."),
], expect("Lakshmi Silks", [("Dhoti", 1, 350), ("Sample Item", 2, 100), ("Silk Saree Premium", 1, 3000),
                            ("Cotton Towel", 4, 120), ("Silk Saree", 1, 1500)], 1000, "READY"))

converse("customer changed mid-bill", [
    ("Bill for Kumar Textiles, two dhotis at 350.", "Done."),
    ("Sorry, the customer is ramraju.", "Got it."),
    ("Items complete.", "Ready."),
], expect("ramraju", [("Dhoti", 2, 350)], 0, "READY"))

converse("wrong firm spoken", [("Bill for ramraju in ranilu, two dhotis at 350.", "Vyapar firm is rajulu")],
         lambda ag, op: True if not screen_rows(op) else f"BILL rows entered despite firm mismatch {screen_rows(op)}")

converse("unknown customer", [("Bill for Zebra Traders.", "Zebra Traders not found. Create or choose?")],
         lambda ag, op: True if not op.customer else "BILL customer set")


def dialog_case():
    ag, op, said = new()
    ag.handle("Bill for ramraju, two dhotis at 350.")
    op.dialog = True
    n = len(said)
    ag.handle("Make that three.")
    r1 = said[n:]
    op.dialog = False
    ag.handle("Make that three.")
    ok_ = r1 and r1[-1].startswith("There's a dialog open") and screen_rows(op) == [("Dhoti", Decimal(3), Decimal(350))]
    return True if ok_ else f"dialog: {r1} rows {screen_rows(op)}"


converse("unexpected dialog stops, then continues", [], lambda ag, op: dialog_case())


def recover_case():
    ag, op, said = new()
    ag.handle("Bill for ramraju, two dhotis at 350.")
    op.fail_next = ("set_qty", "READBACK_MISMATCH")
    n = len(said)
    ag.handle("Actually three.")
    r = said[n:]
    good = r == ["It didn't change. One second.", "Done."] and screen_rows(op) == [("Dhoti", Decimal(3), Decimal(350))]
    return True if good else f"recover: {r} {screen_rows(op)}"


converse("failed verification -> recover, never fake 'Done'", [], lambda ag, op: recover_case())


def hard_fail_case():
    ag, op, said = new()
    ag.handle("Bill for ramraju, two dhotis at 350.")
    op.fail_next = ("set_qty", "CALCULATION_MISMATCH")
    n = len(said)
    ag.handle("Actually three.")
    r = said[n:]
    return True if r and "Done" not in " ".join(r) else f"said Done on failure: {r}"


converse("non-recoverable failure never says Done", [], lambda ag, op: hard_fail_case())


def screen_change_case():
    ag, op, said = new()
    ag.handle("Bill for ramraju, two dhotis at 350.")
    op.rows[0]["qty"] = "7"          # the user edits Vyapar by hand
    op.rows[0]["amount"] = "2450"
    n = len(said)
    ag.handle("Items complete.")
    return True if ag.bill.status == "READY" and ag.bill.live()[0].qty == "7" else f"screen change: {said[n:]} {ag.bill}"


converse("manual edit in Vyapar is picked up", [], lambda ag, op: screen_change_case())



# ---- sale tax: default 5% (independent of party GST), spoken rate overrides
def tax_case():
    ag, op, said = new()
    ag.handle("Create a sale for ramraju. Two sample items at 100 each.")       # ramraju: no GSTIN
    a = op.rows[0].get("tax")
    ag.handle("And one dhoti at 350, GST 12%.")
    b = op.rows[1].get("tax")
    ag.handle("GST 18 percent.")                                                  # applies to the item just said
    c = op.rows[1].get("tax")
    ag.handle("Items complete.")
    want = ("IGST@5%", "GST@12%", "GST@18%", "READY")   # default sale tax: IGST 5% (user correction 2026-11-27)
    got = (a, b, c, ag.bill.status)
    return True if got == want else f"BILL tax {got} != {want}"


converse("tax default 5% / spoken 12% / change to 18%", [], lambda ag, op: tax_case())


# ---- Tests A-D (simulator): three tabs, data never leaks, previous tabs untouched
def tabs_case():
    ag, op, said = new()
    ag.handle("Create a bill for Kumar Textiles. One dhoti at 350, two sample items at 100, one silk saree premium at "
              "3000, four cotton towels at 120 and one silk saree at 1500.")
    snap1 = [dict(r) for r in op.rows]
    ag.handle("Next bill.")
    ag.handle("Lakshmi Silks, three dhotis at 350.")
    ag.handle("Items complete.")
    snap2 = [dict(r) for r in op.rows]
    ag.handle("Next bill.")
    ag.handle("ramraju, two sample items")          # partial: rate missing -> asked
    ag.handle("100.")
    errs = []
    if len(op.other) != 2:
        errs.append(f"{len(op.other)} kept tabs")
    if op.other and op.other[0]["rows"] != snap1:
        errs.append("Sale #1 changed")
    if len(op.other) > 1 and op.other[1]["rows"] != snap2:
        errs.append("Sale #2 changed")
    if op.customer != "ramraju" or screen_rows(op) != [("Sample Item", Decimal(2), Decimal(100))]:
        errs.append(f"Sale #3 wrong {op.customer} {screen_rows(op)}")
    if any(c[0] in ("ensure_sale",) for c in op.calls[1:]) and [c[0] for c in op.calls].count("ensure_sale") > 1:
        errs.append("Alt+S path used after the first bill")
    return True if not errs else "BILL " + "; ".join(errs)


converse("Tests A-D: 3 tabs, no leak, previous untouched", [], lambda ag, op: tabs_case())


def dialog_next_case():
    ag, op, said = new()
    ag.handle("Bill for ramraju, two dhotis at 350.")
    op.dialog = True
    n = len(said)
    ag.handle("Next bill.")
    r = said[n:]
    return True if r and r[-1].startswith("There's a dialog open") and "new_sale_tab" not in [c[0] for c in op.calls] \
        else f"dialog next: {r} {op.calls[-2:]}"


converse("Test E: dialog open -> next bill stops, no + press", [], lambda ag, op: dialog_next_case())


def plus_fail_case():
    ag, op, said = new()
    ag.handle("Bill for ramraju, two dhotis at 350.")
    op.fail_next = ("new_sale_tab", "NEW_TAB_FAILED")
    n = len(said)
    ag.handle("Next bill.")
    r = said[n:]
    return True if r[-1:] == ["Couldn't open a new Sale tab."] and op.customer == "ramraju" \
        and [c[0] for c in op.calls].count("ensure_sale") == 1 else f"plus fail: {r} {[c[0] for c in op.calls]}"


converse("+ fails -> stop, no Alt+S fallback", [], lambda ag, op: plus_fail_case())

print(f"\n{ok} passed, {bad} failed, wrong bills: {wrong_bills}")
sys.exit(1 if bad else 0)
