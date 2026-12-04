"""DEV: inline Add Party / Add Item over the open Sale bill: prepare (fill, NOT saved) -> preview -> discard.
  dev_inline_master.py party|item [row]       never saves (no approval file is ever written here)"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vyapar_operator import db_audit  # noqa: E402
from vyapar_operator.live_bill import LiveBill  # noqa: E402
from vyapar_operator.master_data import MasterRun, _guard  # noqa: E402

kind = sys.argv[1]
row = int(sys.argv[2]) if len(sys.argv) > 2 else None
cf = _guard()["company_file"]
lb = LiveBill()
lb.connect()
s0 = lb.screen()
print("before:", repr(s0["customer"]), [(x["row"], x["item"], x["qty"]) for x in s0["filled"]], [t["title"] for t in lb.tabs()],
      db_audit.snapshot(cf))
spec = {"name": "VT Zebra Traders", "no_gst": True} if kind == "party" else \
    {"name": "VT Zebra Cloth", "hsn": "5407", "tax": "GST@5%", "price": 250, "price_includes_tax": False, "unit": "PIECES (Pcs)"}
m = MasterRun(kind, spec, log=lambda k, v: print(f"  {k:<8} {v}"))
t = time.perf_counter()
r = m.prepare(inline=True, row=row)
print(f"prepare {r['state']} {r.get('error')} in {time.perf_counter() - t:.1f}s")
print(json.dumps(r.get("preview"), indent=1))
time.sleep(1)
d = MasterRun(kind, spec).discard()
print("discard", d["state"], d.get("error"))
time.sleep(0.5)
s1 = lb.screen()
print("after:", repr(s1["customer"]), [(x["row"], x["item"], x["qty"]) for x in s1["filled"]], [t["title"] for t in lb.tabs()],
      s1["dialogs"], db_audit.snapshot(cf))
