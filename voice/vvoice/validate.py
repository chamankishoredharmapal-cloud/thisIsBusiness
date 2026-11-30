"""Name matching against existing records. Never picks a similar-looking record silently.

  EXACT       same text ignoring case/extra spaces                         -> accepted
  NORMALIZED  same after removing spaces/punctuation and a plural 's'      -> accepted, shown to the user
              ("ram raju" -> "ramraju", "sample items" -> "Sample Item", "D.O.D" -> "DOD")
  CONFIRM     close but different (speech-recognition-like error)          -> must be confirmed (voice/click)
  AMBIGUOUS   more than one record matches                                 -> must choose
  NOT_FOUND   nothing close                                                -> must repeat; nothing is ever created
"""
from __future__ import annotations

import difflib
import re


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (s or "").lower())


def key_exact(s: str) -> str:
    return " ".join((s or "").lower().split())


def key_norm(s: str) -> str:
    w = [x[:-1] if len(x) > 3 and x.endswith("s") and not x.endswith("ss") else x for x in _words(s)]
    return "".join(w)


def _swords(s: str) -> set:
    """word set with plural 's' removed ('DODs' ~ 'DOD sarees' share 'dod') - for SUGGESTIONS only."""
    return {w[:-1] if len(w) > 2 and w.endswith("s") and not w.endswith("ss") else w for w in _words(s)}


def key_sound(s: str) -> str:
    """Rough sound-alike key for SUGGESTIONS only ('dodi'/'doda' ~ 'dhoti'): drop h after a consonant,
    collapse doubled letters, unify vowels at the end."""
    k = key_norm(s)
    k = re.sub(r"(?<=[bcdgkpst])h", "", k)
    k = re.sub(r"(.)\1+", r"\1", k)
    k = re.sub(r"[aeiouy]+$", "i", k)
    return k


def match(spoken: str, names: list[str]) -> dict:
    if not spoken:
        return {"status": "MISSING", "spoken": spoken, "match": None, "options": []}
    ex = [n for n in names if key_exact(n) == key_exact(spoken)]
    if len(ex) == 1:
        return {"status": "EXACT", "spoken": spoken, "match": ex[0], "options": []}
    if len(ex) > 1:
        return {"status": "AMBIGUOUS", "spoken": spoken, "match": None, "options": ex}
    nk = key_norm(spoken)
    nm = [n for n in names if key_norm(n) == nk]
    if len(nm) == 1:
        return {"status": "NORMALIZED", "spoken": spoken, "match": nm[0], "options": []}
    if len(nm) > 1:
        return {"status": "AMBIGUOUS", "spoken": spoken, "match": None, "options": nm}
    keys = {key_norm(n): n for n in names}
    close = difflib.get_close_matches(nk, list(keys), n=4, cutoff=0.72)
    # word containment ("sample" -> "Sample Item") is also only a suggestion
    sw = _swords(spoken)
    contain = [n for n in names if sw and (sw <= _swords(n) or _swords(n) <= sw) and keys.get(key_norm(n))]
    snd = {key_sound(n): n for n in names}
    sclose = difflib.get_close_matches(key_sound(spoken), list(snd), n=3, cutoff=0.7) if not close else []
    opts = []
    for n in [keys[c] for c in close] + [snd[c] for c in sclose] + contain:
        if n not in opts:
            opts.append(n)
    if len(opts) == 1:
        return {"status": "CONFIRM", "spoken": spoken, "match": None, "options": opts}
    if opts:
        return {"status": "AMBIGUOUS", "spoken": spoken, "match": None, "options": opts[:4]}
    return {"status": "NOT_FOUND", "spoken": spoken, "match": None, "options": []}
