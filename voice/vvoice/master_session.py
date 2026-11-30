"""Voice flows for master data and e-way bills, used by session.Session.

Each flow collects ONLY what is missing, never invents a value (HSN, tax rate, price, unit, GSTIN, vehicle),
and ends in an explicit step:
  PartyFlow / ItemFlow: ... -> 'prepare' (engine fills Vyapar's form, NOT saved) -> preview from Vyapar
                        -> 'approve' (explicit word or button) -> engine commits -> proven in company file
  EwbFlow:              ... -> read-only readiness checklist; generation stays a human action in Vyapar;
                        'record e-way bill for invoice N' reads the number Vyapar stored.
"""
from __future__ import annotations

import re

from . import gstin as gst
from . import validate
from .numbers import words_to_digits

APPROVE = re.compile(r"^(?:yes,?\s+)?(?:approve|approved|i approve|create it|save it|go ahead and create|confirm creation)\b")
YES = re.compile(r"^(?:yes|yeah|yep|ok(?:ay)?|sure|go ahead|prepare|fill it|do it|correct|right)\b")
# a bare refusal only: 'no HSN' / 'no GST' are data, not a refusal (bug found 2026-11-25)
NO = re.compile(r"^(?:no|nope|cancel|stop|don'?t|discard)(?:\s+(?:thanks|thank you|cancel it))?\s*[.,!]?\s*$")
# Explicit "the party has no GSTIN" answers (root cause 2026-11-25: only 'no gst' was understood, and Whisper
# often wrote GST as GHT/GSD/GSP/GHD; 'unregistered' was not understood at all).
_G = r"(?:gst|gstin|g\.?\s?s\.?\s?t\.?)(?:\s*(?:number|no\.?|registration|in))?"
NO_GST = re.compile(
    rf"\b(?:no|without|nil|zero)\s+{_G}\b"
    rf"|\b(?:does\s*n[o']?t|doesn'?t|don'?t|do not|does not|did not|didn'?t)\s+have\s+(?:a\s+|any\s+)?{_G}"
    rf"|\bhas\s+no\s+{_G}"
    rf"|\bnot\s+(?:registered|enrolled)(?:\s+(?:for|under|with|in)\s+{_G})?\b|\bnot\s+gst\s+registered\b"
    r"|\bun-?\s?registered\b"
    rf"|\b{_G}\s+(?:is\s+)?not\s+applicable\b|\bnot\s+applicable\b|\b{_G}\s+n/?a\b")
# 'no' + a token Whisper produces for 'GST' (GHT, GSD, GSP, GSB, GHD, GHG, JST): ask, never assume
NEAR_NO_GST = re.compile(r"\b(?:no|without)\s+(?:g\.?\s?h\.?\s?[tdg]\.?|g\.?\s?s\.?\s?[dpbc]\.?|j\.?\s?s\.?\s?t\.?|gsd|gsp|gsb|ght|ghd|ghg|jst)\b")
GST_WORD = re.compile(r"\b(?:gst|gstin|g\.?\s?s\.?\s?t|ght|gsd|gsp|gsb|ghd|jst)\b")

UNITS = ['BAGS (Bag)', 'BOTTLES (Btl)', 'BOX (Box)', 'BUNDLES (Bdl)', 'CANS (Can)', 'CARTONS (Ctn)', 'CUBIC METER (Mtq)',
         'DAY (Day)', 'DOZENS (Dzn)', 'GRAMMES (Gm)', 'HOUR (Hur)', 'KILOGRAMS (Kg)', 'KILOMETER (Kmt)', 'LITRE (Ltr)',
         'METERS (Mtr)', 'MILILITRE (Ml)', 'NUMBERS (Nos)', 'PACKS (Pac)', 'PAIRS (Prs)', 'PIECES (Pcs)',
         'QUINTAL (Qtl)', 'ROLLS (Rol)', 'SERVICE (Ser)', 'SET (Set)', 'SQUARE FEET (Sqf)', 'SQUARE METERS (Sqm)',
         'TABLETS (Tbs)', 'TON / METRIC TON (Ton)', 'UNIT (Unit)']   # read live from Vyapar 37.1.0's unit list
