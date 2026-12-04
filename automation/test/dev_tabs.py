"""DEV: inspect Vyapar transaction tabs: the '+' (Open new transaction tab) button, tab labels, and whether fields of
an inactive tab stay in the UIA tree. Read-only except: optional 'fill' (customer + 1 item in the active tab) and
'plus' (UIA Invoke of the '+' button)."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vyapar_operator import uia  # noqa: E402
from vyapar_operator.live_bill import LiveBill  # noqa: E402
from vyapar_operator.vyapar_controller import VyaparController  # noqa: E402

args = sys.argv[1:]
if "fill" in args:
    lb = LiveBill()
    lb.run(lb.ensure_sale)
    lb.run(lb.set_customer, "VT Kumar Textiles")
    print("filled:", lb.run(lb.add_item, -1, "VT Dhoti", 2, 350)["amount"])
c = VyaparController(lambda *a: None).detect()


def dump(tag):
    o = c.observe()
    print(f"--- {tag}: nodes={len(o.nodes)}")
    for n in o.nodes:
        if n.name.startswith("Close transaction tab") or n.name == "Open new transaction tab" or \
                (n.ctype == "Text" and n.rect[1] < 60 and n.rect[2] > 0 and n.rect[0] < 1100) or \
                n.aid in ("salePurchasePartyDropdown", "salePurchaseItemDropdown0", "qty0"):
            print(f"   {n.ctype:<8} aid={n.aid!r:<28} name={n.name[:40]!r:<44} val={n.value!r:<14} rect={n.rect} off={n.offscreen} "
                  f"sel={n.selected} inv={n.el.GetCurrentPropertyValue(30031)} selItem={n.el.GetCurrentPropertyValue(30036)}")


dump("before")
if "plus" in args:
    c.bring_to_front()
    o = c.observe()
    plus = [n for n in o.nodes if n.ctype == "Button" and n.name == "Open new transaction tab"]
    print("plus buttons:", len(plus))
    t = time.perf_counter()
    uia.invoke(plus[0])
    time.sleep(1.2)
    print(f"invoked in {(time.perf_counter() - t) * 1000:.0f} ms (incl. 1.2 s wait)")
    dump("after +")
