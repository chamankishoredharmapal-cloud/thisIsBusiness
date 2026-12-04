"""Wispr command box, end to end through the REAL command window - with a stand-in for Wispr and a FAKE Vyapar.

  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_wispr_bridge_ui.py

Wispr mode = Wispr Flow is the only voice application; this program is a text command box + the existing engine.
Real here: the command window (agent_ui, text mode), the Windows clipboard + real Ctrl+V / real typed keystrokes
(SendInput) into the focused box, paste/burst detection, Enter-to-submit, giving the keyboard back to the box
after the (fake) Vyapar took it, TranscriptResult, the agent, the pipeline log.
Simulated: Wispr's recognition (the stand-in inserts a known sentence) and Vyapar (FakeOperator, nothing saved).
Also checked: in Wispr mode no microphone stream, no speech recognizer and no hotkey are started.
"""
import ctypes
import json
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from vvoice import config  # noqa: E402

sys.path.insert(0, config.AUTOMATION_DIR)
import tkinter as tk  # noqa: E402

from vvoice import agent_ui, speech  # noqa: E402
from vvoice.agent import Agent  # noqa: E402
from vvoice.catalog import Catalog  # noqa: E402
from vvoice.fake_operator import FakeOperator  # noqa: E402

CAT = Catalog("fake", firms=["rajulu", "ranilu"],                   # the real TEST-company names
              parties=["ramraju", "VT Lakshmi Silks", "VT Lakshmi Sarees", "VT Kumar Textiles", "VT Zebra Traders"],
              items=[{"name": n, "price": p, "tax_id": None} for n, p in
                     [("Sample Item", 100), ("VT Cotton Towel", 120), ("VT Dhoti", 350), ("VT Silk Saree", 500),
                      ("VT Silk Saree Premium", 1500), ("VT Zebra Cloth", 200)]])
LOGDIR = os.path.join(config.LOG_DIR, "test_wispr_bridge")
os.makedirs(LOGDIR, exist_ok=True)
config.LOG_DIR = LOGDIR
for f in os.listdir(LOGDIR):
    os.remove(os.path.join(LOGDIR, f))
_base = config.load
config.load = lambda: dict(_base(), speak_replies=False)

u32 = ctypes.windll.user32
u32.GetForegroundWindow.restype = ctypes.c_void_p


class _KI(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_size_t)]


class _IN(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KI), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", ctypes.c_ulong), ("u", _U)]


def keys(seq):
    """seq: [(vk, scan, flags)] -> SendInput."""
    arr = (_IN * len(seq))()
    for i, (vk, scan, fl) in enumerate(seq):
        arr[i].type = 1
        arr[i].ki.wVk, arr[i].ki.wScan, arr[i].ki.dwFlags = vk, scan, fl
    u32.SendInput(len(seq), arr, ctypes.sizeof(_IN))


def ctrl_v():
    keys([(0xA2, 0, 0), (0x56, 0, 0), (0x56, 0, 2), (0xA2, 0, 2)])


def type_text(text, delay):
    for ch in text:
        keys([(0, ord(ch), 4), (0, ord(ch), 4 | 2)])
        time.sleep(delay)


def enter():
    keys([(0x0D, 0, 0), (0x0D, 0, 2)])


class StealingFake(FakeOperator):
    """Like Vyapar: the automation brings Vyapar to the front while it fills the bill."""
    def add_item(self, *a, **k):
        u32.SetForegroundWindow(ctypes.c_void_p(u32.GetShellWindow()))
        return super().add_item(*a, **k)


class TestUI(agent_ui.AgentUI):
    def _load(self):
        self.op = StealingFake(CAT)
        sp = speech.WisprText(self._on_transcript)
        ag = Agent(CAT, self.op, self._from_agent)
        ag.watch["db"] = self.op.db()
        self.q.put(("loaded", (CAT, sp, ag, 0.0)))


def recs():
    p = os.path.join(LOGDIR, time.strftime("pipeline-%Y%m%d.jsonl"))
    return [json.loads(x) for x in open(p, encoding="utf-8")] if os.path.exists(p) else []


def wait_new(n, secs=15):
    t = time.time()
    while len(recs()) <= n and time.time() - t < secs:
        time.sleep(0.1)
    r = recs()
    return r[-1] if len(r) > n else {}


