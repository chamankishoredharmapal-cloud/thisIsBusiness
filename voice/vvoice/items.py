"""Strict item interpretation: the item part of a sentence -> [{name, qty, rate, issues}].

Replaces the old regex item patterns (parser.py), which (real Wispr logs 2026-11-27):
  - split ONE number into qty + rate ('sample item at 500' -> qty 50, rate 0: two adjacent NUM groups, no separator),
  - let price words leak into names ('sample item at', 'at 2 per', 'dod sarees at'),
  - had no pattern for 'NAME, 20 pieces, 500 per piece' / 'NAME, 500 each, 20 pieces' / 'NAME 500 rupees, quantity 20',
  - dropped numbers silently or chose between conflicting numbers.

How it works: tokens -> every number gets a ROLE from the words right next to it
  quantity : '20 pieces', '20 pcs', 'quantity 20', '20 <item name>'
  rate     : 'at 500', '@500', 'rate 500', 'rs 500' (from ₹), '500 rupees', '500 each', '500 per piece', 'for 500'
  bare     : anything else -> used ONLY when unambiguous (no rate known yet AND no quantity yet -> quantity),
             otherwise an issue ('is 350 the rate?') - never guessed.
then names (runs of ordinary words) and roles are grouped into items left to right. A second quantity/rate for the
same item is an issue (never silently chosen). A name said twice ('50 sample pieces, sample item, 500 each') is
merged. Nothing here knows the item master: the agent checks names against Vyapar.
"""
from __future__ import annotations

import re

NUMRX = r"\d+(?:\.\d+)?"
UNIT = {"piece", "pieces", "pc", "pcs", "nos", "numbers", "unit", "units", "pcs.", "no."}
RATE_BEFORE = {"at", "@", "rate", "price", "rs", "for", "costing", "cost", "mrp"}
QTY_BEFORE = {"quantity", "qty"}
RATE_AFTER = {"rupees", "rupee", "rs", "each", "apiece", "only"}
SKIP_BETWEEN = {"is", "of", "should", "be", "will", "=", "to", "per"}     # 'rate is 500', 'quantity of 20'
FILLER = {"add", "put", "give", "include", "enter", "and", "also", "then", "plus", "with", "of", "the", "a", "an",
          "is", "are", "should", "be", "will", "to", "please", "now", "items", "product", "products", "sale", "bill",
          "invoice", "new", "create", "make", "me", "only", "each", "per", "apiece", "rupees", "rupee", "rs", "at",
          "@", "rate", "price", "quantity", "qty", "for", "costing", "cost", "mrp", "piece", "pieces", "pc", "pcs",
          "nos", "unit", "units", "numbers", "okay", "ok", "so", "um", "uh", "hmm", "like", "total", "another",
          "more", "this", "that", "it", "these", "those", "same", "do", "let", "us", "let's", "lets", "can", "you",
          "we", "i", "want", "need", "have", "has", "selling", "sell", "sold", "customer", "gst", "igst", "cgst",
          "sgst", "tax", "percent", "change", "set", "update", "correct", "remove",
          "delete", "instead", "actually", "sorry", "wait", "make", "from"}
SEPS = {",", ";", ":", ".", "and", "also", "then", "plus"}


def _tokens(text: str):
    return re.findall(rf"\d+[a-z][a-z0-9]*|{NUMRX}|[a-z][a-z0-9'&]*|[,;:.@%]", text.lower())


