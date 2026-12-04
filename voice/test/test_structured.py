"""Structured interpretation regression suite - EXACT structured output for every sentence (no Vyapar).

  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_structured.py

Each case: transcript (as Wispr writes it) -> the structured result the agent acts on, after the catalog-aware
customer/item separation:  customer, [(item name, qty, rate)], unclear (= nothing may be executed, a question is
asked), new_bill.  Categories: the 8 real failing transcripts (verbatim, 2026-11-27 logs), 20 quantity/rate
orderings, 30 multi-item sentences, 15 long customer/item names, 15 ambiguous/incomplete, 15 corrections.
The ordering cases are also run through the agent on a simulated Vyapar: identical bill rows every time.
Report: voice\\logs\\structured_report.md
"""
import json
import os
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
from vvoice.speech import clean_transcript  # noqa: E402

PARTIES = ["ramraju", "Sita Mahalakshmi", "Sri Venkateswara Textiles", "Lakshmi Narasimha Silk House",
           "VT Kumar Textiles"]
ITEMS = ["Sample Item", "DOD Sarees", "Cotton Towel", "Dhoti", "Brocade Lot Sarees", "Silk Shawl",
         "Kanchipuram Pure Silk Saree with Zari Border", "Devori Sarees"]
CAT = Catalog("structured", firms=["rajulu"], parties=PARTIES,
              items=[{"name": n, "price": 100, "tax_id": None} for n in ITEMS])
_agent = Agent(CAT, FakeOperator(CAT), lambda k, v: None)


def structure(text, cat_agent=_agent):
    nlu = understand(clean_transcript(text)[0])
    cat_agent._structure(nlu)
    cust = next((i["name"] for i in nlu["intents"] if i["type"] == "CUSTOMER"), None)
    items = [(x.get("name"), x.get("qty"), x.get("rate")) for i in nlu["intents"] if i["type"] == "ADD"
             for x in i["items"]]
    return {"customer": cust, "items": items, "unclear": bool(nlu["unclear"]),
            "new_bill": any(i["type"] == "NEW_BILL" for i in nlu["intents"]),
            "other": [i for i in nlu["intents"] if i["type"] not in ("CUSTOMER", "ADD", "NEW_BILL")]}


ok = bad = 0
REPORT = []


def check(cat, text, got, want):
    global ok, bad
    good = all(got.get(k) == v for k, v in want.items())
    ok += good
    bad += not good
    if not good:
        print(f"FAIL [{cat}] {text!r}\n     got  {json.dumps({k: got.get(k) for k in want})}\n     want {json.dumps(want)}")
    REPORT.append((cat, text, good, {k: got.get(k) for k in want}))


def S(text, cat, customer="-", items="-", unclear=False, new_bill=None, other=None):
    want = {"unclear": unclear}
    if customer != "-":
        want["customer"] = customer
    if items != "-":
        want["items"] = items
    if new_bill is not None:
        want["new_bill"] = new_bill
    got = structure(text)
    if other is not None:
        got_other = [{k: v for k, v in o.items() if k in other[i]} if i < len(other) else o
                     for i, o in enumerate(got["other"])]
        want["other"] = other
        got = dict(got, other=got_other)
    check(cat, text, got, want)
    return got


# ------------------------------------------------------------------ A. the real failing transcripts, verbatim
R = "real"
S("Create a sale for Ramaraju: 50 sample pieces, sample item, ₹500 each. ", R, "ramaraju", [("sample item", "50", "500")],
  new_bill=True)
S("Add a new sale for Sita Mahalakshmi series DOD sarees: 500 pieces, ₹2 each. ", R, "sita mahalakshmi",
  [("series dod sarees", "500", "2")], new_bill=True)
S("Okay add a bill for Ram Raju, Devori sarees, 500 pieces, ₹2 per piece. ", R, "ram raju", [("devori sarees", "500", "2")])
S("Add a new sale: Ramraju, DOD sarees, ₹500 each, 20 pieces. ", R, "ramraju", [("dod sarees", "20", "500")], new_bill=True)
S("Create the item Devoti sarees and then create the sale: Ramraju Devoti sarees, ₹500 per piece, 20 pieces. ", R,
  "ramraju", [("devoti sarees", "20", "500")], new_bill=True)
