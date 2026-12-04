"""DEV: in a BLANK Add Party dialog, list GST Type options + required ('*') labels, then close without saving."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vyapar_operator import uia
from vyapar_operator.vyapar_controller import VyaparController
from vyapar_operator.safety_guard import EmergencyStop, InputGate
c = VyaparController(lambda *a: None).detect(); c.bring_to_front()
es = EmergencyStop().start(); g = InputGate(es, c.hwnd, c.pids, lambda *a: None)
o = c.observe()
assert not o.sale_open and c.find_aid("partyName") is None and c.find_aid("itemName") is None, "a form is open"
g.open_master_shortcut("party"); c.wait_fast(lambda: c.find_aid("partyName") is not None, "dialog", 5, safe=False)
o = c.observe()
print("required labels:", [n.name for n in o.nodes if n.ctype == "Text" and n.name.strip().endswith("*") and n.rect[2] > 0],
      [n.name for n in o.nodes if n.ctype == "Text" and n.name.strip() == "*" and n.rect[2] > 0])
gt = c.node("gstTypeDropDown"); print("gst type now:", gt.value, "| patterns expand:", gt.el.GetCurrentPropertyValue(30028), "invoke:", gt.el.GetCurrentPropertyValue(30031))
base = {(n.name, n.rect) for n in o.nodes if n.ctype == "ListItem"}
uia.expand(gt); time.sleep(0.8)
opts = [n.name for n in c.observe().nodes if n.ctype == "ListItem" and n.rect[2] > 0 and (n.name, n.rect) not in base]
print("GST TYPE OPTIONS:", opts)
print("esc:", g.close_picker()); time.sleep(0.5)
print("gst type after Esc:", c.val("gstTypeDropDown"))
g.discard_master(c.node("close"), "party"); time.sleep(0.6)
print("dialog open:", c.find_aid("partyName") is not None)
es.close()
