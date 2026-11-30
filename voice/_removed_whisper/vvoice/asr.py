"""Speech recognition: faster-whisper (CTranslate2, CPU int8), fully offline once the model is on E:."""
from __future__ import annotations

import os
import time

import numpy as np

from . import config


PROMPT_EXAMPLE = "Example: 2 Sample Item at 100, and 3 Dhoti at 350."   # chosen by test\test_multibill_audio.py: 12 exact + 2 confirmed, 0 wrong (vs 10+3, 0 wrong without)


class ASR:
    def __init__(self, model: str, threads: int = 8):
        from faster_whisper import WhisperModel  # imported late: config sets offline env first
        t = time.perf_counter()
        self.model = WhisperModel(model, device="cpu", compute_type="int8", download_root=config.MODELS_DIR,
                                  cpu_threads=threads, local_files_only=True)
        self.name = model
        self.load_s = time.perf_counter() - t

    @staticmethod
    def prompt_for(catalog) -> str:
        """Vocabulary hint: the real company / customer / item names, so Whisper spells them the Vyapar way."""
        parts = ["Sale bill."]
        if catalog.firms:
            parts.append("Company " + ", ".join(catalog.firms[:10]) + ".")
        if catalog.parties:
            parts.append("Customer " + ", ".join(catalog.parties[:40]) + ".")
        if catalog.items:
            parts.append("Items " + ", ".join(catalog.item_names[:60]) + ".")
        parts.append("Quantity, rate, rupees each, payment received, GST, GSTIN, HSN.")
        # formatting example: shows Whisper that 'at 100 and 2 X' are two numbers (it otherwise writes 'at 102 X')
        parts.append(os.environ.get("VV_PROMPT_EX", PROMPT_EXAMPLE))
        return " ".join(p for p in parts if p)[:900]

    def transcribe(self, audio: np.ndarray, prompt: str = "") -> tuple[str, float]:
        t = time.perf_counter()
        if len(audio) < 16000 * 0.3:
            return "", 0.0
        peak = float(np.abs(audio).max())
        if peak < 0.003:          # silence: do not let Whisper hallucinate
            return "", 0.0
        audio = (audio / peak * 0.9).astype(np.float32)
        segs, _ = self.model.transcribe(audio, language="en", beam_size=5, initial_prompt=prompt or None,
                                        vad_filter=True, vad_parameters={"min_silence_duration_ms": 700},
                                        condition_on_previous_text=False, no_speech_threshold=0.6)
        text = " ".join(s.text.strip() for s in segs if s.no_speech_prob < 0.8).strip()
        return text, time.perf_counter() - t


class TwoTierASR:
    """Short utterances (commands, answers, corrections) on base.en, longer ones (item lists) on small.en.
    Measured on this PC: short clips base.en 0.8 s vs small.en 2.1 s with identical text on 12/13 short clips;
    long clips keep small.en for accuracy."""

    def __init__(self, fast="base.en", accurate="small.en", threads=8, split_s=3.5):
        self.fast = ASR(fast, threads)
        self.accurate = ASR(accurate, threads)
        self.split = split_s
        self.name = f"{fast}<{split_s}s<{accurate}"
        self.load_s = self.fast.load_s + self.accurate.load_s
        z = np.zeros(16000, np.float32)
        z[::50] = 0.01
        for m in (self.fast, self.accurate):      # warm-up: the first call is slow
            m.model.transcribe(z, language="en", beam_size=1, without_timestamps=True)

    def transcribe(self, audio, prompt=""):
        m = self.fast if len(audio) < 16000 * self.split else self.accurate
        text, secs = m.transcribe(audio, prompt)
        return text, secs, m.name