S("Create sale: Ramraju brocade lot sarees, 50 pieces, 650 pieces, ₹650 per piece. ", R, "ramraju",
  unclear=True)                                                   # two quantities: asked, never chosen
S("50 pieces of sam ", R, None, [("sam", "50", None)])           # rate missing: asked; creation needs a yes
S("Creative news sale for tomorrow: 20 sarees, ₹1,100 a piece ", R, None, unclear=True)   # junk words + time: asked

# ------------------------------------------------------------------ B. 20 quantity / rate orderings (same result)
O = "ordering"
DOD = [("dod sarees", "20", "500")]
ORDERINGS = [
    "20 DOD sarees at 500 rupees each.", "DOD sarees, 20 pieces, 500 rupees per piece.",
    "Add 20 pieces of DOD sarees, rate 500.", "DOD sarees 500 rupees, quantity 20.",
    "DOD sarees, ₹500 each, 20 pieces.", "20 pieces DOD sarees at ₹500.", "DOD sarees quantity 20 rate 500.",
    "DOD sarees, rate 500, quantity 20.", "Give 20 DOD sarees, 500 each.", "Put DOD sarees 20 pieces at 500.",
    "DOD sarees: 20 pcs @ 500.", "20 nos DOD sarees at 500 each.", "DOD sarees twenty pieces five hundred rupees each.",
    "DOD sarees, ₹500 per piece, 20 pieces.", "Add DOD sarees, 20 pieces, ₹500 a piece.", "20 DOD sarees, price 500.",
    "DOD sarees 20 pieces, price is 500.", "Add twenty DOD sarees at five hundred.", "DOD sarees 20 at 500.",
    "Twenty pieces of DOD sarees, five hundred rupees each.",
]
for t in ORDERINGS:
    S(t, O, items=DOD)

# ------------------------------------------------------------------ C. 30 multi-item sentences
M = "multi-item"
P = {"q": [("2", "dhoti", "350"), ("3", "cotton towel", "120"), ("20", "dod sarees", "500"), ("5", "silk shawl", "900"),
           ("10", "brocade lot sarees", "650"), ("1", "sample item", "100")]}
FORMS = [lambda q, n, r: f"{q} {n} at {r}", lambda q, n, r: f"{n}, {q} pieces, {r} rupees each",
         lambda q, n, r: f"{n} at {r} each, {q} pieces", lambda q, n, r: f"{q} pieces of {n}, rate {r}",
         lambda q, n, r: f"{n} {q} pieces at ₹{r}"]
JOIN = [", ", " and ", "; ", ", and "]
specs = P["q"]
count = 0
for a in range(len(specs)):
    for b in range(len(specs)):
        if a == b or count >= 22:
            continue
        f1, f2 = FORMS[(a + b) % len(FORMS)], FORMS[(a * 2 + b + 1) % len(FORMS)]
        j = JOIN[(a + b) % len(JOIN)]
        text = f1(*specs[a]) + j + f2(*specs[b]) + "."
        S(text, M, items=[(specs[a][1], specs[a][0], specs[a][2]), (specs[b][1], specs[b][0], specs[b][2])])
        count += 1
for text, want in [
    ("2 dhoti at 350, 3 cotton towel at 120 and 20 dod sarees at 500.",
     [("dhoti", "2", "350"), ("cotton towel", "3", "120"), ("dod sarees", "20", "500")]),
    ("Sale for Ram Raju: dhoti, 2 pieces, 350 each; cotton towel, 3 pieces, 120 each; silk shawl 5 pieces at 900.",
     [("dhoti", "2", "350"), ("cotton towel", "3", "120"), ("silk shawl", "5", "900")]),
    ("- 2 dhoti at 350\n- 3 cotton towel at 120\n- 1 sample item at 100",
     [("dhoti", "2", "350"), ("cotton towel", "3", "120"), ("sample item", "1", "100")]),
    ("Add 10 pieces of brocade lot sarees rate 650 and 5 pieces of silk shawl rate 900.",
     [("brocade lot sarees", "10", "650"), ("silk shawl", "5", "900")]),
    ("dhoti at 350 each 2 pieces, cotton towel at 120 each 3 pieces, dod sarees at 500 each 20 pieces.",
     [("dhoti", "2", "350"), ("cotton towel", "3", "120"), ("dod sarees", "20", "500")]),
    ("1 dhoti at 350 and 1 cotton towel at 120.", [("dhoti", "1", "350"), ("cotton towel", "1", "120")]),
    ("2 dozen dhoti at 300 and 1 dozen cotton towel at 100.", [("dhoti", "24", "300"), ("cotton towel", "12", "100")]),
    ("₹350 dhoti 2 pieces, ₹120 cotton towel 3 pieces.", [("dhoti", "2", "350"), ("cotton towel", "3", "120")]),
]:
    S(text, M, items=want)

