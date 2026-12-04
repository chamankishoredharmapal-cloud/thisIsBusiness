"""Spoken sale command -> partial invoice draft. Deterministic: regular patterns only, never invents values.

parse(text) returns a ParseResult with whatever was clearly said:
  new_sale, company, customer, items [{name, qty, rate}], payment {received: 0|'full'|amount, type},
  corrections that could not be applied inside the utterance (applied to the session draft by session.py),
  and notes. Missing values stay None; the validator asks for them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .numbers import words_to_digits

NUM = r"\d+(?:\.\d+)?"
STOP_LEAD = re.compile(r"^(?:and|also|then|plus|with|next|item|items|another|of|the|a|an|,|\.)\s+")
NAME_TAIL = re.compile(r"\s+(?:each|only|pieces?|pcs|nos|please|rupees|rs)$")


@dataclass
class ParseResult:
    text: str = ""
    new_sale: bool = False
    company: str | None = None
    customer: str | None = None
    items: list = field(default_factory=list)
    payment: dict | None = None
    corrections: list = field(default_factory=list)   # [{'old','new','field','item'}] for the session draft
    notes: list = field(default_factory=list)
    leftover: str = ""
    unclear: list = field(default_factory=list)       # parts that must be repeated (never guessed)


def dedupe_sentences(raw: str) -> str:
    """Whisper sometimes repeats a phrase ('100 rupees each. 100 rupees each. 100 rupees each.'). Drop exact
    consecutive repeats of a sentence (seen on real speech 2026-11-25)."""
    parts = re.split(r"(?<=[.!?])\s+", raw.strip())
    out = []
    for p_ in parts:
        if not out or p_.strip().lower() != out[-1].strip().lower():
            out.append(p_)
    return " ".join(out)


def normalize(raw: str) -> str:
    t = dedupe_sentences(raw).lower()
    t = re.sub(r"(?<=[a-z])'s\b", "s", t)                      # Whisper: "2 Dhoti's" -> "2 dhotis"
    t = t.replace("₹", " rs ").replace("$", " ")
    t = re.sub(r"(?<=\d),(?=\d{2,3}\b)", "", t)              # 1,500 -> 1500 ; 1,50,000 -> 150000
    t = re.sub(r"(?<=\d),(?=\d)", "", t)
    t = re.sub(r"/-", " ", t)
    t = re.sub(r"\brs\.?(?=\s*\d)", " rs ", t)
    t = re.sub(r"\b((?:[a-z]\.){2,})", lambda m: m.group(1).replace(".", "") + " ", t)  # d.o.d. -> dod
    t = re.sub(r"(\d)\s*-?\s*(?:lock|locks|lac|lacs|lakhs?)\b", r"\1 lakh", t)  # Whisper: '1-lock 25,000'
    t = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", t)              # twenty-five -> twenty five
    t = re.sub(r"\bat the rate of\b", "at", t)
    t = re.sub(r"\b(?:rupees|rupee)\s+(?=\d)", "rs ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = words_to_digits(t)
    t = re.sub(r"\b(\d+)\s*k\b", lambda m: str(int(m.group(1)) * 1000), t)
    return t


# ---------------------------------------------------------------- corrections
_CORR = [
    # make that 25 (not 20)
    re.compile(rf"\b(?:no,?\s+|sorry,?\s+)?make (?:that|it|this)\s+(?P<new>{NUM})(?:\s*,?\s*(?:not|instead of)\s+(?P<old>{NUM}))?"),
    # change (the) quantity/rate (of X) (from 20) to 25
    re.compile(rf"\bchange (?:the )?(?P<field>quantity|qty|rate|price)?\s*(?:of (?:the )?(?P<item>[a-z0-9 ]+?)\s+)?(?:from (?P<old>{NUM})\s+)?to (?P<new>{NUM})"),
    # (the) quantity/rate (of X) should be / is 25
    re.compile(rf"\b(?:the )?(?P<field>quantity|qty|rate|price) (?:of (?:the )?(?P<item>[a-z0-9 ]+?) )?(?:should be|is|will be|=) (?P<new>{NUM})(?:\s*,?\s*not (?P<old>{NUM}))?"),
    # 25 not 20  /  25, not 20
    re.compile(rf"(?P<new>{NUM})\s*,?\s*not (?P<old>{NUM})\b"),
    # not 20, 25 / not 20 but 25
    re.compile(rf"\bnot (?P<old>{NUM})\s*,?\s*(?:but |it'?s |it is )?(?P<new>{NUM})\b"),
    # sorry 25 / i mean 25 / actually 25
    re.compile(rf"\b(?:sorry|i mean|no wait|wait|correction|actually|oops)\s*,?\s*(?P<new>{NUM})\b"),
]


def _numbers_before(text: str, pos: int):
    return [m for m in re.finditer(rf"(?<![\w.]){NUM}(?![\w.])", text[:pos])]


def apply_inline_corrections(text: str, item_sentence: bool = False):
    """Apply corrections that refer to a number said earlier in the SAME utterance by rewriting that number.
    Corrections with no earlier number are returned for the session draft."""
    # self-correction while speaking: 'two... no, three sample items' -> '3 sample items'
    text = re.sub(rf"(?<![\w.]){NUM}\s*(?:\.{{2,}}|,)?\s*\b(?:no|sorry|i mean|actually|wait|oops)\b[,.]?\s+(?={NUM}(?![\w.]))",
                  "", text)
    pending = []
    changed = True
    while changed:
        changed = False
        for rx in _CORR:
            if item_sentence and rx is _CORR[2]:
                continue                 # '<item> 20 pieces, price is 500': the item's rate, not a correction
            m = rx.search(text)
            if not m:
                continue
            g = m.groupdict()
            new, old = g.get("new"), g.get("old")
            fld, item = g.get("field"), (g.get("item") or None)
            before = _numbers_before(text, m.start())
            target = None
            if old is not None:
                cands = [x for x in before if float(x.group()) == float(old)]
                target = cands[-1] if cands else None
            elif not fld and before:
                target = before[-1]
            if target is not None and not fld:
                text = text[:target.start()] + new + text[target.end():m.start()] + text[m.end():]
            else:
                pending.append({"old": old, "new": new, "field": _field(fld), "item": item})
                text = text[:m.start()] + text[m.end():]
            text = re.sub(r"\s+", " ", text).strip(" ,")
            changed = True
            break
    return text, pending


def _field(f):
    if not f:
        return None
    return "qty" if f in ("quantity", "qty") else "rate"


# ---------------------------------------------------------------- payment
_PAY_NONE = re.compile(r"\b(?:no|zero|nil|without)\s+(?:payment|amount|money|advance)(?:\s+(?:is\s+)?(?:received|paid|taken|yet))?\b"
                       r"|\bnot\s+(?:yet\s+)?paid\b|\bunpaid\b|\bon credit\b|\bpayment\s+(?:is\s+)?pending\b"
                       r"|\bnothing\s+(?:received|paid)\b|\bpayment\s+not\s+(?:received|done|made)\b")
_PAY_FULL = re.compile(r"\b(?:fully paid|paid (?:in )?full|full payment(?: received| done)?|full amount (?:received|paid)"
                       r"|paid completely|complete payment(?: received)?)\b")
_PAY_AMT = re.compile(rf"\b(?:received|receive|receiving|got|collected|taken|paid|payment(?: received| of| made)?|advance(?: received| of)?)\s+(?:of\s+)?(?:rs\s+)?(?P<a>{NUM})(?:\s+rs)?"
                      rf"|(?:rs\s+)?(?P<b>{NUM})\s+(?:rs\s+)?(?:received|paid|advance)\b")
_PAY_TYPE = re.compile(r"\b(?:in|by|through|via|using|as)?\s*(?P<t>cash|upi|g ?pay|google pay|phone ?pe|paytm|cheque|check|bank transfer|bank|card|online|neft|imps)\b")
_TYPE_MAP = {"cash": "Cash", "cheque": "Cheque", "check": "Cheque"}


def extract_payment(text: str):
    pay = None
    spans = []
    m = _PAY_NONE.search(text)
    if m:
        pay = {"received": 0, "type": None}
        spans.append(m.span())
    m = _PAY_FULL.search(text)
    if m:
        if pay is not None:
            return text, {"conflict": True}
        pay = {"received": "full", "type": None}
        spans.append(m.span())
    m = _PAY_AMT.search(text)
    if m and not any(a <= m.start() < b for a, b in spans):
        amt = m.group("a") or m.group("b")
        if pay is not None and pay["received"] != "full":
            return text, {"conflict": True}
        if pay is None:
            pay = {"received": amt, "type": None}
        spans.append(m.span())
    if pay is not None:
        # payment type: only when spoken near a payment phrase
        lo = min(a for a, _ in spans)
        hi = max(b for _, b in spans)
        window = text[max(0, lo - 25):hi + 30]
        tm = _PAY_TYPE.search(window)
        if tm:
            t = tm.group("t").replace(" ", "")
            pay["type"] = _TYPE_MAP.get(t, t.upper() if t in ("upi", "neft", "imps") else t.title())
            s0 = max(0, lo - 25) + tm.start()
            spans.append((s0, max(0, lo - 25) + tm.end()))
    for a, b in sorted(spans, reverse=True):
        text = text[:a] + " " + text[b:]
    return re.sub(r"\s+", " ", text).strip(), pay


# ---------------------------------------------------------------- header (company / customer)
_KW_STOP = r"(?=\s+(?:in|from|under|for|to|customer|party|company|firm|and|with)\b|[.,;:!?]|\s+\d|$)"
_NEW_SALE = re.compile(r"\b(?:create|make|new|start|prepare|raise|generate|do)\b.{0,15}\b(?:sale|bill|invoice)\b"
                       r"|^(?:sale|bill|invoice)\s+(?:for|to|in)\b|\b(?:sale|bill|invoice)\s+(?:for|to)\b")
_CUST = [re.compile(rf"\b(?:customer|party|client)(?: name)?\s*(?:is|:|=)?\s+(?P<v>[a-z][a-z0-9 .&']*?){_KW_STOP}"),
         re.compile(rf"\b(?:sale|bill|invoice)\s+(?:in\s+[a-z0-9 &']+?\s+)?(?:for|to)\s+(?P<v>[a-z][a-z0-9 .&']*?){_KW_STOP}"),
         re.compile(rf"^(?:for|to)\s+(?P<v>[a-z][a-z0-9 .&']*?){_KW_STOP}")]
_COMP = [re.compile(rf"\b(?:company|firm|business)(?: name)?\s*(?:is|:|=)?\s+(?P<v>[a-z][a-z0-9 .&']*?){_KW_STOP}"),
         re.compile(rf"\b(?:in|from|under)\s+(?:the\s+)?(?:company\s+|firm\s+)?(?P<v>[a-z][a-z0-9 .&']*?){_KW_STOP}")]
_NOT_NAME = {"cash", "credit", "full", "total", "the", "a", "it", "that", "this", "each", "rupees", "rs", "pieces",
             "piece", "me", "you", "him", "her", "them", "us",
             # time words are not customers ('sale for tomorrow: 20 sarees ...' - real Wispr log 2026-11-27)
             "today", "tomorrow", "yesterday", "now", "later", "tonight", "morning", "evening"}
# customer / company said AFTER the items ('..., for ramraju, in rajulu.') - only at a clause start
_CUST_TAIL = re.compile(rf"(?:^|[,.;:]\s*)(?:for|to)\s+(?:customer\s+|party\s+)?(?P<v>[a-z][a-z0-9 .&']*?){_KW_STOP}")
_COMP_TAIL = re.compile(rf"(?:^|[,.;:]\s*)(?:in|from|under)\s+(?:the\s+)?(?:company\s+|firm\s+)?(?P<v>[a-z][a-z0-9 .&']*?){_KW_STOP}")


def _clean_name(v: str | None) -> str | None:
    if not v:
        return None
    v = re.sub(r"[.,;!?]+$", "", v.strip())
    v = re.sub(r"^(?:the|a|an|mr|mrs|ms)\s+", "", v)      # business names keep their Sri / Shri
    v = NAME_TAIL.sub("", v).strip()
    if not v or v in _NOT_NAME:
        return None
    return v


def extract_header(text: str):
    """Customer / company from the first clause (before the first number), plus explicit 'customer is X' /
    'company is X' anywhere. Returns the names and the spans to remove before item parsing."""
    first_num = re.search(rf"(?<![\w.]){NUM}(?![\w.])", text)
    head = text[:first_num.start()] if first_num else text
    cust = comp = None
    spans = []
    for rx in _CUST:
        m = rx.search(head) or (rx.search(text) if rx is _CUST[0] else None)
        if m and _clean_name(m.group("v")):
            cust = _clean_name(m.group("v"))
            spans.append(m.span())
            break
    for rx in _COMP:
        m = rx.search(head) or (rx.search(text) if rx is _COMP[0] else None)
        if m and _clean_name(m.group("v")):
            comp = _clean_name(m.group("v"))
            spans.append(m.span())
            break
    if cust is None:
        for m in _CUST_TAIL.finditer(text):
            if _clean_name(m.group("v")):
                cust = _clean_name(m.group("v"))
                spans.append(m.span())
    if comp is None:
        for m in _COMP_TAIL.finditer(text):
            if _clean_name(m.group("v")):
                comp = _clean_name(m.group("v"))
                spans.append(m.span())
    if cust and comp and cust == comp:
        comp = None
    nm = _NEW_SALE.search(head)
    if nm:
        spans.append(nm.span())
    return cust, comp, spans


# ---------------------------------------------------------------- items
_NAME = r"(?P<name>(?:\d+[a-z]+|[a-z])[a-z0-9' ]*?)"
_RATE_KW = r"(?:at|@|for|rate|price|each at|at rs|rate rs|price rs|costing)"
_EACH = r"(?:\s*(?:rs|rupees))?(?:\s*(?:each|per piece|per item|per unit|per pc|per pcs|apiece|a piece|only))*"
_ITEM_QFIRST = re.compile(rf"(?<![\w.])(?P<qty>{NUM})\s+(?:(?:pieces?|pcs|nos|numbers|units?)\s+(?:of\s+)?|of\s+)?{_NAME}\s+{_RATE_KW}\s+(?:rs\s+)?(?P<rate>{NUM}){_EACH}")
_ITEM_NFIRST = re.compile(rf"{_NAME}\s*,?\s+(?:quantity|qty)\s+(?P<qty>{NUM})\s*,?\s*(?:and\s+)?(?:rate|price|at)\s+(?:rs\s+)?(?P<rate>{NUM}){_EACH}")
_ITEM_NQR = re.compile(rf"(?:^|[.,;]\s*|\band\s+|\balso\s+){_NAME}\s+(?P<qty>{NUM})\s*(?:pieces?|pcs|nos|units?)?\s*,?\s*(?:{_RATE_KW}\s+)?(?:rs\s+)?(?P<rate>{NUM})(?:\s*(?:rs|rupees))?\s*(?:each|per piece|per item|apiece)")
_ITEM_NORATE = re.compile(rf"(?<![\w.])(?P<qty>{NUM})\s+(?:(?:pieces?|pcs|nos|units?)\s+(?:of\s+)?|of\s+)?{_NAME}(?=\s+(?:and|also|then|plus)\b|[.,;!?]|$)")
_ITEM_NOQTY = re.compile(rf"(?:^|[.,;]|\band\b|\balso\b)\s*{_NAME}\s+{_RATE_KW}\s+(?:rs\s+)?(?P<rate>{NUM}){_EACH}")


def _item_name(v: str) -> str | None:
    v = v.strip()
    prev = None
    while prev != v:
        prev = v
        v = STOP_LEAD.sub("", v).strip()
    v = NAME_TAIL.sub("", v).strip()
    if not v or set(v.split()) <= {"rupees", "rupee", "rs", "each", "only", "pieces", "piece", "items", "item", "at"}:
        return None   # '100 rupees each' is a price, not an item
    return v


def extract_items(body: str):
    """Items via the strict interpreter (vvoice.items). Each item: {name, qty, rate} plus 'problem' when it must
    not be executed (no/odd name, two quantities, unclear number). Returns (items, problems, leftover)."""
    from . import items as I
    if not re.search(r"\d", body) or not re.search(r"[a-z]{2,}", body):
        return [], [], body    # no numbers, or ONLY numbers (an answer like "100"): not items                      # no numbers: name-only commands are handled by the NLU
    out, problems = [], []
    found = I.interpret(body)
    for it in found:
        x = {"name": it["name"], "qty": it["qty"], "rate": it["rate"]}
        why = I.name_problem(it["name"]) or next((p for p in (I.number_problem(it["qty"], "quantity"),
                                                              I.number_problem(it["rate"], "rate")) if p), None)
        if not why and it["qty"] is None and it["rate"] is None and len(found) > 1:
            # words with no number in a sentence full of numbers ('creative news ... tomorrow: 20 sarees ...'):
            # never turned into an item silently - asked
            why = "no quantity or rate was said for it"
        if it["issues"] or why:
            label = (it["name"] or "").title() or "An item"
            detail = "; ".join(it["issues"]) if it["issues"] else why
            x["problem"] = detail
            problems.append(f"ITEM: {label}: {detail}.")
        out.append(x)
    return out, problems, ""


def extract_items_regex(body: str):
    """The previous regex extraction (kept for reference; not used: see vvoice.items for why)."""
    items, used = [], []

    def take(rx, kind):
        for m in rx.finditer(body):
            if any(not (m.end() <= a or m.start() >= b) for a, b in used):
                continue
            name = _item_name(m.group("name"))
            if not name:
                continue
            g = m.groupdict()
            items.append({"name": name, "qty": g.get("qty"), "rate": g.get("rate"), "_pos": m.start()})
            used.append(m.span())

    take(_ITEM_QFIRST, "q")
    take(_ITEM_NFIRST, "n")
    take(_ITEM_NQR, "nqr")
    take(_ITEM_NORATE, "norate")
    take(_ITEM_NOQTY, "noqty")
    items.sort(key=lambda d: d["_pos"])
    for d in items:
        d.pop("_pos")
    left = body
    for a, b in sorted(used, reverse=True):
        left = left[:a] + " " + left[b:]
    return items, re.sub(r"[\s.,;]+", " ", left).strip()


# ---------------------------------------------------------------- top level
def parse(raw: str) -> ParseResult:
    r = ParseResult()
    text = normalize(raw)
    r.text = text
    r.new_sale = bool(_NEW_SALE.search(text))
    from . import items as I
    item_sentence = any(x["name"] and x["qty"] for x in I.interpret(text))
    text, pending = apply_inline_corrections(text, item_sentence)
    r.corrections = pending
    text, pay = extract_payment(text)
    if pay and pay.get("conflict"):
        r.notes.append("conflicting payment details")
    else:
        r.payment = pay
    cust, comp, spans = extract_header(text)
    r.customer, r.company = cust, comp
    body = text
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    for a, b in reversed(merged):
        body = body[:a] + " . " + body[b:]
    body = re.sub(r"\s+", " ", body).strip()
    r.items, problems, r.leftover = extract_items(body)
    r.unclear += problems
    # (1) a rate glued to a following item name ('at 102 dodis'): Whisper may have merged 'at 100 and 2 dodis'.
    for it in r.items:
        if it.get("rate") is None:
            continue
        m = re.search(rf"(?:at|@|rate|price|for)\s+(?:rs\s+)?{re.escape(it['rate'])}\s+(?!(?:each|rupees|rs|per|only|and|also|"
                      rf"for|in|to|then|plus|with|apiece|a piece|pieces?|items?)\b)([a-z]{{3,}})", body)
        rv = int(float(it["rate"])) if re.fullmatch(r"\d+", it["rate"]) else None
        if m and rv and rv > 100 and 0 < rv % 100 < 20:
            r.unclear.append(f"'{it['name']} at {it['rate']} {m.group(1)}' - did you mean rate {rv - rv % 100} and "
                             f"{rv % 100} {m.group(1)}, or rate {rv}?")
            it["rate"] = None            # forces 'What is the rate for ...?'
    # (2) leftover words with numbers were silently ignored before: now they must be repeated
    stated = bool(r.items or r.customer or r.company or r.payment)
    if re.search(r"\d", r.leftover) and (stated or re.search(r"[a-z]{3,}", r.leftover)):
        r.unclear.append(f"I did not understand '{r.leftover}'")
    if re.search(r"\b(?:gst|tax|igst|cgst)\b", body):
        r.notes.append("Tax on a bill comes from each item's own GST rate in Vyapar; a spoken tax rate is not applied.")
    return r
