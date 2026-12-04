"""Multi-bill matrix at text level + bill isolation.  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_multibill.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _isolation  # noqa: F401,E402  (temporary protected state)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from multibill_cases import CASES, CAT  # noqa: E402
from vvoice.session import Session  # noqa: E402

ok = bad = 0
failed = []


def run_case(s, turns):
    o = None
    for t in turns:
        o = s.handle(t)
        if o["action"] == "RUN":
            return o, s.invoice_json()
    return o, None


for name, turns, exp in CASES:
    s = Session(CAT)
    o, inv = run_case(s, turns)
    kind, want = exp
    if kind == "RUN":
        good = inv == want
        got = inv if inv is not None else (o["question"] or {}).get("text") or o["notes"]
    else:
        q = (o["question"] or {}).get("text", "") + " " + " ".join(o["notes"])
        good = inv is None and o["action"] != "RUN" and want.lower() in q.lower()
        got = q
    if good:
        ok += 1
    else:
        bad += 1
        failed.append(name)
        print(f"FAIL {name}\n     got:  {got}\n     want: {want}")

# ---- isolation: three consecutive bills in ONE session object, nothing leaks
s = Session(CAT)
bills = [("Sale for ramraju in rajulu, five sample items at 100. Received 200 in cash.", "ramraju"),
         ("Sale for Kumar Textiles in ranilu, two dhotis at 350.", "Kumar Textiles"),
         ("Sale for Lakshmi Silks in rajulu, one silk saree at 1500.", "Lakshmi Silks")]
prev = None
for text, cust in bills:
    s.handle(text)
    o = s.handle("confirm")
    inv = s.invoice_json()
    s.bill_started()          # what the UI calls when the bill is handed to Vyapar
    leak = prev is not None and (inv.get("payment") == prev.get("payment") and "payment" in inv
                                 or any(i in prev["items"] for i in inv["items"]))
    if o["action"] != "RUN" or inv["customer"] != cust or leak:
        bad += 1
        failed.append(f"isolation {cust}")
        print("FAIL isolation", cust, inv)
    else:
        ok += 1
    d = s.draft
    if d["customer"]["spoken"] or d["company"]["spoken"] or d["items"] or d["payment"] is not None:
        bad += 1
        failed.append("draft not reset")
        print("FAIL draft not reset after bill", d)
    else:
        ok += 1
    prev = inv

# ---- previous-bill decisions (never assume saved, never auto-discard)
from vvoice import bills  # noqa: E402
B = {"bill": {"customer": "ramraju", "total": "500", "received": "0", "rows": [["Sample Item", "5", "100", "500"]]},
     "counts": {"transactions": [2, 2]}}
def D(**k):
    base = {"sale_open": False, "dialogs": [], "native_windows": [], "master_form_open": False, "saved_check": None}
    base.update(k); return bills.decide(base, B)
cases = [
    ("verified saved", D(saved_check={"verified": True, "invoice_no": "3", "new_transactions": 1}), ("SAVED_VERIFIED", True, None)),
    ("saved but edited", D(saved_check={"verified": False, "invoice_no": "3", "new_transactions": 1, "diffs": ["total 450 != 500"]}), ("SAVED_DIFFERENT", True, None)),
    ("still open unsaved", D(sale_open=True, blank=False, customer="ramraju", total="500"), ("UNSAVED", False, ("ramraju", "500"))),
    ("other sale open", D(sale_open=True, blank=False, customer="Kumar Textiles", total="700"), ("OTHER_SALE_OPEN", False, None)),
    ("dialog open", D(dialogs=["Window:preview"]), ("DIALOG_OPEN", False, None)),
    ("closed without save", D(saved_check={"verified": False, "new_transactions": 0}), ("NOT_SAVED_CLOSED", True, None)),
]
for name, d, want in cases:
    got = (d["state"], d["resolved"], d.get("discard"))
    if got == want: ok += 1
    else: bad += 1; failed.append(name); print("FAIL", name, got, want)
dfail = bills.decide({"sale_open": True, "blank": False, "customer": "ramraju", "total": "200", "dialogs": [], "native_windows": []},
                     {"failed": True, "bill": None})
if (dfail["state"], dfail["discard"]) == ("OTHER_SALE_OPEN", ("ramraju", "200")): ok += 1
else: bad += 1; failed.append("failed-run form"); print("FAIL failed-run", dfail)
for t, a in [("Create the next bill.", "NEXT_BILL"), ("next bill", "NEXT_BILL"), ("Okay, new bill please.", "NEXT_BILL"),
             ("Discard the previous bill.", "DISCARD_PREVIOUS"), ("new bill for ramraju, 2 sample items at 100", None)]:
    got = Session(CAT).handle(t)["action"]
    if got == a: ok += 1
    else: bad += 1; failed.append(t); print("FAIL command", t, got)

print(f"{ok} passed, {bad} failed")
if failed:
    print("FAILED:", failed)
sys.exit(1 if bad else 0)
