"""DEV probe: can Add Party (ALT+N) / Add Item (ALT+A) open ON TOP of an open Sale tab, and does closing it
(unsaved) leave the Sale tab exactly as it was? Never saves anything. Usage: dev_master_over_sale.py party|item [fill]"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vyapar_operator import _keyboard as kb, db_audit  # noqa: E402
from vyapar_operator.live_bill import LiveBill  # noqa: E402
from vyapar_operator.master_data import MasterRun, _guard  # noqa: E402

kind = sys.argv[1]
lb = LiveBill()
lb.connect()
cf = _guard()["company_file"]
print("db before", db_audit.snapshot(cf))
if "fill" in sys.argv:
    lb.run(lb.ensure_sale)
    lb.run(lb.set_customer, "VT Kumar Textiles")
    lb.run(lb.add_item, -1, "VT Dhoti", 2, 350, "GST@5%")
s0 = lb.screen()
print("sale before:", s0.get("customer"), [(x["item"], x["qty"], x["rate"]) for x in s0["filled"]], s0.get("total"),
      "tabs", lb.tabs())
c = lb.ctl
c.bring_to_front()
o = c.observe()
tab = [n for n in o.nodes if n.name.startswith("Switch transaction tab to")]
print("tab groups", [n.name for n in tab])
# move focus off text fields: the active tab header
try:
    tab[-1].el.SetFocus()
except Exception as e:
    print("setfocus", e)
time.sleep(0.3)
print("focus now", c.focus_aid())
kb.chord("ALT", "N" if kind == "party" else "A")
aid = "partyName" if kind == "party" else "itemName"
t0 = time.time()
while time.time() - t0 < 5 and c.find_aid(aid) is None:
    time.sleep(0.1)
print(f"{aid} present:", c.find_aid(aid) is not None, f"after {time.time() - t0:.1f}s")
print("sale party dropdown still in tree:", c.find_aid("salePurchasePartyDropdown") is not None)
o = c.observe()
print("dialogs", o.dialogs, "native", c.native_dialogs())
texts = [n.name for n in o.nodes if n.ctype == "Text" and n.rect[2] > 0][:25]
print("texts", texts)
r = MasterRun(kind, {"name": "x", "no_gst": True} if kind == "party" else
              {"name": "x", "tax": "None", "price": 1, "unit": "PIECES (Pcs)"}).discard()
print("discard", r.get("state"), r.get("error"))
time.sleep(0.5)
s1 = lb.screen()
print("sale after:", s1.get("customer"), [(x["item"], x["qty"], x["rate"]) for x in s1["filled"]], s1.get("total"),
      "tabs", lb.tabs())
print("db after", db_audit.snapshot(cf))
