"""Adaptive-operator recovery scenarios against the simulated Vyapar (FakeOperator): missing / ambiguous data,
decisions, party/item creation with approval, pause/resume, cancel vs remove, several Sale tabs, dialogs.
  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_recovery.py [-v]"""
import copy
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
AUDIO = "--audio" in sys.argv          # every utterance: Windows TTS -> Whisper (two-tier, app prompt + hint) -> agent
if AUDIO:
    sys.exit("--audio (TTS -> local Whisper) was removed with the Whisper input on 2026-11-27; run without --audio.")
BASE = Catalog("fake", firms=["rajulu", "ranilu"],
               parties=["Lakshmi Silks", "Lakshmi Sarees", "Kumar Textiles", "Kumar Sarees", "ramraju"],
               items=[{"name": "DOD sarees", "price": 1500, "tax_id": None}, {"name": "Dhoti", "price": 350, "tax_id": None},
                      {"name": "Sample Item", "price": 100, "tax_id": None}, {"name": "Silk Saree", "price": 1500, "tax_id": 16},
                      {"name": "Silk Saree Premium", "price": 3000, "tax_id": 16}, {"name": "Cotton Towel", "price": 120, "tax_id": None}])
ok = bad = 0
wrong_bills = 0


def new():
    cat = copy.deepcopy(BASE)
    op = FakeOperator(cat)
    said = []
    ag = Agent(cat, op, lambda k, v: said.append(v) if k == "say" else None)
    ag.auto_create_items = False     # this suite covers the ASK path (create / choose / skip); auto-create: test_autocreate.py
    return ag, op, said


def rows(r):
    return [(x["item"], Decimal(x["qty"]), Decimal(x["rate"])) for x in r if x["item"]]


def R(*t):
    return [(n, Decimal(str(q)), Decimal(str(r))) for n, q, r in t]


def tab(op, title):
    return next((t for t in op.other if t["title"] == title), None)


def bills(op):
    """{customer-or-title: sorted rows} for every open tab (what Vyapar would show)."""
    out = {}
    for t in op.other + ([{"title": op.title, "customer": op.customer, "rows": op.rows}] if op.sale_open else []):
        out[t["customer"] or t["title"]] = sorted(rows(t["rows"]))
    return out


def classify(ref, got):
    """Audio run vs the same scenario as text. WRONG = a customer or row the text run does not have."""
    wrong = []
    ref_rows = {r for rs in ref.values() for r in rs}
    for k, rs in got.items():
        if k not in ref and not k.startswith("Sale #"):
            wrong.append(f"customer {k!r}")
        for r in rs:
            if r not in ref_rows:
                wrong.append(f"row {r} in {k!r}")
    return wrong


audio_tally = {"PASS": 0, "SAFE": 0, "WRONG": 0}


def run(title, turns, final):
    """turns: (utterance | callable(ag, op), expected reply prefix | None). final(ag, op) -> True | message."""
    global ok, bad, wrong_bills, AUDIO
    if AUDIO:                       # reference: the same script as text
        AUDIO = False
        ref_ag, ref_op, _ = new()
        for utt, _w in turns:
            utt(ref_ag, ref_op) if callable(utt) else ref_ag.handle(utt)
        AUDIO = True
    ag, op, said = new()
    fails = []
    if VERBOSE:
        print(f"\n=== {title}")
    for utt, want in turns:
        n = len(said)
        if callable(utt):
            utt(ag, op)
            shown = "<" + utt.__name__ + ">"
        else:
            shown = utt
            if AUDIO:
                got = hear(ag, utt)
                shown = f"{utt} -> [{got}]" if got.strip(" .").lower() != utt.strip(" .").lower() else utt
                utt = got
            ag.handle(utt)
        reply = " | ".join(said[n:])
        if VERBOSE:
            print(f"  U: {shown:<58} A: {reply}")
        if want is not None and not reply.startswith(want):
            fails.append(f"{shown!r}: got {reply!r}, want {want!r}")
    if AUDIO:
        w = classify(bills(ref_op), bills(op))
        res = "WRONG" if w or op.saved or len(op.created) > len(ref_op.created) else \
            ("PASS" if bills(op) == bills(ref_op) else "SAFE")
        audio_tally[res] += 1
        print(f"{res:<5} {title}" + (f"   {w}" if w else "") +
              ("" if res == "PASS" else f"   (stopped with: {said[-1] if said else ''!r})"))
        if VERBOSE or res != "PASS":
            for f in fails:
                print("        " + f)
        return
    got = final(ag, op)
    if got is not True:
        fails.append(f"final: {got}")
        wrong_bills += "BILL" in str(got)
    if op.saved:
        fails.append("BILL SAVED")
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


