"""Natural-language understanding for the live billing agent. Deterministic; reuses parser.py for items, names,
numbers, payment and speech-error handling. One utterance -> ordered list of intents:

  NEW_BILL · CUSTOMER(name) · FIRM(name) · ADD(items) · SET(field qty|rate, value, ref, old) · REMOVE(ref)
  RESTORE · PAYMENT(received 0|'full'|amount, type) · FINISH · NEXT_BILL · DISCARD_PREVIOUS · CANCEL
  YES · NO · ANSWER(text) · READBACK · UNKNOWN
  Speaking protocol V1 (2026-11-27): HELP · SHOW_CUSTOMERS · SHOW_ITEMS · REVIEW · TOTAL · SAVE_INFO · PRINT_INFO
  (informational, valid in any state, never answer a pending question) · ADD_MORE(qty, name|None) · ADD_ASK
  ("add another item") · AFFIRM (a bare yes/okay with no open question: does nothing). See VOICE_COMMAND_GUIDE.md.

ref = None (= most recent row) | {'kind': 'ordinal', 'n': 2} | {'kind': 'last'} | {'kind': 'name', 'name': 'dhotis'}
Row references are resolved by the agent against the live bill model, never here.
"""
from __future__ import annotations

import re

from . import parser as P

NUM = P.NUM
ORDW = {"first": 1, "1st": 1, "one": 1, "second": 2, "2nd": 2, "two": 2, "third": 3, "3rd": 3, "three": 3,
        "fourth": 4, "4th": 4, "four": 4, "fifth": 5, "5th": 5, "five": 5, "sixth": 6, "6th": 6, "six": 6,
        "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10}

R_NEXT = re.compile(r"^(?:ok(?:ay)?,?\s+)?(?:create|start|make|begin|do|prepare|open)?\s*(?:the\s+|a\s+)?(?:next|another|new)\s+(?:bill|sale|invoice)\s*(?:please)?[.!]?$")
R_NEWBILL = re.compile(r"\b(?:create|make|start|new|open|prepare|raise|generate|another)\b.{0,12}\b(?:bill|sale|invoice)\b|^(?:bill|sale|invoice)\s+(?:for|to)\b"
                       r"|\badd\s+(?:a|an|one|the)?\s*(?:bill|sale|invoice)\s+(?:for|to)\b")      # 'add a sale for X'
R_DISCARD_PREV = re.compile(r"\b(?:discard|delete|close|cancel|remove|drop|scrap)\s+(?:the\s+)?(?:(?:previous|last|old|earlier|open|this|that|current|whole)\s+)?(?:bill|sale|invoice)\b")
R_CANCEL = re.compile(r"^(?:cancel|stop|start over|forget it|never ?mind)\b")
R_FINISH = re.compile(r"^(?:done|that'?s it|that'?s all|finish(?:ed)?|complete|all done|verify|"
                      r"(?:items?|all items|bill)\s+(?:complete|completed|done|finished|over)|no more items|"
                      r"that'?s all (?:the )?items|(?:finished|done) adding(?: items)?|yes,? that'?s (?:it|all))[.!]?$")
R_YES = re.compile(r"^(?:yes|yeah|yep|yup|haan|sure|correct|right|ok(?:ay)?|confirm|go ahead|do it|please do)\b[.!]?")
# Discarding a bill needs a STANDALONE yes (audit 2026-11-27: "ha ha, no wait" / "yes, add one more towel" discarded)
R_CONFIRM_YES = re.compile(r"^(?:yes|yeah|yep|yup|haan|sure|confirm(?:ed)?|do it|cancel it|yes,? cancel(?: it| the bill| this bill)?|yes,? please|yes,? do it|yes,? confirm)[.!]?$")
R_CONFIRM_NO = re.compile(r"^(?:no|nope|nah|don'?t|do not|no,? (?:keep|don'?t|wait)(?: it| the bill| this bill)?|keep (?:it|the bill|this bill)|wait|stop|leave it)[.!]?$")
R_NO = re.compile(r"^(?:no|nope|nah|don'?t|wrong)[.!]?$")
R_AFFIRM_ONLY = re.compile(r"^(?:yes|yeah|yep|yup|haan|sure|correct|right|ok(?:ay)?|confirm(?:ed)?|go ahead|ready|"
                           r"fine|good|alright|all right)[.!]?$")

# ---- Speaking protocol V1: informational commands (any state; they never answer or drop a pending question)
_X = r"[.!?]*$"
R_HELP = re.compile(r"^(?:help(?: me)?|commands?|show (?:the )?commands|what (?:can|should|do) i (?:say|do)|"
                    r"what are the commands|how (?:do|to) (?:i )?use (?:this|it|you)|i need help)" + _X)
R_SHOW_CUST = re.compile(r"^(?:please\s+)?(?:(?:show|list|read|tell|give|say)(?: me)?(?: all)?(?: the)?(?: our| my)?\s+"
                         r"(?:customer|customers|party|parties|client|clients)(?:\s+(?:names?|list))?"
                         r"|(?:customer|party|client)s?\s+(?:list|names)|(?:who are|which are) (?:the |my |our )?(?:customers|parties)"
                         r"|what (?:are the )?customers(?: do we have| are there)?)" + _X)
R_SHOW_ITEMS = re.compile(r"^(?:please\s+)?(?:(?:show|list|read|tell|give|say)(?: me)?(?: all)?(?: the)?(?: our| my)?\s+"
                          r"(?:items?|products?|stock|goods)(?:\s+(?:names?|list))?"
                          r"|(?:item|product)s?\s+(?:list|names)|what (?:items|products)(?: do we have| are there| do you have)?)" + _X)
R_REVIEW = re.compile(r"^(?:review|check|read|show|repeat)(?: me)?(?: the| this| my)?\s+(?:bill|invoice)"
                      r"|^read (?:it |the bill )?back|^what'?s on the bill|^repeat the bill")
R_TOTAL = re.compile(r"^(?:(?:read|tell|say|give)(?: me)?(?: the)?(?: bill)? total(?: amount)?|what'?s the total|what is the total"
                     r"(?: amount)?|total(?: amount)?|how much (?:is it|is the total|total)|bill amount)" + _X)
R_SAVE = re.compile(r"\b(?:save|submit|finali[sz]e)\b")
R_PRINT = re.compile(r"\b(?:print|share|send|whats ?app|e-?mail|pdf)\b")
# ---- Speaking protocol V1: new sale, adding items
R_NEW_SALE = re.compile(r"^(?:ok(?:ay)?,?\s+)?(?:(?:i\s+)?(?:want|would like|need|wanna)\s+to\s+|let'?s\s+|please\s+)?"
                        r"(?:(?:make|create|start|begin|open|do|raise|prepare)\s+(?:a\s+|an\s+|one\s+|1\s+|the\s+)?(?:new\s+)?"
                        r"(?:sale|bill|invoice)|new\s+sale)(?:\s+please)?" + _X)
R_MORE = re.compile(r"^(?:please\s+)?(?:(?:add|put|give|include)\s+)?(?P<q>\d+(?:\.\d+)?)\s+more"
                    r"(?:\s+(?:of\s+)?(?:the\s+)?(?P<name>(?!(?:pieces?|pcs|items?|same|of)\b)[a-z][a-z0-9 ]*?))?"
                    r"(?:\s+(?:pieces?|pcs|items?|nos))?(?:\s+of\s+the\s+same(?:\s+item)?)?" + _X)
R_ADDVERB = re.compile(r"^(?:please\s+)?(?:add|put|include|enter|give(?:\s+me)?)\s+(?:(?:the|new)\s+)?(?:(?:item|product)\s+)?")
R_GIVE_TO = re.compile(r"^(?:to\s+)?(?P<name>(?!(?:me|us|him|her|them|it|the|a|an|one|another|more|item|items|quantity|qty|rate|price|tax|gst|discount|payment|cash|total)\b)"
                       r"[a-z][a-z.']*(?:\s+(?!(?:at|and|of|for)\b)[a-z][a-z.']*){0,3}?)\s*,?\s+(?=\d)")
R_ADD_ASK = re.compile(r"^(?:please\s+)?(?:add|put|include|enter|give)(?:\s+(?:an?|one|1))?(?:\s+(?:another|other|new|next|more))?"
                       r"(?:\s+(?:item|product|one|thing))?" + _X)
R_ADD_NAMEONLY = re.compile(r"^(?:(?P<a>an?|1|one)\s+)?(?P<name>[a-z][a-z0-9 .&']*?)" + _X)
_NOT_ITEM = {"it", "that", "this", "them", "back", "it back", "that back", "more", "another", "something", "items",
             "item", "payment", "customer", "party", "bill", "sale", "invoice", "gst", "tax", "discount"}
R_RESTORE = re.compile(r"\b(?:put\s+(?:it|that|them|the\s+\w+(?:\s+\w+)?)\s+back|undo(?:\s+that)?|bring\s+(?:it|that)\s+back|"
                       r"add\s+(?:it|that)\s+back|restore(?:\s+it)?|keep\s+(?:it|that))\b")
R_REMOVE = re.compile(r"\b(?:remove|delete|drop|take\s+out|cancel|scratch|strike)\s+(?P<ref>.+?)[.!]?$")
R_READBACK = re.compile(r"\b(?:read\s+(?:it\s+)?back|what'?s\s+on\s+the\s+bill|repeat\s+the\s+bill|what\s+is\s+the\s+total|total\??$)")
R_NO_PAY = re.compile(r"\b(?:don'?t|do not|didn'?t|no)\s+(?:take\s+)?(?:any\s+)?payment\b|\bno\s+payment\b|\bremove\s+(?:the\s+)?payment\b|"
                      r"\bnothing\s+received\b|\bpayment\s+(?:is\s+)?zero\b|\bnot\s+paid\b|\bon\s+credit\b|\bunpaid\b")
R_PAY = re.compile(rf"\b(?:receive[ds]?|receiving|got|collected?|taken|take|paid|payment(?:\s+of)?|advance)\s+(?:of\s+)?(?:rs\s+)?(?P<a>{NUM})\b")
R_FULL = re.compile(r"\b(?:fully\s+paid|paid\s+(?:in\s+)?full|full\s+payment|full\s+amount|paid\s+completely)\b")
R_PTYPE = re.compile(r"\b(?:in|by|through|via)\s+(?P<t>cash|upi|cheque|check|bank|card|online)\b")
CORR = r"(?:actually|no|sorry|wait|i mean|correction|oops|rather|instead)"
# set: 'make the second one five' / 'make that four' / 'change quantity to 25' / 'make the dhotis five'
R_SET1 = re.compile(rf"\b(?:change|make|set|update|put|correct)\s+(?:the\s+)?(?:(?P<field>quantity|qty|rate|price)\s+(?:of\s+|for\s+)?)?"
                    rf"(?P<ref>[a-z0-9 ]+?)?\s*(?:to|as|=|into)?\s+(?P<val>{NUM})\b(?:\s*,?\s*(?:not|instead of)\s+(?P<old>{NUM}))?")
# 'rate is 400' / 'the rate of dhotis is 400' / 'quantity 6' / 'price should be 1500'
R_SET2 = re.compile(rf"\b(?:the\s+)?(?P<field>rate|price|quantity|qty)\s+(?:of\s+(?:the\s+)?(?P<ref>[a-z0-9 ]+?)\s+)?(?:is|should be|to|=|will be|as)?\s*(?:rs\s+)?(?P<val>{NUM})\b(?:\s*,?\s*not\s+(?P<old>{NUM}))?")
# bare correction: 'actually three' / 'no, four' / 'four, not three' / '1500 not 1200'
R_SET3 = re.compile(rf"^(?:{CORR}[,.]?\s+)?(?:make\s+(?:it|that)\s+)?(?P<val>{NUM})(?:\s*,?\s*(?:not|instead of)\s+(?P<old>{NUM}))?[.!]?$")
R_SET3B = re.compile(rf"^{CORR}[,.]?\s+(?:it'?s\s+|make\s+it\s+)?(?P<val>{NUM})\b")
# '<ref> at 400' / 'dhotis 400 each' (rate correction for an existing row, no quantity)
R_SET4 = re.compile(rf"^(?:{CORR}[,.]?\s+)?(?:the\s+)?(?P<ref>[a-z][a-z ]+?)\s+(?:at|@|for)\s+(?:rs\s+)?(?P<val>{NUM})(?:\s+each|\s+rupees)?[.!]?$")
R_COMMAND = re.compile(r"\b(?:remove|delete|drop|put|undo|restore|make|change|set|update|rate|price|quantity|qty|"
                       r"receive[ds]?|paid|payment|add|next|discard|cancel|bill|sale|invoice|customer|at)\b")
R_CORR_PREFIX = re.compile(rf"^{CORR}\b")
# spoken sale tax: 'GST 12%' / 'IGST 18 percent' / 'tax 5%' / 'no tax'
R_TAX = re.compile(r"\b(?P<k>igst|gst|tax)\s*(?:@|at|of|rate|is|to|should be)?\s*(?P<r>\d+(?:\.\d+)?)\s*(?:%|percent|per cent)"
                   r"|\b(?P<r2>\d+(?:\.\d+)?)\s*(?:%|percent|per cent)\s*(?P<k2>igst|gst|tax)\b")
R_NOTAX = re.compile(r"\b(?:no|without|zero)\s+(?:tax|gst)\b|\btax\s+(?:none|nil)\b")
TAX_RATES = ("0", "0.25", "3", "5", "12", "18", "28", "40")
# ---- bill / task-level phrases (adaptive operator, 2026-11-26)
R_GOBACK = re.compile(r"\b(?:go|switch|move|come|get)\s+back\b|\bback\s+to\s+(?:the\s+)?(?:previous|last|earlier|other|first)\b"
                      r"|\b(?:open|show|switch\s+to|go\s+to|resume|continue)\s+(?:the\s+)?(?:previous|earlier|other|last)\s+(?:bill|invoice|sale|tab)\b"
                      r"|\b(?:switch|go)\s+to\s+(?:the\s+)?(?P<t>[a-z0-9 #.&']+?)(?:'s)?\s+(?:bill|invoice|tab|sale)\b"
                      r"|\bresume\s+(?:the\s+)?(?P<t2>[a-z0-9 #.&']+?)(?:'s)?\s+(?:bill|invoice|sale)\b")
R_GOBACK_T = re.compile(r"\bback\s+to\s+(?:the\s+)?(?P<t>[a-z0-9 #.&']+?)(?:'s)?\s+(?:bill|invoice|tab|sale)\b")
R_STATUS = re.compile(r"\b(?:what'?s|what\s+is|what|which|any)\s+(?:bills?\s+)?(?:are\s+)?(?:still\s+)?(?:open|pending|waiting|left)\b"
                      r"|\b(?:open|pending)\s+bills\b|\bbills?\s+(?:status|open|pending)\b|^status[.?]?$")
R_WAIT = re.compile(r"^(?:ok(?:ay)?,?\s+)?(?:wait|hold\s+on|hold\s+it|one\s+(?:sec|second|minute|moment)|just\s+a\s+(?:sec|second|minute|moment)"
                    r"|pause|stop\s+here|give\s+me\s+a\s+(?:sec|second|minute|moment))[.!]?$|\bhold\s+(?:this|the)\s+bill\b")
R_RESUME = re.compile(r"^(?:ok(?:ay)?,?\s+)?(?:continue|resume|go\s+on|carry\s+on|let'?s\s+continue|back\s+to\s+(?:it|work)|i'?m\s+back)[.!]?$")
R_SKIPBILL = re.compile(r"\b(?:skip|leave|park|hold)\s+(?:this|the|that)\s+(?:bill|invoice|sale)\b|\bcontinue\s+with\s+(?:the\s+)?(?:next|remaining|other)\b"
                        r"|\bmove\s+(?:on\s+)?to\s+(?:the\s+)?next\b|\bgo\s+to\s+(?:the\s+)?next\s+(?:bill|invoice|sale|one|item)\b"
                        r"|^(?:the\s+)?next\s+item[.!]?$")
# 'change the first one's rate' / 'change the rate of the dhoti' (no value said -> asked)
R_SETNOVAL = re.compile(r"^(?:" + CORR + r"[,.]?\s+)?(?:change|update|correct|fix|edit)\s+(?:the\s+)?(?:(?P<f1>rate|price|quantity|qty)\s+(?:of|for)\s+(?:the\s+)?(?P<r1>[a-z ]+?)"
                        r"|(?P<r2>[a-z ']+?)(?:'s|s')?\s+(?P<f2>rate|price|quantity|qty))[.!]?$")

# ---- decisions (answers to a not-found / ambiguous / duplicate question); several may match -> the agent asks
D = {
    "CANCEL_BILL": re.compile(r"\b(?:cancel|discard|delete|scrap|drop|throw\s+away|close)\s+(?:this|the|that|current|whole)?\s*(?:bill|invoice|sale)\b"),
    "SKIP_BILL": R_SKIPBILL,
    "NEXT_BILL": re.compile(r"^(?:ok(?:ay)?,?\s+)?(?:the\s+)?next(?:\s+(?:bill|invoice|sale|customer))?[.!]?$"),
    "WAIT": R_WAIT,
    "LATER": re.compile(r"\bleave\s+(?:it|this|that)?\s*(?:for\s+now|for\s+later|aside)\b|\b(?:for\s+now|do\s+it\s+later|later)\b|\bkeep\s+it\s+pending\b"),
    "ADD_NEW": re.compile(r"\b(?:add|create|make|register)\s+(?:it|that|this|him|her|them|a\s+new|new|as\s+(?:a\s+)?new|that\s+item|this\s+item|the\s+new)\b"
                          r"|^(?:yes,?\s+)?(?:add|create|new|add\s+new|new\s+(?:item|party|customer)|add\s+(?:a\s+)?new\s+(?:item|party|customer))[.!]?$|\bnew\s+(?:item|party|customer)\b"),
    "SKIP": re.compile(r"\bskip\b(?!\s+(?:this|the|that)\s+(?:bill|invoice|sale))|\bleave\s+(?:it|that|this)\s+out\b|\bwithout\s+(?:it|that)\b|\bdon'?t\s+add\b"
                       r"|\bdrop\s+(?:it|that)\b|\bremove\s+(?:it|that)\b|\bforget\s+(?:it|that|this)\b|\bnot\s+needed\b"
                       r"|\bleave\s+(?:it|that)[.!]?$|\bno\s+need\b"),
    "ANOTHER": re.compile(r"\b(?:another|different|other|something\s+else|wrong\s+one|none\s+of\s+(?:them|those|these))\b"
                          r"|\bnot\s+(?:this|that|these|those)(?:\s+(?:one|item|customer|party))?\b"),
    "KEEP_BOTH": re.compile(r"\bkeep\s+(?:both|them\s+both|all|them)\b|\bboth\b|\badd\s+(?:it\s+)?again\b|\banother\s+row\b|\bseparate(?:\s+row)?\b"),
    "UPDATE": re.compile(r"\b(?:update|replace|change|merge|same\s+row|that\s+row|the\s+old\s+one|existing)\b"),
    "APPROVE": re.compile(r"^(?:yes,?\s+)?(?:approve|approved|i\s+approve|create\s+it|go\s+ahead\s+and\s+create|confirm\s+creation)\b"),
}
R_USE = re.compile(r"^(?:no,?\s+|actually,?\s+)?(?:use|take|choose|pick|select|go\s+with|it'?s|make\s+it|i\s+mean|the\s+(?:customer|party|item)\s+is|(?:customer|party|item)\s+is)\s+(?:the\s+)?(?P<name>.+?)[.!]?$")
R_ORD = re.compile(r"\b(first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th)\b")
R_NUMONLY = re.compile(r"^(?:option\s+|number\s+)?(one|two|three|four|five|\d)[.!]?$")


def decide(text: str) -> dict:
    """Decision words in an answer -> {'tags': set, 'use': name or None, 'n': ordinal or None, 'text'}."""
    t = re.sub(r"\b(first|second|third|fourth|fifth|last|that|this|other|next|same|new)\s+one\b", r"\1 item", text, flags=re.I)
    t = re.sub(r"\s+", " ", t.lower()).strip(" .!?")
    tags = {k for k, rx in D.items() if rx.search(t)}
    if "CANCEL_BILL" in tags:
        tags -= {"SKIP", "ANOTHER"}
    if "SKIP_BILL" in tags or "NEXT_BILL" in tags:
        tags -= {"SKIP", "ANOTHER", "LATER", "NEXT_BILL"}
        tags.add("SKIP_BILL")
    if "LATER" in tags and re.search(r"\bleave\b", t):
        tags.discard("SKIP")
    if "KEEP_BOTH" in tags:
        tags -= {"ANOTHER", "UPDATE"}
    if "APPROVE" in tags:
        tags.discard("ADD_NEW")
    m = R_USE.match(t)
    use = m.group("name").strip() if m else None
    n = None
    m2 = R_ORD.search(t)
    if m2 and len(t.split()) <= 6:
        n = ORDW[m2.group(1)]
    elif R_NUMONLY.match(t):
        w = R_NUMONLY.match(t).group(1)
        n = ORDW.get(w) or int(w)
    if n:
        tags.discard("ANOTHER")
    return {"tags": tags, "use": use, "n": n, "text": t}


R_EDIT_START = re.compile(rf"^(?:{CORR}[,.]?\s+)?(?:change|make|set|update|correct|fix|edit|remove|delete|drop|undo|"
                          rf"put\s+back|restore)\b|^(?:{CORR})\b")
R_SETFROM = re.compile(rf"\b(?:change|update|correct|make)\s+(?:the\s+)?(?P<field>quantity|qty|rate|price)?\s*"
                       rf"(?:of\s+(?:the\s+)?(?P<ref>[a-z][a-z ]*?)\s+)?from\s+(?:rs\s+)?(?P<old>{NUM})\s+to\s+(?:rs\s+)?(?P<new>{NUM})\b")
R_LEADNAME = re.compile(rf"^(?P<name>[a-z][a-z .&']{{2,40}}?)\s*[,:;-]\s+(?=(?:{NUM}|[a-z]+\s+{NUM}))")


def parse_ref(s: str | None):
    if not s:
        return None
    s = s.strip(" .,!").lower()
    s = re.sub(r"\b(item|one|row|line)s$", r"\1", s)      # "the first one's rate" -> normalized "first items"
    s = re.sub(r"^(?:the|that|this)\s+(?=\w)", lambda m: "" if not re.match(r"^(?:that|this)\s+(?:one|item|row)$", s) else m.group(0), s)
    if re.fullmatch(r"(?:it|that|this|that one|this one|that item|this item|that row|them|those)", s):
        return {"kind": "that"}
    if re.fullmatch(r"(?:the\s+)?(?:last|final|previous)(?:\s+(?:one|item|row|line))?", s):
        return {"kind": "last"}
    m = re.fullmatch(r"(?:the\s+)?(?:(?P<w>first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th|sixth|6th|seventh|eighth|ninth|tenth)"
                     r"(?:\s+(?:one|item|row|line))?|(?:item|row|line|number)\s+(?P<n>\d+|one|two|three|four|five|six))", s)
    if m:
        n = m.group("w") or m.group("n")
        return {"kind": "ordinal", "n": ORDW.get(n) or int(n)}
    s = re.sub(r"\s+(?:one|item|row|line)s?$", "", s)
    s = re.sub(r"^(?:the|those|these)\s+", "", s)
    return {"kind": "name", "name": s} if s else None


def understand(raw: str, pending: dict | None = None, firms=(), sale_active: bool | None = None) -> dict:
    """-> {'text': normalized, 'intents': [...], 'unclear': [...]}
    Business operations (firm, item/customer master, saved bills, payments, dashboard queries) are recognised FIRST
    by ops_nlu (OP / OP_CLARIFY intents); everything else keeps the sale-protocol rules below."""
    # 'the second one' / 'that one' / 'the last one': 'one' is a pronoun here, not the number 1
    raw = re.sub(r"\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|final|previous|that|this|"
                 r"other|next|same|new)\s+one\b", r"\1 item", raw, flags=re.I)
    # Whisper writes the quantity 'one' as 'won' ('Bill for Ramraju, won Dhoti at 350' - test_recovery --audio)
    raw = re.sub(r"(^|[,.]\s*|\band\s+)won\s+(?=[a-z])", r"\1one ", raw, flags=re.I)
    # Whisper writes 'three fifty' as '3.50': right after a price word that is rupees 350 (before 3.50 -> 3.5 happens)
    raw = re.sub(r"\b(at|@|rate|price|rs\.?|for)((?:\s+(?:is|of|should be|will be|to|=))*)\s+([1-9])\.([1-9]0)\b(?!\d|\.\d)",
                 lambda m: f"{m.group(1)}{m.group(2)} {m.group(3)}{m.group(4)}", raw, flags=re.I)
    # ... and right before 'each' / 'per piece' ('2 dhoti, 3.50 each' = 350 each; found with Wispr-style text)
    raw = re.sub(r"\b([1-9])\.([1-9]0)(\s*(?:rupees|rs\.?)?\s+(?:each|per piece|apiece|a piece))\b",
                 r"\1\2\3", raw, flags=re.I)
    t = protocol_normalize(P.normalize(raw))
    tl = t.strip()
    out = {"text": tl, "intents": [], "unclear": []}
    I = out["intents"]
    if not tl:
        return out
    # ---- business operations (2026-11-30): before the sale rules, which read 'delete bill 25' as "discard the open
    # draft" and 'mark bill 25 as paid' / 'open bill 42' as item rows
    from . import ops_nlu
    op = ops_nlu.parse(tl, firms)
    if op:
        cmd = op.get("cmd") or {}
        if cmd.get("operation") in ("CREATE_ITEM", "CREATE_CUSTOMER") and cmd.get("name"):
            cmd["name"] = ops_nlu.restore_case(cmd["name"], raw)     # a new record keeps the spoken spelling
        I.append(op)
        return out
    # A bare 'create a new customer please' is not a customer named 'please': with no question waiting it is a
    # fragment, not an instruction (with a question waiting it stays the sale dialogue's 'create' answer).
    if pending is None and re.fullmatch(r"(?:please\s+)?(?:create|make|register)\s+(?:a\s+|an\s+)?(?:new\s+)?"
                                        r"(?:item|product|customer|party|client)(?:\s+(?:please|now|also))*[.!]?",
                                        tl):
        I.append({"type": "UNKNOWN", "text": tl, "bare": "", "no_action": True})
        return out
    # ---- protocol: informational commands, in any state (they never answer or drop the open question)
    meta = meta_command(tl)
    if meta:
        I.append(meta)
        return out
    # ---- answers to a pending question come first - but ONLY answer-shaped speech. A full command
    # ('remove the second one', 'rate is 400') is never swallowed as an answer (bug found in tests).
    if pending is not None:
        if R_ADD_ASK.match(tl) or R_MORE.match(tl):
            pass                                   # 'add another item' / '3 more' are commands, not answers
        elif R_YES.match(tl) and len(tl.split()) <= 4 and not R_COMMAND.search(tl):
            I.append({"type": "YES"})
            return out
        if R_NO.match(tl) or re.match(r"^(?:no|nope)\b[,.]?$", tl):
            I.append({"type": "NO"})
            return out
        if len(tl.split()) <= 5 and not R_COMMAND.search(tl) and not R_NEWBILL.search(tl) and not R_PAY.search(tl) \
                and not R_NO_PAY.search(tl) and not R_ADD_ASK.match(tl) and not R_MORE.match(tl):
            I.append({"type": "ANSWER", "text": tl})
            return out
    elif R_AFFIRM_ONLY.match(tl):
        I.append({"type": "AFFIRM"})               # nothing is open: a bare yes/okay must not act
        return out
    # ---- bill-level commands
    if R_STATUS.search(tl):
        I.append({"type": "STATUS"})
        return out
    if R_NEW_SALE.match(tl):
        I.append({"type": "NEW_BILL"})            # 'I want to make one sale' is NOT an item called 'sale'
        return out
    if R_SKIPBILL.search(tl):
        I.append({"type": "NEXT_BILL", "skip": True})
        return out
    if R_NEXT.match(tl):
        I.append({"type": "NEXT_BILL"})
        return out
    if R_DISCARD_PREV.search(tl):
        I.append({"type": "DISCARD_PREVIOUS"})
        return out
    m = R_GOBACK_T.search(tl) or R_GOBACK.search(tl)
    if m and not R_PAY.search(tl):
        tgt = (m.groupdict().get("t") or m.groupdict().get("t2") or "").strip() or None
        if tgt and re.fullmatch(r"(?:previous|last|earlier|other|first|old)", tgt):
            tgt = None
        I.append({"type": "GO_BACK", "target": tgt})
        return out
    if R_WAIT.search(tl):
        I.append({"type": "PAUSE"})
        return out
    if R_RESUME.match(tl):
        I.append({"type": "RESUME"})
        return out
    if R_CANCEL.match(tl):
        I.append({"type": "CANCEL"})
        return out
    if R_FINISH.match(tl):
        I.append({"type": "FINISH"})
        return out
    if R_READBACK.search(tl) and len(tl.split()) <= 6:
        I.append({"type": "READBACK"})
        return out
    if R_RESTORE.search(tl):
        I.append({"type": "RESTORE"})
        return out
    m = R_REMOVE.search(tl)
    if m and not re.search(r"\bpayment\b", tl):
        I.append({"type": "REMOVE", "ref": parse_ref(m.group("ref"))})
        return out
    m = R_SETNOVAL.match(tl)
    if m:
        f = (m.group("f1") or m.group("f2")).lower()
        ref = parse_ref((m.group("r1") or m.group("r2") or "").replace("'s", "").replace("'", ""))
        I.append({"type": "SET", "field": "rate" if f in ("rate", "price") else "qty", "value": None, "ref": ref,
                  "old": None})
        return out
    # ---- payment (may be combined with items)
    work = tl
    if R_NO_PAY.search(work):
        I.append({"type": "PAYMENT", "received": 0, "ptype": None})
        work = R_NO_PAY.sub(" ", work)
    elif R_FULL.search(work):
        pt = R_PTYPE.search(work)
        I.append({"type": "PAYMENT", "received": "full", "ptype": _ptype(pt)})
        work = R_FULL.sub(" ", work)
    else:
        m = R_PAY.search(work)
        if m and not re.search(rf"{re.escape(m.group(0))}\s+(?:pieces?|items?|[a-z]{{4,}}\s+at)", work):
            pt = R_PTYPE.search(work)
            I.append({"type": "PAYMENT", "received": m.group("a"), "ptype": _ptype(pt)})
            work = work.replace(m.group(0), " ")
    if pt_only := (not I and R_PTYPE.search(work) and False):
        pass
    tax = None
    m = R_TAX.search(work)
    if m:
        rate = (m.group("r") or m.group("r2")).rstrip("0").rstrip(".") if "." in (m.group("r") or m.group("r2")) \
            else (m.group("r") or m.group("r2"))
        kind = (m.group("k") or m.group("k2") or "").lower()
        if rate not in TAX_RATES:
            out["unclear"].append(f"{rate}% is not a GST rate")
        else:
            tax = ("IGST@" if kind == "igst" else "GST@") + rate + "%"
        work = work.replace(m.group(0), " ")
    elif R_NOTAX.search(work):
        tax = "NONE"
        work = R_NOTAX.sub(" ", work)
    work = re.sub(r"\s+", " ", work).strip(" ,.")
    if not work or re.fullmatch(r"(?:and|for|with|on|the|it|that|actually|no|make)(?:\s+(?:and|for|with|on|the|it|that|item|one))*", work):
        if tax:
            I.append({"type": "SET", "field": "tax", "value": tax, "ref": None, "old": None, "bare": True})
        return out
    # ---- protocol: adding items
    m = R_MORE.match(work)
    if m:
        nm = (m.group("name") or "").strip() or None
        I.append({"type": "ADD_MORE", "qty": m.group("q"), "name": nm})
        return out
    if R_ADD_ASK.match(work):
        I.append({"type": "ADD_ASK"})
        return out
    mv = R_ADDVERB.match(work)
    if mv and not R_RESTORE.search(work) and not R_NEWBILL.search(work):   # 'add a new sale: ...' = a new bill
        rest = work[mv.end():].strip(" ,.")
        # 'give Ram Raju 2 dhoti at 350': the words between 'give' and the first quantity are the customer
        # (before this they were silently dropped - found 2026-11-27 with Wispr-style sentences)
        gm = R_GIVE_TO.match(rest) if re.fullmatch(r"(?:please\s+)?give\s+", mv.group(0)) else None
        if gm and gm.group("name").strip() not in _NOT_ITEM:
            I.append({"type": "CUSTOMER", "name": gm.group("name").strip()})
            rest = rest[gm.end():]
        pr = P.parse(rest)
        if any(x.get("name") for x in pr.items) and not pr.customer:     # 'give quantity three' is not an item
            for x in pr.items:
                if tax:
                    x["tax"] = tax
                x["explicit"] = True                    # 'add / put / give ...': an explicit add instruction
            I.append({"type": "ADD", "items": pr.items})
            out["unclear"] += pr.unclear
            return out
        m = R_ADD_NAMEONLY.match(rest)
        if m and not re.search(r"\d", rest) and m.group("name").strip() not in _NOT_ITEM:
            name = re.sub(r"\s+(?:please|now|also|too)$", "", m.group("name").strip())
            qty = "1" if m.group("a") else None    # 'add a saree' = one saree; 'add dhoti' -> 'How many pieces?'
            x = {"name": name, "qty": qty, "rate": None, "explicit": True}
            if tax:
                x["tax"] = tax
            I.append({"type": "ADD", "items": [x]})
            return out
    # ---- structured item check FIRST: '<item>, 20 pieces, rate 500' / '<item> 500 rupees, quantity 20' are NEW
    # items, not corrections (before 2026-11-27 'rate 500' / 'quantity 20' inside them was read as a correction)
    item_sentence = False
    if not R_EDIT_START.match(work):
        pr0 = P.parse(work)
        named = [x for x in pr0.items if x.get("name") and (x.get("qty") or x.get("rate"))]
        # one item with ONLY a rate ("dhoti at 350") keeps its meaning: change that row's rate, or add it
        item_sentence = len(named) > 1 or any(x.get("qty") for x in named) or \
            any(x.get("problem") and x.get("problem") != "no item name" for x in pr0.items)
    # ---- edits to existing rows (only when no new item quantity is being stated)
    m = R_SETFROM.search(work) if not item_sentence else None
    if m:                                                   # 'change quantity (of X) from 20 to 25'
        f = (m.group("field") or "").lower()
        I.append({"type": "SET", "field": "rate" if f in ("rate", "price") else ("qty" if f else None),
                  "value": m.group("new"), "ref": parse_ref(m.group("ref")), "old": m.group("old")})
        return out
    for rx in ((R_SET2, R_SET1) if not item_sentence else ()):
        m = rx.search(work)
        if m and not re.search(rf"\b{NUM}\s+[a-z]+(?:\s+[a-z]+)?\s+(?:at|@)\s+{NUM}", work):
            f = (m.groupdict().get("field") or "").lower()
            ref = parse_ref(m.group("ref"))
            I.append({"type": "SET", "field": "rate" if f in ("rate", "price") else ("qty" if f else None),
                      "value": m.group("val"), "ref": ref, "old": m.groupdict().get("old"),
                      # 'No, rate is 400' / 'actually make it 5': a correction of the item just mentioned
                      "bare": ref is None and bool(R_CORR_PREFIX.match(work))})
            return out
    m = (R_SET3.match(work) or R_SET3B.match(work)) if not item_sentence else None
    if m:
        I.append({"type": "SET", "field": None, "value": m.group("val"), "ref": None,
                  "old": m.groupdict().get("old"), "bare": True})
        return out
    m = R_SET4.match(work) if not item_sentence else None
    if m and not R_NEWBILL.search(work):
        I.append({"type": "SET", "field": "rate", "value": m.group("val"), "ref": parse_ref(m.group("ref")),
                  "old": None, "maybe_add": True})
        return out
    # ---- new bill / customer / firm / items
    if R_NEWBILL.search(work):
        I.append({"type": "NEW_BILL"})
    pr = P.parse(work)
    cust = pr.customer
    lead = R_LEADNAME.match(work) if not cust else None
    if lead and not re.search(r"\b(?:make|change|set|remove|receive|actually|no|sorry|sale|bill|invoice|new|create)\b",
                              lead.group("name")):
        rest = work[lead.end():]
        rest_pr = P.parse(rest)
        # customer only when the rest starts with its OWN item name ('ramraju, dod sarees, 20 pieces'), never
        # when it starts with a number ('dhoti, 2 pieces, 350 each': 'dhoti' is the item)
        if rest_pr.items and all(x.get("name") for x in rest_pr.items) and not re.match(r"\s*(?:rs\s+)?\d", rest):   # 'Ramraju, DOD sarees, 20 pieces ...'
            cust = lead.group("name").strip()
            pr = rest_pr
        # else: 'DOD sarees, 20 pieces at 500' - the leading words ARE the item name, not a customer
    if cust:
        I.append({"type": "CUSTOMER", "name": cust})
    if pr.company:
        I.append({"type": "FIRM", "name": pr.company})
    sale_context = bool(cust) or any(i["type"] == "NEW_BILL" for i in I)
    if pr.items and sale_active is False and not sale_context and pending is None:
        # Phase 2.5: no sale is active and the sentence neither starts a sale nor adds explicitly ('Build two.',
        # 'Till date ...'): a speech fragment never starts a bill or an item creation -> NO_ACTION
        I.clear()
        I.append({"type": "UNKNOWN", "text": tl, "bare": "", "no_action": True})
        return out
    if pr.items:
        for x in pr.items:
            if tax:
                x["tax"] = tax              # spoken rate applies to the items said with it
            if sale_context:
                x["explicit"] = True        # said as part of a sale sentence ('sale for X, 2 dhoti at 350')
        I.append({"type": "ADD", "items": pr.items})
    elif tax:
        I.append({"type": "SET", "field": "tax", "value": tax, "ref": None, "old": None, "bare": True})
    out["unclear"] += pr.unclear
    for c in pr.corrections:   # corrections the parser could not apply inside the sentence
        I.append({"type": "SET", "field": c["field"], "value": c["new"], "ref": parse_ref(c["item"]), "old": c["old"]})
    if not I and not out["unclear"]:
        bare = re.sub(r"^(?:customer|party|for|to|bill for|sale for)\s+(?:is\s+)?", "", work).strip(" .,")
        I.append({"type": "UNKNOWN", "text": tl, "bare": bare})
    return out


def protocol_normalize(t: str) -> str:
    """Spoken-number and Indian-English forms the base normaliser leaves (after words_to_digits)."""
    t = re.sub(r"\b(?:a|one|1)\s+dozen\b", "12", t)
    t = re.sub(r"\b(\d+)\s+dozens?\b", lambda m: str(int(m.group(1)) * 12), t)
    t = re.sub(r"(?<![\d.])dozen\b", "12", t)
    # 'at one fifty' / 'rate one twenty' = 150 / 120 (only right after a price word: '2 50' elsewhere stays apart)
    t = re.sub(r"\b(at|@|rate|price|rs|for)((?:\s+(?:is|of|should be|will be|to|=|each))*)\s+([1-9])\s+([1-9]0)\b"
               r"(?!\s*(?:pieces?|pcs|items?|nos))",
               lambda m: f"{m.group(1)}{m.group(2)} {m.group(3)}{m.group(4)}", t)
    # '2 silk shawl and 1 dhoti at 350': 'and' + a quantity starts the next item (the item pattern otherwise read
    # 'silk shawl and 1 dhoti' as ONE name - found 2026-11-27 with dictated multi-item sentences)
    t = re.sub(r"([a-z])\s+and\s+(?=\d+\s+[a-z])", r"\1, and ", t)
    # 'dhoti, three fifty each' (-> 'dhoti, 3 50 each') = 350 each: an item word, then a split price, then 'each'
    t = re.sub(r"\b([a-z]+\s*,?\s+)([1-9])\s+([1-9]0)(\s*(?:rupees|rs)?\s+(?:each|per piece|apiece|a piece))\b",
               r"\1\2\3\4", t)

    def _rate_each(m):          # 'dhoti, 350 rupees each' -> 'dhoti at 350 each' (not after 'at' / 'rate' ...)
        if m.group(1) in ("at", "rate", "price", "for", "rs", "is", "of", "costing", "be"):
            return m.group(0)
        return f"{m.group(1)} at {m.group(2)} {m.group(3)}"
    t = re.sub(r"\b([a-z]+)\s*,?\s+(\d+(?:\.\d+)?)\s*(?:/-|rupees|rs)?\s*(each|per piece|apiece|a piece)\b", _rate_each, t)
    # '500 rupees' is a RATE: keep that meaning ('dod sarees 500 rupees, quantity 20' -> '... at 500, ...');
    # after a price word ('at 500 rupees', 'rate 500 rupees') the word is just dropped
    def _rupees(m):
        pre, num = m.group(1) or "", m.group(2)
        if not pre:
            return "rs " + num                              # '₹350 dhoti 2 pieces' -> 'rs 350 dhoti 2 pieces'
        if pre.strip() in ("at", "@", "rate", "price", "rs", "for", "is", "of", "to", "costing", "be"):
            return pre + num
        return pre + "at " + num
    t = re.sub(r"(\b[a-z@]+\s+)?\b(\d+(?:\.\d+)?)\s*(?:/-|rupees only|rupees|rs)\b", _rupees, t)
    # Whisper renders 'three fifty' as '3.50': after a price word that is rupees 350, never 3.50 (quantities are untouched)
    t = re.sub(r"\b(at|@|rate|price|rs|for)((?:\s+(?:is|of|should be|will be|to|=))*)\s+([1-9])\.([1-9]0)\b(?!\d|\.\d)",
               lambda m: f"{m.group(1)}{m.group(2)} {m.group(3)}{m.group(4)}", t)
    t = re.sub(r"\bre ?total\b", "read total", t)               # Whisper: 'Read total' -> 'Retotal'
    t = re.sub(r"\b(?:pls|plz)\b", "please", t)
    t = re.sub(r"\bsaris?\b", lambda m: "sarees" if m.group(0).endswith("s") else "saree", t)
    return re.sub(r"\s+", " ", t).strip()


def meta_command(tl: str) -> dict | None:
    """Informational / guidance commands of the speaking protocol. Exact-shape matches only."""
    s = tl.strip(" .!?,")
    if R_HELP.match(s):
        return {"type": "HELP"}
    if R_SHOW_CUST.match(s):
        return {"type": "SHOW_CUSTOMERS"}
    if R_SHOW_ITEMS.match(s):
        return {"type": "SHOW_ITEMS"}
    if R_TOTAL.match(s):
        return {"type": "TOTAL"}
    if R_REVIEW.match(s) and len(s.split()) <= 6:
        return {"type": "REVIEW"}
    if R_PRINT.search(s) and len(s.split()) <= 8:
        return {"type": "PRINT_INFO"}
    if R_SAVE.search(s) and len(s.split()) <= 8:
        return {"type": "SAVE_INFO"}
    return None


def _ptype(m):
    if not m:
        return None
    t = m.group("t")
    return {"cash": "Cash", "cheque": "Cheque", "check": "Cheque"}.get(t, t.upper() if t == "upi" else t.title())
