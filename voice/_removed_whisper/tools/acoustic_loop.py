"""Acoustic test: Windows TTS -> WAV -> played on a chosen OUTPUT device -> air -> real microphone -> recorded.
  python tools\\acoustic_loop.py "sentence" out.wav [output-device-substring]"""
import os
import subprocess
import sys
import tempfile
import time
import wave

import numpy as np
import sounddevice as sd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from vvoice.audio import Recorder, save_wav  # noqa: E402

text, out = sys.argv[1], sys.argv[2]
want = sys.argv[3] if len(sys.argv) > 3 else "Speakers"
tts = os.path.join(tempfile.gettempdir(), "vv_tts.wav")
subprocess.run(["powershell", "-NoProfile", "-Command",
                "Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$s.Rate=-1; $s.SetOutputToWaveFile($env:VV_OUT); $s.Speak($env:VV_SAY); $s.Dispose()"],
               env={**os.environ, "VV_SAY": text, "VV_OUT": tts}, check=True)
with wave.open(tts) as w:
    sr = w.getframerate()
    x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
apis = sd.query_hostapis()
outs = [(i, d) for i, d in enumerate(sd.query_devices()) if d["max_output_channels"] > 0 and want.lower() in d["name"].lower()
        and apis[d["hostapi"]]["name"] in ("Windows WASAPI", "MME")]
dev = outs[0][0]
print("output device:", outs[0][1]["name"], "| tts seconds:", round(len(x) / sr, 1))
r = Recorder()
print("input device:", r.name)
r.start()
time.sleep(0.3)
sd.play(x, sr, device=dev)
sd.wait()
time.sleep(0.5)
a = r.stop()
print(f"recorded {len(a) / 16000:.1f}s peak={np.abs(a).max():.3f} rms={np.sqrt((a ** 2).mean()):.4f}")
save_wav(out, a)
