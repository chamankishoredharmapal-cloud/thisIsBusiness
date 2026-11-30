"""Multi-bill matrix at AUDIO level: every turn -> Windows TTS WAV -> Whisper (same prompt/hint as the window)
-> session. When the assistant asks to confirm/choose, the simulated user answers by SPEAKING the number of the
option they meant (also via TTS + Whisper). Outcomes per case:
  EXACT      correct bill, no extra question          CONFIRMED  correct bill after answering a question
  SAFE_STOP  assistant asked to repeat (no bill)      WRONG      a bill different from what was said  (must be 0)
  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_multibill_audio.py"""
import hashlib
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from multibill_cases import CASES, CAT  # noqa: E402
from vvoice import config  # noqa: E402
from vvoice.asr import ASR  # noqa: E402
from vvoice.audio import load_wav  # noqa: E402
from vvoice.session import Session  # noqa: E402

AUD = os.path.join(ROOT, "test", "audio", "multibill")
os.makedirs(AUD, exist_ok=True)
NUMW = ["one", "two", "three", "four"]


def tts(text):
    p = os.path.join(AUD, hashlib.md5(text.encode()).hexdigest()[:12] + ".wav")
    if not os.path.exists(p):
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                        "$s.Rate=0; $s.SetOutputToWaveFile($env:VV_OUT); $s.Speak($env:VV_SAY); $s.Dispose()"],
                       env={**os.environ, "VV_SAY": text, "VV_OUT": p}, check=True)
    return p


cfg = config.load()
asr = ASR(cfg["whisper_model"], cfg["cpu_threads"])
base = ASR.prompt_for(CAT)


def say(s, text):
    h = s.asr_hint()
    return asr.transcribe(load_wav(tts(text)), (h + " " + base).strip() if h else base)[0]


tally = {"EXACT": 0, "CONFIRMED": 0, "SAFE_STOP": 0, "WRONG": 0, "ASK_OK": 0, "ASK_MISSED": 0}
for name, turns, (kind, want) in CASES:
    s = Session(CAT)
    heard, inv, o, answered = [], None, None, 0
    expected_names = set()
    if kind == "RUN":
        expected_names = {want["customer"], want["company"]} | {i["name"] for i in want["items"]}
    queue = list(turns)
    while queue:
        txt = say(s, queue.pop(0))
        heard.append(txt)
        o = s.handle(txt)
        if o["action"] == "RUN":
            inv = s.invoice_json()
            break
        q = o["question"] or {}
        if kind == "RUN" and q.get("kind") == "CHOOSE_FIX" and "remove" in q.get("text", "") and answered < 3:
            import re as _re
            opts = _re.findall(r"(\d)\) ([^(]+?) \(", q["text"])
            hit = [int(k) for k, nm in opts if nm.strip() not in {i["name"] for i in want["items"]}]
            if len(hit) == 1:   # the user says which row they wanted removed
                queue.insert(0, f"Number {NUMW[hit[0] - 1]}.")
                answered += 1
                continue
        if kind == "RUN" and q.get("kind") in ("CONFIRM", "CHOOSE") and answered < 3:
            hit = [k for k, opt in enumerate(q.get("options") or []) if opt in expected_names]
            if len(hit) == 1:   # the user picks what they meant, by voice
                queue.insert(0, f"Number {NUMW[hit[0]]}.")
                answered += 1
    if kind == "RUN":
        if inv is None:
            res = "SAFE_STOP"
        elif inv == want:
            res = "CONFIRMED" if answered else "EXACT"
        else:
            res = "WRONG"
    else:
        qq = ((o["question"] or {}).get("text", "") + " " + " ".join(o["notes"])).lower()
        res = "ASK_OK" if inv is None and want.lower() in qq else ("WRONG" if inv is not None else "ASK_MISSED")
    tally[res] += 1
    print(f"{res:<10} {name}")
    if res in ("WRONG", "SAFE_STOP", "ASK_MISSED"):
        print("     heard:", heard)
        print("     asked:", (o["question"] or {}).get("text"))
        if res == "WRONG":
            print("     got:  ", inv, "\n     want: ", want)
print(tally)
sys.exit(1 if tally["WRONG"] or tally["ASK_MISSED"] else 0)
