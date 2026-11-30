"""DEV: open the Tax Rate list and the Select Unit dialog of the BLANK Add Item panel and list their options."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vyapar_operator import _keyboard as kb, uia
from vyapar_operator.vyapar_controller import VyaparController
c = VyaparController(lambda *a: None).detect(); c.bring_to_front()
assert c.find_aid("itemName") is not None and c.val("itemName") == "", "blank Add Item panel not open"
base = {(n.aid, n.name) for n in c.observe().nodes}
uia.expand(c.node("itemTaxRate")); time.sleep(0.8)
o = c.observe()
print("TAX OPTIONS:", [ (n.ctype, n.aid, n.name, n.el.GetCurrentPropertyValue(30036), n.el.GetCurrentPropertyValue(30031)) for n in o.nodes if (n.aid, n.name) not in base and n.rect[2] > 0 and n.ctype in ("MenuItem", "ListItem", "Button", "Text", "Option")][:60])
uia.collapse(c.node("itemTaxRate")); time.sleep(0.5)
print("panel still open after Esc:", c.find_aid("itemName") is not None)
base = {(n.aid, n.name) for n in c.observe().nodes}
o = c.observe(); unit = next(n for n in o.nodes if n.ctype == "Button" and n.name == "Select Unit")
uia.invoke(unit); time.sleep(0.8)
o = c.observe()
print("UNIT DIALOG:", [(n.ctype, n.aid, n.name[:40], n.value) for n in o.nodes if (n.aid, n.name) not in base and n.rect[2] > 0 and n.ctype in ("Edit", "Button", "Text", "ListItem", "ComboBox")][:60])
