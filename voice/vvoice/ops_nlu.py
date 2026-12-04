"""Business-operation understanding (Phase 1, 2026-11-30): firm, item/customer master, bills, payments, dashboard
queries. Deterministic and conservative. Input = the text AFTER the existing normalisation (lower case, spoken numbers
as digits). Output:

  {"type": "OP", "cmd": {strict command}}            - a complete command for operations.validate() / the executor
  {"type": "OP_CLARIFY", "operation": X, "say": ...}  - the request is about X but unsafe/incomplete: ask, never act
  None                                                - not a business operation: the existing sale NLU handles it

Runs BEFORE the sale rules, because those read 'delete bill 25' as "discard the open draft" and 'mark bill 25 as
paid' / 'open bill 42' as item rows (found in the 2026-11-30 audit). Never guesses a bill number, an amount or a
name: hedged ('maybe', 'around'), two candidates, or a trailing '...' -> OP_CLARIFY.
"""
from __future__ import annotations

import re

NUM = r"\d+(?:\.\d+)?"
HEDGE = re.compile(r"\b(?:maybe|perhaps|probably|possibly|i think|i guess|around|about|approximately|roughly|"
                   r"something like|or so|kind of|sort of|not sure)\b")
BILLW = r"(?:bill|invoice)"
R_BILLNUM = re.compile(rf"\b{BILLW}\s*(?:number|no\.?|num|#)?\s*#?\s*(?P<n>{NUM})\b")
R_ANY_BILL = re.compile(rf"\b{BILLW}s?\b")
R_FIRM_OF = re.compile(r"\b(?:of|in|from|for)\s+(?:the\s+)?(?:firm\s+)?(?P<f>[a-z][a-z .&']{1,40}?)\s*(?:firm)?[.?!]*$")
INCOMPLETE = re.compile(r"(?:\.\.\.|…|-\s*$|\b(?:and|or|to|the|of)\s*[.?!]*$)")
STOP = " .,!?"


_JUNK_NAME_WORDS = {"bill", "build", "invoice", "number", "date", "till", "delete", "show", "mark", "paid", "pending",
                    "balance", "outstanding", "firm", "form", "sale", "okay", "yes", "no", "thank", "thanks", "please",
                    "how", "much", "what", "who", "which", "password", "secret", "hello", "cancel", "save", "approve",
                    "address"}


def _clarify(op, say, reason="unclear"):
    return {"type": "OP_CLARIFY", "operation": op, "say": say, "reason": reason}


def _cmd(**kw):
    return {"type": "OP", "cmd": {k: v for k, v in kw.items() if v is not None}}


def _num(s):
    f = float(s)
    return int(f) if f == int(f) else round(f, 2)


def _clean_name(s):
    s = re.sub(r"\s+", " ", (s or "")).strip(STOP + "'\"")
    s = re.sub(r"^(?:the|a|an|called|named|name)\s+", "", s)
    s = re.sub(r"^(?:called|named)\s+", "", s)
    s = re.sub(r"^(?:please|kindly)\b\s*|\s*\b(?:please|now|also)$", "", s.strip(STOP))   # never part of a name
    return s.strip(STOP)


def _bill(tl, op):
    """-> (number, None) or (None, OP_CLARIFY). Exactly one clean whole number right after 'bill'."""
    nums = [m.group("n") for m in R_BILLNUM.finditer(tl)]
    if HEDGE.search(tl) or re.search(rf"\b{NUM}\s+or\s+{NUM}\b", tl):
        return None, _clarify(op, "I can't safely tell which bill you mean. Say the bill number clearly, like: bill 25.",
                              "hedged bill number")
    if not nums:
        return None, _clarify(op, "Which bill? Say the bill number, like: bill 25.", "bill number missing")
    if len(set(nums)) > 1:
        return None, _clarify(op, "I heard more than one bill number. Say one bill number.", "two bill numbers")
    if "." in nums[0]:
        return None, _clarify(op, f"{nums[0]} isn't a bill number. Say the bill number again.", "decimal bill number")
    return int(nums[0]), None


