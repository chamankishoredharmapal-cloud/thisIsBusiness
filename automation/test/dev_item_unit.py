"""DEV: close an open tax menu with Esc, then open the Select Unit dialog of the blank Add Item panel and list it."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vyapar_operator import _keyboard as kb, uia
from vyapar_operator.vyapar_controller import VyaparController
c = VyaparController(lambda *a: None).detect(); c.bring_to_front()
if c.find_aid("itemName") is None:
    kb._send([kb._ki(0x1B), kb._ki(0x1B, 0, kb.KEYEVENTF_KEYUP)]); time.sleep(0.6)
print("panel visible:", c.find_aid("itemName") is not None, "tax:", c.node("itemTaxRate").name if c.node("itemTaxRate") else None)
o = c.observe(); base = {(n.aid, n.name) for n in o.nodes}
unit = next(n for n in o.nodes if n.ctype == "Button" and n.name == "Select Unit")
uia.invoke(unit); time.sleep(0.9)
o = c.observe()
for n in o.nodes:
    if (n.aid, n.name) not in base and n.rect[2] > 0 and n.ctype in ("Edit", "Button", "Text", "ListItem", "ComboBox", "CheckBox"):
        print(n.ctype, repr(n.aid), repr(n.name[:50]), repr(n.value), n.rect,
              "exp" if n.el.GetCurrentPropertyValue(30028) else "")
