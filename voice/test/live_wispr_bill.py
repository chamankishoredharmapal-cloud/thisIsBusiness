"""LIVE: one bill through the real command window AND the real Vyapar (TEST company), text from a Wispr stand-in.

  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\live_wispr_bill.py

Wispr's recognition is replaced by a stand-in that pastes a known sentence with a real Ctrl+V into the command box
(exactly how Wispr inserts text) - and ONLY when the command box has the keyboard. Everything else is real:
command box -> TranscriptResult -> NLU -> agent -> LiveBill engine -> Vyapar, and after each action the command
box must get the keyboard back from Vyapar by itself (so a real Wispr dictation would land there too).
The engine's test guard refuses any firm that is not the TEST company. Nothing is saved: the bill is cancelled
with the agent's own yes/no confirmation and the company file counts are compared before/after."""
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

from vvoice import agent_ui  # noqa: E402
from vyapar_operator import bill_state  # noqa: E402
from vyapar_operator.sale_workflow import load_test_guard  # noqa: E402

CF = (load_test_guard() or {}).get("company_file")
assert CF and {f.lower() for f in (load_test_guard() or {}).get("allowed_firms", [])} == {"rajulu", "ranilu"}, \
    "test guard / TEST company (firms rajulu + ranilu) not configured - stopping"
LOGDIR = os.path.join(config.LOG_DIR, "live_wispr_bill")
os.makedirs(LOGDIR, exist_ok=True)
config.LOG_DIR = LOGDIR
for f in os.listdir(LOGDIR):
    os.remove(os.path.join(LOGDIR, f))
_base = config.load
config.load = lambda: dict(_base(), speak_replies=False)

STEPS = ["Make a sale for Ram Raju, add two dhoti at three hundred fifty each.", "Check the bill.",
         "Cancel this bill.", "Yes."]
if len(sys.argv) > 1:                      # e.g. test\live_wispr_bill.py "sentence 1" "sentence 2" ...
    STEPS = sys.argv[1:]
u32 = ctypes.windll.user32


class _KI(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_size_t)]


class _IN(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KI), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", ctypes.c_ulong), ("u", _U)]


def ctrl_v():
    seq = [(0xA2, 0), (0x56, 0), (0x56, 2), (0xA2, 2)]
    arr = (_IN * 4)()
    for i, (vk, fl) in enumerate(seq):
        arr[i].type, arr[i].ki.wVk, arr[i].ki.dwFlags = 1, vk, fl
    u32.SendInput(4, arr, ctypes.sizeof(_IN))


def recs():
    p = os.path.join(LOGDIR, time.strftime("pipeline-%Y%m%d.jsonl"))
    return [json.loads(x) for x in open(p, encoding="utf-8")] if os.path.exists(p) else []


def on_ui(fn):
    ev, box = threading.Event(), {}
    UI.root.after(0, lambda: (box.update(v=fn()), ev.set()))
    ev.wait(5)
    return box.get("v")


OUT = []


def driver():
    before = bill_state.status(CF)
    OUT.append(f"BEFORE counts {before['counts']}  sale_open={before['sale_open']}")
    t0 = time.time()
    while (UI.sp is None or UI.agent is None) and time.time() - t0 < 60:
        time.sleep(0.2)
    time.sleep(3)
    for s in STEPS:
        while UI.agent.state in ("UNDERSTANDING", "INSPECTING_SCREEN", "EXECUTING", "VERIFYING", "RECOVERING"):
            time.sleep(0.1)
        time.sleep(0.5)
        ready = on_ui(UI.box_ready)
        OUT.append(f"\ncommand box has the keyboard before '{s}': {ready}  (foreground: {UI._fg_title()!r})")
        if not ready:
            OUT.append("STOP: not pasting - the keyboard is not in the command box")
            break
        n = len(recs())
        on_ui(lambda: (UI.root.clipboard_clear(), UI.root.clipboard_append(s)))
        t = time.perf_counter()
        ctrl_v()
        while len(recs()) <= n and time.perf_counter() - t < 60:
            time.sleep(0.1)
        r = recs()[-1] if len(recs()) > n else {}
        ex = r.get("execution", {})
        OUT.append(f"PASTED {s!r}  [{time.perf_counter() - t:.1f}s paste -> done]\n"
                   f"  1 RAW        {r.get('raw_transcript')!r} (provider {r.get('provider')})\n"
                   f"  2 NORMALIZED {r.get('normalized')!r}\n  3 INTENT     {r.get('intents')}\n"
                   f"  4 ENTITIES   {json.dumps(r.get('entities'), default=str)}\n"
                   f"  5 VALIDATED  {json.dumps(r.get('validated'), default=str)}\n"
                   f"  6 EXECUTION  state={ex.get('state')} ops={ex.get('ops')} error={ex.get('error')}\n"
                   f"  REPLY        {r.get('says')}")
        if s.lower().startswith("check the bill"):
            st = bill_state.status(CF)
            OUT.append(f"  VYAPAR SCREEN (read back): customer={st.get('customer')!r} rows={st.get('rows')} "
                       f"total={st.get('total')!r}")
    time.sleep(2)
    after = bill_state.status(CF)
    OUT.append(f"\nAFTER counts {after['counts']}  sale_open={after['sale_open']}")
    OUT.append(f"company file unchanged: {after['counts'] == before['counts']}")
    UI.root.after(0, UI.root.destroy)


root = tk.Tk()
UI = agent_ui.AgentUI(root)
threading.Thread(target=driver, daemon=True).start()
root.after(300000, root.destroy)
root.mainloop()
txt = "\n".join(OUT)
print(txt)
with open(os.path.join(LOGDIR, "result.txt"), "w", encoding="utf-8") as f:
    f.write(txt)
