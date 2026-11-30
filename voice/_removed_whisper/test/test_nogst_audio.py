"""Audio-level no-GST tests: speech (Windows TTS WAVs + the user's real recordings) -> Whisper (with the live
context hint) -> session. Uses the same ASR/prompt/hint code path as the window.
  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_nogst_audio.py"""
import glob
import os
import subprocess
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from vvoice import catalog, config  # noqa: E402
from vvoice.asr import ASR  # noqa: E402
from vvoice.audio import load_wav  # noqa: E402
from vvoice.session import Session  # noqa: E402

AUD = os.path.join(ROOT, "test", "audio", "nogst")
os.makedirs(AUD, exist_ok=True)


def tts(name, text):
    p = os.path.join(AUD, name + ".wav")
    if not os.path.exists(p):
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                        "$s.Rate=-1; $s.SetOutputToWaveFile($env:VV_OUT); $s.Speak($env:VV_SAY); $s.Dispose()"],
                       env={**os.environ, "VV_SAY": text, "VV_OUT": p}, check=True)
    return p


cfg = config.load()
cat = catalog.load(cfg["company_file"])
asr = ASR(cfg["whisper_model"], cfg["cpu_threads"])
base = ASR.prompt_for(cat)
ok = bad = 0


def hear(s, audio):
    h = s.asr_hint()
    return asr.transcribe(audio, (h + " " + base).strip() if h else base)[0]


def check(name, got, want, heard=""):
    global ok, bad
    flag = "ok  " if got == want else "FAIL"
    if got == want:
        ok += 1
    else:
        bad += 1
    print(f"{flag} {name:<48} heard: {heard!r}")


start_wav = load_wav(tts("start", "Add a new party named Subhaya Textiles."))


def started():
    s = Session(cat)
    t = hear(s, start_wav)
    o = s.handle(t)
    assert o["question"] and "GSTIN" in o["question"]["text"], (t, o["question"])
    return s


print("--- spoken no-GST variations (TTS through Whisper)")
for i, ph in enumerate(["No GST.", "No GST number.", "They don't have GST.", "Not registered for GST.", "Unregistered.",
                        "GST not applicable."]):
    s = started()
    t = hear(s, load_wav(tts(f"v{i}", ph)))
    o = s.handle(t)
    check(f"no-GST {ph!r}", (o["flow"]["spec"]["no_gst"], o["flow"]["spec"]["gstin"]), (True, None), t)

print("--- unclear speech / silence must re-ask")
for i, ph in enumerate(["No fees received.", "Hmm, let me think.", "Okay."]):
    s = started()
    t = hear(s, load_wav(tts(f"u{i}", ph)))
    o = s.handle(t)
    check(f"unclear {ph!r}", (o["flow"]["spec"]["no_gst"], "GSTIN" in o["question"]["text"]), (False, True), t)
s = started()
t = hear(s, np.zeros(16000 * 2, np.float32))
check("silence -> empty transcript (never 'no GST')", t, "", t)
t = hear(s, (np.random.default_rng(1).standard_normal(16000 * 2) * 0.002).astype(np.float32))
check("low noise -> empty transcript", t, "", t)

print("--- registered party regression (spelled GSTIN)")
s = started()
t = hear(s, load_wav(tts("g1", "GST number is 3 6, A, A, A, C, R, 1 2 3 4, A, 1, Z, 4.")))
o = s.handle(t)
check("valid GSTIN", (o["flow"]["spec"]["gstin"], o["flow"]["spec"]["no_gst"]), ("36AAACR1234A1Z4", False), t)

print("--- the user's real recordings 2026-11-25 04:04-04:06 (GSTIN question open)")
want = {"040444": True, "040505": True, "040520": True, "040543": True, "040630": True}
for f in sorted(glob.glob(os.path.join(ROOT, "logs", "audio", "utt-20261125-040[4-6]*.wav"))):
    k = os.path.basename(f)[13:19]
    if k not in want:
        continue
    s = started()
    t = hear(s, load_wav(f))
    o = s.handle(t)
    got = o["flow"]["spec"]["no_gst"] or ("Did you mean NO GST" in o["question"]["text"])
    check(f"real {k}", got, want[k], t)

print(f"{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
