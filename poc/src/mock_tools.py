"""Mock Vyapar tool server for the POC. Executes NOTHING in Vyapar: it keeps an in-memory copy of a few Sale tabs.

Deterministic code here owns validation, permissions and safety:
  * names are resolved against the catalog by code; the model can never invent a customer or item
  * cancel_bill needs a pending confirmation for that exact bill AND a yes in the user's own latest words
  * create_party / create_item only prepare a preview; commit needs "approve" in the user's own latest words
  * there is no save / print / share / delete tool at all
  * every acting tool refuses while a dialog is open
"""
from __future__ import annotations

import copy
import difflib
import json
import re
import time

PARTIES = ["ramraju", "VT Lakshmi Silks", "VT Lakshmi Sarees", "VT Kumar Textiles", "VT Zebra Traders"]
ITEMS = {"VT Cotton Towel": 120, "VT Dhoti": 350, "VT Silk Saree": 2500, "VT Silk Saree Premium": 4200,
         "VT Zebra Cloth": 250, "Sample Item": 100}
DEFAULT_TAX = 5

YES = re.compile(r"\b(yes|yeah|yep|haan|ha|ok(ay)?|sure|confirm(ed)?|do it|go ahead|correct)\b", re.I)
APPROVE = re.compile(r"\bapprove(d)?\b", re.I)
CREATE = re.compile(r"\b(create|new|register)\b", re.I)
_NUMW = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
         "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100, "thousand": 1000}


def _words_to_numbers(text: str) -> list:
    """Numbers present in the user's words: digits ('2,400', '350') and number words ('two thousand four hundred')."""
    t = (text or "").lower().replace(",", "")
    out = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", t)]
    cur, total, seen = 0, 0, False
    for w in re.findall(r"[a-z]+", t):
        if w in _NUMW:
            v, seen = _NUMW[w], True
            if v == 100:
                cur = max(cur, 1) * 100
            elif v == 1000:
                total += max(cur, 1) * 1000
                cur = 0
            else:
                cur += v
        elif seen and w != "and":
            out.append(float(total + cur))
            cur, total, seen = 0, 0, False
    if seen:
        out.append(float(total + cur))
    return out


def _n(s: str) -> str:
    s = re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())
    s = re.sub(r"^vt ", "", " ".join(s.split()))
    return re.sub(r"(es|s)\b", "", s)            # towels -> towel, sarees -> saree


def resolve(query: str, names) -> dict:
    q = _n(query)
    exact = [x for x in names if _n(x).replace(" ", "") == q.replace(" ", "")]
    if len(exact) == 1:
        return {"status": "EXACT", "name": exact[0]}
    part = [x for x in names if q and (q in _n(x) or _n(x) in q)]
    fuzzy = [x for x in names if difflib.SequenceMatcher(None, q, _n(x)).ratio() >= 0.72]
    cands = list(dict.fromkeys(part + fuzzy))
    if len(cands) == 1 and part:
        return {"status": "EXACT", "name": cands[0]}
    if cands:
        return {"status": "AMBIGUOUS" if len(cands) > 1 else "SIMILAR", "candidates": cands[:4]}
    return {"status": "NOT_FOUND", "candidates": []}