def _firm_suffix(tl, bill_end):
    m = R_FIRM_OF.search(tl[bill_end:])
    if not m:
        return None
    f = _clean_name(m.group("f"))
    if not f or re.fullmatch(r"(?:it|this|that|him|her|them|me|bill|the bill|today|now)", f):
        return None
    if re.fullmatch(r"(?:full|total|all|part|cash|upi|gpay|google pay|phonepe|paytm|bank|bank transfer|cheque|check|card|"
                    r"neft|rtgs|imps|online)(?:\s+(?:payment|mode))?", f):
        return None                                    # 'paid in cash', 'paid in full': a payment word, not a firm
    return f


R_PAYTYPE_OTHER = re.compile(r"\b(upi|gpay|google pay|phonepe|paytm|bank transfer|bank|cheque|check|card|neft|rtgs|imps|"
                             r"online)\b")


def _pay_type(tl):
    """The payment type the person SAID (never a default). 'Cash' is the only one voice can record; any other named
    type is passed on so validation refuses it with a reason."""
    if re.search(r"\bcash\b", tl):
        return "Cash"
    m = R_PAYTYPE_OTHER.search(tl)
    return m.group(1).title() if m else None


def _bill_firm(tl):
    m = R_BILLNUM.search(tl)
    return _firm_suffix(tl, m.end()) if m else None


def _amounts_except_bill(tl):
    """Amounts in the sentence that are not the bill number."""
    spans = [m.span("n") for m in R_BILLNUM.finditer(tl)]
    out = []
    for m in re.finditer(NUM, tl):
        if any(a <= m.start() < b for a, b in spans):
            continue
        out.append(m.group())
    return out


# ---------------------------------------------------------------- item / customer master
UNITS = {"pieces": "PIECES (Pcs)", "piece": "PIECES (Pcs)", "pcs": "PIECES (Pcs)", "pc": "PIECES (Pcs)"}
R_UNITWORD = re.compile(r"\b(?:pieces?|pcs|pc|meters?|metres?|mtrs?|kgs?|kilograms?|kilos?|boxes|box|dozens?|"
                        r"bags?|bundles?|sets?|pairs?|litres?|liters?|grams?|numbers|nos)\b")
R_HSN = re.compile(r"\bhsn\s*(?:code)?\s*(?:is\s+)?(?P<h>\d+)\b")
R_TAXSPEC = re.compile(r"\b(?P<k>igst|gst)\s*(?:@|at|of|is)?\s*(?P<r>\d+(?:\.\d+)?)\s*(?:%|percent|per cent)?"
                       r"|\b(?P<r2>\d+(?:\.\d+)?)\s*(?:%|percent|per cent)\s*(?P<k2>igst|gst)\b"
                       r"|\b(?P<none>no\s+(?:tax|gst)|tax\s+exempt|exempt)\b")
R_PRICE = re.compile(rf"\b(?:(?:selling\s+)?(?:price|rate)\s*(?:is|of|=)?|at|rs|for)\s*(?P<p>{NUM})\b"
                     rf"|\b(?P<p2>{NUM})\s*(?:rupees|rs)\b")
R_CREATE_ITEM = re.compile(r"^(?:please\s+)?(?:create|make|register)\s+(?:a\s+|an\s+)?(?:new\s+)?(?:item|product)"
                           r"(?:\s+(?:called|named))?\s*(?P<rest>.*)$")
R_CREATE_BARE = re.compile(r"^(?:please\s+)?create\s+(?:a\s+|an\s+)?(?:new\s+)?(?P<rest>[a-z].*)$")
R_CREATE_CUST = re.compile(r"^(?:please\s+)?(?:create|make|register)\s+(?:a\s+|an\s+)?(?:new\s+)?"
                           r"(?:customer|party|client)(?:\s+(?:called|named))?\s*(?P<rest>.*)$")


