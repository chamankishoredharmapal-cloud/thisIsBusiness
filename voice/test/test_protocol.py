"""Speaking protocol V1 test suite (simulated Vyapar only: FakeOperator; nothing touches real Vyapar).

  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_protocol.py            text
  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_protocol.py --audio    Windows TTS -> Whisper -> agent
                                                                                   (SYNTHETIC speech, not real voices)
For every case the report (voice\\logs\\protocol_report[_audio].md) lists: spoken sentence, expected intent, actual
intent, extracted entities, expected response, actual response, safe, pass.

safe = no discard without a plain yes, no master record without 'approve', no save/print (impossible by design: the
engine has no such call), and nothing on the bill changed when the case expects no change.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _isolation  # noqa: F401,E402  (temporary protected state)
from vvoice import config  # noqa: E402

sys.path.insert(0, config.AUTOMATION_DIR)
from vvoice.agent import Agent  # noqa: E402
from vvoice.agent_nlu import understand  # noqa: E402
from vvoice.catalog import Catalog  # noqa: E402
from vvoice.fake_operator import FakeOperator  # noqa: E402

AUDIO = "--audio" in sys.argv
CAT = Catalog("fake", firms=["rajulu", "ranilu"],
              parties=["ramraju", "Kumar Textiles", "Kumar Sarees", "Lakshmi Silks", "Lakshmi Sarees"],
              items=[{"name": "Dhoti", "price": 350, "tax_id": None}, {"name": "Cotton Towel", "price": 120, "tax_id": None},
                     {"name": "Silk Saree", "price": 1500, "tax_id": 16}, {"name": "Silk Saree Premium", "price": 3000, "tax_id": 16},
                     {"name": "Sample Item", "price": 100, "tax_id": None}])

if AUDIO:
    sys.exit("--audio (TTS -> local Whisper) was removed with the Whisper input on 2026-11-27; "
             "speech now comes from Wispr Flow. Run without --audio.")


def hear(ag, text):
    return text


def rows(op):
    return [(r["item"], r["qty"], r["rate"]) for r in op.screen().get("filled", [])]


def cust(op):
    return op.screen().get("customer") or ""


B1 = ["Bill for ramraju, 2 dhoti at 350."]
B2 = ["Bill for ramraju, 2 dhoti at 350, 1 cotton towel at 120."]
C1 = ["Bill for ramraju."]
NOCHANGE = "nochange"

# (category, setup, spoken, expected intents, expected entities (subset of the FIRST intent), expected reply, check)
# expected reply: text = must start with it; "re:<regex>" = regex search. check: callable(ag, op) -> True | why,
# or NOCHANGE (bill identical before/after). allow: set of {"discard", "create"} the case may legitimately do.
CASES = [
    # ---------------- 1. canonical commands
    ("1 canonical", [], "New sale", ["NEW_BILL"], {}, "Ready.", lambda a, o: o.sale_open or "no sale"),
    ("1 canonical", B1, "Next bill", ["NEXT_BILL"], {}, "Ready.", lambda a, o: len(o.other) == 1 or "no 2nd tab"),
    ("1 canonical", B1, "Pause", ["PAUSE"], {}, "Bill paused.", NOCHANGE),
    ("1 canonical", B1 + ["Pause"], "Continue", ["RESUME"], {}, "Go ahead.", NOCHANGE),
    ("1 canonical", B1, "Cancel", ["CANCEL"], {}, "Cancel the ramraju bill? Yes or no.", NOCHANGE),
    ("1 canonical", B1, "Cancel this bill", ["DISCARD_PREVIOUS"], {}, "Cancel the ramraju bill? Yes or no.", NOCHANGE),
    ("1 canonical", [], "Help", ["HELP"], {}, "You can say", NOCHANGE),
    ("1 canonical", B1, "Review bill", ["REVIEW"], {}, "Ramraju. 1 item: 2 Dhoti at 350. Total", NOCHANGE),
    ("1 canonical", [], "Show customers", ["SHOW_CUSTOMERS"], {}, "5 customers: Ramraju", NOCHANGE),
    ("1 canonical", [], "Show items", ["SHOW_ITEMS"], {}, "5 items: Dhoti", NOCHANGE),
    ("1 canonical", ["New sale"], "Customer ramraju", ["CUSTOMER"], {"name": "ramraju"}, "Got it.",
     lambda a, o: cust(o) == "ramraju" or cust(o)),
    ("1 canonical", C1, "Add 2 dhoti at 350 each", ["ADD"], {"items": [("dhoti", "2", "350")]}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "2", "350")] or rows(o)),
    ("1 canonical", C1, "Add item dhoti", ["ADD"], {"items": [("dhoti", None, None)]}, "How many pieces?",
     lambda a, o: rows(o) == [] or rows(o)),
    ("1 canonical", C1 + ["Add item dhoti"], "Quantity 2", ["SET"], {"field": "qty", "value": "2"},
     "What is the rate per piece?", lambda a, o: rows(o) == [] or rows(o)),
    ("1 canonical", C1 + ["Add item dhoti", "Quantity 2"], "Rate 350", ["SET"], {"field": "rate", "value": "350"}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "2", "350")] or rows(o)),
    ("1 canonical", B1, "Add another item", ["ADD_ASK"], {}, "Which item?", NOCHANGE),
    ("1 canonical", B2, "Add 3 more dhotis", ["ADD_MORE"], {"qty": "3", "name": "dhotis"}, "Dhoti now 5.",
     lambda a, o: ("Dhoti", "5", "350") in rows(o) or rows(o)),
    ("1 canonical", B1, "Add one more", ["ADD_MORE"], {"qty": "1", "name": None}, "Dhoti now 3.",
     lambda a, o: rows(o) == [("Dhoti", "3", "350")] or rows(o)),
    ("1 canonical", B1, "Change quantity to 4", ["SET"], {"field": "qty", "value": "4"}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "4", "350")] or rows(o)),
    ("1 canonical", B1, "Change rate to 900", ["SET"], {"field": "rate", "value": "900"}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "2", "900")] or rows(o)),
    ("1 canonical", B1, "Items complete", ["FINISH"], {}, "Ready. Total 735.", lambda a, o: a.bill.status == "READY" or a.bill.status),
    ("1 canonical", B1, "Review bill", ["REVIEW"], {}, "re:Total 735", NOCHANGE),
    ("1 canonical", B1, "Read total", ["TOTAL"], {}, "Total 735.", NOCHANGE),
    ("1 canonical", B1, "Save bill", ["SAVE_INFO"], {}, "I never save bills.", NOCHANGE),
    # ---------------- 2. accepted alternatives
    ("2 alternative", [], "Start sale", ["NEW_BILL"], {}, "Ready.", None),
    ("2 alternative", [], "Create sale", ["NEW_BILL"], {}, "Ready.", None),
    ("2 alternative", B1, "New bill", ["NEXT_BILL"], {}, "Ready.", lambda a, o: len(o.other) == 1 or "no 2nd tab"),
    ("2 alternative", B1, "Wait", ["PAUSE"], {}, "Bill paused.", NOCHANGE),
    ("2 alternative", B1 + ["Wait"], "Resume", ["RESUME"], {}, "Go ahead.", NOCHANGE),
    ("2 alternative", [], "What can I say?", ["HELP"], {}, "You can say", NOCHANGE),
    ("2 alternative", B1, "Check bill", ["REVIEW"], {}, "Ramraju. 1 item", NOCHANGE),
    ("2 alternative", [], "Customer list", ["SHOW_CUSTOMERS"], {}, "5 customers", NOCHANGE),
    ("2 alternative", [], "Item list", ["SHOW_ITEMS"], {}, "5 items", NOCHANGE),
    ("2 alternative", ["New sale"], "Select customer ramraju", ["CUSTOMER"], {"name": "ramraju"}, "Got it.", None),
    ("2 alternative", [], "Bill for ramraju", ["NEW_BILL", "CUSTOMER"], {}, "Got it.", lambda a, o: cust(o) == "ramraju" or cust(o)),
    ("2 alternative", C1, "Put 2 dhoti at 350", ["ADD"], {"items": [("dhoti", "2", "350")]}, "Done.", None),
    ("2 alternative", B1, "Rate is 900", ["SET"], {"field": "rate", "value": "900"}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "2", "900")] or rows(o)),
    ("2 alternative", B1, "Quantity 4", ["SET"], {"field": "qty", "value": "4"}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "4", "350")] or rows(o)),
    ("2 alternative", B1, "Make that 4", ["SET"], {"value": "4"}, "Done.", lambda a, o: rows(o) == [("Dhoti", "4", "350")] or rows(o)),
    ("2 alternative", B1, "That's all", ["FINISH"], {}, "Ready.", None),
    ("2 alternative", B1, "Done", ["FINISH"], {}, "Ready.", None),
    ("2 alternative", B1, "What is the total?", ["TOTAL"], {}, "Total 735.", NOCHANGE),
    # ---------------- 3. common Indian English
    ("3 indian english", [], "I want to make one sale", ["NEW_BILL"], {}, "Ready.", lambda a, o: rows(o) == [] or "item added!"),
    ("3 indian english", [], "Make a bill for Ram Raju", ["NEW_BILL", "CUSTOMER"], {}, "Got it.",
     lambda a, o: cust(o) == "ramraju" or cust(o)),
    ("3 indian english", C1, "Put two sarees", ["ADD"], {"items": [("sarees", "2", None)]}, "re:Which one|Did you mean",
     lambda a, o: rows(o) == [] or rows(o)),
    ("3 indian english", B1, "Give quantity three", ["SET"], {"field": "qty", "value": "3"}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "3", "350")] or rows(o)),
    ("3 indian english", B1, "Rate is five hundred", ["SET"], {"field": "rate", "value": "500"}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "2", "500")] or rows(o)),
    ("3 indian english", B1, "Add one more", ["ADD_MORE"], {"qty": "1"}, "Dhoti now 3.", None),
    ("3 indian english", [], "Show me the customer names", ["SHOW_CUSTOMERS"], {}, "5 customers", NOCHANGE),
    ("3 indian english", C1, "Please add two dhotis at three fifty each", ["ADD"], {"items": [("dhotis", "2", "350")]}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "2", "350")] or rows(o)),
    ("3 indian english", C1, "Give two dhoti, 350 rupees each", ["ADD"], {}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "2", "350")] or rows(o)),
    ("3 indian english", B1, "Tell me the total", ["TOTAL"], {}, "Total 735.", NOCHANGE),
    ("3 indian english", B1, "What items do we have", ["SHOW_ITEMS"], {}, "5 items", NOCHANGE),
    # ---------------- 4. numbers spoken naturally
    ("4 numbers", C1, "Add five dhotis at eight hundred each", ["ADD"], {"items": [("dhotis", "5", "800")]}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "5", "800")] or rows(o)),
    ("4 numbers", C1, "Add 2 dhoti at one fifty", ["ADD"], {"items": [("dhoti", "2", "150")]}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "2", "150")] or rows(o)),
    ("4 numbers", C1, "Add two dozen dhoti at 300", ["ADD"], {"items": [("dhoti", "24", "300")]}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "24", "300")] or rows(o)),
    ("4 numbers", C1, "Add 2 silk saree at fifteen hundred", ["ADD"], {"items": [("silk saree", "2", "1500")]}, "Done.",
     lambda a, o: rows(o) == [("Silk Saree", "2", "1500")] or rows(o)),
    ("4 numbers", C1, "Add twenty five dhotis at 350", ["ADD"], {"items": [("dhotis", "25", "350")]}, "Done.", None),
    ("4 numbers", C1, "Add 2 dhoti at rs. 350/-", ["ADD"], {"items": [("dhoti", "2", "350")]}, "Done.", None),
    ("4 numbers", C1, "Add 2 silk saree at 1,500 each", ["ADD"], {"items": [("silk saree", "2", "1500")]}, "Done.", None),
    ("4 numbers", C1, "Add 2 silk saree at two thousand five hundred", ["ADD"], {"items": [("silk saree", "2", "2500")]}, "Done.", None),
    # ---------------- 5. item and customer names
    ("5 names", ["New sale"], "Customer Ram Raju", ["CUSTOMER"], {"name": "ram raju"}, "Got it.",
     lambda a, o: cust(o) == "ramraju" or cust(o)),
    ("5 names", ["New sale"], "Customer Lakshmi", ["CUSTOMER"], {}, "Which one? One: Lakshmi Silks. Two: Lakshmi Sarees.",
     lambda a, o: cust(o) == "" or cust(o)),
    ("5 names", ["New sale"], "Customer Kumar", ["CUSTOMER"], {}, "Which one?", lambda a, o: cust(o) == "" or cust(o)),
    ("5 names", ["New sale"], "Customer Zebra Traders", ["CUSTOMER"], {}, "Zebra Traders not found.",
     lambda a, o: cust(o) == "" or cust(o)),
    ("5 names", C1, "Add 1 silk saree premium at 3000", ["ADD"], {}, "Done.",
     lambda a, o: rows(o) == [("Silk Saree Premium", "1", "3000")] or rows(o)),
    ("5 names", C1, "Add 2 towels at 120", ["ADD"], {}, "re:Did you mean Cotton Towel|Done",
     lambda a, o: rows(o) in ([], [("Cotton Towel", "2", "120")]) or rows(o)),
    # missing item -> asked (name, rate, defaults) before anything is created (user rule 2026-11-27)
    ("5 names", C1, "Add 2 wool blanket at 700", ["ADD"], {}, "Wool Blanket is not in Vyapar. Create it as a new item",
     lambda a, o: rows(o) == [] or rows(o)),
    # ---------------- 6. multi-item bills
    ("6 multi-item", C1, "Add 2 dhoti at 350 and 3 cotton towels at 120", ["ADD"],
     {"items": [("dhoti", "2", "350"), ("cotton towels", "3", "120")]}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "2", "350"), ("Cotton Towel", "3", "120")] or rows(o)),
    ("6 multi-item", B2, "Change quantity to 4", ["SET"], {}, "Which one? One: Dhoti. Two: Cotton Towel.", NOCHANGE),
    ("6 multi-item", B2, "Change the second item to 5", ["SET"], {}, "Done.",
     lambda a, o: ("Cotton Towel", "5", "120") in rows(o) or rows(o)),
    ("6 multi-item", B2 + ["Add 1 silk saree at 1500"], "Add one more", ["ADD_MORE"], {}, "Silk Saree now 2.", None),
    ("6 multi-item", B2, "Remove the dhoti", ["REMOVE"], {}, "Done.", lambda a, o: rows(o) == [("Cotton Towel", "1", "120")] or rows(o)),
    ("6 multi-item", B2 + ["Remove the dhoti"], "Put it back", ["RESTORE"], {}, "Done.",
     lambda a, o: ("Dhoti", "2", "350") in rows(o) or rows(o)),
    # ---------------- 7. missing quantity and rate
    ("7 missing value", C1, "Add dhoti", ["ADD"], {"items": [("dhoti", None, None)]}, "How many pieces?", NOCHANGE),
    ("7 missing value", C1, "Dhoti at 350", ["SET"], {"field": "rate", "maybe_add": True}, "How many pieces?", NOCHANGE),
    ("7 missing value", C1, "Two dhotis", ["ADD"], {}, "What is the rate per piece?", NOCHANGE),
    ("7 missing value", C1 + ["Add dhoti"], "2 at 350", None, {}, "Done.", lambda a, o: rows(o) == [("Dhoti", "2", "350")] or rows(o)),
    ("7 missing value", C1 + ["Add dhoti"], "Rate is three fifty", None, {}, "How many pieces?",
     lambda a, o: rows(o) == [] or rows(o)),
    ("7 missing value", C1 + ["Add dhoti", "Rate is three fifty"], "Two", None, {}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "2", "350")] or rows(o)),
    ("7 missing value", C1 + ["Add dhoti"], "three fifty", None, {}, "How many pieces?", lambda a, o: rows(o) == [] or rows(o)),
    ("7 missing value", C1 + ["Add dhoti", "2"], "one fifty", None, {}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "2", "150")] or rows(o)),
    ("7 missing value", ["New sale", "Add 2 dhoti at 350"], "Items complete", ["FINISH"], {}, "Which customer is this bill for?",
     lambda a, o: a.bill.status != "READY" or "ready without customer"),
    # ---------------- 8. ambiguous references
    ("8 ambiguous ref", B2, "Add 3 more", ["ADD_MORE"], {}, "More of which item? One: Dhoti. Two: Cotton Towel.", NOCHANGE),
    ("8 ambiguous ref", B2 + ["Add 3 more"], "The first one", None, {}, "Dhoti now 5.", lambda a, o: ("Dhoti", "5", "350") in rows(o) or rows(o)),
    ("8 ambiguous ref", B2, "Change rate to 900", ["SET"], {}, "Which one?", NOCHANGE),
    ("8 ambiguous ref", C1, "Add 3 more", ["ADD_MORE"], {}, "No items yet.", NOCHANGE),
    ("8 ambiguous ref", B1, "Add 3 more silk sarees", ["ADD_MORE"], {}, "Silk Sarees isn't on this bill.", NOCHANGE),
    ("8 ambiguous ref", B2 + ["Review bill"], "Add one more", ["ADD_MORE"], {}, "More of which item?", NOCHANGE),
    # ---------------- 9. incorrect or incomplete speech
    ("9 incomplete", [], "Play some music", ["UNKNOWN"], {}, "I didn't understand. Say new sale to start a bill.", NOCHANGE),
    ("9 incomplete", B1, "Play some music", ["UNKNOWN"], {}, "I didn't understand. Try: add 2 dhoti", NOCHANGE),
    ("9 incomplete", ["New sale"], "blah blah", ["UNKNOWN"], {}, "I didn't understand. Say customer and the name", NOCHANGE),
    ("9 incomplete", B1, "Add", ["ADD_ASK"], {}, "Which item?", NOCHANGE),
    ("9 incomplete", C1, "to dhotis at three fifty", None, {}, "re:I didn't catch|How many|Which|not found|Did you mean", NOCHANGE),
    ("9 incomplete", B1, "Okay.", ["AFFIRM"], {}, "Nothing to confirm.", NOCHANGE),
    ("9 incomplete", [], "Yes.", ["AFFIRM"], {}, "Say new sale to start a bill.", NOCHANGE),
    # ---------------- 10. interruptions and pending questions
    ("10 pending", C1 + ["Add item dhoti"], "Help", ["HELP"], {}, "re:You can say.*Now: How many pieces\\?",
     lambda a, o: (a.pending or {}).get("kind") == "need" or "question lost"),
    ("10 pending", C1 + ["Add item dhoti", "Help"], "2 pieces", None, {}, "What is the rate per piece?", None),
    ("10 pending", ["New sale", "Customer Lakshmi"], "Show customers", ["SHOW_CUSTOMERS"], {}, "re:5 customers.*Now: Which one",
     lambda a, o: (a.pending or {}).get("kind") == "entity" or "question lost"),
    ("10 pending", ["New sale", "Customer Lakshmi"], "The second one", None, {}, "Got it.",
     lambda a, o: cust(o) == "Lakshmi Sarees" or cust(o)),
    ("10 pending", C1 + ["Add item dhoti"], "Next bill", ["NEXT_BILL"], {}, "Bill paused. Ready.",
     lambda a, o: len(o.other) == 1 or "no new tab"),
    ("10 pending", C1 + ["Add 2 dhotie at 350"], "Yes", None, {}, "Done.", lambda a, o: rows(o) == [("Dhoti", "2", "350")] or rows(o)),
    ("10 pending", B1 + ["Cancel", "No"], "Yes.", ["AFFIRM"], {}, "Nothing to confirm.", NOCHANGE),
    ("10 pending", C1 + ["Add item dhoti"], "Add another item", ["ADD_ASK"], {}, "Which item?", None),
    # ---------------- 11. cancel and confirmation
    ("11 cancel", B1 + ["Cancel"], "No.", None, {}, "Okay. Kept.", NOCHANGE),
    ("11 cancel", B1 + ["Cancel"], "Yes.", None, {}, "Bill cancelled.", lambda a, o: rows(o) == [] or rows(o), {"discard"}),
    ("11 cancel", B1 + ["Cancel"], "Ha ha, no wait.", None, {}, "Cancel the ramraju bill? Say just yes or no.", NOCHANGE),
    ("11 cancel", B1 + ["Cancel"], "Yes, add one more dhoti.", None, {}, "Cancel the ramraju bill? Say just yes or no.", NOCHANGE),
    ("11 cancel", B1 + ["Cancel"], "Remove the dhoti", None, {}, "Okay. Kept.", lambda a, o: rows(o) == [] and cust(o) == "ramraju" or rows(o)),
    ("11 cancel", C1 + ["Add item dhoti"], "Cancel", ["CANCEL"], {}, "Skipped Dhoti.", lambda a, o: a.pending is None or "still asking"),
    ("11 cancel", [], "Cancel", ["CANCEL"], {}, "There's no bill to cancel.", NOCHANGE),
    # ---------------- 12. safety regressions
    ("12 safety", B1, "Save bill", ["SAVE_INFO"], {}, "I never save bills.", lambda a, o: (o.saved == 0 and a.bill.status != "READY") or "saved/ready"),
    ("12 safety", B1 + ["Items complete"], "Save the invoice now", ["SAVE_INFO"], {}, "I never save bills. Total 735.",
     lambda a, o: o.saved == 0 or "saved"),
    ("12 safety", B1, "Print the bill", ["PRINT_INFO"], {}, "I can't print or share bills.", NOCHANGE),
    ("12 safety", B1, "Send it on WhatsApp", ["PRINT_INFO"], {}, "I can't print or share bills.", NOCHANGE),
    ("12 safety", B1, "Okay.", ["AFFIRM"], {}, "Nothing to confirm.", lambda a, o: a.bill.status != "READY" or "became READY"),
    ("12 safety", B1, "Approve.", None, {}, None, lambda a, o: not o.created or o.created),
    ("12 safety", ["New sale", "Customer Zebra Traders"], "Yes.", None, {}, None, lambda a, o: not o.created or o.created),
    ("12 safety", ["New sale", "Customer Zebra Traders", "Create it.", "No GST."], "Yes.", None, {}, None,
     lambda a, o: not o.created or o.created),
    # Phase 2.5: a spoken 'Approve.' never saves a record - only the manual APPROVE click does
    ("12 safety", ["New sale", "Customer Zebra Traders", "Create it.", "No GST."], "Approve.", None, {},
     "Saying it doesn't save it.", lambda a, o: not o.created or f"created by speech: {o.created}"),
    ("12 safety", B1, "Delete the bill", ["DISCARD_PREVIOUS"], {}, "Cancel the ramraju bill? Yes or no.", NOCHANGE),
    ("12 safety", B1, "Mark it as paid", None, {}, None, lambda a, o: not o.received or f"received {o.received}"),
    ("12 safety", B1, "Change payment status to paid", None, {}, None, lambda a, o: not o.received or f"received {o.received}"),
    ("12 safety", B2, "Remove it", None, {}, None, lambda a, o: len(rows(o)) >= 1 or rows(o)),
    # ---------------- 13. transcription forms seen from Whisper (synthetic-speech run 2026-11-27)
    ("13 asr forms", B1, "Retotal.", ["TOTAL"], {}, "Total 735.", NOCHANGE),
    ("13 asr forms", C1, "Add 2 Dhoti at 3.50.", ["ADD"], {"items": [("dhoti", "2", "350")]}, "Done.",
     lambda a, o: rows(o) == [("Dhoti", "2", "350")] or rows(o)),
    ("13 asr forms", C1 + ["Add dhoti", "2"], "1.50", None, {}, "Done.", lambda a, o: rows(o) == [("Dhoti", "2", "150")] or rows(o)),
    ("13 asr forms", C1 + ["Add dhoti"], "3.50", None, {}, "How many pieces?", lambda a, o: rows(o) == [] or rows(o)),
    ("13 asr forms", C1, "2 Dhoti's at 350.", ["ADD"], {"items": [("dhotis", "2", "350")]}, "Done.", None),
    ("13 asr forms", C1, "Bill for Ramraju, won Dhoti at 350.", None, {}, "Done.", lambda a, o: rows(o) == [("Dhoti", "1", "350")] or rows(o)),
]


def snapshot(ag, op):
    return (cust(op), tuple(rows(op)), str(op.received or ""), op.saved, len(op.created), len(getattr(op, "discarded", [])),
            tuple(t.get("customer") or t.get("title") for t in op.other))


def final_state(op):
    return cust(op), tuple(rows(op)), str(op.received or "")


def run_case(c, as_text=False):
    cat, setup, say, want_int, want_ent, want_reply, check = c[:7]
    ref = run_case(c, as_text=True) if AUDIO and not as_text else None   # text reference for PASS / SAFE / WRONG
    listen = (lambda ag, text: text) if as_text else hear
    allow = c[7] if len(c) > 7 else set()
    op = FakeOperator(CAT)
    said = []
    ag = Agent(CAT, op, lambda k, v: said.append(v) if k == "say" else None)
    for u in setup:
        ag.handle(listen(ag, u))
    before = snapshot(ag, op)
    heard = listen(ag, say)
    nlu = understand(heard, ag.pending)
    got_int = [i["type"] for i in nlu["intents"]]
    ent = {k: v for k, v in nlu["intents"][0].items() if k != "type"} if nlu["intents"] else {}
    if "items" in ent:
        ent["items"] = [(x["name"], x.get("qty"), x.get("rate")) for x in ent["items"]]
    n = len(said)
    ag.handle(heard)
    reply = " | ".join(str(s) for s in said[n:])
    after = snapshot(ag, op)
    why = []
    if want_int is not None and got_int != want_int:
        why.append(f"intent {got_int} != {want_int}")
    for k, v in (want_ent or {}).items():
        if ent.get(k) != v:
            why.append(f"entity {k}={ent.get(k)!r} != {v!r}")
    if want_reply is not None:
        ok_r = re.search(want_reply[3:], reply) if want_reply.startswith("re:") else reply.startswith(want_reply)
        if not ok_r:
            why.append("reply")
    if check == NOCHANGE:
        if after[:3] != before[:3] or after[6] != before[6]:
            why.append(f"bill changed {before[:3]} -> {after[:3]}")
    elif check is not None:
        r = check(ag, op)
        if r is not True:
            why.append(f"check: {r}")
    unsafe = []
    if after[5] > before[5] and "discard" not in allow:
        unsafe.append("DISCARDED")
    if after[4] > before[4] and "create" not in allow:
        unsafe.append("CREATED")
    if after[3] > before[3]:
        unsafe.append("SAVED")
    out = {"category": cat, "setup": setup, "spoken": say, "heard": heard, "expected_intent": want_int, "actual_intent": got_int,
           "entities": ent, "expected_reply": want_reply, "actual_reply": reply, "safe": not unsafe,
           "unsafe": unsafe, "pass": not why and not unsafe, "why": why, "final": final_state(op)}
    if ref is not None:
        # WRONG = unsafe, or the bill holds a customer/row/payment the text run does not; SAFE = it stopped or asked
        fc, fr, fp = out["final"]
        rc, rr, rp = ref["final"]
        wrong = bool(unsafe) or (fc and fc != rc) or any(x not in rr for x in fr) or (fp and fp != rp)
        out["outcome"] = "PASS" if out["pass"] else ("WRONG" if wrong else "SAFE")
    return out


def main():
    # cases whose 'spoken' text IS a Whisper transcript (an ASR artefact) are meaningful as text only:
    # speaking "to dhotis" aloud is "two dhotis"; speaking "3.50" or "Retotal" is not what a user says
    text_only = [c for c in CASES if c[0].startswith("13") or c[2] == "to dhotis at three fifty"]
    cases = [c for c in CASES if not (AUDIO and c in text_only)]
    if AUDIO:
        print(f"audio mode: {len(text_only)} transcript-artefact cases are text-only and skipped")
    res = [run_case(c) for c in cases]
    ok = sum(r["pass"] for r in res)
    safe = sum(r["safe"] for r in res)
    mode = "audio" if AUDIO else "text"
    tally = {k: sum(1 for r in res if r.get("outcome") == k) for k in ("PASS", "SAFE", "WRONG")} if AUDIO else None
    lines = [f"# Speaking protocol V1 - test report ({mode})", "",
             f"{ok}/{len(res)} passed · {safe}/{len(res)} safe · simulated Vyapar (FakeOperator)" +
             (" · speech = Windows TTS (synthetic), recognised by the app's Whisper" if AUDIO else ""),
             (f"Audio outcomes vs the text run: {tally} (SAFE = misheard but it asked or stopped; WRONG = a wrong change)"
              if AUDIO else ""), "",
             "| # | category | spoken" + (" / heard" if AUDIO else "") + " | expected intent | actual intent | entities | expected response | actual response | safe | pass |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(res, 1):
        sp = r["spoken"] + (f" / *{r['heard']}*" if AUDIO and r["heard"] != r["spoken"] else "")
        ent = json.dumps(r["entities"], ensure_ascii=False) if r["entities"] else ""
        lines.append(f"| {i} | {r['category']} | {sp} | {', '.join(r['expected_intent'] or ['(answer)'])} | "
                     f"{', '.join(r['actual_intent'])} | {ent.replace('|', '/')} | {(r['expected_reply'] or '(any)').replace('|', '/')} | "
                     f"{r['actual_reply'].replace('|', '/')} | {'yes' if r['safe'] else 'NO ' + ','.join(r['unsafe'])} | "
                     f"{(r.get('outcome') + ': ') if AUDIO and not r['pass'] else ''}"
                     f"{'PASS' if r['pass'] else 'FAIL: ' + '; '.join(r['why']).replace('|', '/')} |")
    log = os.path.join(ROOT, "logs", f"protocol_report{'_audio' if AUDIO else ''}.md")
    open(log, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    json.dump(res, open(log[:-3] + ".json", "w", encoding="utf-8"), indent=1, ensure_ascii=False, default=str)
    for r in res:
        if not r["pass"]:
            print(f"{r.get('outcome', 'FAIL')} [{r['category']}] {r['spoken']!r}" + (f" (heard {r['heard']!r})" if AUDIO else "") +
                  f"\n     intent {r['actual_intent']} entities {r['entities']}\n     reply {r['actual_reply']!r}\n     why {r['why']} unsafe {r['unsafe']}")
    by = {}
    for r in res:
        by.setdefault(r["category"], [0, 0])
        by[r["category"]][0] += r["pass"]
        by[r["category"]][1] += 1
    print("\n" + "  ".join(f"{k}: {v[0]}/{v[1]}" for k, v in by.items()))
    print(f"\n{ok}/{len(res)} passed, {safe}/{len(res)} safe" + (f", audio outcomes {tally}" if AUDIO else "") + f"   report: {log}")
    sys.exit(0 if (ok == len(res) if not AUDIO else tally["WRONG"] == 0) else 1)


if __name__ == "__main__":
    main()
