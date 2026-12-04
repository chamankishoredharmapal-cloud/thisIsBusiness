"""Offline GSTIN validation (deterministic, no network).

GSTIN = 2-digit state code + 10-char PAN + entity number (1-9, A-Z) + 'Z' (default) + check character.
Validates: length/format, a real state code, the PAN structure, and the official mod-36 check character.
What it CANNOT do offline: confirm the GSTIN is registered/active or fetch the legal name - that needs the GST
portal (or Vyapar's own online lookup, if the installed version offers one). Callers must say so.
Speech helpers turn "three six A A B C..." / NATO-ish words into the 15 characters.
"""
from __future__ import annotations

import re

CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
STATES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya",
    "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka",
    "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
    "97": "Other Territory", "99": "Centre Jurisdiction",
}
PAN_TYPE = {"P": "Individual", "C": "Company", "H": "HUF", "F": "Firm/LLP", "A": "Association of Persons",
            "T": "Trust", "B": "Body of Individuals", "L": "Local Authority", "J": "Artificial Juridical Person",
            "G": "Government"}
FORMAT = re.compile(r"^(\d{2})([A-Z]{5}\d{4}[A-Z])([1-9A-Z])Z([0-9A-Z])$")


def check_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        p = CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += p // 36 + p % 36
    return CHARS[(36 - total % 36) % 36]


def validate(g: str) -> dict:
    g = (g or "").strip().upper()
    r = {"gstin": g, "valid": False, "errors": [], "state_code": None, "state": None, "pan": None,
         "pan_holder_type": None, "verified_online": False}
    m = FORMAT.match(g)
    if len(g) != 15:
        r["errors"].append(f"GSTIN must have 15 characters (heard {len(g)})")
        return r
    if not m:
        r["errors"].append("GSTIN pattern is wrong (expected 2 digits, PAN, entity number, 'Z', check character)")
        return r
    sc, pan = m.group(1), m.group(2)
    r.update(state_code=sc, state=STATES.get(sc), pan=pan, pan_holder_type=PAN_TYPE.get(pan[3]))
    if sc not in STATES:
        r["errors"].append(f"'{sc}' is not a GST state code")
    if pan[3] not in PAN_TYPE:
        r["errors"].append(f"PAN 4th character '{pan[3]}' is not a valid holder type")
    exp = check_char(g[:14])
    if g[14] != exp:
        r["errors"].append(f"check character is '{g[14]}' but should be '{exp}' - a character was probably misheard")
    r["valid"] = not r["errors"]
    return r


_WORDS = {"zero": "0", "oh": "0", "one": "1", "two": "2", "to": "2", "too": "2", "three": "3", "four": "4",
          "for": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
          "alpha": "A", "bravo": "B", "charlie": "C", "delta": "D", "echo": "E", "foxtrot": "F", "golf": "G",
          "hotel": "H", "india": "I", "juliet": "J", "kilo": "K", "lima": "L", "mike": "M", "november": "N",
          "oscar": "O", "papa": "P", "quebec": "Q", "romeo": "R", "sierra": "S", "tango": "T", "uniform": "U",
          "victor": "V", "whiskey": "W", "xray": "X", "x-ray": "X", "yankee": "Y", "zulu": "Z",
          "ay": "A", "bee": "B", "see": "C", "dee": "D", "ee": "E", "ef": "F", "gee": "G", "aitch": "H", "jay": "J",
          "kay": "K", "el": "L", "em": "M", "en": "N", "pee": "P", "queue": "Q", "cue": "Q", "are": "R", "ar": "R",
          "es": "S", "tee": "T", "you": "U", "vee": "V", "double you": "W", "ex": "X", "why": "Y", "zed": "Z",
          "zee": "Z"}


def from_speech(text: str) -> str:
    """'gst number is 36 AABCU 9603 R 1 Z M' / 'three six a a b c ...' -> '36AABCU9603R1ZM' (best effort)."""
    t = text.lower()
    t = re.sub(r"\b(?:gstin|gst number|gst no|gst|number|is|the|my|it's|its)\b", " ", t)
    t = re.sub(r"\bdouble\s+(\w)\b", r"\1 \1", t)
    out = []
    for tok in re.findall(r"[a-z]+-?[a-z]*|\d", t):
        if tok in _WORDS:
            out.append(_WORDS[tok])
        elif re.fullmatch(r"\d", tok):
            out.append(tok)
        elif len(tok) <= 6 and tok.isalpha():
            out.append(tok.upper())   # letters spoken as a block ('aabcu')
    joined = "".join(out)
    # digits typed as a block by Whisper ('9603') are kept by the \d branch above; strip anything non-alnum
    return re.sub(r"[^0-9A-Z]", "", joined + "".join(re.findall(r"\d{2,}", "")))