def _role(tok, i):
    """Role of the number at tok[i]: ('Q'|'R'|'B', consumed_after) - consumed tokens are unit / price words."""
    j = i - 1
    while j >= 0 and tok[j] in SKIP_BETWEEN - {"per"}:
        j -= 1
    prev = tok[j] if j >= 0 else ""
    nxt = tok[i + 1] if i + 1 < len(tok) else ""
    nxt2 = tok[i + 2] if i + 2 < len(tok) else ""
    if nxt in UNIT:
        n = 1
        if i + 2 < len(tok) and tok[i + 2] in ("each",):      # '20 pieces each' (rare) - still a quantity
            n = 2
        return "Q", n
    if prev in QTY_BEFORE:
        return "Q", 0
    if nxt in ("rupees", "rupee", "rs"):
        n = 1
        if nxt2 in ("each", "apiece", "only"):
            n = 2
        elif nxt2 == "per" and i + 3 < len(tok):
            n = 3
        return "R", n
    if nxt in ("each", "apiece"):
        return "R", 1
    if nxt == "per" and nxt2:
        return "R", 2
    if nxt == "a" and nxt2 in ("piece", "pc"):
        return "R", 2
    if prev in RATE_BEFORE:
        return "R", 0
    return "B", 0


def interpret(text: str) -> list:
    """-> [{'name': str|None, 'qty': str|None, 'rate': str|None, 'issues': [..]}] in the order spoken."""
    tok = _tokens(text)
    el = []                                    # ('N', words) | ('Q'|'R'|'B', num) | ('S',)
    orphans_pre = []
    i = 0
    while i < len(tok):
        t = tok[i]
        if re.fullmatch(NUMRX, t) and i + 1 < len(tok) and re.fullmatch(r"[1-9]", t) and \
                re.fullmatch(r"[1-9]0", tok[i + 1]):
            # spoken 'one twenty' -> '1 20': one price (120) when a price word is next to it; otherwise ask
            prev = tok[i - 1] if i else ""
            after = tok[i + 2] if i + 2 < len(tok) else ""
            if prev in RATE_BEFORE or after in ("each", "rupees", "rs", "per", "apiece"):
                tok[i:i + 2] = [t + tok[i + 1]]
            else:
                orphans_pre.append(f"is '{t} {tok[i + 1]}' {t}{tok[i + 1]}, or {t} and {tok[i + 1]}?")
        if re.fullmatch(NUMRX, t) and ((i + 1 < len(tok) and tok[i + 1] in ("%", "percent")) or
                                       (i and tok[i - 1] in ("gst", "igst", "cgst", "sgst", "tax"))):
            i += 2 if i + 1 < len(tok) and tok[i + 1] in ("%", "percent") else 1     # a tax rate, not an item number
            continue
        if t == "%":
            i += 1
            continue
        if re.fullmatch(NUMRX, t):
            t = tok[i]
            role, used = _role(tok, i)
            el.append((role, t))
            i += 1 + used
            continue
        if t in SEPS:
            el.append(("S",))
            i += 1
            continue
        if t in ("with", "of") and el and el[-1][0] == "N" and i + 1 < len(tok) and \
                re.fullmatch(r"[a-z][a-z0-9'&]*", tok[i + 1]) and tok[i + 1] not in FILLER | UNIT:
            el[-1] = ("N", el[-1][1] + [t])       # 'saree with zari border', 'box of tea' stay one name
            i += 1
            continue
        if (t in FILLER and t != "items") or (t in ("item", "items") and (not el or el[-1][0] != "N")):
            i += 1
            continue
        if el and el[-1][0] == "N":
            el[-1] = ("N", el[-1][1] + [t])
        else:
            el.append(("N", [t]))
        i += 1
    items, cur, buf, orphans = [], None, [], list(orphans_pre)

    def new_item(words):
        it = {"name": " ".join(words), "qty": None, "rate": None, "issues": []}
        for k, v in buf:
            _put(it, k, v)
        buf.clear()
        return it

    def next_is_name(k):
        while k < len(el) and el[k][0] == "S":
            return False
        return k < len(el) and el[k][0] == "N"

    for k, e in enumerate(el):
        kind = e[0]
        if kind == "S":
            continue
        if kind == "N":
            if cur is not None:
                items.append(cur)
            cur = new_item(e[1])
            continue
        v = e[1]
        if kind == "B":                         # bare number: only when it cannot be anything else
            if next_is_name(k + 1):
                buf.append(("qty", v))           # '20 dod sarees': the quantity OF THE NEXT name
                continue
            elif cur is not None and cur["qty"] is None and cur["rate"] is None:
                kind = "Q"                       # 'dhoti 2'
            elif cur is not None and cur["qty"] is not None and cur["rate"] is None:
                cur["issues"].append(f"is {v} the rate or the quantity?")
                continue
            elif cur is not None and cur["rate"] is not None and cur["qty"] is None:
                kind = "Q"
            elif cur is not None:
                cur["issues"].append(f"what is {v}?")
                continue
            else:
                orphans.append(f"what is {v}?")
                continue
        field = "qty" if kind == "Q" else "rate"
        if cur is None or (cur[field] is not None and next_is_name(k + 1)) or \
                (cur[field] is not None and _upcoming_name(el, k)):
            buf.append((field, v))               # belongs to the NEXT item ('2 dhoti at 350, 3 towel at 120')
        else:
            _put(cur, field, v)
    if cur is not None:
        items.append(cur)
    if buf or orphans:                           # numbers with no item name after them: never dropped silently
        it = {"name": None, "qty": None, "rate": None, "issues": list(orphans)}
        for f, v in buf:
            _put(it, f, v)
        items.append(it)
    return _merge_restated(items)