# ------------------------------------------------------------------ D. 15 long customer / item names
L = "long names"
KZ = "kanchipuram pure silk saree with zari border"
for text, cust, items in [
    ("Sale for Sri Venkateswara Textiles, 10 dhoti at 350.", "sri venkateswara textiles", [("dhoti", "10", "350")]),
    ("Bill for Lakshmi Narasimha Silk House: 5 Kanchipuram pure silk saree with zari border at 4500 each.",
     "lakshmi narasimha silk house", [(KZ, "5", "4500")]),
    ("Sale for Lakshmi Narasimha Silk House 5 Kanchipuram pure silk saree with zari border at 4500.",
     "lakshmi narasimha silk house", [(KZ, "5", "4500")]),
    ("Sale for Sri Venkateswara Textiles DOD sarees 20 pieces at 500.", "sri venkateswara textiles", DOD),
    ("Sale for Sita Mahalakshmi, Kanchipuram pure silk saree with zari border, 2 pieces, ₹4500 each.",
     "sita mahalakshmi", [(KZ, "2", "4500")]),
    ("Create a bill for Lakshmi Narasimha Silk House. 3 brocade lot sarees at 650 and 2 silk shawl at 900.",
     "lakshmi narasimha silk house", [("brocade lot sarees", "3", "650"), ("silk shawl", "2", "900")]),
    ("Sale for Sri Venkateswara Textiles: Kanchipuram pure silk saree with zari border, quantity 4, rate 4500.",
     "sri venkateswara textiles", [(KZ, "4", "4500")]),
    ("Sale for VT Kumar Textiles, 2 Kanchipuram pure silk saree with zari border at 4500.", "vt kumar textiles",
     [(KZ, "2", "4500")]),
    ("Sale for ramraju, 6 pieces of Kanchipuram pure silk saree with zari border, ₹4,500 per piece.", "ramraju",
     [(KZ, "6", "4500")]),
    ("Bill for Sita Mahalakshmi: brocade lot sarees, 10 pieces, 650 rupees each.", "sita mahalakshmi",
     [("brocade lot sarees", "10", "650")]),
    ("Make a sale for Sri Venkateswara Textiles, add 2 dhoti at 350 each.", "sri venkateswara textiles",
     [("dhoti", "2", "350")]),
    ("Sale for Lakshmi Narasimha Silk House, brocade lot sarees at ₹650 each, 12 pieces.",
     "lakshmi narasimha silk house", [("brocade lot sarees", "12", "650")]),
    ("Sale for Sita Mahalakshmi DOD sarees 20 pieces at ₹500 each.", "sita mahalakshmi", DOD),
    ("Sale for Ram Raju, Devori sarees, 20 pieces at ₹500 each.", "ram raju", [("devori sarees", "20", "500")]),
    ("Customer Sri Venkateswara Textiles. 1 sample item at 100.", "sri venkateswara textiles", [("sample item", "1", "100")]),
]:
    S(text, L, cust, items)

# ------------------------------------------------------------------ E. 15 ambiguous / incomplete
A = "ambiguous/incomplete"
for text in ["Dhoti 2 350.", "2 dhoti 3 50.", "DOD sarees 20 pieces 30 pieces at 500.", "DOD sarees at 500 at 600.",
             "500 pieces at 2 each.", "Add 20 pieces.", "Sale for Mahesh sarees: 20 pieces at 500.", "At 500 each.",
             "DOD sarees, 20, 500.", "DOD sarees for 500, 20 pieces, 40 pieces.", "Three fifty DOD sarees.",
             "Cotton towel, 3 pieces, 5 pieces, 120 each."]:
    S(text, A, unclear=True)