def check(*conds):
    bad_ = [str(m) for c, m in conds if not c]
    return True if not bad_ else "BILL " + "; ".join(bad_)


def click_approve(ag, op):
    """Phase 2.5: the person's APPROVE click in the command window (tests run on the main thread = Tk thread)."""
    req = ag.approver.open_request()
    ag.handle_manual(ag.approver.approve(req["request_id"]) if req else None)


# 1 ---------------------------------------------------------------------------------------------------------------
run("1 missing customer -> create -> approve -> same bill resumes", [
    ("Create a sale for Zebra Traders, two dhotis at 350.", "Zebra Traders not found. Create or choose?"),
    ("Create a new party.", "GSTIN, or no GST?"),
    ("No GST.", "New party Zebra Traders, no GST. Check the form in Vyapar, then click APPROVE"),
    ("Yes.", "Saying it doesn't save it."),             # a plain yes is NOT the approval
    ("Approve.", "Saying it doesn't save it."),         # Phase 2.5: no spoken word saves a record
    (click_approve, "Created. | Done."),
    ("Items complete.", "Ready. Total 735."),
], lambda ag, op: check((op.created == [("party", "Zebra Traders")], f"created {op.created}"),
                        (op.customer == "Zebra Traders", f"customer {op.customer}"),
                        (rows(op.rows) == R(("Dhoti", 2, 350)), f"rows {rows(op.rows)}"),
                        (ag.bill.status == "READY", ag.bill.status)))

run("1b party with GSTIN claimed but not said -> asks for it; cancel creation -> nothing created", [
    ("Bill for Zebra Traders.", "Zebra Traders not found."),
    ("Yes, add it.", "GSTIN, or no GST?"),
    ("They are registered.", "Say the GSTIN."),
    ("Cancel.", "Not created. Create or choose?"),
    ("Use Kumar Textiles.", "Got it."),
], lambda ag, op: check((op.created == [], f"created {op.created}"), (op.customer == "Kumar Textiles", op.customer)))

# 2 ---------------------------------------------------------------------------------------------------------------
run("2 missing customer -> choose an existing alternative", [
    ("Bill for Kumar Traders, one dhoti at 350.", "Kumar Traders not found. Kumar Sarees or Kumar Textiles? Or create."),
    ("Yes.", "Create or choose?"),                      # 'yes' does not say WHICH -> asked again
    ("The second one.", "Done."),
], lambda ag, op: check((op.customer == "Kumar Textiles", op.customer), (rows(op.rows) == R(("Dhoti", 1, 350)), rows(op.rows)),
                        (op.created == [], "created")))

# 3 ---------------------------------------------------------------------------------------------------------------
run("3 missing customer -> pause bill -> another bill -> back -> resolve", [
    ("Create a sale for Zebra Traders, two dhotis at 350.", "Zebra Traders not found."),
    ("Skip this bill.", "Bill paused. Ready."),
    ("Ramraju, one sample item at 100.", "Done."),
    ("What bills are open?", None),
    ("Go back to the previous bill.", "Sale #1. Zebra Traders not found. Create or choose?"),
    ("Kumar Sarees.", "Done."),
], lambda ag, op: check((op.customer == "Kumar Sarees" and rows(op.rows) == R(("Dhoti", 2, 350)), f"bill1 {op.customer} {rows(op.rows)}"),
                        (tab(op, "ramraju") and rows(tab(op, "ramraju")["rows"]) == R(("Sample Item", 1, 100)), f"bill2 {op.other}"),
                        ("discard" not in [c[0] for c in op.calls], "discarded")))