_UNIT_WORDS = {"piece": "PIECES (Pcs)", "pieces": "PIECES (Pcs)", "pc": "PIECES (Pcs)", "pcs": "PIECES (Pcs)",
               "meter": "METERS (Mtr)", "meters": "METERS (Mtr)", "metre": "METERS (Mtr)", "metres": "METERS (Mtr)",
               "mtr": "METERS (Mtr)", "kg": "KILOGRAMS (Kg)", "kgs": "KILOGRAMS (Kg)", "kilo": "KILOGRAMS (Kg)",
               "kilos": "KILOGRAMS (Kg)", "kilogram": "KILOGRAMS (Kg)", "kilograms": "KILOGRAMS (Kg)",
               "gram": "GRAMMES (Gm)", "grams": "GRAMMES (Gm)", "litre": "LITRE (Ltr)", "liter": "LITRE (Ltr)",
               "litres": "LITRE (Ltr)", "liters": "LITRE (Ltr)", "box": "BOX (Box)", "boxes": "BOX (Box)",
               "dozen": "DOZENS (Dzn)", "dozens": "DOZENS (Dzn)", "pair": "PAIRS (Prs)", "pairs": "PAIRS (Prs)",
               "set": "SET (Set)", "sets": "SET (Set)", "bundle": "BUNDLES (Bdl)", "bundles": "BUNDLES (Bdl)",
               "roll": "ROLLS (Rol)", "rolls": "ROLLS (Rol)", "pack": "PACKS (Pac)", "packs": "PACKS (Pac)",
               "packet": "PACKS (Pac)", "packets": "PACKS (Pac)", "number": "NUMBERS (Nos)", "numbers": "NUMBERS (Nos)",
               "nos": "NUMBERS (Nos)", "bag": "BAGS (Bag)", "bags": "BAGS (Bag)", "bottle": "BOTTLES (Btl)",
               "bottles": "BOTTLES (Btl)", "carton": "CARTONS (Ctn)", "cartons": "CARTONS (Ctn)", "unit": "UNIT (Unit)",
               "units": "UNIT (Unit)"}
RATES = ("0", "0.25", "3", "5", "12", "18", "28", "40")


def parse_unit(t: str):
    t = t.lower()
    m = re.search(r"\bunits?\s+(?:is\s+|of\s+)?([a-z]+)\b", t)
    if m:                       # 'unit X' said explicitly: X must be a known unit, otherwise nothing
        return _UNIT_WORDS.get(m.group(1))
    for w in re.findall(r"[a-z]+", t):
        if w in _UNIT_WORDS and w not in ("unit", "units", "number", "numbers"):
            return _UNIT_WORDS[w]
    if t.strip() in ("unit", "units", "numbers", "nos"):
        return _UNIT_WORDS[t.strip()]
    return None


def parse_unit_explicit(t: str):
    """Unit only when SAID as a unit ('unit meters', 'sold in meters', 'per kg') - never from words inside an item
    name such as 'Gift Box'. Returns a Vyapar unit, ('BAD', word) for an unknown unit, or None."""
    m = re.search(r"\b(?:units?|sold in|sold by|measured in|sell in|per)\s+(?:is\s+|of\s+)?([a-z]+)\b", t.lower())
    if not m:
        return None
    return _UNIT_WORDS.get(m.group(1)) or ("BAD", m.group(1))


def parse_tax(t: str):
    t = t.lower()
    if re.search(r"\bexempt(?:ed)?\b|\bnil rated\b", t):
        return "Exempt"
    if re.search(r"\bno (?:gst|tax)\b|\bwithout gst\b|\btax (?:is )?none\b", t):
        return "None"
    m = re.search(r"\b(i?gst)?\s*(?:@|at|rate|of)?\s*(\d+(?:\.\d+)?)\s*(?:%|percent|per cent)", t) or \
        re.search(r"\b(i?gst)\s+(?:rate\s+)?(?:is\s+)?(\d+(?:\.\d+)?)\b", t)
    if not m:
        return None
    rate = m.group(2).rstrip("0").rstrip(".") if "." in m.group(2) else m.group(2)
    if rate not in RATES:
        return ("BAD", rate)
    return ("IGST@" if (m.group(1) or "").lower() == "igst" else "GST@") + rate + "%"


def parse_hsn(t: str):
    t = words_to_digits(t.lower())
    m = re.search(r"\b(?:hsn|h s n|hsn code|sac)\s*(?:code\s*)?(?:is\s*|number\s*)?((?:\d\s*){4,8})\b", t)
    if not m:
        return None
    d = re.sub(r"\s", "", m.group(1))
    return d if len(d) in (4, 6, 8) else ("BAD", d)


