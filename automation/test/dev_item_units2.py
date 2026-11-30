"""DEV: list base-unit options, Esc the list, close unit dialog and the BLANK Add Item panel without saving."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vyapar_operator import _keyboard as kb, uia
from vyapar_operator.vyapar_controller import VyaparController
c = VyaparController(lambda *a: None).detect(); c.bring_to_front()
esc = lambda: (kb._send([kb._ki(0x1B), kb._ki(0x1B, 0, kb.KEYEVENTF_KEYUP)]), time.sleep(0.6))
uia.expand(c.node("itemBaseUnit")); time.sleep(0.8)
o = c.observe()
print("UNITS:", [n.name for n in o.nodes if n.ctype == "ListItem" and n.rect[2] > 0])
esc()
print("unit dialog still open:", c.find_aid("itemBaseUnit") is not None, "| panel:", c.find_aid("itemName") is not None)
o = c.observe()
cl = [n for n in o.nodes if n.ctype == "Button" and n.name == "Close" and n.rect[2] > 0]
if cl and c.find_aid("itemBaseUnit") is not None:
    uia.invoke(cl[0]); time.sleep(0.6)
print("unit dialog after Close:", c.find_aid("itemBaseUnit") is not None, "| panel:", c.find_aid("itemName") is not None)
uia.invoke(c.node("formCloseIcon")); time.sleep(0.8)
o = c.observe()
print("panel after close icon:", c.find_aid("itemName") is not None, "| dialogs:", o.dialogs)
print([ (n.ctype, n.aid, n.name[:50]) for n in o.nodes if n.rect[2] > 0 and n.ctype in ("Button", "Text") and 250 < n.rect[1] < 450 and n.rect[0] > 350][:12])