def _item_spec(rest, op="CREATE_ITEM"):
    """'dod sarees, pieces, hsn 5407, 5 percent igst, price 450' -> command / clarify."""
    rest = rest.strip(STOP)
    if not rest:      # 'create a new item' with no name answers the sale dialogue's 'Create or choose?' (test_recovery)
        return None
    first = re.split(r",|\s+(?=(?:hsn|igst|gst|price|rate|selling|at|rs|with|unit|tax|no tax)\b)|\s+(?=\d)", rest, 1)[0]
    name = _clean_name(first)
    attrs = rest[len(first):]
    if not name:
        return None
    if re.search(r"\d", name) or len(name) > 60:
        return _clarify(op, "I didn't catch the item name. Say: create item, then the name.", "item name unclear")
    if name in ("item", "items", "product", "new item", "sale", "bill", "invoice", "customer", "party"):
        return _clarify(op, "What is the name of the new item?", "item name missing")
    unit, hsn, tax, price = None, None, None, None
    u = R_UNITWORD.search(attrs)
    if u:
        unit = UNITS.get(u.group())
        if unit is None:
            return _clarify(op, f"By voice I can only create items in Pieces. Create {name.title()} in Vyapar for "
                                f"'{u.group()}'.", "unit not supported")
    m = R_HSN.search(attrs)
    if m:
        hsn = m.group("h")
        if not re.fullmatch(r"\d{4}|\d{6}|\d{8}", hsn):
            return _clarify(op, f"HSN {hsn} isn't 4, 6 or 8 digits. Say the HSN again.", "bad hsn")
        attrs = attrs.replace(m.group(0), " ")
    m = R_TAXSPEC.search(attrs)
    if m:
        if m.group("none"):
            tax = "Exempt" if "exempt" in m.group("none") else "None"
        else:
            r = m.group("r") or m.group("r2")
            r = r.rstrip("0").rstrip(".") if "." in r else r
            k = (m.group("k") or m.group("k2")).upper()
            if r not in ("0", "0.25", "3", "5", "12", "18", "28", "40"):
                return _clarify(op, f"{r}% isn't a GST rate. Which rate?", "bad tax")
            tax = f"{k}@{r}%"
        attrs = attrs.replace(m.group(0), " ")
    m = R_PRICE.search(attrs)
    if m:
        price = _num(m.group("p") or m.group("p2"))
        attrs = attrs.replace(m.group(0), " ")
    left = re.sub(r"\b(?:pieces?|pcs|pc|unit|and|with|tax|percent|each|per piece|the|a|selling|code)\b", " ", attrs)
    if re.search(r"\d", left):
        return _clarify(op, f"I heard a number I can't place for {name.title()}. Say it like: create item "
                            f"{name}, price 450, HSN 5407.", "stray number")
    # Phase 2.5 (real Wispr 'Create new item. Body, double body.'): words that are neither the name nor a known
    # attribute are never silently dropped - the name may be wrong, so ask
    if re.search(r"[a-z]{2,}", re.sub(r"\b(?:igst|gst|rs|rupees|price|rate|at|for|only|please|now|also)\b", " ", left)):
        return _clarify(op, f"I heard more than the item name: '{left.strip(STOP)}'. Say just: create item, the name, "
                            f"and the price.", "unplaced words")
    junk = set(re.findall(r"[a-z]+", name.lower())) & _JUNK_NAME_WORDS
    if junk:
        return _clarify(op, f"'{name}' doesn't sound like an item name. Say: create item, then the name.", "junk name")
    return _cmd(operation="CREATE_ITEM", name=name.title() if name.islower() else name, price=price, unit=unit,
                hsn=hsn, tax=tax)


