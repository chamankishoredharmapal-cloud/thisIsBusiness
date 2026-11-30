"""Spoken numbers -> digits. Deterministic.

  "twenty five" -> 25 · "fifteen hundred" -> 1500 · "two thousand five hundred" -> 2500 · "one lakh" -> 100000
  "a hundred" -> 100 · "one hundred and fifty each" -> 150 each
'and' is joined into a number only when the number then clearly ends (each / rupees / per / punctuation / end);
otherwise it stays an item separator: "fifteen hundred each and five sample items" keeps 1500 and 5 apart.
"""
from __future__ import annotations

import re

UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())}
UNITS.update({"oh": 0, "nil": 0})
TENS = {w: (i + 2) * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
SCALES = {"hundred": 100, "thousand": 1000, "lakh": 100000, "lakhs": 100000, "lac": 100000, "lacs": 100000,
          "crore": 10000000}
NUMWORD = set(UNITS) | set(TENS) | set(SCALES)
ENDERS = {"each", "rupees", "rupee", "rs", "per", "only", "apiece", "piece", "pieces", "pcs", ".", ",", ";", "!", "?",
          "not", "instead", "received", "paid"}

_TOKEN = re.compile(r"\d+[a-z][a-z0-9]*|\d+(?:\.\d+)?|[a-z]+(?:'[a-z]+)?|[^\sa-z\d]")  # '2d' stays one token


def _is_num(tok: str) -> bool:
    return tok in NUMWORD or bool(re.fullmatch(r"\d+(?:\.\d+)?", tok))


def _value(tokens: list[str]) -> float | None:
    """Value of a contiguous run of number tokens (no 'and')."""
    total, cur, seen = 0.0, 0.0, False
    for t in tokens:
        if re.fullmatch(r"\d+(?:\.\d+)?", t):
            cur += float(t)
            seen = True
        elif t in UNITS:
            cur += UNITS[t]
            seen = True
        elif t in TENS:
            cur += TENS[t]
            seen = True
        elif t in SCALES:
            sc = SCALES[t]
            if not seen and cur == 0:
                cur = 1
            if sc == 100:
                cur *= 100
            else:
                total += cur * sc
                cur = 0
            seen = True
        else:
            return None
    return total + cur if seen else None


def _valid_sequence(tokens: list[str]) -> bool:
    """Reject runs that are really two numbers spoken back to back ('20 5', 'five six')."""
    prev = None
    for t in tokens:
        small = t in UNITS or t in TENS or re.fullmatch(r"\d+(?:\.\d+)?", t)
        if prev is not None and small and prev[0] == "small":
            # 'twenty five' is fine (tens followed by unit), digits/units back to back are not
            if not (prev[1] in TENS and t in UNITS and 0 < UNITS[t] < 10):
                return False
        prev = ("small", t) if small else ("scale", t)
    return True


def words_to_digits(text: str) -> str:
    toks = _TOKEN.findall(text)
    out: list[str] = []
    i = 0
    while i < len(toks):
        t = toks[i]
        if not _is_num(t) and not (t == "a" and i + 1 < len(toks) and toks[i + 1] in SCALES):
            out.append(t)
            i += 1
            continue
        j = i + (1 if t == "a" else 0)
        run = []
        while j < len(toks) and _is_num(toks[j]):
            run.append(toks[j])
            j += 1
        # "... hundred and fifty each": join 'and' only if the number clearly ends right after
        if run and run[-1] in SCALES and j + 1 < len(toks) and toks[j] == "and" and _is_num(toks[j + 1]):
            k = j + 1
            tail = []
            while k < len(toks) and _is_num(toks[k]) and toks[k] not in SCALES:
                tail.append(toks[k])
                k += 1
            if tail and (k >= len(toks) or toks[k] in ENDERS):
                run += tail
                j = k
        # split runs that are two numbers ('5 2' / 'two three'): emit greedily valid prefixes
        while run:
            n = len(run)
            while n > 1 and not _valid_sequence(run[:n]):
                n -= 1
            v = _value(run[:n])
            if v is None:
                out.append(run[0])
                run = run[1:]
                continue
            out.append(str(int(v)) if v == int(v) else str(v))
            run = run[n:]
        i = j
    s = ""
    for t in out:  # re-join: no space before punctuation
        s += t if (re.fullmatch(r"[^\sa-z\d]", t) and t not in "&@") else (" " + t if s else t)
    return s.strip()
