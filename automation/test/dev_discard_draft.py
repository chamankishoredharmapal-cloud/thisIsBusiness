"""DEV/TEST ONLY - discards the currently open UNSAVED Sale draft so live tests can be repeated.
Not used by the engine (the engine has no Esc/close/discard capability). Never run this on a bill you want to keep.
Sequence: Vyapar foreground -> Esc -> Vyapar's own 'changes will be discarded' prompt -> its OK/Yes button (UIA Invoke)."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vyapar_operator import uia, _keyboard as kb
from vyapar_operator.vyapar_controller import VyaparController

c = VyaparController(lambda *a: None).detect()
c.bring_to_front()
o = c.observe()
if not o.sale_open:
    print("no Sale form open - nothing to discard"); sys.exit(0)
kb._send([kb._ki(0x1B), kb._ki(0x1B, 0, kb.KEYEVENTF_KEYUP)])  # Esc
t0 = time.time()
while time.time() - t0 < 3:
    o = c.observe()
    if not o.sale_open:
        print("Sale form closed (it was blank)"); sys.exit(0)
    txt = " ".join(n.name for n in o.nodes if n.visible and n.ctype == "Text")
    btns = [n for n in o.nodes if n.visible and n.ctype == "Button" and n.name.strip().lower() in ("ok", "yes", "discard")]
    if "discard" in txt.lower() and len(btns) == 1:
        print("engine dialog detector saw:", o.dialogs, "| invoke available:", btns[0].el.GetCurrentPropertyValue(30031), btns[0].name)
        uia.invoke(btns[0])
        c.wait(lambda o: not o.sale_open, "form closed", 3)
        print("draft discarded"); sys.exit(0)
    time.sleep(0.1)
print("discard prompt not found; dialog texts:", [n.name for n in o.nodes if n.visible and n.ctype in ("Text", "Button") and n.rect[1] > 100][:40])
sys.exit(1)
