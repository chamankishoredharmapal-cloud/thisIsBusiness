"""Headless pipeline for testing: audio (WAV file or live microphone) -> Whisper -> session -> [engine].
  python -m vvoice.cli --wav a.wav [--wav b.wav ...] [--run]
  python -m vvoice.cli --mic 8 [--mic 4 ...] [--run]     (records from the real microphone)
Each --wav/--mic is one spoken turn of the same conversation. With --run, a 'confirm' reaching RUN (or a ready
draft at the end) is handed to the existing engine."""
import argparse
import json
import time

from . import catalog, config, engine_bridge
from .asr import ASR
from .audio import Recorder, load_wav, save_wav
from .session import Session


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", action="append", default=[])
    ap.add_argument("--mic", action="append", type=float, default=[])
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    cfg = config.load()
    cat = catalog.load(cfg["company_file"])
    asr = ASR(cfg["whisper_model"], cfg["cpu_threads"])
    prompt = ASR.prompt_for(cat)
    s = Session(cat)
    turns = [("wav", w) for w in a.wav] + [("mic", m) for m in a.mic]
    out = None
    for kind, v in turns:
        if kind == "wav":
            audio = load_wav(v)
        else:
            r = Recorder()
            input(f"Press Enter and speak for {v} s...")
            r.start()
            time.sleep(v)
            audio = r.stop()
            save_wav(time.strftime(config.LOG_DIR + r"\cli-%H%M%S.wav"), audio)
        text, secs = asr.transcribe(audio, prompt)
        print(f"\nHEARD ({secs:.2f}s): {text}")
        out = s.handle(text)
        print("QUESTION:", out["question"]["text"] if out["question"] else None, "| READY:", out["ready"],
              "| ACTION:", out["action"], "| NOTES:", out["notes"])
        if out["action"] == "RUN":
            break
    if out and out["ready"]:
        inv = s.invoice_json()
        print("INVOICE:", json.dumps(inv))
        if a.run:
            res = engine_bridge.run(inv, print)
            print("ENGINE:", res.get("final_state"), res.get("error"))


if __name__ == "__main__":
    main()