def parse_price(t: str):
    t = words_to_digits(t.lower())
    m = re.search(r"\b(?:selling price|sale price|price|mrp|rate|sell(?:s|ing)? (?:at|for))\s*(?:is\s*|of\s*)?(?:rs\s*|rupees\s*)?(\d+(?:\.\d+)?)", t)
    return float(m.group(1)) if m else None


def parse_price_mode(t: str):
    t = t.lower()
    if re.search(r"\b(?:with(?:out)? tax|including tax|inclusive|tax included|excluding tax|exclusive|plus tax|plus gst)\b", t):
        return not bool(re.search(r"\bwithout tax\b|\bexcluding tax\b|\bexclusive\b|\bplus (?:tax|gst)\b", t))
    return None


class PartyFlow:
    kind = "party"

    def __init__(self, cat, name=None, text=""):
        self.cat = cat
        self.spec = {"name": None, "gstin": None, "phone": None}
        self.gst_answered = False
        self.no_gst = False
        self.pending_no_gst = False
        self.format_check = None
        self.stage = "COLLECT"      # COLLECT -> CONFIRM_PREPARE -> (engine) PREVIEW -> (engine) DONE
        self.preview = None
        self.notes = []
        if name:
            self.spec["name"] = name.strip().title() if name.islower() else name.strip()
        self.absorb(text)

    def absorb(self, text):
        t = text.lower()
        m = re.search(r"\b(?:party|customer|named|called|name is|name)\s+(?:named\s+|called\s+)?(?P<n>[a-z][a-z0-9 .&']+?)(?=\s*(?:,|\.|$|\bgst|\bwith\b|\bphone\b|\bmobile\b))", t)
        if m and not self.spec["name"]:
            nm = m.group("n").strip()
            if nm not in ("a", "new", "the"):
                self.spec["name"] = nm.title()
        g_try = gst.from_speech(re.sub(r"\b(?:ght|gsd|gsp|gsb|ghd|jst)\b", "gst", t)) if GST_WORD.search(t) else ""
        has_id = len(re.sub(r"[^0-9]", "", g_try)) >= 4 and len(g_try) >= 10
        if NO_GST.search(t) and not has_id:
            self.spec["gstin"], self.gst_answered, self.no_gst = None, True, True
            self.notes.append("Understood: the party has NO GSTIN (unregistered).")
        elif NO_GST.search(t) and has_id:
            self.notes.append("I heard both 'no GST' and a GSTIN. Please say just one.")
        elif NEAR_NO_GST.search(t):
            self.pending_no_gst = True
            self.notes.append(f"I heard '{NEAR_NO_GST.search(t).group(0)}'. Did you mean NO GST? Say yes or no.")
        elif GST_WORD.search(t) or re.fullmatch(r"[0-9a-z ]{15,60}", t.strip()):
            g = gst.from_speech(re.sub(r"\b(?:ght|gsd|gsp|gsb|ghd|jst)\b", "gst", t))
            if len(g) >= 8:
                v = gst.validate(g)
                if v["valid"]:
                    self.spec["gstin"], self.gst_answered, self.no_gst = v["gstin"], True, False
                    self.format_check = (f"format and check character OK ({v['state']}, {v['pan_holder_type']}) - "
                                         "this does NOT prove the GSTIN is genuine or active")
                    self.notes.append(f"GSTIN {v['gstin']}: {self.format_check}. Vyapar checks it online when "
                                      "the form is filled.")
                else:
                    self.notes.append("GSTIN problem: " + "; ".join(v["errors"]) + ". Please say it again slowly.")
        ph = re.search(r"\b(?:phone|mobile|number)\s*(?:number\s*)?(?:is\s*)?((?:\d\s*){10})\b", words_to_digits(t))
        if ph:
            self.spec["phone"] = re.sub(r"\s", "", ph.group(1))

    def missing_question(self):
        if self.pending_no_gst:
            return "Did you mean NO GST? Say yes or no."
        if not self.spec["name"]:
            return "What is the party's legal or business name?"
        existing = validate.match(self.spec["name"], self.cat.parties)
        if existing["status"] in ("EXACT", "NORMALIZED"):
            return (f"'{existing['match']}' already exists - nothing will be created. Say 'cancel', "
                    f"or say a different name.")
        if not self.gst_answered:
            return "Does the party have a GSTIN? Say the 15-character GSTIN, or say 'no GST'."
        return None

    def engine_spec(self):
        s = dict(self.spec)
        s["no_gst"] = bool(self.no_gst)   # explicit answer only; required by the engine when there is no GSTIN
        return s

    def asr_hint(self):
        if self.stage == "COLLECT" and (not self.gst_answered or self.pending_no_gst):
            return ("Does the party have a GSTIN? No GST. No GST number. They don't have GST. Not registered for GST. "
                    "Unregistered. GST not applicable. Yes. GST number is 36AAACR1234A1Z4.")
        return ""

    def handle(self, text) -> dict:
        self.notes = []
        t = words_to_digits(text.lower()).strip()
        if self.stage == "PREVIEW":
            if APPROVE.match(t):
                return {"action": "COMMIT_MASTER"}
            if NO.match(t):
                return {"action": "DISCARD_MASTER"}
            return {"question": "Say 'approve' to create this party in Vyapar, or 'cancel'."}
        if self.stage == "CONFIRM_PREPARE":
            if YES.match(t) or APPROVE.match(t):
                return {"action": "PREPARE_MASTER"}
            if NO.match(t):
                return {"action": "END_FLOW", "question": "Party creation cancelled. Nothing was created."}
        if self.pending_no_gst:
            self.pending_no_gst = False
            if YES.match(t):
                self.spec["gstin"], self.gst_answered, self.no_gst = None, True, True
                self.notes.append("Understood: the party has NO GSTIN (unregistered).")
                return self.next()
            if re.match(r"^(?:no|nope)\b", t) and not NO_GST.search(t):
                return {"question": "OK. Please say the 15-character GSTIN, or say 'no GST'."}
        asked_gst = (self.stage == "COLLECT" and self.spec["name"] is not None and not self.gst_answered
                     and validate.match(self.spec["name"], self.cat.parties)["status"] not in ("EXACT", "NORMALIZED"))
        if self.stage == "COLLECT" and self.spec["name"] is None and not GST_WORD.search(t) and not re.search(r"\bphone\b", t):
            self.spec["name"] = re.sub(r"^(?:it'?s|the name is|name is|call it)\s+", "", text.strip()).strip(" .").title()
        elif asked_gst and re.fullmatch(r"(?:no|nope|nah)(?:[,.]?\s*(?:it|they|he|she)\s+(?:does\s*n[o']?t|doesn'?t|don'?t|do not|does not))?[.!]?", t):
            # a plain 'No.' answering exactly "Does the party have a GSTIN?" is an explicit answer
            self.spec["gstin"], self.gst_answered, self.no_gst = None, True, True
            self.notes.append("Understood: the party has NO GSTIN (unregistered).")
        else:
            before = (self.spec["gstin"], self.gst_answered, self.pending_no_gst)
            self.absorb(text)
            if asked_gst and not self.notes and before == (self.spec["gstin"], self.gst_answered, self.pending_no_gst):
                self.notes.append(f"I heard '{text.strip()}' - that is not a GSTIN or a 'no GST' answer.")
        return self.next()

    def next(self):
        q = self.missing_question()
        if q:
            self.stage = "COLLECT"
            return {"question": " ".join(self.notes + [q])}
        self.stage = "CONFIRM_PREPARE"
        sim = validate.match(self.spec["name"], self.cat.parties)
        warn = ""
        if sim["options"]:
            warn = f"Similar existing parties: {', '.join(sim['options'])}. "
        return {"question": " ".join(self.notes) + f" {warn}New party '{self.spec['name']}'"
                + (f", GSTIN {self.spec['gstin']}" if self.spec["gstin"] else ", no GSTIN (GST type Unregistered/Consumer)")
                + (f", phone {self.spec['phone']}" if self.spec["phone"] else "")
                + ". Shall I fill the Add Party form in Vyapar? (It will NOT be saved until you approve.)"}

    def summary(self):
        s = self.spec
        out = (f"NEW PARTY\n  Name:  {s['name'] or '?'}\n  GSTIN: {s['gstin'] or ('none - unregistered' if self.gst_answered else '?')}"
               f"\n  Phone: {s['phone'] or '-'}")
        if s["gstin"]:
            out += f"\n  GSTIN format check (offline): {self.format_check or '?'}"
            vy = (self.preview or {}).get("gstin_check") if self.preview else None
            if self.preview is not None:
                out += f"\n  Vyapar online verification: {vy or 'NO RESULT shown - treat as UNVERIFIED'}"
            else:
                out += "\n  Vyapar online verification: not run yet (happens when the form is filled)"
        return out