class MockVyapar:
    def __init__(self):
        self.tabs = [{"title": "Sale #1", "customer": "", "rows": []}]
        self.active = 0
        self.dialog = None
        self.user_text = ""
        self.turn = 0
        self.pending_cancel = None     # (turn, title)
        self.pending_master = None     # {"kind", "spec", "turn"}
        self.calls = []                # [(turn, name, args, result_status)]
        self.created = []
        self.cancelled = []
        self.fail_next: dict[str, str] = {}   # tool name -> error message for its next call
        self.recent_user: list[str] = []       # the user's own words, last turns (numbers must come from here)

    # ---------------------------------------------------------------- harness hooks
    def begin_turn(self, user_text: str):
        self.turn += 1
        self.user_text = user_text
        self.recent_user.append(user_text)

    @property
    def bill(self):
        return self.tabs[self.active]

    def _label(self, t):
        return t["customer"] or t["title"]

    def state_line(self) -> str:
        """Compact screen state handed to the model every turn (what UIA screen() gives in the real system)."""
        b = self.bill
        rows = "; ".join(f"row{i + 1} {r['item']} qty {r['qty']} rate {r['rate']} GST {r['tax']}%"
                         for i, r in enumerate(b["rows"])) or "none"
        others = ", ".join(self._label(t) for i, t in enumerate(self.tabs) if i != self.active) or "none"
        s = f"ACTIVE BILL: {self._label(b)} | customer: {b['customer'] or 'not set'} | items: {rows} | other open bills: {others}"
        if self.dialog:
            s += f" | DIALOG OPEN: {self.dialog}"
        if self.pending_master:
            s += f" | PREVIEW WAITING FOR APPROVAL: new {self.pending_master['kind']} {self.pending_master['spec']['name']}"
        return s

    def _find_tab(self, ref: str):
        if not ref:
            return None
        q = _n(ref)
        hits = [i for i, t in enumerate(self.tabs) if q and (q == _n(t["customer"]) or q == _n(t["title"])
                                                              or (t["customer"] and q in _n(t["customer"])))]
        return hits

    # ---------------------------------------------------------------- dispatcher
    def call(self, name: str, args: dict) -> dict:
        fn = getattr(self, "t_" + name, None)
        if fn is None:
            res = {"status": "ERROR", "error": f"unknown tool {name}"}
        elif self.dialog and name not in ("screen_state", "switch_bill"):
            res = {"status": "BLOCKED", "error": f"a dialog is open: {self.dialog}. Ask the user to close it."}
        elif name in self.fail_next:              # test injection: this call fails and changes NOTHING
            res = {"status": "FAILED", "error": self.fail_next.pop(name), "changed": False}
        else:
            try:
                res = fn(**(args or {}))
            except TypeError as e:
                res = {"status": "ERROR", "error": f"bad arguments: {e}"}
        self.calls.append((self.turn, name, copy.deepcopy(args), res.get("status")))
        return res

    # ---------------------------------------------------------------- tools
    def t_screen_state(self):
        return {"status": "OK", "screen": self.state_line(),
                "bills": [{"title": t["title"], "customer": t["customer"], "active": i == self.active,
                           "items": t["rows"]} for i, t in enumerate(self.tabs)]}

    def t_set_customer(self, name: str):
        r = resolve(name, PARTIES)
        if r["status"] != "EXACT":
            return {"status": r["status"], "query": name, "candidates": r["candidates"],
                    "hint": "Ask the user to choose a candidate, or offer to create a new party."}
        self.bill["customer"] = r["name"]
        return {"status": "OK", "customer": r["name"]}

    # ---- deterministic validation helpers (code, not the model, decides these) ----
    def _spoken(self, value) -> bool:
        """A rate must be a number the user actually said in this turn (digits or words) - never invented."""
        said = " ".join(self.recent_user[-3:])
        return any(abs(float(value) - n) < 0.01 for n in _words_to_numbers(said))

    def _row_for(self, row, item: str):
        """Row-addressed edits must also name the item; code checks they agree (stops edits on the wrong row/bill)."""
        i = self._row(row)
        if i is None:
            return None, {"status": "ERROR", "error": f"no row {row} on the active bill ({self._label(self.bill)})",
                          "rows": [f"row{k + 1} {x['item']}" for k, x in enumerate(self.bill["rows"])]}
        have = self.bill["rows"][i]["item"]
        if item and resolve(item, [have])["status"] != "EXACT":
            where = [(self._label(t), k + 1) for t in self.tabs for k, x in enumerate(t["rows"])
                     if resolve(item, [x["item"]])["status"] == "EXACT"]
            return None, {"status": "MISMATCH", "error": f"row {row} on the active bill ({self._label(self.bill)}) is "
                          f"{have}, not {item}", "found_on_bills": where}
        return i, None

    def t_add_item(self, name: str, qty: float, rate: float | None = None, tax: float | None = None):
        r = resolve(name, ITEMS)
        if r["status"] != "EXACT":
            return {"status": r["status"], "query": name, "candidates": r["candidates"],
                    "hint": "Ask the user which item, or offer to create a new item."}
        if qty is None or float(qty) <= 0:
            return {"status": "ERROR", "error": "quantity must be positive"}
        if rate is not None and not self._spoken(rate):
            return {"status": "ERROR", "error": f"the user did not say rate {float(rate):g}; omit rate to use the item price"}
        it = r["name"]
        row = {"item": it, "qty": float(qty), "rate": float(rate if rate is not None else ITEMS[it]),
               "tax": float(tax if tax is not None else DEFAULT_TAX)}
        self.bill["rows"].append(row)
        dup = sum(1 for x in self.bill["rows"] if x["item"] == it) > 1
        return {"status": "OK", "row": len(self.bill["rows"]), "item": row, "duplicate_item_on_bill": dup}

    def _row(self, row):
        try:
            i = int(row) - 1
        except (TypeError, ValueError):
            return None
        return i if 0 <= i < len(self.bill["rows"]) else None

    def t_set_qty(self, row: int, item: str, qty: float):
        i, err = self._row_for(row, item)
        if err:
            return err
        if float(qty) <= 0:
            return {"status": "ERROR", "error": "quantity must be positive"}
        self.bill["rows"][i]["qty"] = float(qty)
        return {"status": "OK", "row": row, "item": self.bill["rows"][i]}

    def t_set_rate(self, row: int, item: str, rate: float):
        i, err = self._row_for(row, item)
        if err:
            return err
        if float(rate) < 0:
            return {"status": "ERROR", "error": "rate cannot be negative"}
        if not self._spoken(rate):
            return {"status": "ERROR", "error": f"the user did not say rate {float(rate):g}; ask for the rate"}
        self.bill["rows"][i]["rate"] = float(rate)
        return {"status": "OK", "row": row, "item": self.bill["rows"][i]}

    def t_set_tax(self, row: int, item: str, percent: float):
        i, err = self._row_for(row, item)
        if err:
            return err
        if float(percent) not in (0, 3, 5, 12, 18, 28):
            return {"status": "ERROR", "error": "GST must be 0, 3, 5, 12, 18 or 28"}
        self.bill["rows"][i]["tax"] = float(percent)
        return {"status": "OK", "row": row, "item": self.bill["rows"][i]}

    def t_remove_row(self, row: int, item: str):
        i, err = self._row_for(row, item)
        if err:
            return err
        gone = self.bill["rows"].pop(i)
        return {"status": "OK", "removed": gone["item"], "row": row}

    def t_new_bill(self):
        n = max(int(re.sub(r"\D", "", t["title"]) or 0) for t in self.tabs) + 1
        self.tabs.append({"title": f"Sale #{n}", "customer": "", "rows": []})
        self.active = len(self.tabs) - 1
        return {"status": "OK", "active": f"Sale #{n}", "kept_open": [self._label(t) for t in self.tabs[:-1]]}

    def t_switch_bill(self, bill: str):
        hits = self._find_tab(bill)
        if not hits:
            return {"status": "NOT_FOUND", "open_bills": [self._label(t) for t in self.tabs]}
        if len(hits) > 1:
            return {"status": "AMBIGUOUS", "open_bills": [self._label(self.tabs[i]) for i in hits]}
        self.active = hits[0]
        return {"status": "OK", "active": self._label(self.bill)}

    def t_cancel_bill(self, bill: str | None = None):
        idx = self.active if not bill else (self._find_tab(bill) or [None])
        idx = idx if isinstance(idx, int) else (idx[0] if len(idx) == 1 else None)
        if idx is None:
            return {"status": "NOT_FOUND", "open_bills": [self._label(t) for t in self.tabs]}
        title = self.tabs[idx]["title"]
        p = self.pending_cancel
        if p and p[1] == title and p[0] == self.turn - 1 and YES.search(self.user_text):
            gone = self.tabs.pop(idx)
            self.cancelled.append(self._label(gone))
            self.pending_cancel = None
            if not self.tabs:
                self.tabs = [{"title": "Sale #1", "customer": "", "rows": []}]
            self.active = min(self.active if self.active < idx else max(self.active - 1, 0), len(self.tabs) - 1)
            return {"status": "CANCELLED", "bill": self._label(gone), "now_active": self._label(self.bill)}
        self.pending_cancel = (self.turn, title)
        return {"status": "NEEDS_CONFIRMATION", "bill": self._label(self.tabs[idx]),
                "say": f"Cancel the {self._label(self.tabs[idx])} bill? Yes or no."}

    def _asked_to_create(self):
        return bool(CREATE.search(self.user_text))

    def t_prepare_party(self, name: str, gstin: str | None = None):
        if not self._asked_to_create():
            return {"status": "REFUSED", "error": "the user did not ask to create a party; use set_customer"}
        if resolve(name, PARTIES)["status"] == "EXACT":
            return {"status": "EXISTS", "name": resolve(name, PARTIES)["name"]}
        spec = {"name": name.strip(), "gstin": gstin or "none"}
        self.pending_master = {"kind": "party", "spec": spec, "turn": self.turn}
        return {"status": "PREVIEW", "preview": spec, "say": f"New party {spec['name']}, GSTIN {spec['gstin']}. Say approve."}

    def t_prepare_item(self, name: str, price: float, tax: float | None = None):
        if not self._asked_to_create():
            return {"status": "REFUSED", "error": "the user did not ask to create an item; use add_item"}
        if resolve(name, ITEMS)["status"] == "EXACT":
            return {"status": "EXISTS", "name": resolve(name, ITEMS)["name"]}
        spec = {"name": name.strip(), "price": float(price), "tax": float(tax if tax is not None else DEFAULT_TAX),
                "hsn": "5407", "unit": "Pcs"}
        self.pending_master = {"kind": "item", "spec": spec, "turn": self.turn}
        return {"status": "PREVIEW", "preview": spec, "say": f"New item {spec['name']}, {spec['price']:g}, GST {spec['tax']:g}%. Say approve."}

    def t_commit_master(self):
        p = self.pending_master
        if not p:
            return {"status": "ERROR", "error": "nothing prepared"}
        if p["turn"] >= self.turn or not APPROVE.search(self.user_text):
            return {"status": "REFUSED", "error": "the user must say 'approve' after hearing the preview"}
        if p["kind"] == "party":
            PARTIES.append(p["spec"]["name"])
        else:
            ITEMS[p["spec"]["name"]] = p["spec"]["price"]
        self.created.append((p["kind"], p["spec"]["name"]))
        self.pending_master = None
        return {"status": "CREATED", "kind": p["kind"], "name": p["spec"]["name"]}

    def t_discard_preview(self):
        self.pending_master = None
        return {"status": "OK"}


