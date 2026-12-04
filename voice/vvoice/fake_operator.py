"""In-memory Vyapar with the same interface as automation LiveBill (for fast agent tests).
Behaves like the live app: Sale tabs ('+' keeps the current bill, titles 'Sale #N' until a customer is chosen, then
the customer's name), two blank rows to start, add-row appends, blanking a row empties it, tax per row, total with
round-off, received/balance, discard of the ACTIVE tab only (another tab becomes active), Add Party / Add Item
opened over the bill (prepare = filled, NOT saved; commit adds the record), dialogs and injected failures."""
from __future__ import annotations

from decimal import Decimal


class FakeOperator:
    def __init__(self, catalog, firm="rajulu", tax=None):
        from vyapar_operator.safety_guard import AutomationStop
        self.AS = AutomationStop
        self.cat = catalog
        self.firm_shown = firm
        self.tax = tax or {i["name"]: (5.0 if i.get("tax_id") == 16 else 0.0) for i in catalog.items}
        self.company_file = None
        self.ctl = None
        self.other = []            # bills kept in other Sale tabs: {'title','customer','rows','received'}
        self.title = None
        self.sale_open = False
        self.reset_screen()
        self.calls = []
        self.fail_next = None          # (method, code) -> raise once, before acting
        self.fail_after = None         # (method, code) -> act, then raise once (a half-verified action)
        self.dialog = False
        self.saved = 0
        self.master = None             # open Add Party/Item form: (kind, spec)
        self.created = []              # records created (approval-gated)
        self.simulated = True          # never writes the real audit trail (agent._make_executor)
        self.discarded = []            # tabs discarded on explicit confirmed instruction

    def reset_screen(self):
        self.customer = ""
        self.rows = [self._blank(), self._blank()]
        self.received = Decimal(0)

    @staticmethod
    def _blank():
        return {"item": "", "qty": "", "rate": "", "amount": ""}

    def _next_title(self):
        used = {t["title"] for t in self.other} | ({self.title} if self.title else set())
        n = 1
        while f"Sale #{n}" in used:
            n += 1
        return f"Sale #{n}"

    # interface
    def connect(self):
        return self

    def run(self, fn, *a):
        name = fn.__name__
        self.calls.append((name, a))
        if self.dialog:
            raise self.AS("UNEXPECTED_DIALOG", "Window:test dialog")
        if self.master is not None:
            raise self.AS("UNEXPECTED_DIALOG", "Add form open")
        if self.fail_next and self.fail_next[0] == name:
            code = self.fail_next[1]
            self.fail_next = None
            raise self.AS(code, "injected")
        if self.fail_after and self.fail_after[0] == name:
            code = self.fail_after[1]
            self.fail_after = None
            r = fn(*a)
            if name == "add_item":          # like live: the row is filled but its tax never got chosen
                row = r["row"]
                self.rows[row]["tax"] = "NONE"
                self.rows[row]["amount"] = self._amount(self.rows[row])
            raise self.AS(code, "injected after acting")
        return fn(*a)

    def _amount(self, r):
        if not r["item"]:
            return ""
        base = Decimal(str(r["qty"])) * Decimal(str(r["rate"]))
        lab = r.get("tax") or "NONE"
        pct = Decimal(lab.split("@")[1].rstrip("%")) if "@" in lab else Decimal(str(self.tax.get(r["item"], 0)))
        amt = base * (1 + pct / 100)
        return str(amt.quantize(Decimal("0.01")).normalize())

    def total(self):
        s = sum((Decimal(r["amount"]) for r in self.rows if r["amount"]), Decimal(0))
        from decimal import ROUND_HALF_UP
        return str(s.quantize(Decimal(1), rounding=ROUND_HALF_UP))

    def screen(self):
        filled = [dict(r, row=i, tax=r.get("tax", "")) for i, r in enumerate(self.rows) if r["item"] or r["qty"]]
        return {"foreground": True, "native_windows": [], "dialogs": ["Window:test"] if self.dialog else [],
                "sale_open": self.sale_open, "master_form": self.master is not None, "focus": "",
                "customer": self.customer if self.sale_open else "",
                "rows": [dict(r, row=i) for i, r in enumerate(self.rows)], "filled": filled if self.sale_open else [],
                "total": self.total() if self.sale_open else "", "received": str(self.received) if self.received else "",
                "blank": self.sale_open and not self.customer and not filled,
                "db": self.db()}

    def db(self):
        return {"transactions": [2 + self.saved, 2 + self.saved], "parties": [len(self.cat.parties)] * 2,
                "items": [len(self.cat.items)] * 2}

    def watch(self):
        return {"sale": self.sale_open, "dialogs": ["Window:test"] if self.dialog else [],
                "master_form": self.master is not None, "db": self.db()}

    def tab_titles(self):
        return [t["title"] for t in self.other] + ([self.title] if self.sale_open else [])

    def ensure_sale(self, want_firm=None):
        opened = not self.sale_open
        if opened:
            self.reset_screen()
            self.title = self._next_title()
        self.sale_open = True
        if want_firm and want_firm.lower() != self.firm_shown:
            raise self.AS("FIRM_MISMATCH", f"Vyapar shows firm '{self.firm_shown}'")
        return {"opened": opened, "firm": self.firm_shown}

    def set_customer(self, name):
        if name not in self.cat.parties:
            raise self.AS("CUSTOMER_NOT_FOUND", name)
        self.customer = name
        self.title = name                 # Vyapar renames the tab to the party
        return {"customer": name, "changed": True}

    def free_row(self, after):
        for i in range(after + 1, len(self.rows)):
            if not self.rows[i]["item"] and not self.rows[i]["qty"]:
                return i
        self.rows.append(self._blank())
        return len(self.rows) - 1

    def fill_row(self, row, name, qty, rate, tax=None):
        if self.rows[row]["item"] or self.rows[row]["qty"]:
            raise self.AS("ROW_NOT_EMPTY", str(row))
        if name not in self.cat.item_names:
            raise self.AS("ITEM_NOT_FOUND", name)
        self.rows[row] = {"item": name, "qty": str(qty), "rate": str(rate), "amount": "",
                          "tax": tax or ("GST@5%" if self.tax.get(name) else "NONE")}
        self.rows[row]["amount"] = self._amount(self.rows[row])
        return {"row": row, "amount": self.rows[row]["amount"], "rate": str(rate), "qty": str(qty)}

    def add_item(self, after, name, qty, rate, tax=None):
        return self.fill_row(self.free_row(after), name, qty, rate, tax)

    def set_tax(self, row, name, qty, rate, label):
        self._check(row, name)
        self.rows[row]["tax"] = label
        self.rows[row]["amount"] = self._amount(self.rows[row])
        return {"row": row, "amount": self.rows[row]["amount"], "tax": label}

    def _snap(self):
        return {"title": self.title, "customer": self.customer, "rows": [dict(r) for r in self.rows],
                "received": self.received}

    def _load(self, t):
        self.title, self.customer, self.rows, self.received = t["title"], t["customer"], t["rows"], t["received"]

    def new_sale_tab(self):
        if not self.sale_open:
            raise self.AS("NEW_TAB_FAILED", "no Sale tab")
        kept = self.tab_titles()
        self.other.append(self._snap())
        new = self._next_title()
        self.reset_screen()
        self.title = new
        return {"tabs": kept + [new], "new": new, "kept": kept, "firm": self.firm_shown}

    def switch_tab(self, title):
        hit = [t for t in self.other if t["title"] == title]
        if len(hit) != 1:
            raise self.AS("TAB_NOT_FOUND", title)
        i = self.other.index(hit[0])
        self.other[i] = self._snap()
        self._load(hit[0])
        return {"tab": title}

    def _check(self, row, name):
        if self.rows[row]["item"] != name:
            raise self.AS("ROW_CHANGED", f"row {row}")

    def set_qty(self, row, name, qty, rate, tax=None):
        self._check(row, name)
        self.rows[row]["qty"] = str(qty)
        self.rows[row]["amount"] = self._amount(self.rows[row])
        return {"row": row, "amount": self.rows[row]["amount"], "qty": str(qty), "rate": self.rows[row]["rate"]}

    def set_rate(self, row, name, qty, rate, tax=None):
        self._check(row, name)
        self.rows[row]["rate"] = str(rate)
        self.rows[row]["amount"] = self._amount(self.rows[row])
        return {"row": row, "amount": self.rows[row]["amount"], "qty": self.rows[row]["qty"], "rate": str(rate)}

    def clear_row(self, row, name):
        self._check(row, name)
        self.rows[row] = self._blank()
        return {"row": row, "blank": True}

    def set_received(self, amount):
        a = Decimal(str(amount or 0))
        if a > Decimal(self.total()):
            raise self.AS("INVALID_INPUT", "more than total")
        self.received = a
        return {"received": str(a), "changed": True}

    def human_save(self, new_tab=False):
        """TEST: the HUMAN presses Save in Vyapar. A transaction is written; the active tab closes (another open tab
        becomes active), or a blank Sale opens ('Save & New')."""
        self.saved += 1
        self.last_saved = {"invoice_no": str(2 + self.saved), "customer": self.customer, "total": self.total(),
                           "rows": [dict(r) for r in self.rows]}
        if new_tab:
            self.reset_screen()
            self.sale_open = True
        elif self.other:
            self._load(self.other.pop())
        else:
            self.reset_screen()

    def last_saved_sale(self):
        return getattr(self, "last_saved", None)

    def discard(self, customer, total):
        """Explicit, confirmed instruction only: closes the ACTIVE tab; another open tab becomes active."""
        if self.customer != customer or self.total() != str(total or 0):
            return {"state": "FAILED", "error": {"code": "NOT_THE_EXPECTED_BILL"}}
        self.discarded.append(self._snap())
        if self.other:
            self._load(self.other.pop())
        else:
            self.reset_screen()
            self.sale_open = False
            self.title = None
        return {"state": "DISCARDED", "customer": customer, "total": total}

    # ---- master data over the open bill
    def master_prepare(self, kind, spec, row=None):
        from vyapar_operator.master_data import validate_spec
        if self.fail_next and self.fail_next[0] == "master_prepare":
            code, self.fail_next = self.fail_next[1], None
            return {"state": "FAILED", "error": {"code": code, "detail": "injected"}}
        if self.dialog or self.master is not None:
            return {"state": "FAILED", "error": {"code": "PRECONDITION_FAILED", "detail": "dialog/form open"}}
        try:
            sp = validate_spec(kind, spec)
        except self.AS as e:
            return {"state": "FAILED", "error": {"code": e.code, "detail": e.detail}}
        if kind == "party":
            self.customer = ""             # the bill's customer field holds the typed name, then the form opens
        self.master = (kind, sp, row)
        prev = dict(sp, form="Add Party" if kind == "party" else "Add Item")
        from vyapar_operator import approval as appr        # real fingerprints, like MasterRun
        return {"state": "READY_FOR_APPROVAL", "preview": prev, "preview_fp": appr.fingerprint(prev),
                "request_fp": appr.fingerprint(sp)}

    def master_prepare_standalone(self, kind, spec):
        """Like MasterRun.prepare(inline=False): refused while a Sale form or dialog is open."""
        if self.sale_open:
            return {"state": "FAILED", "error": {"code": "PRECONDITION_FAILED", "detail": "a Sale form is open"}}
        return self.master_prepare(kind, spec, None)

    def current_firm(self):
        return self.firm_shown if self.sale_open else None

    def default_firm(self):
        return getattr(self, "default_firm_shown", None)

    def master_commit(self, approval_file):
        if self.master is None:
            return {"state": "FAILED", "error": {"code": "PRECONDITION_FAILED", "detail": "nothing prepared"}}
        if not approval_file:
            return {"state": "FAILED", "error": {"code": "APPROVAL_MISSING", "detail": ""}}
        kind, sp, row = self.master
        # Phase 2.5: the simulator enforces the SAME engine gate as MasterRun.commit - a signed, unused, fresh
        # approval file for exactly this request (no 'fake approval' shortcut any more)
        from vyapar_operator import approval as appr
        try:
            appr.verify(approval_file, kind, sp)
            appr.consume(approval_file)
        except self.AS as e:
            return {"state": "FAILED", "error": {"code": e.code, "detail": e.detail}}
        self.master = None
        if kind == "party":
            self.cat.parties.append(sp["name"])
        else:
            self.cat.items.append({"name": sp["name"], "price": sp["price"], "tax_id": None})
            self.tax[sp["name"]] = float(sp["tax"].split("@")[1].rstrip("%")) if "@" in sp["tax"] else 0.0
        self.created.append((kind, sp["name"]))
        return {"state": "CREATED", "sale_after": {"customer": self.customer, "row": row}}

    def master_discard(self):
        st = "DISCARDED" if self.master else "NOTHING_OPEN"
        self.master = None
        return {"state": st}

    def verify_all(self, customer, rows, received, payment_type=None):
        if self.customer != customer:
            raise self.AS("READBACK_MISMATCH", "customer")
        want = {r["row"]: r for r in rows}
        lines = []
        for i, r in enumerate(self.rows):
            if i in want:
                w = want[i]
                if r["item"] != w["name"] or Decimal(r["qty"]) != Decimal(str(w["qty"])) or Decimal(r["rate"]) != Decimal(str(w["rate"])) \
                        or (w.get("tax") and r.get("tax") != w["tax"]):
                    raise self.AS("READBACK_MISMATCH", f"row {i}")
                lines.append({"row": i, "amount": r["amount"], "rate": r["rate"], "expected_amount": r["amount"]})
            elif r["item"] or r["qty"]:
                raise self.AS("READBACK_MISMATCH", f"row {i} not on bill")
        if Decimal(str(received or 0)) != self.received:
            raise self.AS("READBACK_MISMATCH", "received")
        tot = self.total()
        return {"firm": self.firm_shown, "customer": customer, "lines": lines, "total": tot, "expected_total": tot,
                "received": str(self.received), "balance": str(Decimal(tot) - self.received),
                "bill": {"customer": customer, "total": tot, "received": str(self.received),
                         "rows": [[w["name"], str(w["qty"]), str(w["rate"]), l["amount"]] for w, l in zip(rows, lines)]},
                "db": self.db()}