ITEM_DEFAULTS = {"unit": "PIECES (Pcs)", "hsn": "5407"}   # user decision 2026-11-25; override by voice


class ItemFlow:
    kind = "item"

    def __init__(self, cat, name=None, text="", defaults=None):
        self.cat = cat
        d = dict(ITEM_DEFAULTS, **(defaults or {}))
        # defaults apply ONLY to this new item; existing items are never touched
        self.spec = {"name": None, "hsn": d["hsn"], "tax": None, "price": None, "price_includes_tax": None,
                     "unit": d["unit"]}
        self.source = {"hsn": "default", "unit": "default"}
        self.hsn_answered = True
        self.stage = "COLLECT"
        self.preview = None
        self.notes = []
        if name:
            self.spec["name"] = name.strip().title() if name.islower() else name.strip()
        self.absorb(text)

    def absorb(self, text):
        t = text.lower()
        m = re.search(r"\bitem\s+(?:named\s+|called\s+)?(?P<n>[a-z0-9][a-z0-9 .&'-]+?)(?=\s*(?:,|\.|$|\bhsn\b|\bgst\b|\bprice\b|\bunit\b|\bselling\b|\bwith\b|\bat\b|\bin\b))", t)
        if m and not self.spec["name"]:
            nm = m.group("n").strip()
            if nm not in ("a", "new", "the"):
                self.spec["name"] = nm.title()
        h = parse_hsn(text)
        if isinstance(h, tuple):
            self.notes.append(f"HSN '{h[1]}' must have 4, 6 or 8 digits. Please say it again.")
        elif h:
            self.spec["hsn"], self.hsn_answered = h, True
            self.source["hsn"] = "spoken"
        if re.search(r"\bno hsn\b|\bwithout hsn\b|\bhsn (?:not|none)\b", t):
            self.spec["hsn"], self.hsn_answered = None, True
            self.source["hsn"] = "spoken"
        tx = parse_tax(text)
        if isinstance(tx, tuple):
            self.notes.append(f"{tx[1]}% is not a GST rate Vyapar offers ({', '.join(RATES)}). Please say the rate again.")
        elif tx:
            self.spec["tax"] = tx
        u = parse_unit_explicit(text)
        if isinstance(u, tuple):
            self.notes.append(f"'{u[1]}' is not a Vyapar unit. Say e.g. 'unit pieces', 'unit meters', 'unit kg'.")
        elif u:
            self.spec["unit"] = u
            self.source["unit"] = "spoken"
        p = parse_price(text)
        if p:
            self.spec["price"] = p
        pm = parse_price_mode(text)
        if pm is not None:
            self.spec["price_includes_tax"] = pm

    def _taxed(self):
        return self.spec["tax"] not in (None, "None", "Exempt") and not self.spec["tax"].endswith("@0%")

    def missing_question(self):
        s = self.spec
        if not s["name"]:
            return "What is the item name?"
        ex = validate.match(s["name"], self.cat.item_names)
        if ex["status"] in ("EXACT", "NORMALIZED"):
            return f"'{ex['match']}' already exists - nothing will be created. Say 'cancel', or a different name."
        if not self.hsn_answered:
            return "What is the HSN code? Say the digits, or say 'no HSN'."
        if not s["tax"]:
            return "What GST rate? For example 'five percent', 'eighteen percent', 'exempt' or 'no tax'."
        if not s["unit"]:
            return "What unit? For example pieces, meters, kilograms, box or set."
        if not s["price"]:
            return "What is the selling price?"
        if self._taxed() and s["price_includes_tax"] is None:
            return "Is that price with tax or without tax?"
        return None

    def handle(self, text) -> dict:
        self.notes = []
        t = words_to_digits(text.lower()).strip()
        if self.stage == "PREVIEW":
            if APPROVE.match(t):
                return {"action": "COMMIT_MASTER"}
            if NO.match(t):
                return {"action": "DISCARD_MASTER"}
            return {"question": "Say 'approve' to create this item in Vyapar, or 'cancel'."}
        if self.stage == "CONFIRM_PREPARE":
            if YES.match(t) or APPROVE.match(t):
                return {"action": "PREPARE_MASTER"}
            if NO.match(t):
                return {"action": "END_FLOW", "question": "Item creation cancelled. Nothing was created."}
        q = self.missing_question()
        before = dict(self.spec)
        self.absorb(text)
        if self.spec == before and q and not self.notes:
            # bare answer to the pending question
            if q.startswith("What is the item name"):
                self.spec["name"] = text.strip(" .").title()
            elif q.startswith("What is the HSN"):
                d = re.sub(r"\D", "", words_to_digits(t))
                if len(d) in (4, 6, 8):
                    self.spec["hsn"], self.hsn_answered = d, True
                else:
                    self.notes.append(f"I heard '{d}'. HSN must have 4, 6 or 8 digits.")
            elif q.startswith("What GST rate"):
                tx = parse_tax("gst " + t if re.fullmatch(r"[\d.]+\s*(?:%|percent)?", t) else t)
                if isinstance(tx, str):
                    self.spec["tax"] = tx
            elif q.startswith("What is the selling price"):
                m = re.search(r"\d+(?:\.\d+)?", t)
                if m:
                    self.spec["price"] = float(m.group())
        return self.next()

    def next(self):
        q = self.missing_question()
        if q:
            self.stage = "COLLECT"
            return {"question": " ".join(self.notes + [q])}
        self.stage = "CONFIRM_PREPARE"
        s = self.spec
        sim = validate.match(s["name"], self.cat.item_names)
        warn = f"Similar existing items: {', '.join(sim['options'])}. " if sim["options"] else ""
        tag = lambda k: " (default)" if self.source[k] == "default" else ""
        return {"question": " ".join(self.notes) + f" {warn}New item '{s['name']}', HSN {s['hsn'] or 'none'}{tag('hsn')}, "
                            f"unit {s['unit']}{tag('unit')}, {s['tax']}, "
                            f"price {s['price']:g} {'with' if s['price_includes_tax'] else 'without'} tax. "
                            "To change a default say e.g. 'HSN 6006' or 'unit meters'. "
                            "Shall I fill the Add Item form in Vyapar? (It will NOT be saved until you approve.)"}

    def summary(self):
        s = self.spec
        pm = {True: "with tax", False: "without tax", None: "?"}[s["price_includes_tax"]] if self._taxed() else "-"
        tag = lambda k: "  (default)" if self.source[k] == "default" else "  (you said)"
        return (f"NEW ITEM\n  Name:  {s['name'] or '?'}\n  HSN:   {s['hsn'] or 'none'}{tag('hsn')}"
                f"\n  GST:   {s['tax'] or '?'}\n  Unit:  {s['unit'] or '?'}{tag('unit')}\n  Price: "
                f"{s['price'] if s['price'] else '?'}  ({pm})")

    def engine_spec(self):
        s = dict(self.spec)
        if not self._taxed():
            s["price_includes_tax"] = False
        return s


