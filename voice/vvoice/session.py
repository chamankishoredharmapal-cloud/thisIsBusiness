"""Dialogue session: merges each spoken utterance into one invoice draft, validates it against existing records
and produces exactly one question at a time until the draft is complete. Never fills a value that was not said
(or explicitly confirmed)."""
from __future__ import annotations

import re
from decimal import Decimal

from . import validate
from .master_session import EwbFlow, ItemFlow, PartyFlow
from .numbers import words_to_digits
from .parser import NUM, normalize, parse

YES = re.compile(r"^(?:yes|yeah|yep|yup|ya|haan|ha|confirm(?:ed)?|go ahead|proceed|ok(?:ay)?|correct|right|"
                 r"that'?s (?:right|correct)|do it|prepare(?: it| the bill| bill)?|sure|fine)\b")
NO = re.compile(r"^(?:no|nope|nah|wrong|incorrect|not that|that'?s wrong)\b")
CANCEL = re.compile(r"^(?:cancel|stop|start over|reset|clear(?: all)?|forget it|discard)\b")
REMOVE = re.compile(r"\b(?:remove|delete|drop)\s+(?:the\s+)?(?P<what>last item|last one|.+?)\s*$")
OPTION = re.compile(r"\b(?:option|number|choice)?\s*(?P<n>1|2|3|4|first|second|third|fourth)\b")
ORD = {"1": 0, "first": 0, "2": 1, "second": 1, "3": 2, "third": 2, "4": 3, "fourth": 3}
NEXT_BILL = re.compile(r"^(?:ok(?:ay)?,?\s+)?(?:create|start|make|begin|do|go to|prepare)?\s*(?:the\s+|a\s+)?(?:next|another|new)\s+(?:bill|sale|invoice)\s*(?:please)?[.!]?$")
DISCARD_PREV = re.compile(r"\b(?:discard|delete|close|cancel|remove)\s+(?:the\s+)?(?:previous|last|old|earlier|open)\s+(?:bill|sale|invoice)\b")
NOT_XY = re.compile(r"^(?:no,?\s+|sorry,?\s+)?not\s+(?P<old>[a-z][a-z0-9 .&']*?)\s*[,.]\s*(?:it'?s\s+|but\s+|it is\s+)?(?P<new>[a-z][a-z0-9 .&']*?)[.!]?$")
CREATE_PARTY = re.compile(r"\b(?:add|create|make|new|register)\s+(?:a\s+)?(?:new\s+)?(?:party|customer)\b")
CREATE_ITEM = re.compile(r"\b(?:add|create|make|new|register)\s+(?:a\s+)?(?:new\s+)?(?:item|product)\b")
CREATE_IT = re.compile(r"^(?:create|add)\s+(?:it|them|this|that|new)\b|^create (?:a )?new (?:one|party|customer|item)\b")
SEARCH = re.compile(r"\b(?:search|find|look up|lookup|show|check)\s+(?:for\s+)?(?:the\s+)?(?P<k>party|parties|customer|customers|item|items|product|products)\s+(?:named\s+|called\s+)?(?P<q>.+)$")
EWB = re.compile(r"\be\s?-?\s?way\s?bill\b|\bewaybill\b|\beway bill\b")
RECORD_EWB = re.compile(r"\brecord\b")
LEAD_IN = re.compile(r"^(?:.{0,25}\bname is|it'?s|it is|its|the (?:customer|party|company|firm|item)(?: name)? is|"
                     r"(?:customer|party|company|firm|item)(?: name)? is|name is|i said|i mean|i meant)\s+")


def _num(text: str):
    m = re.search(rf"(?<![\w.]){NUM}(?![\w.])", words_to_digits(text.lower()))
    return m.group() if m else None


def _dec(x):
    try:
        return Decimal(str(x))
    except Exception:
        return None