def _upcoming_name(el, k):
    """After this number, does a name come before any other number of the same item? ('3 towel at 120')"""
    for e in el[k + 1:]:
        if e[0] == "N":
            return True
        if e[0] in ("Q", "R", "B"):
            return False
    return False


def _put(it, field, v):
    if it[field] is None:
        it[field] = v
    elif float(it[field]) != float(v):
        it["issues"].append(f"two {'quantities' if field == 'qty' else 'rates'}: {it[field]} and {v}")


def _fills(a, b):
    return all(a[f] is None or b[f] is None for f in ("qty", "rate"))


def _merge_into(a, b):
    for f in ("qty", "rate"):
        if a[f] is None:
            a[f] = b[f]


def _conflict_text(a, b):
    parts = [f"{'quantity' if f == 'qty' else 'rate'} {a[f]} or {b[f]}" for f in ("qty", "rate")
             if a[f] is not None and b[f] is not None and float(a[f]) != float(b[f])]
    return "two values: " + ", ".join(parts) if parts else "numbers without an item name"


def _merge_restated(items):
    """'50 sample pieces, sample item, 500 each' / 'create the item X ... X at 500, 20 pieces':
    adjacent items whose names contain one another and whose numbers do not clash are ONE item."""
    out = []
    for it in items:
        if out and it["name"] and out[-1]["name"]:
            a, b = out[-1], it
            wa, wb = set(a["name"].split()), set(b["name"].split())
            if (wa <= wb or wb <= wa) and _fills(a, b):
                keep = a if len(a["name"]) >= len(b["name"]) else b
                merged = {"name": keep["name"], "qty": a["qty"] or b["qty"], "rate": a["rate"] or b["rate"],
                          "issues": a["issues"] + b["issues"]}
                out[-1] = merged
                continue
        out.append(it)
    return out


# ------------------------------------------------------------------ validation (before anything is executed)
BAD_NAME_WORDS = FILLER | UNIT | {"item", "per", "rupees", "rs", "each"}


def name_problem(name) -> str | None:
    """Why this cannot be an item name (None = fine). Price words, units, numbers never belong in a name."""
    if not name or not name.strip():
        return "no item name"
    w = name.split()
    if any(re.fullmatch(NUMRX, x) for x in w):
        return f"a number inside the item name '{name}'"
    if w[0] in BAD_NAME_WORDS or w[-1] in BAD_NAME_WORDS - {"item", "items"}:
        return f"'{name}' does not sound like an item name"
    if sum(len(x) for x in w if x not in BAD_NAME_WORDS) < 3:
        return f"'{name}' is too short to be an item name"
    return None


def number_problem(v, what) -> str | None:
    if v is None:
        return None
    try:
        f = float(v)
    except ValueError:
        return f"{what} '{v}' is not a number"
    if f <= 0:
        return f"{what} must be more than 0"
    return None