def on_ui(fn):
    done = threading.Event()
    box = {}
    UI.root.after(0, lambda: (box.update(v=fn()), done.set()))
    done.wait(5)
    return box.get("v")


RESULT = []


def driver():
    ok = bad = 0

    def check(name, cond, info=""):
        nonlocal ok, bad
        ok += bool(cond)
        bad += not cond
        RESULT.append(("ok   " if cond else "FAIL ") + name + ("" if cond else f"   -> {info}"))
    t0 = time.time()
    while (UI.sp is None or UI.agent is None) and time.time() - t0 < 20:
        time.sleep(0.1)
    time.sleep(1.0)
    check("Wispr mode: no hotkey registered", not hasattr(UI, "ptt"))
    check("Wispr mode: no microphone / recognizer loaded", "sounddevice" not in sys.modules and
          "faster_whisper" not in sys.modules and not hasattr(UI.sp, "rec"), [m for m in ("sounddevice", "faster_whisper")
                                                                              if m in sys.modules])
    check("at start the command box has the keyboard", on_ui(UI.box_ready), UI._fg_title())

    sentences = ["Make a sale for Ram Raju, add 2 dhoti at $3.50 each.", "Add 1 more dhoti.",
                 "Change rate to ₹400.", "Check the bill."]
    for i, s in enumerate(sentences):
        ready = on_ui(UI.box_ready)
        check(f"[{i + 1}] before dictating: command box ready (after Vyapar had the keyboard)", ready, UI._fg_title())
        if not ready:
            break                                  # never paste into another window
        n = len(recs())
        on_ui(lambda: (UI.root.clipboard_clear(), UI.root.clipboard_append(s)))
        ctrl_v()                                   # this is how Wispr inserts its text
        r = wait_new(n)
        check(f"[{i + 1}] Wispr paste submitted automatically, raw == pasted", r.get("raw_transcript") == s and
              r.get("provider") == "wispr", r.get("raw_transcript"))
        RESULT.append(f"     RAW {r.get('raw_transcript')!r} -> {r.get('intents')} -> "
                      f"{r.get('validated', {}).get('outcome')} -> bill {r.get('execution', {}).get('bill_after', {}).get('rows')}")
        time.sleep(0.5)
    rows = [(x["item"], float(x["qty"]), float(x["rate"])) for x in UI.op.screen().get("filled", [])]
    check("bill: ramraju, VT Dhoti 3 x 400", UI.op.screen().get("customer") == "ramraju" and
          rows == [("VT Dhoti", 3.0, 400.0)], rows)

    # hand typing: NOT submitted until Enter (no partial commands)
    n = len(recs())
    if on_ui(UI.box_ready):
        type_text("Read total", 0.12)              # a person typing (~8 keys/s)
        time.sleep(1.5)
        check("hand-typed text is NOT submitted without Enter", len(recs()) == n and
              on_ui(lambda: UI.wvar.get()) == "Read total", (len(recs()) - n, on_ui(lambda: UI.wvar.get())))
        enter()
        r = wait_new(n)
        check("... Enter submits it (provider 'typed')", r.get("provider") == "typed" and r.get("intents") == ["TOTAL"], r)
    # Wispr typing characters very fast instead of pasting: still taken automatically once it stops
    n = len(recs())
    if on_ui(UI.box_ready):
        type_text("Review bill.", 0.004)
        r = wait_new(n)
        check("fast machine-typed burst (Wispr) submitted automatically", r.get("provider") == "wispr" and
              r.get("intents") == ["REVIEW"], r)
    check("nothing saved", UI.op.saved == 0, UI.op.saved)
    check("command box empty at the end", on_ui(lambda: UI.wvar.get()) == "", on_ui(lambda: UI.wvar.get()))
    RESULT.append(f"\n{ok} passed, {bad} failed")
    UI.root.after(0, UI.root.destroy)


root = tk.Tk()
UI = TestUI(root)
threading.Thread(target=driver, daemon=True).start()
root.after(120000, root.destroy)
root.mainloop()
print("\n".join(RESULT))
with open(os.path.join(LOGDIR, "result.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(RESULT))
sys.exit(0 if RESULT and RESULT[-1].strip().endswith(" 0 failed") else 1)
