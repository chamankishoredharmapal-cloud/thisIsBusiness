"""Semantic command JSON - exact output, Business Index first (simulated Vyapar only).

  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_semantic.py

Transcript -> understand -> semantic stage (Business Index: customers, items, firms, aliases) -> strict command JSON.
Checks operation, firm, customer (canonical), each item (canonical name, quantity, rate, unit, new_item),
needs_clarification and blocked (= nothing may execute). Names are only ever replaced by an EXACT / alias match from
the index - never by a 'sounds like' correction.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _isolation  # noqa: F401,E402  (temporary protected state)
from vvoice import config  # noqa: E402

sys.path.insert(0, config.AUTOMATION_DIR)
from vvoice import business_index as bi  # noqa: E402
from vvoice.agent import Agent  # noqa: E402
from vvoice.catalog import from_index  # noqa: E402
from vvoice.fake_operator import FakeOperator  # noqa: E402
from vvoice.speech import clean_transcript  # noqa: E402

IX = {"schema": 1,
      "firms": [{"id": 1, "name": "rajulu"}, {"id": 2, "name": "ranilu"}],
      "customers": [{"name": n} for n in ["Ram Raju", "Sita Mahalakshmi", "Sri Venkateswara Textiles",
                                           "Lakshmi Narasimha Silk House", "Kumar Textiles", "Kumar Sarees"]],
      "items": [{"name": n, "unit": "PIECES", "unit_short": "Pcs", "hsn": "5407", "tax": "IGST@5%"} for n in
                ["DOD Sarees", "Sample Item", "Cotton Towel", "Silk Saree", "Silk Saree Premium",
                 "Kanchipuram Pure Silk Saree with Zari Border", "Brocade Lot Sarees"]]}
for kind in ("firms", "customers", "items"):
    for r in IX[kind]:
        r["aliases"] = bi._auto_aliases(r["name"], [])
IX["customers"][0]["aliases"].append("ramu garu")          # a user alias (data\aliases.json)
problems = bi.validate_index(IX)
CAT = from_index(IX, "semantic-fixture")

ok = bad = 0
ROWS = []


def new():
    op = FakeOperator(CAT)
    traces = []
    ag = Agent(CAT, op, lambda k, v: traces.append(v) if k == "pipeline" else None)
    ag.watch["db"] = op.db()
    return ag, op, traces


def command(ag, text):
    from vvoice.agent_nlu import understand
    nlu = understand(clean_transcript(text)[0], ag.pending)
    ag._structure(nlu)
    return ag._command(nlu)


def item(name, q, r, unit="Pcs", new=False):
    return {"name": name, "quantity": q, "rate": r, "unit": unit, "new_item": new}


def check(text, got, want):
    global ok, bad
    g = {k: got.get(k) for k in want if k != "items"}
    w = {k: v for k, v in want.items() if k != "items"}
    if "items" in want:
        g["items"] = [{k: x.get(k) for k in ("name", "quantity", "rate", "unit", "new_item")} for x in got["items"]]
        w["items"] = want["items"]
    good = g == w
    ok += good
    bad += not good
    ROWS.append((text, good, got))
    print(("ok   " if good else "FAIL ") + text + ("" if good else f"\n     got  {json.dumps(g)}\n     want {json.dumps(w)}"))


def T(text, **want):
    ag, _op, _t = new()
    check(text, command(ag, text), want)


DOD20 = [item("DOD Sarees", 20, 500)]
print("--- index-first resolution")
T("Add a sale for Ramraju, 20 pieces of DOD sarees at 500 each.", operation="NEW_SALE", customer="Ram Raju",
  items=DOD20, needs_clarification=False, blocked=False)
for t in ["Sale for Ram Raju, 20 DOD sarees at 500 rupees each.", "Sale for Ram Raju, DOD sarees, 20 pieces, 500 rupees per piece.",
          "Sale for Ram Raju, add 20 pieces of DOD sarees, rate 500.", "Sale for Ram Raju, DOD sarees 500 rupees, quantity 20."]:
    T(t, customer="Ram Raju", items=DOD20, needs_clarification=False)
T("Sale for ramu garu, 20 DOD sarees at 500.", customer="Ram Raju", items=DOD20)          # user alias
T("Sale for Ram Raju, 20 D O D sarees at 500.", items=DOD20)                              # spelled letters
T("Sale for Ram Raju, 20 Devoti sarees at 500.", items=[item("devoti sarees", 20, 500)],
  needs_clarification=True)          # kept as spoken, NOT turned into 'DOD Sarees'; similar -> asked
T("Sale for Ram Raju, 500 pieces of DOD sarees, 200 each.", items=[item("DOD Sarees", 500, 200)])

print("--- the real failure classes")
T("Create a sale for Ram Raju: 50 sample pieces, sample item, ₹500 each.", customer="Ram Raju",
  items=[item("Sample Item", 50, 500)], blocked=False)
T("Add a new sale for Sita Mahalakshmi series DOD sarees: 500 pieces, ₹2 each.", customer="Sita Mahalakshmi",
  needs_clarification=True)                       # 'series dod sarees' is not an item: asked, never created as-is
T("Sale for Ram Raju, DOD sarees, 500 pieces, ₹2 per piece.", items=[item("DOD Sarees", 500, 2)], blocked=False)
T("Sale for Ram Raju, DOD sarees, ₹500 each, 20 pieces.", items=DOD20, blocked=False)
T("Create the item DOD sarees and then create the sale: Ram Raju DOD sarees, ₹500 per piece, 20 pieces.",
  customer="Ram Raju", items=DOD20, blocked=False)
T("Sale for Ram Raju, brocade lot sarees, 50 pieces, 650 pieces, ₹650 per piece.", needs_clarification=True,
  blocked=True)
T("Sale for Ram Raju, DOD sarees at 500 at 600, 20 pieces.", needs_clarification=True, blocked=True)
T("From the firm Rani Lu, add a sale for Ram Raju, 2 cotton towel at 120.", firm="ranilu", customer="Ram Raju",
  items=[item("Cotton Towel", 2, 120)], needs_clarification=False)
T("Sale for Lakshmi Narasimha Silk House, 5 Kanchipuram pure silk saree with zari border at 4500 each.",
  customer="Lakshmi Narasimha Silk House", items=[item("Kanchipuram Pure Silk Saree with Zari Border", 5, 4500)])
T("Sale for Sri Venkateswara Textiles DOD sarees 20 pieces at 500.", customer="Sri Venkateswara Textiles", items=DOD20)
T("Sale for Ram Raju: 20 DOD sarees at 500, 3 cotton towel at 120 and 1 sample item at 100.",
  items=[item("DOD Sarees", 20, 500), item("Cotton Towel", 3, 120), item("Sample Item", 1, 100)],
  needs_clarification=False)
T("Sale for Ram Raju, 20 DOD sarees.", items=[item("DOD Sarees", 20, None)], needs_clarification=True, blocked=False)
T("Sale for Kumar, 2 cotton towel at 120.", customer=None, needs_clarification=True)     # Kumar Textiles / Sarees
T("Sale for Ram Raju, 2 saree at 1500.", items=[item("saree", 2, 1500, unit="Pcs", new=False)],
  needs_clarification=True)                                                             # Silk Saree / Premium
T("Sale for Ram Raju, 3 silk stole at 250.", items=[item("silk stole", 3, 250)], needs_clarification=True)  # ~Silk Saree
T("Sale for Ram Raju, 3 woollen cap at 150.", items=[item("woollen cap", 3, 150, new=True)], needs_clarification=False)
T("Sale for Ram Raju, at 2 per piece, 500 pieces.", needs_clarification=True, blocked=True)
T("Sale for Mahesh sarees: 20 pieces at 500.", needs_clarification=True, blocked=True)

print("--- no stale item from a previous command")
ag, op, _t = new()
ag.handle(clean_transcript("50 pieces of sam")[0])
c = command(ag, "Sale for Ram Raju, 2 cotton towel at 120.")
check("(after '50 pieces of sam') Sale for Ram Raju, 2 cotton towel at 120.", c,
      {"customer": "Ram Raju", "items": [item("Cotton Towel", 2, 120)]})

print("--- the command is logged with every utterance")
ag, op, traces = new()
ag.handle(clean_transcript("Sale for Ram Raju, 20 DOD sarees at 500.")[0])
t = traces[-1] if traces else {}
check("pipeline record carries the command JSON", {"has": bool((t.get("command") or {}).get("items"))}, {"has": True})
print(f"\nindex validation problems: {problems}")
print(f"{ok} passed, {bad} failed")
os.makedirs(config.LOG_DIR, exist_ok=True)
with open(os.path.join(config.LOG_DIR, "semantic_report.md"), "w", encoding="utf-8") as f:
    f.write(f"# Semantic command JSON\n\n{ok} passed, {bad} failed\n\n")
    for text, good, got in ROWS:
        f.write(f"## {'ok' if good else 'FAIL'}: {text}\n```json\n{json.dumps(got, indent=1, ensure_ascii=False)}\n```\n")
sys.exit(1 if bad else 0)