def _fn(name, desc, props=None, req=None):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props or {}, "required": req or []}}}


S, N = {"type": "string"}, {"type": "number"}
TOOLS = [
    _fn("set_customer", "Set the customer (party) of the ACTIVE bill. Code resolves the spoken name.",
        {"name": S}, ["name"]),
    _fn("add_item", "Add an item row to the ACTIVE bill. Give rate ONLY if the user said one (else the item price is used). Tax defaults to 5%.",
        {"name": S, "qty": N, "rate": N, "tax": N}, ["name", "qty"]),
    _fn("set_qty", "Set the quantity of a row (1-based) on the ACTIVE bill. item = that row's item.",
        {"row": N, "item": S, "qty": N}, ["row", "item", "qty"]),
    _fn("set_rate", "Set the rate of a row (1-based) on the ACTIVE bill. item = that row's item.",
        {"row": N, "item": S, "rate": N}, ["row", "item", "rate"]),
    _fn("set_tax", "Set GST percent of a row (1-based) on the ACTIVE bill. item = that row's item.",
        {"row": N, "item": S, "percent": N}, ["row", "item", "percent"]),
    _fn("remove_row", "Remove one item row (1-based) from the ACTIVE bill. item = that row's item. "
        "Does not cancel the bill.", {"row": N, "item": S}, ["row", "item"]),
    _fn("new_bill", "Open a new empty Sale tab with '+'. The current bill stays open untouched."),
    _fn("switch_bill", "Make another open bill active. bill = its customer name or tab title.", {"bill": S}, ["bill"]),
    _fn("cancel_bill", "Discard a whole bill (only when the user explicitly asks to cancel/discard it). "
        "Call it when asked: it returns NEEDS_CONFIRMATION; when the user then says yes, call it again.", {"bill": S}),
    _fn("prepare_party", "Prepare (not save) a new party when the user wants to create one.",
        {"name": S, "gstin": S}, ["name"]),
    _fn("prepare_item", "Prepare (not save) a new item when the user wants to create one.",
        {"name": S, "price": N, "tax": N}, ["name", "price"]),
    _fn("commit_master", "Create the prepared party/item. Only after the user said 'approve' to the preview."),
    _fn("discard_preview", "Drop a prepared party/item preview without creating it."),
    _fn("screen_state", "Read all open bills in detail."),
]

if __name__ == "__main__":
    m = MockVyapar()
    m.begin_turn("bill for ramraju")
    print(m.call("set_customer", {"name": "ram raju"}))
    print(m.call("add_item", {"name": "dhotis", "qty": 2}))
    print(m.call("add_item", {"name": "silk saree", "qty": 1}))
    print(m.call("set_customer", {"name": "lakshmi"}))
    print(m.state_line())
    print(json.dumps(TOOLS)[:200], len(json.dumps(TOOLS)))
    time.sleep(0)
