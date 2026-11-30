"""Whisper provider through the real Voice Bill window (fake Vyapar, recorded WAVs instead of the microphone).

  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_whisper_provider_ui.py

Proves the refactor kept the local-Whisper path working: WAV -> WhisperProvider (faster-whisper) ->
TranscriptResult -> agent -> six-stage pipeline log. Nothing touches the real Vyapar."""
import glob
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
from vvoice.audio import load_wav  # noqa: E402
from vvoice.catalog import Catalog  # noqa: E402
from vvoice.fake_operator import FakeOperator  # noqa: E402

CAT = Catalog("fake", firms=["rajulu", "ranilu"], parties=["ramraju", "VT Kumar Textiles"],
              items=[{"name": "VT Dhoti", "price": 350, "tax_id": None}, {"name": "Sample Item", "price": 100, "tax_id": None}])
LOGDIR = os.path.join(config.LOG_DIR, "test_whisper_provider")
os.makedirs(LOGDIR, exist_ok=True)
config.LOG_DIR = LOGDIR
for f in os.listdir(LOGDIR):
    os.remove(os.path.join(LOGDIR, f))
_base = config.load
config.load = lambda: dict(_base(), speech_provider="whisper", speak_replies=False, save_audio=False)
agent_ui.Speaker.say = lambda self, *a, **k: None
WAVS = sorted(glob.glob(os.path.join(ROOT, "test", "audio", "agent", "*.wav")))[:3]


class TestUI(agent_ui.AgentUI):
    def _load(self):
        self.op = FakeOperator(CAT)
        sp = speech.make(self.cfg, self._on_transcript, self._on_speech_status)
        sp.load(CAT)
        ag = Agent(CAT, self.op, self._from_agent)
        ag.watch["db"] = self.op.db()
        self.q.put(("loaded", (CAT, sp, ag, 0.0)))


def recs():
    p = os.path.join(LOGDIR, time.strftime("pipeline-%Y%m%d.jsonl"))
    return [json.loads(x) for x in open(p, encoding="utf-8")] if os.path.exists(p) else []


OUT = []


def driver():
    t0 = time.time()
    while UI.sp is None and time.time() - t0 < 120:
        time.sleep(0.2)
    ok = isinstance(UI.sp, speech.WhisperProvider)
    for w in WAVS:
        n = len(recs())
        UI.sp.transcribe_audio(load_wav(w))
        t = time.time()
        while len(recs()) <= n and time.time() - t < 30:
            time.sleep(0.1)
        r = recs()[-1] if len(recs()) > n else {}
        good = r.get("provider") == "whisper" and bool(r.get("raw_transcript")) and "validated" in r
        ok &= good
        OUT.append(f"{'ok  ' if good else 'FAIL'} {os.path.basename(w)}: {r.get('raw_transcript')!r} -> {r.get('intents')} "
                   f"-> {r.get('validated', {}).get('outcome')}")
    ok &= UI.op.saved == 0
    OUT.append(f"\nwhisper provider through the UI: {'PASS' if ok and WAVS else 'FAIL'} ({len(WAVS)} recordings, nothing saved)")
    UI.root.after(0, UI.root.destroy)


root = tk.Tk()
UI = TestUI(root)
threading.Thread(target=driver, daemon=True).start()
root.after(240000, root.destroy)
root.mainloop()
print("\n".join(OUT))
sys.exit(0 if OUT and "PASS" in OUT[-1] else 1)
