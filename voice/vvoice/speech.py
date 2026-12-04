"""Wispr Flow text -> TranscriptResult. Wispr Flow is the ONLY speech application: it listens, recognises and
types the finished text into the command box of the command window. This module only describes that text and
undoes dictation formatting. It has no microphone, no speech recognition and no hotkey.

    Wispr Flow -> command box -> WisprText.text_arrived() -> TranscriptResult -> Agent.submit()
"""
from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field


@dataclass
class TranscriptResult:
    text: str                       # cleaned text handed to the command layer
    raw_text: str                   # exactly what the provider produced
    provider: str                   # 'wispr' (inserted by Wispr) | 'typed' (Enter)
    timestamp: float = field(default_factory=time.time)
    confidence: float | None = None  # neither provider reports one today
    latency_ms: int | None = None
    model: str | None = None
    cleanup: list = field(default_factory=list)   # which formatting rules changed the text

    def as_log(self) -> dict:
        return asdict(self)


# ------------------------------------------------------------------ transcript cleanup (formatting only)
_CUR = r"(?:₹|\$|\brs\.?|\binr)"


def clean_transcript(raw: str) -> tuple[str, list]:
    """Undo dictation-app formatting so the existing command layer sees plain spoken words.
    Formatting only: it never decides a customer, item, quantity or rate."""
    rules = []
    t = raw or ""

    def sub(name, pat, rep, s, flags=re.I):
        new = re.sub(pat, rep, s, flags=flags)
        if new != s:
            rules.append(name)
        return new
    t = sub("lines", r"[\r\n]+\s*(?:[-*•]|\d+[.)])?\s*", ", ", t)                 # list / line breaks -> commas
    t = sub("bullet", r"^\s*(?:[-*•]|\d+[.)])\s+", "", t)
    # currency written as money: '$3.50' / '₹3.50' for spoken 'three fifty' (rupee rates are whole numbers here;
    # the same reading the command layer already uses for 'at 3.50')
    t = sub("currency_split", rf"{_CUR}\s*([1-9])\.([1-9]0)\b(?!\d|\.\d)", r"\1\2 rupees", t)
    t = sub("currency", rf"{_CUR}\s*(\d+(?:,\d{{2,3}})*(?:\.\d+)?)(?:\s*/-)?", r"\1 rupees", t)
    t = sub("currency_after", r"(\d)\s*(?:/-|rs\.?|inr)(?=\W|$)", r"\1 rupees", t)
    t = sub("rupees_twice", r"\brupees\s+rupees\b", "rupees", t)
    t = sub("thousands", r"(?<=\d),(?=\d{3}\b)", "", t)                              # 1,500 -> 1500
    t = sub("spaces", r"\s{2,}", " ", t)
    t = sub("dup_commas", r"(?:,\s*){2,}", ", ", t)
    return t.strip(" ,"), rules


def wispr_running() -> bool:
    """Is the Wispr Flow desktop app running? (process list only)"""
    import subprocess
    try:
        out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, timeout=5,
                             creationflags=0x08000000).stdout.lower()
    except Exception:
        return False
    return "wispr" in out or '"flow.exe"' in out


class WisprText:
    """The text side of the command box. Wispr inserted the text (provider 'wispr'), or it was typed and sent with
    Enter (provider 'typed'). Calls on_result(TranscriptResult, t)."""
    name = "wispr"

    def __init__(self, on_result):
        self.on_result = on_result

    def describe(self):
        return "Wispr Flow " + ("running" if wispr_running() else "NOT RUNNING - start Wispr Flow")

    def text_arrived(self, raw: str, typed=False):
        clean, rules = clean_transcript(raw)
        self.on_result(TranscriptResult(text=clean, raw_text=raw, provider="typed" if typed else "wispr",
                                        model=None if typed else "Wispr Flow", cleanup=rules), time.perf_counter())