class EwbFlow:
    kind = "ewb"

    def __init__(self, cat, text=""):
        self.cat = cat
        self.invoice = None
        self.vehicle = None
        self.distance = None
        self.stage = "COLLECT"
        self.notes = []
        self.absorb(text)

    def absorb(self, text):
        t = words_to_digits(text.lower())
        m = re.search(r"\b(?:invoice|bill)\s*(?:number|no)?\s*(\d+)\b", t)
        if m:
            self.invoice = m.group(1)
        m = re.search(r"\bvehicle\s*(?:number|no)?\s*(?:is\s*)?([a-z0-9 ]{6,20}?)(?=\s*(?:,|\.|$|\bdistance\b|\band\b))", t)
        if m:
            from .ewaybill import vehicle_from_speech
            self.vehicle = vehicle_from_speech(m.group(1))
        m = re.search(r"\b(\d+)\s*(?:km|kms|kilomet(?:er|re)s?)\b", t)
        if m:
            self.distance = int(m.group(1))

    def handle(self, text):
        self.notes = []
        self.absorb(text)
        if not self.invoice:
            return {"question": "Which saved invoice number is the e-way bill for?"}
        if not self.vehicle:
            return {"question": "What is the vehicle number? (By road, the vehicle number is enough for Part-B.)"}
        return {"action": "EWB_CHECK"}

    def summary(self):
        return (f"E-WAY BILL (preparation only)\n  Invoice:  {self.invoice or '?'}\n  Vehicle:  {self.vehicle or '?'}"
                f"\n  Distance: {str(self.distance) + ' km' if self.distance else 'not given (Vyapar/NIC can compute from pincodes)'}"
                f"\n  Mode:     {'Road' if self.vehicle else '?'}")