def _cust_spec(rest):
    from . import gstin as G
    rest = rest.strip(STOP)
    if not rest:      # 'create a new party' with no name answers the sale dialogue's 'Create or choose?'
        return None
    first = re.split(r",|\s+(?=(?:gst|gstin|no gst|phone|mobile|address|with|without|not registered|unregistered)\b)",
                     rest, 1)[0]
    name = _clean_name(first)
    attrs = rest[len(first):]
    if not name:
        return None
    if re.search(r"\d", name) or len(name) > 60:
        return _clarify("CREATE_CUSTOMER", "I didn't catch the customer name. Say: create customer, then the name.",
                        "customer name unclear")
    if set(re.findall(r"[a-z]+", name.lower())) & _JUNK_NAME_WORDS:
        return _clarify("CREATE_CUSTOMER", f"'{name}' doesn't sound like a customer name. Say: create customer, then "
                                           f"the name.", "junk name")
    no_gst = True if re.search(r"\b(?:no|without)\s+gst(?:in| number)?\b|\bnot\s+registered\b|\bunregistered\b", attrs) else None
    gst = None
    m = re.search(r"\bgst(?:in)?(?:\s+number)?\s*(?:is\s+)?(?P<g>[0-9a-z ]{15,25})", attrs)
    if m and not no_gst:
        g = G.from_speech(m.group("g")) if hasattr(G, "from_speech") else m.group("g").replace(" ", "").upper()
        v = G.validate(g)
        if not v.get("ok", v.get("valid")):
            return _clarify("CREATE_CUSTOMER", "That GSTIN isn't valid. Say it again, or say no GST.", "bad gstin")
        gst = v.get("gstin") or g
    phone = None
    m = re.search(r"\b(?:phone|mobile|number)\s*(?:is\s+)?(?:number\s+)?(?P<p>[\d ]{10,14})\b", attrs)
    if m:
        phone = re.sub(r"\D", "", m.group("p"))
        if len(phone) != 10:
            return _clarify("CREATE_CUSTOMER", "The phone number must have 10 digits.", "bad phone")
    address = None
    m = re.search(r"\baddress(?:\s+is|\s*:)?\s*(?P<a>.+?)(?=\s*(?:,?\s*(?:gst|gstin|no gst|phone|mobile|with|without|"
                  r"not registered|unregistered)\b)|$)", attrs)
    if m:
        address = re.sub(r"\s+", " ", m.group("a")).strip(STOP)
        if not re.search(r"\w", address):
            return _clarify("CREATE_CUSTOMER", "I didn't catch the customer address. Say the address again, or leave "
                                               "it out.", "empty address")
        if len(address) > 200 or re.search(r"[\r\n\t]", address):
            return _clarify("CREATE_CUSTOMER", "That address is too long or has unreadable characters. Say a shorter "
                                               "address.", "bad address")
        address = address.title() if address.islower() else address
    extra = {"address": address} if address else {}
    return _cmd(operation="CREATE_CUSTOMER", name=name.title() if name.islower() else name, gstin=gst,
                no_gst=no_gst, phone=phone, **extra)


