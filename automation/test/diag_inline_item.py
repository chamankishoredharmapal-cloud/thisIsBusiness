"""DIAGNOSIS (TEST company only): reproduce 'Add Item over the bill' after an item row, record what Vyapar shows.
Never saves a bill, never commits an item: the Add Item form is DISCARDED and the draft bill is discarded at the end.
  ..\\voice\\.venv\\Scripts\\python.exe test\\diag_inline_item.py [switch]
'switch' = put another window in front between the item row and the Add Item step (as the command window does)."""
import ctypes
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from vyapar_operator import uia, bill_state  # noqa: E402
from vyapar_operator.live_bill import LiveBill  # noqa: E402
from vyapar_operator.sale_workflow import load_test_guard  # noqa: E402

G = load_test_guard() or {}
assert G.get("company_file") and {f.lower() for f in G.get("allowed_firms", [])} == {"rajulu", "ranilu"}, \
    "TEST company guard (firms rajulu + ranilu) missing - stop"
SWITCH = "switch" in sys.argv
EVENTS = []


def snap(tag, lb):
    c = lb.ctl
    o = c.observe()
    f = uia.focused_element()
    EVENTS.append({"t": tag, "fg_vyapar": c.is_foreground(), "focus": (f.aid, f.name, f.ctype, f.cls) if f else None,
                   "dialogs": o.dialogs if hasattr(o, "dialogs") else None,
                   "suggestions": [(r.aid, getattr(r, "text", None)) for r in c.suggestions(with_texts=True)][:6]})
    print(json.dumps(EVENTS[-1], default=str))


_orig = uia.set_focus


def traced_set_focus(node):
    _orig(node)
    time.sleep(0.25)
    f = uia.focused_element()
    EVENTS.append({"t": f"after set_focus({node.aid}) rect={node.rect} enabled={node.enabled}",
                   "focus_now": (f.aid, f.name, f.ctype, f.cls) if f else None})
    print(json.dumps(EVENTS[-1], default=str))


uia.set_focus = traced_set_focus

lb = LiveBill(log=lambda *a: None)
lb.connect()
st = bill_state.status(G["company_file"])
assert not st.get("sale_open") and not st.get("dialogs"), f"Vyapar not in a clean state: {st}"
before = st["counts"]
lb.run(lb.ensure_sale, None)
lb.run(lb.set_customer, "ramraju")
r = lb.run(lb.add_item, -1, "Sample Item", "20", "100", "IGST@5%")
print("row added:", r)
snap("after add_item", lb)
if SWITCH:
    import tkinter as tk
    root = tk.Tk()
    root.title("diag-other-window")
    root.geometry("200x80+50+50")
    root.update()
    hwnd = int(root.wm_frame(), 16)
    u = ctypes.windll.user32
    fg = u.GetForegroundWindow()
    other = u.GetWindowThreadProcessId(fg, None)
    cur = ctypes.windll.kernel32.GetCurrentThreadId()
    u.AttachThreadInput(other, cur, True)
    u.SetForegroundWindow(hwnd)
    u.AttachThreadInput(other, cur, False)
    root.focus_force()
    root.update()
    time.sleep(0.5)
    print("foreground switched away:", not lb.ctl.is_foreground())
row = lb.run(lb.free_row, 1)
print("free row:", row)
snap("before master_prepare", lb)
res = lb.master_prepare("item", {"name": "Diag Probe Item", "hsn": "5407", "tax": "IGST@5%", "price": 10.0,
                                 "price_includes_tax": False, "unit": "PIECES (Pcs)"}, row)
print("master_prepare:", res.get("state"), res.get("error"))
time.sleep(1.5)
lb.ctl = lb.ctl or None
snap("after master_prepare (+1.5 s)", lb)
d = lb.master_discard()
print("master_discard:", d.get("state"))
time.sleep(1.0)
st = bill_state.status(G["company_file"])
print("state before cleanup:", {k: st.get(k) for k in ("sale_open", "dialogs", "customer", "total", "rows")})
with open(os.path.join(HERE, "test", "diag_inline_item.json"), "w", encoding="utf-8") as f:
    json.dump({"switch": SWITCH, "events": EVENTS, "prepare": res, "state": st}, f, indent=1, default=str)
print("counts before", before, "after", st["counts"])