# 4 ---------------------------------------------------------------------------------------------------------------
run("4 missing item -> create (defaults, HSN override) -> approve -> same bill resumes with original qty/rate", [
    ("Bill for ramraju. Two zebra cloth at 250 and one dhoti at 350.", "Zebra Cloth not found. Create, choose or skip?"),
    ("Create it.", "New item Zebra Cloth: 250, IGST 5%, HSN 5407, Pcs. Check the form in Vyapar, then click APPROVE"),
    # Phase 2.5: a spoken correction re-prepares the form (new approval request); only the click saves
    ("HSN 6006.", "New item Zebra Cloth: 250, IGST 5%, HSN 6006, Pcs. Check the form in Vyapar, then click APPROVE"),
    ("Approve.", "Saying it doesn't save it."),
    (click_approve, "Created. | Done."),
    ("Items complete.", "Ready."),
], lambda ag, op: check((op.created == [("item", "Zebra Cloth")], f"created {op.created}"),
                        (rows(op.rows) == R(("Zebra Cloth", 2, 250), ("Dhoti", 1, 350)), f"rows {rows(op.rows)}"),
                        (all(r.get("tax") == "IGST@5%" for r in op.rows if r["item"]), "tax")))

# 5 ---------------------------------------------------------------------------------------------------------------
run("5 missing item -> choose a similar item", [
    ("Bill for ramraju, two bath towels at 120.", "Bath Towels not found. Cotton Towel? Or create, or skip."),
    ("Use the first one.", "Done."),
    ("And one silk at 1500.", "Which one? One: Silk Saree. Two: Silk Saree Premium."),
    ("The second one.", "Done."),
], lambda ag, op: check((rows(op.rows) == R(("Cotton Towel", 2, 120), ("Silk Saree Premium", 1, 1500)), rows(op.rows)),
                        (op.created == [], "created")))

# 6 ---------------------------------------------------------------------------------------------------------------
run("6 missing item -> skip only that item, keep the rest", [
    ("Bill for ramraju, one dhoti at 350, two zebra cloth at 250 and one sample item at 100.", "Zebra Cloth not found."),
    ("Skip that item.", "Skipped Zebra Cloth. | Done."),
    ("Items complete.", "Ready. Total 473."),
], lambda ag, op: check((rows(op.rows) == R(("Dhoti", 1, 350), ("Sample Item", 1, 100)), rows(op.rows)),
                        (op.customer == "ramraju", op.customer)))

run("6b 'we'll do it later' keeps the item: asked again before Ready", [
    ("Bill for ramraju, two zebra cloth at 250 and one dhoti at 350.", "Zebra Cloth not found."),
    ("We'll do it later.", "Okay. Zebra Cloth later. | Done."),
    ("Items complete.", "Zebra Cloth isn't added yet. Add or skip?"),
    ("Skip it.", "Skipped Zebra Cloth."),
    ("Items complete.", "Ready."),
], lambda ag, op: check((rows(op.rows) == R(("Dhoti", 1, 350)), rows(op.rows))))

# 7 ---------------------------------------------------------------------------------------------------------------
run("7 missing item -> cancel current bill (confirmed) -> other bill untouched -> next bill via +", [
    ("Bill for Kumar Textiles, one dhoti at 350.", "Done."),
    ("Next bill.", "Ready."),
    ("Ramraju, two dhotis at 350 and one zebra cloth at 250.", "Zebra Cloth not found."),
    ("Cancel this bill.", "Cancel the ramraju bill? Yes or no."),
    ("Yes.", "Bill cancelled. Now Kumar Textiles."),
    ("Next bill.", "Ready."),
    ("Lakshmi Silks, one sample item at 100.", "Done."),
], lambda ag, op: check((len(op.discarded) == 1 and op.discarded[0]["customer"] == "ramraju", f"discarded {op.discarded}"),
                        (tab(op, "Kumar Textiles") and rows(tab(op, "Kumar Textiles")["rows"]) == R(("Dhoti", 1, 350)), f"tabs {op.other}"),
                        (op.customer == "Lakshmi Silks", op.customer),
                        ([c[0] for c in op.calls].count("ensure_sale") >= 1 and "new_sale_tab" in [c[0] for c in op.calls], "tabs")))

run("7b cancel bill -> 'no' keeps everything and the open question", [
    ("Bill for ramraju, one dhoti at 350 and two zebra cloth at 250.", "Zebra Cloth not found."),
    ("Cancel this invoice.", "Cancel the ramraju bill? Yes or no."),
    ("No.", "Okay. Kept. Create, choose or skip?"),
    ("Skip it.", "Skipped Zebra Cloth."),
], lambda ag, op: check((op.discarded == [], "discarded"), (rows(op.rows) == R(("Dhoti", 1, 350)), rows(op.rows))))

