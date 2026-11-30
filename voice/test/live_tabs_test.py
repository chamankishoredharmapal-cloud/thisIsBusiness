"""LIVE Tests A-E in the TEST company through the real Agent + LiveBill (same code as the voice window, text in
place of the mic). Never saves. Earlier tabs are verified by switching to them and comparing with a snapshot.
  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\live_tabs_test.py"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from vvoice import catalog as catalog_mod  # noqa: E402
from vvoice import config  # noqa: E402

sys.path.insert(0, config.AUTOMATION_DIR)
from vyapar_operator import db_audit  # noqa: E402
from vyapar_operator.live_bill import LiveBill  # noqa: E402
from vyapar_operator.vyapar_controller import VyaparController  # noqa: E402

from vvoice.agent import Agent  # noqa: E402

cat = catalog_mod.load(config.load()["company_file"])
op = LiveBill()
log, said = [], []
ag = Agent(cat, op, lambda k, v: (said.append(v) if k == "say" else None, log.append((k, v))))
results = []


def say(text):
    n = len(said)
    t = time.perf_counter()
    ag.handle(text)
    ms = int((time.perf_counter() - t) * 1000)
    reply = " | ".join(said[n:])
    print(f"  U: {text:<70} A: {reply:<40} ({ms} ms after text)")
    return reply


def snap():
    s = op.screen()
    return {"customer": s.get("customer"), "total": s.get("total"),
            "rows": [(x["item"], x["qty"], x["rate"], x["tax"], x["amount"]) for x in s.get("filled", [])]}


def tabs():
    return [t["title"] for t in op.run(op.tabs)]


def check_tab(title, want, back_to):
    op.run(op.switch_tab, title)
    got = snap()
    op.run(op.switch_tab, back_to)
    ok = got == want
    print(f"     {'OK ' if ok else 'BAD'} tab '{title}' re-read: {got}")
    return ok


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")


cf = op.company_file
db0 = db_audit.snapshot(cf)
print("BEFORE", db0)
ag._startup_sync()

# ---------------- Test A: Sale #1, next bill -> Sale #2, Sale #1 still open
print("\nTest A")
say("Create a bill for VT Kumar Textiles. Two VT dhotis at 350 and one sample item at 100.")
s1 = snap()
tax_ok = all(r[3] == "GST@5%" for r in s1["rows"])
print(f"     Sale #1: {s1}   (row tax 5%: {tax_ok})")
t0 = tabs()
r = say("Next bill.")
t1 = tabs()
s2 = snap()
okA = r.startswith("Next bill. | Ready.") and len(t1) == len(t0) + 1 and t0[0] in t1 and s2["customer"] == "" and not s2["rows"] \
    and s2["total"] in ("", "0") and check_tab(t0[0], s1, t1[-1])
record("A: next bill opens Sale #2, Sale #1 kept", okA, f"tabs {t0} -> {t1}")
record("5% default tax on new rows (no-GST customer)", tax_ok, str([r[3] for r in s1["rows"]]))

# ---------------- Test B: different data in Sale #2, Sale #1 exactly unchanged
print("\nTest B")
say("VT Lakshmi Silks, three sample items at 100.")
say("Two VT cotton towels at 120, GST 12%.")
s2 = snap()
tabB = tabs()
okB = s2["customer"] == "VT Lakshmi Silks" and len(s2["rows"]) == 2 and s2["rows"][1][3] == "GST@12%" \
    and check_tab(tabB[0], s1, tabB[-1])
record("B: Sale #2 different data, Sale #1 unchanged", okB, f"Sale #2 {s2}")

# ---------------- Test C: Sale #3; all three accessible, no leak
print("\nTest C")
r = say("Next bill.")
say("ramraju, one VT silk saree at 1500.")
s3 = snap()
tabC = tabs()
okC = r.startswith("Next bill. | Ready.") and len(tabC) == 3 and s3["customer"] == "ramraju" and len(s3["rows"]) == 1 \
    and check_tab(tabC[0], s1, tabC[-1]) and check_tab(tabC[1], s2, tabC[-1])
record("C: 3 tabs, each keeps its own bill", okC, f"tabs {tabC}")

# ---------------- Test D: partial bill (open question) in the current tab, next bill keeps it
print("\nTest D")
r1 = say("And two VT dhotis.")                      # rate missing -> asked; the tab holds a partial bill
s3p = snap()
r = say("Next bill.")
tabD = tabs()
okD = r1 == "Rate?" and r.startswith("Next bill. | Ready.") and len(tabD) == 4 and check_tab(tabD[2], s3p, tabD[-1]) \
    and check_tab(tabD[0], s1, tabD[-1])
record("D: partial bill kept when moving on", okD, f"tabs {tabD}")

# ---------------- Test E: a Vyapar dialog is open -> next bill must stop without pressing +
print("\nTest E")
say("VT Kumar Textiles, one sample item at 100.")
c = VyaparController(lambda *a: None).detect()
c.bring_to_front()
from vyapar_operator.safety_guard import EmergencyStop, InputGate  # noqa: E402
es = EmergencyStop().start()
g = InputGate(es, c.hwnd, c.pids, lambda *a: None)
g.focus(c.node("qty0"))
time.sleep(0.3)
g.esc_close_sale()                                   # Vyapar's own 'changes will be discarded' prompt appears
time.sleep(0.8)
dlg = c.dom_dialogs()
print("     dialog open:", dlg)
n_tabs = len(tabs())
r = say("Next bill.")
n_after = len(tabs())
okE = bool(dlg) and r.startswith("A dialog is open") and n_after == n_tabs
# close the prompt with CANCEL (keeps the bill)
o = c.observe()
cancel = [x for x in o.nodes if x.ctype == "Button" and x.name.lower() == "cancel" and x.rect[2] > 0]
if len(cancel) == 1:
    from vyapar_operator import uia
    uia.invoke(cancel[0])
    time.sleep(0.6)
es.close()
okE = okE and not c.dom_dialogs() and len(tabs()) == n_tabs
record("E: dialog open -> 'next bill' stops, + not pressed", okE, f"reply {r!r}; tabs {n_tabs} -> {n_after}")

db1 = db_audit.snapshot(cf)
print("\nAFTER ", db1)
record("ZERO bills saved", db1["transactions"] == db0["transactions"], f"{db0['transactions']} -> {db1['transactions']}")
print("\nTabs left open (unsaved):", tabs())
timings = [v for k, v in log if k == "timing"]
json.dump({"results": results, "timings": timings}, open(os.path.join(config.LOG_DIR, "live_tabs_test.json"), "w"), indent=2, default=str)
print(f"\n{sum(1 for r in results if r[1])}/{len(results)} passed")