# ---------------------------------------------------------------- main
def parse(tl: str, firms=()) -> dict | None:
    t = re.sub(r"\s+", " ", (tl or "").lower()).strip()
    t = t.replace("bill#", "bill #").replace("invoice#", "invoice #")
    s = t.rstrip(" .!?")
    if not s:
        return None

    # ---------------- firm
    # live 2026-12-01: 'which firm is currently open?' fell through to the sale rule as a firm NAMED "currently open".
    # Real Wispr (same day) wrote 'firm' as 'form' three times ('Which form is current?', 'Which form is currently
    # open?'): in this READ-ONLY question 'form' is accepted as 'firm' (the answer also says whether a bill is open).
    F = r"(?:firm|form)"
    if re.fullmatch(rf"(?:(?:which|what)(?:'s| is)?\s+(?:the\s+)?(?:current|active|selected|open|default)?\s*{F}"
                    r"(?:\s+(?:is\s+)?(?:currently\s+|now\s+)?(?:this|it|open|opened|selected|active|current|in use|being used|now|on))?"
                    r"(?:\s+(?:now|right now|currently))?"
                    rf"|(?:show|tell|say)(?:\s+me)?\s+(?:the\s+)?(?:current|active|selected|default)?\s*{F}"
                    rf"|(?:the\s+)?(?:current|currently open|active|selected|default) {F}"
                    rf"|(?:which|what) {F} (?:am i|are we) (?:in|on|using|working in))", s):
        return _cmd(operation="SHOW_CURRENT_FIRM")
    m = re.match(r"^(?:please\s+)?(?:change|switch|set|move|select)\s+(?:the\s+)?(?:firm|company|business)\s+(?:to|as)\s+(?P<f>.+)$", t) \
        or re.match(r"^(?:please\s+)?(?:switch|change)\s+(?:over\s+)?to\s+(?:the\s+)?(?:firm\s+)?(?P<f>.+?)(?:\s+firm)?$", t) \
        or re.match(r"^(?:please\s+)?use\s+(?:the\s+)?(?:firm\s+)?(?P<f>.+?)(?:\s+firm)?$", t)
    if m:
        raw = m.group("f").strip()
        explicit = bool(re.search(r"\b(?:firm|company|business)\b", m.group(0)))
        name = _clean_name(raw)
        known = _firm_known(name, firms)
        if explicit or known:
            if INCOMPLETE.search(raw) or HEDGE.search(raw) or not name:
                return _clarify("CHANGE_FIRM", "Which firm? Say the full firm name.", "incomplete firm name")
            return _cmd(operation="CHANGE_FIRM", firm=name)

    # ---------------- master data: create ('add item dhoti' stays the sale protocol's "add to this bill"; a sentence
    # that also starts a sale - 'create the item X and then create the sale ...' - stays with the sale flow)
    compound = re.search(r"\b(?:sale|bill|invoice)\b|\band then\b", s)
    m = None if compound else R_CREATE_CUST.match(s)
    if m:
        return _cust_spec(m.group("rest"))
    m = None if compound else R_CREATE_ITEM.match(s)
    if m:
        return _item_spec(m.group("rest"))
    m = None if compound else R_CREATE_BARE.match(s)
    if m and re.search(r"\b(?:hsn|igst|gst|pieces|pcs)\b", m.group("rest")) \
            and not re.match(r"(?:sale|bill|invoice|customer|party)\b", m.group("rest")):
        return _item_spec(m.group("rest"))

    # ---------------- master data: search / show
    m = re.match(r"^(?:please\s+)?(?:search|find|look\s*up|lookup)\s+(?:for\s+)?(?:the\s+)?(?P<k>items?|products?|customers?|parties|party|clients?)\s+"
                 r"(?:called\s+|named\s+|with\s+|for\s+)?(?P<q>.+)$", s) \
        or re.match(r"^(?:please\s+)?(?:search|find|look\s*up|lookup)\s+(?:for\s+)?(?P<q>.+?)\s+(?:in\s+)?(?:the\s+)?(?P<k>items?|products?|customers?|parties|clients?)$", s)
    if m:
        q = _clean_name(m.group("q"))
        kind = "SEARCH_ITEM" if m.group("k").startswith(("item", "product")) else "SEARCH_CUSTOMER"
        if not q or q in ("list", "names", "all"):
            return None
        return _cmd(operation=kind, query=q)
    m = re.match(r"^(?:please\s+)?(?:show|tell|give|read)(?:\s+me)?\s+(?:the\s+)?(?:details\s+(?:of|for)\s+)?(?:the\s+)?"
                 r"(?P<k>item|product|customer|party|client)\s+(?:details\s+(?:of|for)\s+)?(?P<q>.+)$", s) \
        or re.match(r"^(?P<k>item|product|customer|party|client)\s+details\s+(?:of|for)\s+(?P<q>.+)$", s) \
        or re.match(r"^(?:please\s+)?(?:show|give)(?:\s+me)?\s+(?:the\s+)?details\s+(?:of|for)\s+(?:the\s+)?(?P<k>item|product|customer|party|client)\s+(?P<q>.+)$", s)
    if m:
        q = _clean_name(m.group("q"))
        if q and q not in ("list", "names", "all", "list names") and not re.match(r"(?:list|names)\b", q):
            kind = "SHOW_ITEM" if m.group("k") in ("item", "product") else "SHOW_CUSTOMER"
            return _cmd(operation=kind, name=q)
    if re.fullmatch(r"(?:please\s+)?(?:refresh|reload|update|rebuild)\s+(?:the\s+)?(?:business\s+)?(?:index|names|catalog|catalogue|master data)", s):
        return _cmd(operation="REFRESH_BUSINESS_INDEX")

    # ---------------- dashboard queries (no bill number)
    if not R_BILLNUM.search(s) and not re.search(rf"\b{BILLW}\s+(?:maybe|perhaps|probably|around|about)\b", s):
        f = None
        mf = re.search(r"\b(?:for|of|in)\s+(?:the\s+)?(?:firm\s+)?(?P<f>[a-z][a-z .&']+?)\s+firm$|\bfirm\s+(?P<f2>[a-z][a-z .&']+)$", s)
        if mf:
            f = _clean_name(mf.group("f") or mf.group("f2"))
        if re.search(r"\b(?:today'?s|todays)\s+(?:sales?|total|business|collection|billing)\b|\bsales?\s+(?:for\s+)?today\b"
                     r"|\bhow\s+much\s+(?:did|have)\s+(?:we|i)\s+(?:sell|sold|billed?)\s+today\b|\bsold\s+today\b", s):
            return _cmd(operation="TODAY_SALES", firm=f)
        mc = re.match(r"^(?:how\s+much\s+(?:has|have|did)\s+(?P<a>.+?)\s+(?:paid|pay)(?:\s+(?:so\s+far|in\s+total|till\s+now))?"
                      r"|how\s+much\s+(?:does|do|did)\s+(?P<b>.+?)\s+(?:owe|still\s+owe|have\s+to\s+pay|need\s+to\s+pay)(?:\s+us)?"
                      r"|how\s+much\s+is\s+(?:pending|due|outstanding|left)\s+(?:from|for|with)\s+(?P<c>.+?)"
                      r"|what\s+(?:is|'s)\s+(?:the\s+)?(?:balance|outstanding|pending\s+amount|due)\s+(?:of|for|from)\s+(?P<d>.+?)"
                      r"|(?:show|tell)(?:\s+me)?\s+(?:the\s+)?(?:balance|outstanding)\s+(?:of|for)\s+(?P<e>.+?)"
                      r"|(?P<g>(?!(?:how|what|whats|is|the|total|our|my|show|tell)\b)[a-z][a-z .&']+?)'?s\s+"
                      r"(?:balance|outstanding|dues?|pending\s+amount))$", s)
        if mc:
            who = _clean_name(next(g for g in mc.groups() if g))
            # real Wispr 2026-12-01: 'How much does Still Raju owe us?', 'How much does still customer Ram Raju owe
            # us?' - filler words in front of the name are not part of it
            who = re.sub(r"^(?:(?:still|stil|stel|steel|the|customer|party|client|mr|mister|shri|sri)\s+)+", "", who)
            if re.fullmatch(r"(?:he|she|they|him|her|them|it|this|that|this customer|the customer)", who):
                return _clarify("CUSTOMER_BALANCE", "Which customer? Say the customer's name.", "pronoun")
            if who in ("we", "i", "the total", "total", "everyone", "everybody"):
                return _cmd(operation="OUTSTANDING", firm=f)
            return _cmd(operation="CUSTOMER_BALANCE", customer=who)
        # Phase 2.5 (real Wispr 'Who is the top outstanding bowler?', 'No, holding the outstanding Alabama'): only a
        # question / request SHAPE is a query - a word in an unrelated sentence is not
        if re.match(r"^(?:please\s+)?(?:how\s+much|what(?:'s| is| are)?|whats|show|tell|give|read|total|outstanding"
                    r"|receivables?|dues)\b", s) \
                and re.search(r"\b(?:total\s+)?outstanding\b|\bhow\s+much\s+is\s+(?:pending|due|to\s+be\s+collected)\b"
                              r"|\btotal\s+(?:pending|due|receivable)\b|\b(?:receivables?|dues)\b", s) \
                and not re.search(r"\b(?:pay|paid|mark|delete|open|who|bowler|player)\b", s):
            return _cmd(operation="OUTSTANDING", firm=f)
        m = re.match(r"^(?:show|list|find|what are|which are|read)(?:\s+me)?(?:\s+all)?(?:\s+the)?\s+(?P<st>unpaid|partly paid|partially paid|"
                     r"part paid|fully paid|paid|pending)\s+(?:bills|invoices)(?:\s+(?:of|for)\s+(?P<c>.+))?$", s)
        if m:
            st = {"unpaid": "UNPAID", "pending": "UNPAID", "paid": "PAID", "fully paid": "PAID"}.get(m.group("st"), "PARTIAL")
            return _cmd(operation="SEARCH_BILL", status=st, customer=_clean_name(m.group("c")) if m.group("c") else None)
        m = re.match(r"^(?:find|show|open|get|search)(?:\s+me)?\s+(?:the\s+)?(?:(?P<c1>[a-z][a-z .&']+?)'?s\s+(?P<l1>latest|last|newest|recent)\s+"
                     rf"{BILLW}|(?P<l2>latest|last|newest)\s+{BILLW}\s+(?:of|for)\s+(?P<c2>.+?)"
                     rf"|(?P<st>unpaid|partly paid|partially paid|paid)\s+{BILLW}s?\s+(?:of|for)\s+(?P<c3>.+?)"
                     rf"|{BILLW}s\s+(?:of|for)\s+(?P<c4>.+?))$", s)
        if m:
            c = _clean_name(m.group("c1") or m.group("c2") or m.group("c3") or m.group("c4"))
            st = m.group("st")
            st = {"unpaid": "UNPAID", "paid": "PAID"}.get(st, "PARTIAL") if st else None
            latest = bool(m.group("l1") or m.group("l2")) or None
            return _cmd(operation="SEARCH_BILL", customer=c, status=st, latest=latest)

    # ---------------- bill-number operations
    has_bill = R_BILLNUM.search(s) or re.search(rf"\b{BILLW}\s+(?:maybe|perhaps|probably|around|about|number)\b", s)
    if re.search(r"\b(?:delete|erase|remove|destroy)\b", s) and R_ANY_BILL.search(s) and \
            (has_bill or HEDGE.search(s) or re.search(r"\d", s)):
        n, c = _bill(s, "DELETE_BILL")
        return c or _cmd(operation="DELETE_BILL", bill_number=n, firm=_bill_firm(s))
    if re.match(r"^(?:mark|set|make)\s+(?:it|this|that|the bill|this bill|that bill)?\s*(?:as\s+)?"
                r"(?:fully\s+|partly\s+|partially\s+)?(?:paid|unpaid)\b", s) and not has_bill:
        return _clarify("UPDATE_PAYMENT", "Which saved bill? Say: mark bill 25 as paid. For the bill you are "
                                          "making now, say: fully paid.", "bill number missing")
    if has_bill:
        question = re.match(r"^(?:how|what|is|has|was|did|tell|show me how|check|give me)\b", s) or s.endswith("?") and False
        pay_words = re.search(r"\b(?:paid|unpaid|partial(?:ly)?|partly|received|got|collected|payment|balance|pending|due|outstanding|owe|left|remaining|settled|cleared)\b", s)
        if re.search(r"\b(?:payment\s+history|history\s+of\s+(?:the\s+)?payments?|(?:list|show|all)\s+(?:the\s+)?payments?"
                     r"\s+(?:on|for|of|against|made))\b", s):
            n, c = _bill(s, "PAYMENT_HISTORY")
            return c or _cmd(operation="PAYMENT_HISTORY", bill_number=n, firm=_bill_firm(s))
        if question and pay_words:
            n, c = _bill(s, "BILL_PAYMENT_STATUS")
            if c:
                return c
            firm = _bill_firm(s)
            if re.search(r"\b(?:pending|balance|due|outstanding|left|remaining|owe|unpaid amount|to be paid)\b", s):
                return _cmd(operation="BILL_BALANCE", bill_number=n, firm=firm)
            if re.search(r"\bhow much\b.*\b(?:paid|received|collected|payment)\b", s):
                return _cmd(operation="BILL_PAID_AMOUNT", bill_number=n, firm=firm)
            return _cmd(operation="BILL_PAYMENT_STATUS", bill_number=n, firm=firm)
        if re.search(r"\b(?:payment\s+)?status\b", s) and not re.search(r"\b(?:mark|set|make|change|update)\b", s):
            n, c = _bill(s, "BILL_PAYMENT_STATUS")
            return c or _cmd(operation="BILL_PAYMENT_STATUS", bill_number=n, firm=_bill_firm(s))
        if pay_words and re.search(r"\b(?:mark|set|make|change|update|is|was|has been|got|received|receive|paid|record)\b", s):
            n, c = _bill(s, "UPDATE_PAYMENT")
            if c:
                return c
            firm = _bill_firm(s)
            amts = _amounts_except_bill(s)
            if len(set(amts)) > 1:
                return _clarify("UPDATE_PAYMENT", "I heard more than one amount. Say the total paid on the bill once.",
                                "two amounts")
            amt = _num(amts[0]) if amts else None
            ptype = _pay_type(s)
            if amt is not None and re.search(r"\b(?:received|receive|got|record(?:ed)?|collected|payment\s+of)\b", s) \
                    and not re.search(r"\b(?:partial(?:ly)?|partly|part|mark|set|make|update|change|total|unpaid|fully|"
                                      r"full|in all)\b", s):
                return _cmd(operation="RECORD_PAYMENT", bill_number=n, amount=amt, payment_type=ptype, firm=firm)
            if re.search(r"\bunpaid\b|\bnot\s+paid\b", s):
                if amt:
                    return _clarify("UPDATE_PAYMENT", "Unpaid, but you also said an amount. Which is it?", "inconsistent")
                return _cmd(operation="MARK_UNPAID", bill_number=n, firm=firm)
            if re.search(r"\b(?:partial(?:ly)?|partly|part)\b", s):
                if amt is None:
                    return _clarify("MARK_PARTIAL", f"How much has been paid on bill {n} in total?", "payment amount missing")
                return _cmd(operation="MARK_PARTIAL", bill_number=n, amount_paid=amt, payment_type=ptype, firm=firm)
            if re.search(r"\b(?:fully\s+paid|paid\s+in\s+full|paid\s+fully|full(?:y)?\s+settled|settled|cleared|as\s+paid|is\s+paid|marked?\s+paid)\b", s) \
                    and amt is None:
                return _cmd(operation="MARK_PAID", bill_number=n, payment_type=ptype, firm=firm)
            if amt is not None:
                return _cmd(operation="UPDATE_PAYMENT", bill_number=n, amount_paid=amt, payment_type=ptype, firm=firm)
            if re.search(r"\bpaid\b", s):
                return _cmd(operation="MARK_PAID", bill_number=n, payment_type=ptype, firm=firm)
            return _clarify("UPDATE_PAYMENT", f"What should bill {n} show: paid, partly paid with the amount, or unpaid?",
                            "status missing")
        if re.match(r"^(?:please\s+)?open\b", s):
            n, c = _bill(s, "OPEN_BILL")
            return c or _cmd(operation="OPEN_BILL", bill_number=n, firm=_bill_firm(s))
        if re.match(r"^(?:please\s+)?(?:show|review|read|check|display|view|tell me about|what(?:'s| is) (?:on|in))\b", s) \
                or re.fullmatch(rf"{BILLW}\s*(?:number|no\.?|#)?\s*#?\s*\d+(?:\s+details)?", s):
            n, c = _bill(s, "REVIEW_BILL")
            return c or _cmd(operation="REVIEW_BILL", bill_number=n, firm=_bill_firm(s))
        if re.match(r"^(?:please\s+)?(?:find|search|look\s*up)\b", s):
            n, c = _bill(s, "REVIEW_BILL")
            return c or _cmd(operation="REVIEW_BILL", bill_number=n, firm=_bill_firm(s))
        # Phase 2.5 (real Wispr 'Till date bill number 2'): a saved-bill number with no recognised action is a
        # question back - never an item row, never a financial operation
        n = R_BILLNUM.search(s)
        return _clarify("REVIEW_BILL", f"What about bill {n.group('n') if n else ''}? Say for example: show bill "
                                       f"{n.group('n') if n else '2'}, or how much is pending on bill "
                                       f"{n.group('n') if n else '2'}.", "bill number without an action")

    # ---------------- pronoun-only sale fragments ('give him ten') - never guessed into a bill row
    if re.match(r"^(?:give|send|sell)\s+(?:him|her|them)\s+\d+\b", s):
        return _clarify("ADD_SALE_ITEM", "Who is the customer, and which item? Say it like: sale for Ram Raju, "
                                         "10 dhoti at 350.", "pronoun customer, no item")
    return None