# 8 ---------------------------------------------------------------------------------------------------------------
snaps = {}


def snap1(ag, op):
    snaps[1] = [dict(r) for r in op.rows]


run("8 three bills, one paused, switch between them without leakage", [
    ("Bill for Kumar Textiles, one dhoti at 350 and two sample items at 100.", "Done."),
    ("Items complete.", "Ready. Total 578."),
    (snap1, None),
    ("Next bill.", "Ready."),
    ("Lakshmi Silks, three zebra cloth at 250 and one cotton towel at 120.", "Zebra Cloth not found."),
    ("Leave it for now.", "Okay. Zebra Cloth later. | Done."),
    ("Next bill.", "Bill paused. Ready."),
    ("Ramraju, four dhotis at 350.", "Done."),
    ("Items complete.", "Ready."),
    ("Go back to Lakshmi Silks bill.", "Lakshmi Silks. Zebra Cloth isn't added yet. Add or skip?"),
    ("Skip.", "Skipped Zebra Cloth."),
    ("Items complete.", "Ready. Total 126."),
    ("Switch to Kumar Textiles bill.", "Kumar Textiles. Ready. Total 578."),
], lambda ag, op: check((op.customer == "Kumar Textiles" and op.rows == snaps[1], f"bill1 {op.customer} {rows(op.rows)}"),
                        (tab(op, "Lakshmi Silks") and rows(tab(op, "Lakshmi Silks")["rows"]) == R(("Cotton Towel", 1, 120)), "bill2"),
                        (tab(op, "ramraju") and rows(tab(op, "ramraju")["rows"]) == R(("Dhoti", 4, 350)), "bill3"),
                        (op.discarded == [], "discarded")))

# 9 ---------------------------------------------------------------------------------------------------------------
run("9 ambiguous / irrelevant answers -> one short question again", [
    ("Bill for ramraju, two zebra cloth at 250.", "Zebra Cloth not found. Create, choose or skip?"),
    ("Use the first one.", "Create, choose or skip?"),     # nothing was offered: an ordinal is not a name
    ("Hmm.", "Create, choose or skip?"),
    ("Yes.", "Create, choose or skip?"),
    ("Skip it and add new.", "Create or skip?"),
    ("Not this item.", "Which one?"),
    ("Dhoti.", "Done."),
], lambda ag, op: check((rows(op.rows) == R(("Dhoti", 2, 250)), rows(op.rows)), (op.created == [], "created")))

# 10 --------------------------------------------------------------------------------------------------------------
run("10 'remove item' and 'cancel bill' are never confused", [
    ("Bill for ramraju, one dhoti at 350 and two sample items at 100.", "Done."),
    ("Remove the dhoti.", "Done."),
    ("Cancel this bill.", "Cancel the ramraju bill? Yes or no."),
    ("No.", "Okay. Kept."),
    ("Next bill.", "Ready."),
], lambda ag, op: check((op.discarded == [], "a bill was discarded"),
                        (tab(op, "ramraju") and rows(tab(op, "ramraju")["rows"]) == R(("Sample Item", 2, 100)), f"{op.other}")))

# 11 --------------------------------------------------------------------------------------------------------------
def dialog_on(ag, op):
    op.dialog = True
    ag._tick()


def dialog_off(ag, op):
    op.dialog = False
    ag._tick()


run("11 unexpected dialog -> stop safely -> continue only after it closed and the bill is unchanged", [
    ("Bill for ramraju, one dhoti at 350.", "Done."),
    (dialog_on, "There's a dialog open."),
    ("Add one sample item at 100.", "There's a dialog open."),
    (dialog_off, "Dialog closed. Continue?"),
    ("Yes.", "Done."),
], lambda ag, op: check((rows(op.rows) == R(("Dhoti", 1, 350), ("Sample Item", 1, 100)), rows(op.rows))))

