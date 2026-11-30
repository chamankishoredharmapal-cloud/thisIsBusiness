"""Benchmark faster-whisper models on recorded WAVs (CPU, int8).  python tools\\bench_asr.py wav [wav...]"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, ".cache", "hf"))
sys.path.insert(0, ROOT)
from faster_whisper import WhisperModel  # noqa: E402

from vvoice.audio import load_wav  # noqa: E402

PROMPT = "Sale invoice. Customer ramraju. Items: Sample Item, DOD sarees. Quantity, rate, rupees, each."
for name in (sys.argv[1].split(",") if sys.argv[1].count(".en") else ["base.en", "small.en"]):
    pass
models = os.environ.get("BENCH_MODELS", "base.en,small.en").split(",")
wavs = sys.argv[1:]
for m in models:
    t = time.perf_counter()
    model = WhisperModel(m, device="cpu", compute_type="int8", download_root=os.path.join(ROOT, "models"),
                         cpu_threads=8)
    load = time.perf_counter() - t
    for w in wavs:
        a = load_wav(w)
        a = a / max(1e-4, float(abs(a).max())) * 0.9  # normalise gain
        t = time.perf_counter()
        segs, info = model.transcribe(a, language="en", beam_size=5, initial_prompt=PROMPT, vad_filter=False)
        text = " ".join(s.text.strip() for s in segs)
        dt = time.perf_counter() - t
        print(f"{m:<9} load {load:5.1f}s  audio {len(a) / 16000:4.1f}s  transcribe {dt:5.2f}s  | {text}")