class Session:
    def __init__(self, catalog, item_defaults=None):
        self.cat = catalog
        self.item_defaults = item_defaults
        self.reset()

    # ------------------------------------------------------------ state
    def asr_hint(self) -> str:
        """Extra vocabulary for the next utterance (e.g. GST phrases while the GSTIN question is open)."""
        f = self.flow
        return f.asr_hint() if f is not None and hasattr(f, "asr_hint") else ""

    def set_catalog(self, catalog):
        self.cat = catalog

    def bill_started(self):
        """The UI handed this bill to Vyapar: remember it and start a completely fresh draft (no leakage)."""
        self.last_bill = self.invoice_json() if self.ready() else None
        self.reset()

    def reset(self):
        self.flow = None
        self.unclear = []        # parts of an utterance that must be repeated before the bill can run
        self.pending = None      # one open clarification: {'kind': 'corr'|'remove', ...}
        self.draft = {"company": self._name_field(None), "customer": self._name_field(None), "items": [],
                      "payment": None}
        self.question = None
        self.notes = []

    @staticmethod
    def _name_field(spoken):
        return {"spoken": spoken, "value": None, "status": "MISSING", "options": []}

    def _resolve(self, fld: dict, names):
        if fld.get("status") == "CONFIRMED":
            return
        r = validate.match(fld["spoken"], names)
        fld.update(status=r["status"], value=r["match"], options=r["options"])

    def _new_item(self, it):
        d = {"spoken": it.get("name"), "value": None, "status": "MISSING", "options": [],
             "qty": it.get("qty"), "rate": it.get("rate")}
        self._resolve(d, self.cat.item_names)
        return d

    # ------------------------------------------------------------ main entry
    def handle(self, raw: str) -> dict:
        self.notes = []
        text = normalize(raw)
        q = self.question
        if self.flow is not None:
            if CANCEL.match(text) and self.flow.stage != "PREVIEW":
                self.flow = None
                self.notes.append("Cancelled - nothing was created.")
                return self._review(raw, text)
            return self._flow_out(raw, text, self.flow.handle(raw))
        # bill-level commands first: 'discard the previous bill' must not be read as 'cancel this draft'
        if getattr(self, "unclear", None) and re.match(r"^(?:ignore (?:that|it)|skip (?:that|it)|leave it)\b", text):
            self.unclear = []
            self.notes.append("Ignored.")
            return self._review(raw, text)
        if NEXT_BILL.match(text):
            return self._out(raw, text, action="NEXT_BILL")
        if DISCARD_PREV.search(text):
            return self._out(raw, text, action="DISCARD_PREVIOUS")
        if CANCEL.match(text):
            self.reset()
            return self._out(raw, text, action="RESET")
        m = SEARCH.search(text)
        if m:
            kind = "item" if m.group("k").startswith(("item", "product")) else "party"
            names = self.cat.item_names if kind == "item" else self.cat.parties
            qq = m.group("q").strip(" .")
            r = validate.match(qq, names)
            hits = ([r["match"]] if r["match"] else []) + [o for o in r["options"] if o != r["match"]]
            kq = validate.key_norm(qq)
            for n in names:   # partial: 'raj' -> 'Rajesh Textiles' (search only - never selects)
                if n not in hits and kq and (kq in validate.key_norm(n) or
                                             any(w.startswith(qq.lower()) for w in n.lower().split())):
                    hits.append(n)
            self.notes.append(f"{'Items' if kind == 'item' else 'Parties'} matching '{m.group('q').strip(' .')}': "
                              + (", ".join(hits) if hits else "none found") + ".")
            return self._review(raw, text)
        if EWB.search(text):
            if RECORD_EWB.search(text):
                inv = re.search(r"\b(?:invoice|bill)\s*(?:number|no)?\s*(\d+)", text)
                return self._out(raw, text, action="EWB_RECORD", extra={"invoice": inv.group(1) if inv else None})
            self.flow = EwbFlow(self.cat, text)
            return self._flow_out(raw, text, self.flow.handle(""))
        # 'create new party/item' - standalone, or as the answer to a 'not found' question in the sale
        pend = q["field"] if q else None
        if CREATE_PARTY.search(text) or (CREATE_IT.match(text) and pend == "customer"):
            name = None
            if pend == "customer":
                name = self.draft["customer"]["spoken"]
            self.flow = PartyFlow(self.cat, name, "" if name else raw)
            self.flow.origin = "customer" if pend == "customer" else None
            return self._flow_out(raw, text, self.flow.next())
        if CREATE_ITEM.search(text) or (CREATE_IT.match(text) and isinstance(pend, tuple) and pend[2] == "name"):
            name = None
            if isinstance(pend, tuple) and pend[2] == "name":
                name = self.draft["items"][pend[1]]["spoken"]
            self.flow = ItemFlow(self.cat, name, raw, self.item_defaults)
            self.flow.origin = pend if isinstance(pend, tuple) else None
            return self._flow_out(raw, text, self.flow.next())


        if self.pending is not None:
            r = self._resolve_pending(text)
            if r:
                return self._review(raw, text)

        m = NOT_XY.match(text)
        if m and not re.search(r"\d", text):
            self._replace_name(m.group("old"), m.group("new"))
            return self._review(raw, text)

        # answers to a pending choice
        if q and q.get("options"):
            m = OPTION.search(text)
            if YES.match(text) and q["kind"] == "CONFIRM":
                self._accept(q, q["options"][0])
                return self._review(raw, text)
            if NO.match(text) and q["kind"] == "CONFIRM":
                self._reject(q)
                return self._review(raw, text)
            if m and len(text.split()) <= 3 and ORD[m.group("n")] < len(q["options"]):
                self._accept(q, q["options"][ORD[m.group("n")]])
                return self._review(raw, text)
            for o in q["options"]:  # user says the option itself
                if validate.key_norm(o) == validate.key_norm(LEAD_IN.sub("", text)):
                    self._accept(q, o)
                    return self._review(raw, text)

        if YES.match(text) and len(text.split()) <= 4:
            if self.ready():
                return self._out(raw, text, action="RUN")
            self.notes.append("Not ready yet - " + (self.question["text"] if self.question else "nothing to confirm"))
            return self._review(raw, text)

        m = REMOVE.search(text)
        if m and self.draft["items"]:
            what = m.group("what")
            if what in ("last item", "last one"):
                self.draft["items"].pop()
            else:
                hit = [i for i, it in enumerate(self.draft["items"])
                       if validate.key_norm(it["value"] or it["spoken"] or "") == validate.key_norm(what)]
                if not hit:  # 'remove the dhoti' when the row was heard as 'dhotis' etc.
                    hit = [i for i, it in enumerate(self.draft["items"])
                           if validate.match(what, [it["value"] or it["spoken"] or ""])["status"] in ("EXACT", "NORMALIZED")]
                if len(hit) == 1:
                    self.draft["items"].pop(hit[0])
                elif hit:
                    self.pending = {"kind": "remove", "cands": hit}
                else:
                    # never silently skip a requested removal (bug found by the audio matrix: 'remove the DODA'
                    # was ignored and the bill could be confirmed with the dhoti still on it): ask which one
                    names = [it["value"] or it["spoken"] or "" for it in self.draft["items"]]
                    sug = validate.match(what, names)["options"]
                    cands = [i for i, n in enumerate(names) if n in sug] or list(range(len(names)))
                    self.notes.append(f"I heard 'remove {what}'.")
                    self.pending = {"kind": "remove", "cands": cands}
            return self._review(raw, text)

        p = parse(raw)
        if p.new_sale:
            self.reset()
        got = False
        if p.company:
            self.draft["company"] = self._name_field(p.company)
            got = True
        if p.customer:
            self.draft["customer"] = self._name_field(p.customer)
            got = True
        if p.items:
            for it in p.items:
                self.draft["items"].append(self._new_item(it))
            got = True
        if p.payment is not None:
            self.draft["payment"] = p.payment
            got = True
        if p.unclear:
            self.unclear = list(p.unclear)
            got = True
        elif got and p.items:
            self.unclear = []
        for c in p.corrections:
            self._apply_correction(c)
            got = True
        self.notes += p.notes

        if not got and q:  # a bare answer to the pending question
            self._answer(q, raw, text)
        elif not got:
            self.notes.append("I did not understand that. Please say the sale again, e.g. 'Sale for <customer> in "
                              "<company>, 2 <item> at 100 each'.")
        return self._review(raw, text)

    # ------------------------------------------------------------ helpers
    def _target(self, q):
        f = q["field"]
        if f in ("company", "customer"):
            return self.draft[f]
        if isinstance(f, tuple) and f[0] == "item" and f[1] < len(self.draft["items"]):
            return self.draft["items"][f[1]]
        return None

    def _accept(self, q, option):
        t = self._target(q)
        if t is not None:
            t.update(value=option, status="CONFIRMED", options=[])

    def _reject(self, q):
        t = self._target(q)
        if t is not None:
            t.update(spoken=None, value=None, status="REJECTED", options=[])

    def _answer(self, q, raw, text):
        f = q["field"]
        if f in ("company", "customer") or (isinstance(f, tuple) and f[2] == "name"):
            ans = LEAD_IN.sub("", text).strip(" .,")
            if not ans:
                return
            t = self._target(q)
            t.update(spoken=ans, value=None, status="MISSING", options=[])
        elif isinstance(f, tuple) and f[2] in ("qty", "rate"):
            n = _num(raw)
            if n is None:
                self.notes.append("I did not hear a number.")
            else:
                self._target(q)[f[2]] = n
        elif f == "items":
            self.notes.append("Please say the items with quantity and rate, e.g. '2 sample items at 100 each'.")

    def _apply_correction(self, c):
        items = self.draft["items"]
        if not items:
            self.notes.append("There is nothing to correct yet.")
            return
        fields = [c["field"]] if c["field"] else ["qty", "rate"]
        cand = []
        for i, it in enumerate(items):
            if c["item"] and validate.key_norm(c["item"]) not in (validate.key_norm(it["value"] or ""),
                                                                   validate.key_norm(it["spoken"] or "")):
                continue
            for f in fields:
                if c["old"] is None or (_dec(it[f]) is not None and _dec(it[f]) == _dec(c["old"])):
                    cand.append((i, f))
        if len(cand) == 1:
            i, f = cand[0]
            items[i][f] = c["new"]
        elif not cand:
            self.notes.append(f"Could not find {c['old'] or 'the value'} to change to {c['new']}.")
        else:   # more than one row could be meant: ask ONE question, never guess
            self.pending = {"kind": "corr", "cands": cand, "new": c["new"]}

    def _cand_label(self, i, f=None):
        it = self.draft["items"][i]
        nm = it["value"] or it["spoken"]
        return f"{nm} (qty {it['qty']}, rate {it['rate']})" if f is None else f"{nm} ({'qty' if f == 'qty' else 'rate'} {it[f]})"

    def _resolve_pending(self, text) -> bool:
        p = self.pending
        cands = p["cands"]
        labels = [self._cand_label(*c) if p["kind"] == "corr" else self._cand_label(c) for c in cands]
        pick = None
        m = OPTION.search(text)
        if m and ORD[m.group("n")] < len(cands) and len(text.split()) <= 4:
            pick = ORD[m.group("n")]
        else:
            ans = validate.key_norm(LEAD_IN.sub("", re.sub(r"^(?:the|change the|for the)\s+", "", text)))
            hits = [k for k, c in enumerate(cands) if ans and ans in validate.key_norm(
                self.draft["items"][c[0] if p["kind"] == "corr" else c]["value"] or "")]
            pick = hits[0] if len(hits) == 1 else None
        if CANCEL.match(text) or re.match(r"^(?:no|never ?mind|leave it)\b", text):
            self.pending = None
            self.notes.append("OK, nothing changed.")
            return True
        if pick is None:
            self.notes.append("Please say the number of the item: " + ", ".join(f"{k + 1}) {l}" for k, l in enumerate(labels)))
            return True
        self.pending = None
        if p["kind"] == "corr":
            i, f = cands[pick]
            self.draft["items"][i][f] = p["new"]
        else:
            self.draft["items"].pop(cands[pick])
        return True

    def _replace_name(self, old, new):
        """'Not ramraju, Kumar Textiles' - replace whichever single field currently holds `old`."""
        ko = validate.key_norm(old)
        hits = []
        for fld in ("customer", "company"):
            f = self.draft[fld]
            if ko and ko in (validate.key_norm(f["spoken"] or ""), validate.key_norm(f["value"] or "")):
                hits.append(("f", fld))
        for i, it in enumerate(self.draft["items"]):
            if ko and ko in (validate.key_norm(it["spoken"] or ""), validate.key_norm(it["value"] or "")):
                hits.append(("i", i))
        if len(hits) != 1:
            self.notes.append(f"I could not tell which '{old}' to change. Say e.g. 'the customer is {new}'.")
            return
        kind, k = hits[0]
        if kind == "f":
            self.draft[k] = self._name_field(new)
        else:
            self.draft["items"][k].update(spoken=new, value=None, status="MISSING", options=[])

    # ------------------------------------------------------------ review / questions
    def _review(self, raw, text):
        d = self.draft
        self._resolve(d["company"], self.cat.firms)
        self._resolve(d["customer"], self.cat.parties)
        for it in d["items"]:
            self._resolve(it, self.cat.item_names)
        self.question = self._first_issue()
        return self._out(raw, text)

    def _name_q(self, field, fld, label):
        st = fld["status"]
        if st in ("MISSING", "REJECTED"):
            return {"field": field, "kind": "ASK", "options": self._choices(field),
                    "text": f"Which {label}? Please say the {label} name."}
        if st == "NOT_FOUND":
            offer = ""
            if field == "customer":
                offer = " or say 'create new party'"
            elif isinstance(field, tuple):
                offer = " or say 'create new item'"
            return {"field": field, "kind": "ASK", "options": [],
                    "text": f"I could not find {label} '{fld['spoken']}'. Please say it again{offer}."}
        if st == "CONFIRM":
            return {"field": field, "kind": "CONFIRM", "options": fld["options"],
                    "text": f"I heard '{fld['spoken']}'. Did you mean {fld['options'][0]}? Say yes or no."}
        if st == "AMBIGUOUS":
            opts = fld["options"]
            return {"field": field, "kind": "CHOOSE", "options": opts,
                    "text": f"'{fld['spoken']}' matches more than one {label}: " +
                            ", ".join(f"{i + 1}) {o}" for i, o in enumerate(opts)) + ". Say the number."}
        return None

    def _choices(self, field):
        if field == "company":
            return list(self.cat.firms)[:4]
        return []

    def _first_issue(self):
        d = self.draft
        if getattr(self, "unclear", None):
            return {"field": "unclear", "kind": "REPEAT", "options": [],
                    "text": " ".join(self.unclear) + ". Please repeat that item with its quantity and rate "
                            "(e.g. 'two dhotis at 350'), or say 'ignore that'."}
        p = getattr(self, "pending", None)
        if p is not None:
            if p["kind"] == "corr":
                labels = [self._cand_label(*c) for c in p["cands"]]
                what = "quantity" if p["cands"][0][1] == "qty" and len({f for _, f in p["cands"]}) == 1 else "value"
                return {"field": "pending", "kind": "CHOOSE_FIX", "options": [],
                        "text": f"Which item should get {what} {p['new']}? " +
                                ", ".join(f"{k + 1}) {l}" for k, l in enumerate(labels)) + ". Say the number."}
            labels = [self._cand_label(c) for c in p["cands"]]
            return {"field": "pending", "kind": "CHOOSE_FIX", "options": [],
                    "text": "Which one should I remove? " + ", ".join(f"{k + 1}) {l}" for k, l in enumerate(labels))
                            + ". Say the number."}
        for field, label in (("company", "company"), ("customer", "customer")):
            q = self._name_q(field, d[field], label)
            if q:
                return q
        if not d["items"]:
            return {"field": "items", "kind": "ASK", "options": [],
                    "text": "What items? Say quantity, item and rate, e.g. '2 sample items at 100 each'."}
        for i, it in enumerate(d["items"]):
            q = self._name_q(("item", i, "name"), it, f"item #{i + 1}")
            if q:
                return q
            nm = it["value"]
            if _dec(it["qty"]) is None or _dec(it["qty"]) <= 0:
                return {"field": ("item", i, "qty"), "kind": "ASK", "options": [],
                        "text": f"How many {nm}? Please say the quantity."}
            if _dec(it["rate"]) is None or _dec(it["rate"]) <= 0:
                return {"field": ("item", i, "rate"), "kind": "ASK", "options": [],
                        "text": f"What is the rate for {nm}? Please say the rate."}
        pay = d["payment"]
        if pay and pay["received"] not in (0, "full"):
            sub = self.subtotal()
            if _dec(pay["received"]) is None:
                return {"field": "payment", "kind": "ASK", "options": [], "text": "How much payment was received?"}
            if sub is not None and not self.any_tax() and _dec(pay["received"]) > sub:
                return {"field": "payment", "kind": "ASK", "options": [],
                        "text": f"Received {pay['received']} is more than the bill total {sub}. Please repeat the payment."}
        return None

    def any_tax(self):
        taxed = {i["name"] for i in self.cat.items if i.get("tax_id")}
        return any(it["value"] in taxed for it in self.draft["items"])

    def subtotal(self):
        try:
            return sum((_dec(it["qty"]) * _dec(it["rate"]) for it in self.draft["items"]), Decimal(0))
        except Exception:
            return None

    def ready(self) -> bool:
        return self._first_issue() is None and bool(self.draft["items"])

    def invoice_json(self) -> dict:
        """The engine's invoice format. Only resolved, existing names and spoken numbers."""
        if not self.ready():
            raise ValueError("draft is not complete")
        d = self.draft
        inv = {"company": d["company"]["value"], "customer": d["customer"]["value"],
               "items": [{"name": it["value"], "quantity": float(_dec(it["qty"])) if "." in str(it["qty"]) else int(_dec(it["qty"])),
                          "rate": float(_dec(it["rate"])) if "." in str(it["rate"]) else int(_dec(it["rate"]))}
                         for it in d["items"]]}
        if d["payment"] is not None:
            rec = d["payment"]["received"]
            inv["payment"] = {"received": rec if rec in (0, "full") else float(_dec(rec)),
                              "type": d["payment"]["type"]}
        return inv

    # ------------------------------------------------------------ flows (party / item / e-way bill)
    def _flow_out(self, raw, text, r):
        if r.get("action") == "END_FLOW":
            self.flow = None
            self.notes.append(r.get("question", ""))
            return self._review(raw, text)
        fq = {"field": "flow", "kind": "FLOW", "options": [], "text": r["question"]} if r.get("question") else None
        out = self._out(raw, text, action=r.get("action"))
        out["question"] = fq
        out["ready"] = False
        return out

    def master_prepared(self, res: dict) -> dict:
        """Engine filled the form (not saved). Show Vyapar's own read-back and ask for explicit approval."""
        f = self.flow
        if res.get("state") != "READY_FOR_APPROVAL":
            e = res.get("error") or {}
            f.stage = "COLLECT"
            return self._flow_out("", "", {"question": f"Could not fill the form: {e.get('code')} - {e.get('detail')}. "
                                                       "Nothing was created."})
        f.stage, f.preview, f.preview_fp = "PREVIEW", res["preview"], res["preview_fp"]
        pv = res["preview"]
        if f.kind == "party":
            check = pv.get("gstin_check")
            txt = (f"Vyapar's form now shows: {pv['name']}, GSTIN {pv.get('gstin') or 'none'}, {pv.get('gst_type')}, "
                   f"state {pv.get('state') or '-'}, phone {pv.get('phone') or '-'}.")
            if f.spec["gstin"]:
                txt += f" Offline format check: passed - this is NOT proof the GSTIN is genuine or active."
                if not check:
                    txt += " Vyapar online verification: no result shown - treat the GSTIN as UNVERIFIED."
                elif re.search(r"\b(?:not|unable|failed|invalid)\b", check.lower()):
                    txt += f" Vyapar online verification: '{check}'. WARNING: UNVERIFIED GSTIN."
                else:
                    txt += f" Vyapar online verification: '{check}'."
            else:
                txt += f" No GSTIN: GST type in Vyapar's form reads '{pv.get('gst_type')}'."
        else:
            txt = (f"Vyapar's form now shows: {pv['name']}, HSN {pv.get('hsn') or 'none'}, unit {pv.get('unit')}, "
                   f"price {pv.get('price')} {pv.get('price_tax_mode')}, tax {pv.get('tax')}. "
                   f"HSN and unit were read back from Vyapar's form and match"
                   + (" the defaults." if all(v == "default" for v in f.source.values()) else " what was requested."))
        return self._flow_out("", "", {"question": txt + " Check it in Vyapar. Say 'approve' to create it, or 'cancel'."})

    def master_finished(self, res: dict, catalog=None) -> dict:
        f, self.flow = self.flow, None
        if catalog is not None:
            self.cat = catalog
        if res.get("state") == "CREATED":
            name = f.spec["name"]
            self.notes.append(f"Created {f.kind} '{name}' (proven in the company file).")
            origin = getattr(f, "origin", None)
            if origin == "customer":
                self.draft["customer"] = self._name_field(name)
            elif isinstance(origin, tuple) and origin[1] < len(self.draft["items"]):
                self.draft["items"][origin[1]].update(spoken=name, value=None, status="MISSING", options=[])
        elif res.get("state") == "DISCARDED":
            self.notes.append(f"The {f.kind} form was closed. Nothing was created.")
        else:
            e = res.get("error") or {}
            self.notes.append(f"Not created: {e.get('code')} - {e.get('detail')}.")
        return self._review("", "")

    def _out(self, raw, text, action=None, extra=None):
        out = self._out_base(raw, text, action)
        if extra:
            out.update(extra)
        f = self.flow
        out["flow"] = None if f is None else {"kind": f.kind, "stage": f.stage, "summary": f.summary(),
                                               "spec": getattr(f, "engine_spec", lambda: getattr(f, "spec", None))()
                                               if f.kind != "ewb" else None,
                                               "preview_fp": getattr(f, "preview_fp", None)}
        return out

    def _out_base(self, raw, text, action=None):
        return {"heard": raw, "normalized": text, "draft": self.draft, "question": self.question,
                "ready": self.ready(), "action": action, "notes": list(self.notes),
                "subtotal": str(self.subtotal()) if self.draft["items"] and self.subtotal() is not None else None,
                "tax_note": "Items with tax: Vyapar applies the item's tax; the engine verifies it." if self.any_tax() else ""}
