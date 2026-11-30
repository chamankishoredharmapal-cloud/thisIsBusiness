"""DEV: open a blank master-data form with a documented shortcut and dump its controls (read-only otherwise).
  python test\\dev_dump_dialog.py party|item|none
Never types, never saves. Leaves the blank form open for inspection."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vyapar_operator import _keyboard as kb  # noqa: E402
from vyapar_operator import uia  # noqa: E402
from vyapar_operator.vyapar_controller import VyaparController  # noqa: E402

what = sys.argv[1] if len(sys.argv) > 1 else "none"
c = VyaparController(lambda *a: None).detect()
c.bring_to_front()
o = c.observe()
f = uia.focused_element()
if what != "none":
    if o.sale_open or (f and f.ctype == "Edit"):
        sys.exit("refusing: a form is open or a text field has focus")
    kb.chord("ALT", "N" if what == "party" else "A") if ("N" in kb.VK or what != "party") else None
    time.sleep(1.2)
    o = c.observe()
for n in o.nodes:
    if n.rect[2] > 0 and (n.aid or n.ctype in ("Edit", "Button", "CheckBox", "ComboBox", "TabItem", "RadioButton")
                          or (n.ctype == "Text" and n.name.strip())) and n.rect[0] > 200:
        print(n.idx, n.ctype, repr(n.aid), repr(n.name[:50]), repr(n.value)[:30] if n.value is not None else "",
              n.rect, "tog" + str(n.toggle) if n.toggle is not None else "", "F" if n.focus else "")