# 12 --------------------------------------------------------------------------------------------------------------
run("12 every unresolved bill stays recoverable (wait / continue / status / go back)", [
    ("Bill for Zebra Traders, one dhoti at 350.", "Zebra Traders not found."),
    ("Wait.", "Bill paused."),
    ("Continue.", "Create or choose?"),
    ("Move to the next bill.", "Bill paused. Ready."),
    ("Bill for Lakshmi Silks, two zebra cloth at 250.", "Zebra Cloth not found."),
    ("Next bill.", "Bill paused. Ready."),
    ("Kumar Sarees, one sample item at 100.", "Done."),
    ("What's pending?", "Sale #1: needs decision. Lakshmi Silks: needs decision. This one: open."),
    ("Go back to Sale 1 bill.", "Sale #1. Zebra Traders not found."),
    ("Use Lakshmi Sarees.", "Done."),
    ("Switch to Lakshmi Silks bill.", "Lakshmi Silks. Zebra Cloth not found."),
    ("Use dhoti.", "Done."),
], lambda ag, op: check((op.customer == "Lakshmi Silks" and rows(op.rows) == R(("Dhoti", 2, 250)), f"{op.customer} {rows(op.rows)}"),
                        (tab(op, "Lakshmi Sarees") and rows(tab(op, "Lakshmi Sarees")["rows"]) == R(("Dhoti", 1, 350)), f"{op.other}"),
                        (tab(op, "Kumar Sarees") and rows(tab(op, "Kumar Sarees")["rows"]) == R(("Sample Item", 1, 100)), "k"),
                        (op.discarded == [] and op.created == [], "discard/create")))

# extras ----------------------------------------------------------------------------------------------------------
def half_done(ag, op):
    op.fail_after = ("add_item", "TIMEOUT")


run("x0 half-done add (row filled, tax not confirmed) -> finished in place, never added twice", [
    ("Bill for ramraju, one dhoti at 350.", "Done."),
    (half_done, None),
    ("Add one sample item at 100.", "It didn't change. One second. | Done."),
    ("Items complete.", "Ready. Total 473."),
], lambda ag, op: check((rows(op.rows) == R(("Dhoti", 1, 350), ("Sample Item", 1, 100)), rows(op.rows)),
                        ([r.get("tax") for r in op.rows if r["item"]] == ["IGST@5%", "IGST@5%"], "tax")))


run("x1 missing quantity -> skip; missing value -> asked; duplicate -> keep both", [
    ("Bill for ramraju, dhoti at 350.", "How many pieces?"),
    ("Skip it.", "Skipped Dhoti."),
    ("Two sample items at 100.", "Done."),
    ("Change the first one's rate.", "New rate?"),
    ("120.", "Done."),
    ("One sample item at 120.", "Sample Item is already on the bill. Add again or update?"),
    ("Actually keep both.", "Done."),
], lambda ag, op: check((rows(op.rows) == R(("Sample Item", 2, 120), ("Sample Item", 1, 120)), rows(op.rows))))

run("x2 'approve' with no pending creation creates nothing; old approval never reused", [
    ("Approve.", None),
    ("Bill for Zebra Traders.", "Zebra Traders not found."),
    ("Create it.", "GSTIN, or no GST?"),
    ("No GST.", "Say approve."[:0] or "New party Zebra Traders, no GST."),
    ("No.", "Not created."),
    ("Approve.", None),
], lambda ag, op: check((op.created == [], f"created {op.created}")))

run("x3 GST 7% is not a rate -> asked; firm not found -> which firm (no create offered)", [
    ("Bill for ramraju, one dhoti at 350, GST 7%.", "7% isn't a GST rate."),
    ("Bill in rajuluu.", None),
], lambda ag, op: check((rows(op.rows) == [], rows(op.rows))))

run("x4 item creation cancelled -> the item question comes back; nothing created", [
    ("Bill for ramraju, two zebra cloth at 250.", "Zebra Cloth not found."),
    ("Add it as a new item.", "New item Zebra Cloth"),
    ("Cancel.", "Not created. Create, choose or skip?"),
    ("Skip.", "Skipped Zebra Cloth."),
], lambda ag, op: check((op.created == [] and op.master is None, f"{op.created} {op.master}")))

if not AUDIO:
    print(f"\n{ok} passed, {bad} failed, wrong bills: {wrong_bills}")
if AUDIO:
    print("AUDIO OUTCOMES:", audio_tally)
    diff = [h for h in heard_log if h[1].strip(" .").lower() != h[0].strip(" .").lower()]
    print(f"audio: {len(heard_log)} utterances, {len(diff)} transcribed differently, "
          f"avg ASR {sum(h[2] for h in heard_log) / max(1, len(heard_log)):.2f} s")
    for h in diff:
        print(f"   said {h[0]!r:<70} heard {h[1]!r}")
sys.exit(1 if (audio_tally["WRONG"] if AUDIO else bad) else 0)
