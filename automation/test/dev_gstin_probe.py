"""DEV: type a FAKE checksum-valid GSTIN into the open BLANK Add Party dialog and watch what Vyapar changes."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vyapar_operator import _keyboard as kb, uia
from vyapar_operator.vyapar_controller import VyaparController
c = VyaparController(lambda *a: None).detect(); c.bring_to_front()
def snap():
    o = c.observe()
    return {(n.ctype, n.aid, n.name[:40]): (n.value, n.rect[2] > 0) for n in o.nodes if n.ctype in ("Edit", "ComboBox", "Text", "Button")}
title = c.find_aid("add-edit-party-dialog-title")
assert title is not None and c.val("partyName") == "", "Add Party dialog not open or not blank"
before = snap()
g = c.node("gstin"); uia.set_focus(g); time.sleep(0.2)
assert uia.focused_element().aid == "gstin"
kb.text(sys.argv[1] if len(sys.argv) > 1 else "36AAACR1234A1Z4")
for t in (0.5, 1.5, 4.0):
    time.sleep(t - (0 if t == 0.5 else (0.5 if t == 1.5 else 1.5)))
    now = snap()
    ch = {k: (before.get(k), v) for k, v in now.items() if before.get(k) != v}
    print(f"after {t}s changes:", {f"{k[0]}:{k[1] or k[2]}": v for k, v in ch.items()})
