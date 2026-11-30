"""DEV probe: in a BLANK Sale tab, type an unknown name into the party (or item) field and dump the suggestion
list (looking for Vyapar's own 'Add Party' / 'Add Item' entry). Never invokes anything; clears the field after."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vyapar_operator.live_bill import LiveBill  # noqa: E402
from vyapar_operator.safety_guard import EmergencyStop, InputGate  # noqa: E402

kind = sys.argv[1]
text = sys.argv[2]
lb = LiveBill()
lb.connect()
c = lb.ctl
c.bring_to_front()
s = lb.screen()
assert s["sale_open"] and s["blank"], "need a blank Sale tab"
aid = "salePurchasePartyDropdown" if kind == "party" else "salePurchaseItemDropdown0"
es = EmergencyStop().start()
g = InputGate(es, c.hwnd, c.pids, lambda *a: None)
g.focus(c.node(aid))
time.sleep(0.3)
g.type_text(aid, text)
time.sleep(1.2)
o = c.observe()
for n in o.nodes:
    if n.rect[2] > 0 and (n.ctype in ("ListItem", "Button", "MenuItem", "Hyperlink") or "react-autowhatever" in (n.aid or "")
                          or "add" in n.name.lower()) and n.rect[1] > 60:
        print(n.idx, n.ctype, repr(n.aid), repr(n.name[:60]), n.rect, n.selected)
g.clear_field(aid) if hasattr(g, "clear_field") else None
time.sleep(0.5)
print("value after clear", repr(c.val(aid)))
es.close()
