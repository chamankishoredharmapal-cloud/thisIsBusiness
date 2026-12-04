"""DEV (read-only navigation): open Sale > Sale Invoices, open the first row's action menu, list its entries."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vyapar_operator import uia
from vyapar_operator.vyapar_controller import VyaparController
c = VyaparController(lambda *a: None).detect(); c.bring_to_front()
o = c.observe()
assert not o.sale_open and c.find_aid("itemName") is None and c.find_aid("partyName") is None, "a form is open"
acc = c.node("LEFT_NAV_SALE_ACCORDION")
if uia.expand_state(acc) != 1:
    try: uia.expand(acc)
    except Exception: uia.invoke(acc)
time.sleep(0.6)
o = c.observe()
link = [n for n in o.nodes if n.rect[2] > 0 and n.name.strip() in ("Sale Invoices", "Sale Invoice") and n.ctype in ("Button", "Hyperlink", "Text", "ListItem")]
print("links:", [(n.ctype, n.aid, n.name) for n in link])
tgt = next((n for n in link if n.aid == "LEFT_NAV_TXN_TYPE_SALE"), None)
uia.invoke(tgt); time.sleep(1.5)
o = c.observe()
for n in o.nodes:
    if n.rect[2] > 0 and n.rect[0] > 230 and n.ctype in ("Button", "MenuItem", "Text", "DataItem", "50029") and (n.aid or n.name.strip()):
        print(n.idx, n.ctype, repr(n.aid), repr(n.name[:60]), n.rect)