for text, items in [("20 DOD sarees.", [("dod sarees", "20", None)]),          # incomplete, valid: rate is asked
                    ("Add 20 DOD sarees and 3 cotton towel.", [("dod sarees", "20", None), ("cotton towel", "3", None)]),
                    ("Quantity 20 DOD sarees.", [("dod sarees", "20", None)])]:
    S(text, A, items=items, unclear=False)

# ------------------------------------------------------------------ F. 15 corrections (exact intent + fields)
C = "corrections"
for text, other in [
    ("Change quantity to 4.", [{"type": "SET", "field": "qty", "value": "4"}]),
    ("Change rate to 500.", [{"type": "SET", "field": "rate", "value": "500"}]),
    ("Change rate to ₹500.", [{"type": "SET", "field": "rate", "value": "500"}]),
    ("Make it 5.", [{"type": "SET", "field": None, "value": "5"}]),
    ("No, rate is 400.", [{"type": "SET", "field": "rate", "value": "400", "bare": True}]),
    ("Change the rate of DOD sarees to 450.", [{"type": "SET", "field": "rate", "value": "450",
                                               "ref": {"kind": "name", "name": "dod sarees"}}]),
    ("Change quantity of cotton towel to 6.", [{"type": "SET", "field": "qty", "value": "6",
                                                "ref": {"kind": "name", "name": "cotton towel"}}]),
    ("The quantity should be 8.", [{"type": "SET", "field": "qty", "value": "8"}]),
    ("Change the second item to 5.", [{"type": "SET", "value": "5", "ref": {"kind": "ordinal", "n": 2}}]),
    ("Add 3 more DOD sarees.", [{"type": "ADD_MORE", "qty": "3", "name": "dod sarees"}]),
    ("Add 1 more.", [{"type": "ADD_MORE", "qty": "1", "name": None}]),
    ("Remove the cotton towel.", [{"type": "REMOVE", "ref": {"kind": "name", "name": "cotton towel"}}]),
    ("Change quantity from 20 to 25.", [{"type": "SET", "field": "qty", "value": "25", "old": "20"}]),
    ("Change dhoti rate to 380.", [{"type": "SET", "field": "rate", "value": "380"}]),
    ("Actually make that 3.", [{"type": "SET", "value": "3"}]),
    # rate-only: change the row if it is on the bill, else add it (quantity asked)
    ("DOD sarees at 500.", [{"type": "SET", "field": "rate", "value": "500", "maybe_add": True,
                            "ref": {"kind": "name", "name": "dod sarees"}}]),
]:
    S(text, C, items=[], other=other)

# ------------------------------------------------------------------ G. orderings through the agent: identical rows
G = "agent rows"
for t in ORDERINGS:
    op = FakeOperator(CAT)
    said = []
    ag = Agent(CAT, op, lambda k, v: said.append(v) if k == "say" else None)
    ag.handle(clean_transcript("Make a sale for ramraju.")[0])
    ag.handle(clean_transcript(t)[0])
    got = [(r["item"], r["qty"], r["rate"]) for r in op.rows if r["item"]]
    check(G, t, {"rows": got, "unclear": False}, {"rows": [("DOD Sarees", "20", "500")], "unclear": False})

print(f"\n{ok} passed, {bad} failed")
os.makedirs(config.LOG_DIR, exist_ok=True)
with open(os.path.join(config.LOG_DIR, "structured_report.md"), "w", encoding="utf-8") as f:
    f.write(f"# Structured interpretation suite\n\n{ok} passed, {bad} failed\n\n| category | transcript | ok | result |\n"
            "|---|---|---|---|\n")
    for cat, text, good, got in REPORT:
        f.write(f"| {cat} | {text.strip().replace('|', '/')} | {'ok' if good else 'FAIL'} | "
                f"{json.dumps(got, ensure_ascii=False).replace('|', '/')} |\n")
from collections import Counter  # noqa: E402
print(dict(Counter(c for c, *_ in REPORT)))
sys.exit(1 if bad else 0)
