"""Microphone check (never touches Vyapar). Uses the same device choice as Voice Bill (config "input_device").
  python tools\\mic_check.py --list                     list microphones, show which one Voice Bill will use
  python tools\\mic_check.py SECONDS                    record and print the level (speak during it)
  python tools\\mic_check.py SECONDS "sentence" [out]   also make Windows speak the sentence through the speakers
  set VV_MIC=<name part>  to try another device without changing config"""
import os
import subprocess
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vvoice import config  # noqa: E402
from vvoice.audio import SILENT_PEAK, Recorder, input_devices, pick_input_device, save_wav  # noqa: E402

pref = os.environ.get("VV_MIC") or config.load().get("input_device", "default")
if "--list" in sys.argv:
    chosen = pick_input_device(pref)
    for d in input_devices():
        print(("-> " if d["index"] == chosen[0] else "   ") + f"{d['index']:>3}  {d['api']:<20} {d['rate']:>6} Hz  {d['name']}")
    print(f"\nVoice Bill uses: {chosen[2]}  (config input_device = {pref!r})")
    sys.exit(0)

secs = float(sys.argv[1]) if len(sys.argv) > 1 else 3
say = sys.argv[2] if len(sys.argv) > 2 else None
out = sys.argv[3] if len(sys.argv) > 3 else None
r = Recorder(pref)
print("input device:", r.name, r.sr, "Hz  - speak now")
time.sleep(0.5)                       # the stream is already open; give a Bluetooth link a moment
r.start()
t0 = time.time()
if say:
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                    "$s.Rate=-1; $s.Volume=100; $s.Speak($env:VV_SAY)"], env={**os.environ, "VV_SAY": say})
while time.time() - t0 < secs:
    time.sleep(0.05)
a = r.stop()
r.close()
peak = float(np.abs(a).max()) if len(a) else 0.0
print(f"samples={len(a)} peak={peak:.3f} rms={np.sqrt((a ** 2).mean()) if len(a) else 0:.4f}  "
      + ("SILENT - Voice Bill would say 'No sound from the microphone'" if peak < SILENT_PEAK else
         "OK - sound received" if peak > 0.05 else "LOW - speak closer / raise the input level"))
if out:
    save_wav(out, a)