def restore_case(name: str, raw: str) -> str:
    """The name exactly as the transcript spelled it (live defect D3, 2026-12-01: 'VT Test Item' became
    'Vt Test Item' because the interpreter works on lower-case text). Found word by word in the raw transcript;
    an all-lower-case original is title-cased, keeping configured name prefixes ('VT ') in capitals."""
    words = [w for w in re.split(r"\s+", (name or "").strip()) if w]
    if not words or not raw:
        return name
    m = re.search(r"(?<![\w])" + r"[\s,]+".join(re.escape(w) for w in words) + r"(?![\w])", raw, re.I)
    got = re.sub(r"\s+", " ", m.group(0)).strip(" ,") if m else None
    if got and not got.islower():
        return got
    from . import config
    base = got or name
    for p in config.load().get("ignore_name_prefixes", []):
        if base.lower().startswith(p.lower()) and len(base) > len(p):
            return p + " ".join(w[:1].upper() + w[1:] for w in base[len(p):].split())
    return " ".join(w if (w.isupper() and len(w) > 1) else (w[:1].upper() + w[1:]) for w in base.split())


def _firm_known(name, firms):
    from . import validate
    if not name or not firms:
        return False
    r = validate.match(name, list(firms))
    return r["status"] in ("EXACT", "NORMALIZED")
