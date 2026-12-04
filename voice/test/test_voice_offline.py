"""Offline tests for numbers, parser, validation and the dialogue session (no microphone, no Vyapar).
  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_voice_offline.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _isolation  # noqa: F401,E402  (temporary protected state)
from vvoice.catalog import Catalog  # noqa: E402
from vvoice.numbers import words_to_digits as w  # noqa: E402
from vvoice.parser import parse  # noqa: E402
from vvoice.session import Session  # noqa: E402
from vvoice import validate  # noqa: E402

ok = bad = 0


def check(name, got, want):
    global ok, bad
    if got == want:
        ok += 1
    else:
        bad += 1
        print(f"FAIL {name}: got {got!r} want {want!r}")


# realistic catalog with confusable names
CAT = Catalog("fake", firms=["Sai Anjana Sarees", "rajulu", "ranilu"],
              parties=["Rajesh", "Rajesh Kumar", "Ramesh", "ramraju", "Suresh Traders", "suresh traders"],
              items=[{"name": "DOD sarees", "price": 1500, "tax_id": None}, {"name": "Sample Item", "price": 100, "tax_id": None},
                     {"name": "2D sarees", "price": 900, "tax_id": None}, {"name": "Silk Saree", "price": 2000, "tax_id": 3},
                     {"name": "Silk Sarees Premium", "price": 3000, "tax_id": None}])

# ---- numbers
check("num 25", w("twenty five"), "25")
check("num 1500", w("fifteen hundred"), "1500")
check("num 2500", w("two thousand five hundred"), "2500")
check("num and-each", w("one hundred and fifty each"), "150 each")
check("num and-separator", w("fifteen hundred each and five sample items"), "1500 each and 5 sample items")
check("num lakh", w("one lakh"), "100000")
check("num 2d", w("ten 2d sarees"), "10 2d sarees")

# ---- parser
r = parse("Create a sale for Rajesh in Sai Anjana Sarees. Twenty DOD sarees at fifteen hundred each and five sample "
          "items at nine hundred each. No payment received.")
check("ex company", r.company, "sai anjana sarees")
check("ex customer", r.customer, "rajesh")
check("ex items", [(i["name"], i["qty"], i["rate"]) for i in r.items], [("dod sarees", "20", "1500"), ("sample items", "5", "900")])
check("ex payment", r.payment, {"received": 0, "type": None})
check("ex new", r.new_sale, True)
r = parse("sale for ramraju in rajulu, twenty sample items at 100 each, make that twenty five, not twenty")
check("inline make-that", r.items[0]["qty"], "25")
r = parse("sale for ramraju in rajulu 3 sample items at 150, sorry 120")
check("inline sorry", r.items[0]["rate"], "120")
r = parse("bill to Ram Raju company rajulu. Sample item quantity 3 rate 100. also 2 D.O.D. sarees at $1,500 each. paid 500 in cash")
check("name-first item", [(i["name"], i["qty"], i["rate"]) for i in r.items], [("sample item", "3", "100"), ("dod sarees", "2", "1500")])
check("payment amount+type", r.payment, {"received": "500", "type": "Cash"})
check("full UPI", parse("fully paid by upi").payment, {"received": "full", "type": "UPI"})
check("followup corr", parse("make that 25 not 20").corrections, [{"old": "20", "new": "25", "field": None, "item": None}])
check("field corr", parse("change the rate of sample item to 150").corrections,
      [{"old": None, "new": "150", "field": "rate", "item": "sample item"}])
r = parse("create a sale in rajulu for ramraju 2 sample items at 100 each and ten 2D sarees at 900")
check("order company-first", (r.company, r.customer, [(i["name"], i["qty"], i["rate"]) for i in r.items]),
      ("rajulu", "ramraju", [("sample items", "2", "100"), ("2d sarees", "10", "900")]))
r = parse("new bill for ramraju. 5 sample items")
check("missing rate", (r.items[0]["qty"], r.items[0]["rate"]), ("5", None))

# ---- validation
check("exact", validate.match("rajesh", CAT.parties)["status"], "EXACT")
check("normalized spaces", validate.match("ram raju", CAT.parties)["match"], "ramraju")
check("normalized plural", validate.match("sample items", CAT.item_names)["match"], "Sample Item")
check("dod plural", validate.match("dod saree", CAT.item_names)["match"], "DOD sarees")
check("dup exact -> ambiguous", validate.match("suresh traders", CAT.parties)["status"], "AMBIGUOUS")
check("asr error -> confirm", validate.match("ramesj", CAT.parties)["status"] in ("CONFIRM", "AMBIGUOUS"), True)
check("partial -> not silently", validate.match("silk", CAT.item_names)["status"], "AMBIGUOUS")
check("unknown", validate.match("zebra", CAT.parties)["status"], "NOT_FOUND")

# ---- dialogue: complete in one go
s = Session(CAT)
o = s.handle("Create a sale for Rajesh in Sai Anjana Sarees. Twenty DOD sarees at fifteen hundred each and five sample "
             "items at nine hundred each. No payment received.")
check("one-shot ready", o["ready"], True)
inv = s.invoice_json()
check("json", inv, {"company": "Sai Anjana Sarees", "customer": "Rajesh",
                    "items": [{"name": "DOD sarees", "quantity": 20, "rate": 1500}, {"name": "Sample Item", "quantity": 5, "rate": 900}],
                    "payment": {"received": 0, "type": None}})
o = s.handle("make that twenty five not twenty")
check("followup correction", s.invoice_json()["items"][0]["quantity"], 25)
o = s.handle("change the rate of sample item to 950")
check("field correction", s.invoice_json()["items"][1]["rate"], 950)
o = s.handle("yes")
check("confirm -> RUN", o["action"], "RUN")

# ---- dialogue: incomplete -> questions
s = Session(CAT)
o = s.handle("new bill for ramraju. 5 sample items")
check("asks company", o["question"]["field"], "company")
check("offers firms", o["question"]["options"][:2], ["Sai Anjana Sarees", "rajulu"])
o = s.handle("second")
check("picked firm", s.draft["company"]["value"], "rajulu")
check("asks rate", o["question"]["field"], ("item", 0, "rate"))
o = s.handle("one hundred")
check("rate filled", s.draft["items"][0]["rate"], "100")
check("ready after answers", o["ready"], True)
check("yes runs", s.handle("go ahead")["action"], "RUN")

# ---- ambiguity / confirmation / not found
s = Session(CAT)
o = s.handle("sale for ramesj in rajulu 2 sample items at 100")
check("confirm asked", o["question"]["kind"] in ("CONFIRM", "CHOOSE"), True)
check("not ready while unconfirmed", o["ready"], False)
check("yes alone does not run", s.handle("yes")["action"] if o["question"]["kind"] == "CHOOSE" else "skip", None if o["question"]["kind"] == "CHOOSE" else "skip")
s = Session(CAT)
o = s.handle("sale for suresh traders in rajulu 2 sample items at 100")
check("duplicate party -> choose", o["question"]["kind"], "CHOOSE")
o = s.handle("zebra")
check("garbage answer -> not ready", s.ready(), False)
s = Session(CAT)
o = s.handle("sale for zebra in rajulu 2 sample items at 100")
check("not found asks again", o["question"]["text"].startswith("I could not find customer"), True)
o = s.handle("ramraju")
check("answered name", s.draft["customer"]["value"], "ramraju")
check("unknown company", Session(CAT).handle("sale for ramraju in xyz traders 1 sample item at 100")["question"]["field"], "company")
s = Session(CAT)
s.handle("sale for ramraju in rajulu 2 sample items at 100 and 1 silk at 2000")
check("partial item name not chosen", s.ready(), False)
check("cancel resets", Session(CAT).handle("cancel")["action"], "RESET")
s = Session(CAT)
o = s.handle("sale for ramraju in rajulu 2 sample items at 100. received 5000")
check("overpayment asked", o["question"]["field"], "payment")

# ---- real-speech regressions (2026-11-25 recordings)
r = parse("100 rupees each. 100 rupees each. 100 rupees each. Sample Item 10, 100 rupees each.")
check("whisper repeat + item-first order", [(i["name"], i["qty"], i["rate"]) for i in r.items], [("sample item", "10", "100")])
check("spoken tax noted", any("Tax on a bill" in n for n in parse("sale for ramraju 2 sample items at 100. gst 5%").notes), True)
s = Session(CAT)
s.handle("new bill for ramraju. 5 sample items at 100")
o = s.handle("As per my name is Rajulu")
check("lead-in trimmed", s.draft["company"]["value"], "rajulu")

print(f"{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
