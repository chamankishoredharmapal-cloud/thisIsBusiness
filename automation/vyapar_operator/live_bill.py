"""Live, incremental operation of ONE Vyapar Sale form, for the voice agent.

Every method acts through the existing InputGate (allow/deny lists, focus checks, emergency stop) and returns only
after reading the result back from Vyapar. Nothing here can save, print, share or discard a bill (the sale has no
commit path at all; discarding stays in bill_state.discard, used only on an explicit spoken instruction).

Must be used from ONE thread (UI Automation / COM). Typical costs measured live: customer 0.6-0.8 s, item row
0.5-0.8 s, quantity/rate change 0.1-0.2 s, remove row 0.3-0.5 s, inspect 20-60 ms.
"""
from __future__ import annotations

import json
import os
import re
import time
from decimal import Decimal

from . import customer_selector, db_audit, item_selector, uia, verifier
from . import invoice_calculator as calc
from .safety_guard import AutomationStop, EmergencyStop, InputGate, norm
from .vyapar_controller import VyaparController

AUTOMATION_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARTY = "salePurchasePartyDropdown"


def _guard() -> dict:
    p = os.path.join(AUTOMATION_DIR, "config", "test_guard.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}


class LiveBill:
    def __init__(self, log=lambda *a: None):
        self.log = log
        self.ctl: VyaparController | None = None
        self.gate: InputGate | None = None
        self.estop: EmergencyStop | None = None
        self.guard = _guard()
        self.company_file = self.guard.get("company_file")
        from .sale_workflow import master_tax_rates
        self.tax_rates = master_tax_rates(self.company_file)

    # ------------------------------------------------------------ plumbing
    def connect(self):
        if self.ctl is None:
            self.ctl = VyaparController(lambda *a: None).detect()
        return self

    def _begin(self):
        """Start one action: fresh emergency-stop watcher, Vyapar in front, gate bound to the verified window."""
        self.t_verify = 0.0        # seconds spent reading back / verifying inside this call (for timing logs)
        self.connect()
        self.estop = EmergencyStop()
        self.estop.start()
        self.ctl.bring_to_front()
        self.gate = InputGate(self.estop, self.ctl.hwnd, self.ctl.pids, self.log)

    def _end(self):
        if self.estop is not None:
            self.estop.close()
            self.estop = None

    def run(self, fn, *a, **k):
        """Execute one operation with start/stop bookkeeping. Raises AutomationStop on any failure."""
        self._begin()
        try:
            return fn(*a, **k)
        finally:
            self._end()

    def reload_tax_rates(self):
        from .sale_workflow import master_tax_rates
        self.tax_rates = master_tax_rates(self.company_file)

    # ------------------------------------------------------------ inspection (cheap, targeted)
    def screen(self) -> dict:
        """Computer state in ~20-60 ms: foreground, form, dialogs, focus, customer, filled rows, total, received."""
        self.connect()
        c = self.ctl
        st = {"foreground": c.is_foreground(), "native_windows": c.native_dialogs(), "dialogs": [],
              "sale_open": c.find_aid(PARTY) is not None,
              "master_form": bool(c.find_aid("partyName") or c.find_aid("itemName")), "focus": c.focus_aid()}
        st["dialogs"] = c.dom_dialogs()
        if st["sale_open"]:
            rows, r = [], 0
            while c.find_aid(f"salePurchaseItemDropdown{r}") is not None:
                ln = item_selector.read_line(c, r)
                rows.append({"row": r, "item": ln.item or "", "qty": ln.qty or "", "rate": ln.rate or "",
                             "amount": ln.amount or "", "tax": ln.tax_text or ""})
                r += 1
            rec = c.by_name(50004, "Received amount")
            st.update(customer=c.val(PARTY) or "", rows=rows, total=c.total_value() or "",
                      received=(rec.value if rec else None) or "",
                      filled=[x for x in rows if x["item"] or x["qty"] or x["amount"]])
            st["blank"] = not st["customer"] and not st["filled"] and not calc.to_dec(st["total"])
        st["db"] = db_audit.snapshot(self.company_file)
        return st

    def _safe(self, need_form=True):
        self.ctl.check_fast(self.estop, expect_form=need_form)

    # ------------------------------------------------------------ saved bills (C06: sale list / preview / Payment-In)
    def open_bill_preview(self, invoice_no, firm, customer, total) -> dict:
        """OPEN_BILL: the saved bill's read-only PREVIEW (never View/Edit), verified: firm, number, customer, total."""
        from .saved_bill import SavedBills
        t = {"invoice_no": str(invoice_no), "firm": firm, "customer": customer, "total": total}
        got = SavedBills(self).open_preview(t, leave_open=True)
        pv = got["preview"]
        return {"verified": True, "verification": f"Vyapar's preview shows bill {pv['invoice_no']} of {firm}, "
                                                  f"{customer}, total {pv['total']}, balance {pv['balance']} (UI read)."}

    def record_payment(self, target: dict, amount, payment_type: str, approve=None) -> dict:
        """ONE Payment-In of `amount` against exactly this saved bill (row menu Receive Payment). Save only with the
        signed single-use PAYMENT approval that approve(preview) returns after the form was read back."""
        if approve is None:
            raise AutomationStop("APPROVAL_MISSING", "recording a payment needs explicit human approval")
        from .saved_bill import SavedBills
        return SavedBills(self).record_payment(target, amount, payment_type, approve)

    def firm(self) -> str | None:
        btn = self.ctl.by_name(50000, "Select business firm")
        if btn is None:
            return None
        t = uia.children_texts(btn)
        return t[-1] if t else None

    def select_firm(self, target: str) -> dict:
        """Change the firm shown on the OPEN, BLANK Sale form. A non-blank sale is refused; the choice is read back."""
        c, g = self.ctl, self.gate
        self._safe()
        if c.find_aid(PARTY) is None:
            raise AutomationStop("PRECONDITION_FAILED", "open a blank Sale form before changing the firm")
        customer = c.val(PARTY) or ""
        filled = False
        r = 0
        while c.find_aid(f"salePurchaseItemDropdown{r}") is not None:
            ln = item_selector.read_line(c, r)
            if ln.item or ln.qty or ln.amount:
                filled = True
            r += 1
        if customer or filled or calc.to_dec(c.total_value() or ""):
            raise AutomationStop("PRECONDITION_FAILED",
                                 "the current sale is not blank; finish or cancel it before changing the firm")
        allowed = {norm(x) for x in (self.guard.get("allowed_firms") or [])}
        if allowed and norm(target) not in allowed:
            raise AutomationStop("FIRM_NOT_ALLOWED", f"firm {target!r} is not an allowed test firm")
        open_btns = [n for n in c.observe().nodes if n.ctype == "Button" and n.aid == ""
                     and n.name == "Open firm selection dropdown" and n.visible]
        if len(open_btns) != 1:
            raise AutomationStop("FIELD_NOT_FOUND", f"{len(open_btns)} firm-selection dropdown triggers found")
        g.open_firm_dropdown(open_btns[0])

        def menu_options():
            opts = [n for n in c.observe().nodes if n.ctype == "MenuItem" and n.aid == "" and n.visible]
            return opts if opts else None

        options = c.wait_fast(menu_options, "firm selection menu", 3, estop=self.estop, safe=False)
        hit = [n for n in options if norm(n.name) == norm(target)]
        if len(hit) != 1:
            raise AutomationStop("OPTION_NOT_FOUND",
                                 f"'{target}' offered {len(hit)} time(s) among {len(options)} firm options")
        g.choose_firm_option(hit[0], hit[0].name)
        try:
            c.wait_fast(lambda: not any(n.ctype == "Menu" and n.visible for n in c.observe().nodes),
                        "firm selection menu closed", 2, estop=self.estop, safe=False)
        except AutomationStop as e:
            if e.code != "TIMEOUT":
                raise
            g.close_picker()
            c.wait_fast(lambda: not any(n.ctype == "Menu" and n.visible for n in c.observe().nodes),
                        "firm selection menu closed", 2, estop=self.estop, safe=False)
        c.wait_fast(lambda: norm(self.firm() or "") == norm(target), "firm read-back", 3,
                    estop=self.estop, safe=False)
        got = self.firm()
        if norm(got or "") != norm(target):
            raise AutomationStop("READBACK_MISMATCH", f"Vyapar shows firm {got!r}, not {target!r}")
        return {"done": True, "firm": got}

    # ------------------------------------------------------------ actions (all verified)
    def ensure_sale(self, want_firm: str | None = None) -> dict:
        """Adopt the open Sale form (blank, or the bill being built) or open one with a SINGLE Alt+S."""
        c, g = self.ctl, self.gate
        self.ctl.check_fast(self.estop, expect_form=False)
        opened = False
        if c.find_aid(PARTY) is None:
            if c.find_aid("partyName") or c.find_aid("itemName"):
                raise AutomationStop("PRECONDITION_FAILED", "an Add Party/Item form is open")
            g.open_sale_shortcut()
            opened = True
            # Vyapar can be slow after a discard/save: wait for the form, never press Alt+S twice
            c.wait_fast(lambda: c.find_aid(PARTY) is not None, "Sale form", 25, estop=self.estop, safe=False)
        c.wait_fast(lambda: c.find_aid("salePurchaseItemDropdown0") is not None and c.total_value() is not None,
                    "Sale form ready", 6, estop=self.estop)
        firm = self.firm()
        allowed = {f.lower() for f in self.guard.get("allowed_firms", [])}
        if self.guard and (firm or "").lower() not in allowed:
            raise AutomationStop("FIRM_NOT_ALLOWED", f"firm {firm!r} is not a test firm")
        if want_firm and norm(firm) != norm(want_firm):
            raise AutomationStop("FIRM_MISMATCH", f"Vyapar shows firm '{firm}', not '{want_firm}'")
        return {"opened": opened, "firm": firm}

    def set_customer(self, name: str) -> dict:
        c, g = self.ctl, self.gate
        self._safe()
        cur = c.val(PARTY) or ""
        if norm(cur) == norm(name):
            return {"customer": cur, "changed": False}
        if cur:
            g.focus(c.node(PARTY))
            c.wait_fast(lambda: c.focus_aid() == PARTY, "focus customer", 2, estop=self.estop, safe=False)
            g.clear_field(PARTY, len(cur))
            c.wait_fast(lambda: not (c.val(PARTY) or ""), "customer cleared", 2, estop=self.estop, safe=False)
        r = customer_selector.select_customer(c, g, self.estop, name, self.log)
        if norm(c.val(PARTY)) != norm(name):
            raise AutomationStop("READBACK_MISMATCH", f"customer reads {c.val(PARTY)!r}")
        return {"customer": c.val(PARTY), "changed": True, "signals": r.get("signals")}

    def _row_line(self, row):
        return item_selector.read_line(self.ctl, row)

    def _verify_row(self, row, name, qty, rate, tax_label=None):
        t = time.perf_counter()
        try:
            return self._verify_row_inner(row, name, qty, rate, tax_label)
        finally:
            self.t_verify = getattr(self, "t_verify", 0.0) + time.perf_counter() - t

    def _verify_row_inner(self, row, name, qty, rate, tax_label=None):
        """tax_label: the row tax REQUESTED for this bill (spoken rate, else the 5% default). When given it takes
        precedence over the item master's rate (user decision 2026-11-26: sale tax is independent of party GST and
        of the item master); the item-master rate is still reported when it differs."""
        req = {"name": name, "quantity": calc.to_dec(qty), "rate": calc.to_dec(rate) if rate is not None else None}
        if tax_label is None:
            return verifier.verify_line(self._row_line(row), req, self.tax_rates.get(name))
        pct = calc.tax_percent(tax_label)
        res = verifier.verify_line(self._row_line(row), req, float(pct))
        res["tax_source"] = f"requested {tax_label}"
        m = self.tax_rates.get(name)
        if m is not None and float(m) != float(pct):
            res["item_master_tax"] = f"{m}% (overridden by the bill's {tax_label})"
        return res

    def _blank(self, row) -> bool:
        ln = self._row_line(row)
        return not (ln.item or ln.qty or ln.amount)

    def free_row(self, after: int) -> int:
        """First blank row after row index `after` (gaps from removed rows are kept for 'put it back')."""
        c = self.ctl
        r = after + 1
        while c.find_aid(f"salePurchaseItemDropdown{r}") is not None:
            if self._blank(r):
                return r
            r += 1
        return item_selector.target_row(c, self.gate, self.estop, r - 1, self.log)

    def fill_row(self, row: int, name: str, qty, rate, tax_label: str | None = None) -> dict:
        """Select an EXISTING item into a blank row, set quantity, rate and (if given) the row tax; verify."""
        c, g = self.ctl, self.gate
        self._safe()
        if not self._blank(row):
            raise AutomationStop("ROW_NOT_EMPTY", f"row {row + 1} is not empty")
        item_selector.select_item(c, g, self.estop, row, name, self.log)
        item_selector.set_quantity(c, g, self.estop, row, qty, self.log)
        if rate is not None:
            item_selector.set_rate(c, g, self.estop, row, rate, self.log)
        if tax_label:
            return self.set_tax(row, name, qty, rate, tax_label)
        return self._verify_row(row, name, qty, rate)

    def add_item(self, after: int, name: str, qty, rate, tax_label: str | None = None) -> dict:
        self._safe()
        row = self.free_row(after)
        out = self.fill_row(row, name, qty, rate, tax_label)
        out["row"] = row
        return out

    def set_qty(self, row: int, name: str, qty, rate, tax_label: str | None = None) -> dict:
        self._safe()
        if norm(self._row_line(row).item) != norm(name):
            raise AutomationStop("ROW_CHANGED", f"row {row + 1} no longer shows {name}")
        item_selector.set_quantity(self.ctl, self.gate, self.estop, row, qty, self.log)
        return self._verify_row(row, name, qty, rate, tax_label)

    def set_rate(self, row: int, name: str, qty, rate, tax_label: str | None = None) -> dict:
        self._safe()
        if norm(self._row_line(row).item) != norm(name):
            raise AutomationStop("ROW_CHANGED", f"row {row + 1} no longer shows {name}")
        item_selector.set_rate(self.ctl, self.gate, self.estop, row, rate, self.log)
        return self._verify_row(row, name, qty, rate, tax_label)

    def clear_row(self, row: int, name: str) -> dict:
        """'Remove': blank the row (item name + quantity; Vyapar then clears rate and amount). Live evidence:
        a blanked row is identical to Vyapar's own unused rows and drops out of the total."""
        c, g = self.ctl, self.gate
        self._safe()
        ln = self._row_line(row)
        if norm(ln.item) != norm(name):
            raise AutomationStop("ROW_CHANGED", f"row {row + 1} shows {ln.item!r}, not {name}")
        for aid in (f"salePurchaseItemDropdown{row}", f"qty{row}", f"priceUnit{row}"):
            v = c.val(aid) or ""
            if not v:
                continue
            g.focus(c.node(aid))
            c.wait_fast(lambda: c.focus_aid() == aid, f"focus {aid}", 2, estop=self.estop, safe=False)
            g.clear_field(aid, len(v))
            c.wait_fast(lambda: not (c.val(aid) or ""), f"{aid} cleared", 2, estop=self.estop, safe=False)
        g.focus(c.node(f"qty{row}"))           # blur the item field: closes its suggestion list
        c.wait_fast(lambda: not c.suggestions(), "suggestions closed", 2, estop=self.estop, safe=False)
        c.wait_fast(lambda: self._blank(row), f"row {row + 1} blank", 3, estop=self.estop)
        return {"row": row, "blank": True}

    def set_tax(self, row: int, name: str, qty, rate, label: str) -> dict:
        """Row tax (e.g. 'GST@5%'): type into the tax search box, choose the EXACT option, read the field back."""
        c, g = self.ctl, self.gate
        self._safe()
        aid = f"search-box-taxPercent{row}"
        if norm(self._row_line(row).item) != norm(name):
            raise AutomationStop("ROW_CHANGED", f"row {row + 1} no longer shows {name}")
        if (c.val(aid) or "").upper() == label.upper():
            return self._verify_row(row, name, qty, rate, label)
        g.focus(c.node(aid))
        c.wait_fast(lambda: c.focus_aid() == aid, f"focus {aid}", 2, estop=self.estop, safe=False)
        cur = c.val(aid) or ""
        if cur:
            g.clear_field(aid, len(cur))
        g.type_text(aid, label)
        want = f"Tax percentage {label}"

        last = [None]

        def option():
            # the list re-renders while it filters: require the same option list on two consecutive reads
            # only THIS row's options (aid item-label-taxPercent<row>): another row's list can still be open
            # (seen live 2026-11-26: two lists open -> two 'GST@5%' options)
            rows = [n for n in self._tax_rows() if n.aid == f"item-label-taxPercent{row}"]
            sig = tuple((n.name, n.rect) for n in rows)
            stable, last[0] = sig == last[0], sig
            hit = [n for n in rows if n.name == want]
            return hit[0] if stable and len(hit) == 1 else None

        for attempt in range(2):
            opt = c.wait_fast(option, f"tax option {label}", 3, estop=self.estop, safe=False)
            try:
                g.choose_tax(opt, label)
                break
            except RuntimeError:          # element replaced between read and action: re-find once
                last[0] = None
                if attempt:
                    raise AutomationStop("TAX_NOT_SET", f"could not choose {label}")
        try:
            c.wait_fast(lambda: (c.val(aid) or "").upper() == label.upper(), f"tax reads {label}", 1.5,
                        estop=self.estop, safe=False)
        except AutomationStop as e:
            # seen live 2026-11-26 (new bottom row, right after a dialog): the first choice did not register while
            # this row's list stayed open -> choose the same exact option once more, then require the read-back
            if e.code != "TIMEOUT":
                raise
            last[0] = None
            opt = c.wait_fast(option, f"tax option {label} (again)", 2, estop=self.estop, safe=False)
            g.choose_tax(opt, label)
            c.wait_fast(lambda: (c.val(aid) or "").upper() == label.upper(), f"tax reads {label}", 3,
                        estop=self.estop, safe=False)
        g.focus(c.node(f"qty{row}"))           # leave the tax box: closes its list
        c.wait_fast(lambda: (c.val(aid) or "").upper() == label.upper()
                    and not [n for n in self._tax_rows() if n.aid == f"item-label-taxPercent{row}"],
                    "tax list closed", 3, estop=self.estop, safe=False)
        return self._verify_row(row, name, qty, rate, label)

    # ------------------------------------------------------------ transaction tabs
    def tabs(self) -> list:
        """[{'title', 'active'}] for every open transaction tab. 'active' uses the inner style class learned when a
        single tab was open (generated class names can change between Vyapar sessions), else None."""
        o = self.ctl.observe()
        out = []
        for i, n in enumerate(o.nodes):
            if n.ctype == "Group" and n.name.startswith("Switch transaction tab to "):
                inner = [m.cls.split()[0] for m in o.nodes[i + 1:i + 4] if m.ctype == "Group" and m.cls]
                out.append({"title": n.name[len("Switch transaction tab to "):], "cls": inner[-1] if inner else "",
                            "node": n})
        if len(out) == 1 and out[0]["cls"]:
            self.active_tab_cls = out[0]["cls"]
        elif len(out) >= 3 and not getattr(self, "active_tab_cls", None):
            from collections import Counter
            cnt = Counter(t["cls"] for t in out)
            odd = [k for k, v in cnt.items() if v == 1]
            if len(cnt) == 2 and len(odd) == 1 and odd[0]:
                self.active_tab_cls = odd[0]
        act = getattr(self, "active_tab_cls", None)
        for t in out:
            t["active"] = (t["cls"] == act) if act else None
        return out

    def tab_count(self) -> int:
        """Number of open transaction tabs = their close icons (one Image query, ~50 ms; independent of layout)."""
        A = uia.automation()
        try:      # the tab strip re-renders during changes: an element can vanish mid-read -> -1 = "not settled"
            arr = self.ctl.root.FindAllBuildCache(uia.TreeScope_Descendants, A.CreatePropertyCondition(uia.P_CTYPE, 50006),
                                                  uia._cache)
            return sum(1 for i in range(arr.Length)
                       if str(arr.GetElement(i).GetCachedPropertyValue(uia.P_NAME) or "").startswith("Close transaction tab to "))
        except Exception:
            return -1

    def _tax_rows(self):
        A = uia.automation()
        arr = self.ctl.root.FindAllBuildCache(uia.TreeScope_Descendants, A.CreatePropertyCondition(uia.P_CTYPE, 50007),
                                              uia._cache)
        out = []
        for i in range(arr.Length):
            n = uia._to_node(i, arr.GetElement(i))
            if n.rect[2] > 0 and (n.aid or "").startswith("item-label-taxPercent"):
                out.append(n)
        return out

    def new_sale_tab(self) -> dict:
        """'Next bill': keep the current Sale tab, press Vyapar's '+', and verify a NEW blank Sale is active.
        Never Alt+S, never closes or discards anything. Raises if the new tab can't be verified."""
        c, g = self.ctl, self.gate
        self.ctl.check_fast(self.estop, expect_form=False)   # stops on any dialog BEFORE pressing '+'
        before = self.tabs()
        titles = [t["title"] for t in before]
        o = c.observe()
        plus = [n for n in o.nodes if n.ctype == "Button" and n.name == "Open new transaction tab" and n.rect[2] > 0]
        if len(plus) != 1:
            raise AutomationStop("NEW_TAB_FAILED", f"{len(plus)} '+' buttons found")
        n0 = len(before)
        g.new_sale_tab(plus[0])
        tv = time.perf_counter()
        # one more tab = one more close icon (layout-independent; the '+' stops moving once the strip is full)
        c.wait_fast(lambda: self.tab_count() == n0 + 1, "new Sale tab", 8, estop=self.estop, safe=False)
        after = self.tabs()
        from collections import Counter
        extra = Counter(t["title"] for t in after) - Counter(titles)
        lost = Counter(titles) - Counter(t["title"] for t in after)
        if lost:
            raise AutomationStop("NEW_TAB_FAILED", f"previous tab(s) disappeared: {list(lost)}")
        new = [{"title": t} for t in extra.elements()]
        if len(new) != 1 or not re.fullmatch(r"Sale #\d+", new[0]["title"]):
            raise AutomationStop("NEW_TAB_FAILED", f"tabs now {[t['title'] for t in after]}")
        new[0]["active"] = next((t.get("active") for t in after if t["title"] == new[0]["title"]), None)
        c.wait_fast(lambda: c.find_aid(PARTY) is not None and c.find_aid("salePurchaseItemDropdown0") is not None
                    and c.total_value() is not None, "new Sale form", 6, estop=self.estop, safe=False)
        s = self.screen()
        if not s.get("blank"):
            raise AutomationStop("NEW_TAB_FAILED", f"new tab is not blank: customer {s.get('customer')!r} total {s.get('total')!r}")
        if new[0].get("active") is False:
            raise AutomationStop("NEW_TAB_FAILED", "the new tab is not the active tab")
        self.t_verify = time.perf_counter() - tv     # waiting for + verifying the new blank tab
        return {"tabs": [t["title"] for t in after], "new": new[0]["title"], "kept": titles, "firm": self.firm()}

    def switch_tab(self, title: str) -> dict:
        c = self.ctl
        self.ctl.check_fast(self.estop, expect_form=False)
        t = [x for x in self.tabs() if x["title"] == title]
        if len(t) != 1:
            raise AutomationStop("TAB_NOT_FOUND", title)
        self.gate.switch_tab(t[0]["node"])
        c.wait_fast(lambda: [x for x in self.tabs() if x["title"] == title and x.get("active") is not False],
                    f"tab {title} active", 4, estop=self.estop, safe=False)
        return {"tab": title}

    def tab_titles(self) -> list:
        return [t["title"] for t in self.tabs()]

    # ------------------------------------------------------------ master data over the open bill (approval-gated)
    def master_prepare(self, kind: str, spec: dict, row: int | None = None) -> dict:
        """Fill Vyapar's Add Party / Add Item form OVER this bill (opened from the bill's own field). NOT saved.
        Not wrapped in run(): MasterRun owns its emergency stop and gate."""
        from .master_data import MasterRun
        self._end()
        self.master = MasterRun(kind, spec, log=self.log)
        return self.master.prepare(inline=True, row=row)

    def master_prepare_standalone(self, kind: str, spec: dict) -> dict:
        """Fill Vyapar's Add Party / Add Item form with NO bill open (MasterRun's existing non-inline mode: it refuses
        when a Sale form or dialog is open, because Alt+N / Alt+A would discard a bill). NOT saved; commit needs the
        approval file, exactly like master_prepare."""
        from .master_data import MasterRun
        self._end()
        self.master = MasterRun(kind, spec, log=self.log)
        return self.master.prepare(inline=False)

    def current_firm(self) -> str | None:
        """READ-ONLY: the firm shown on the open Sale form (None when no Sale form is open). Sends no input."""
        self.connect()
        if self.ctl.find_aid(PARTY) is None:
            return None
        return self.firm()

    def default_firm(self) -> str | None:
        """READ-ONLY: the firm on the left-menu firm badge (AutomationId 'editFirmCTA'), i.e. Vyapar's default firm
        (company setting VYAPAR.DEFAULTFIRMID; seen live 2026-12-01). Sends no input."""
        self.connect()
        badge = self.ctl.find_aid("editFirmCTA")
        if badge is None:
            return None
        nodes = uia.snapshot(badge)
        texts = [n.name.strip() for n in nodes if n.ctype == "Text" and (n.name or "").strip()]
        return texts[0] if len(texts) == 1 else None

    def master_commit(self, approval_file: str) -> dict:
        """Save the prepared form - only with the human approval file bound to its request + preview."""
        if getattr(self, "master", None) is None:
            return {"state": "FAILED", "error": {"code": "PRECONDITION_FAILED", "detail": "nothing prepared"}}
        self._end()
        r = self.master.commit(approval_file)
        self.master = None
        if r.get("state") == "CREATED":
            self.reload_tax_rates()
        return r

    def master_discard(self) -> dict:
        from .master_data import MasterRun
        m = getattr(self, "master", None)
        self.master = None
        self._end()
        kind = m.kind if m else ("party" if self.ctl and self.ctl.find_aid("partyName") else "item")
        spec = {"name": "x", "no_gst": True} if kind == "party" else {"name": "x", "tax": "None", "price": 1,
                                                                       "unit": "PIECES (Pcs)"}
        return MasterRun(kind, spec, log=self.log).discard()

    def watch(self) -> dict:
        """Watcher snapshot between utterances: Sale form present, dialogs, company-file counts."""
        self.connect()
        c = self.ctl
        sale = c.find_aid(PARTY) is not None
        return {"sale": sale, "dialogs": c.dom_dialogs() + c.native_dialogs(),
                "master_form": bool(c.find_aid("partyName") or c.find_aid("itemName")),
                "db": db_audit.snapshot(self.company_file)}

    def set_received(self, amount) -> dict:
        """amount: Decimal >= 0 ('full' must be resolved by the caller from the verified total)."""
        c, g = self.ctl, self.gate
        self._safe()
        rec = c.by_name(50004, "Received amount")
        if rec is None:
            raise AutomationStop("FIELD_NOT_FOUND", "Received amount (add an item first)")
        want = calc.to_dec(amount) or Decimal(0)
        cur = rec.value or ""
        if calc.equal(cur or 0, want):
            return {"received": cur or "0", "changed": False}
        tot = calc.to_dec(c.total_value())
        if tot is not None and want > tot:
            raise AutomationStop("INVALID_INPUT", f"received {want} is more than the total {tot}")
        g.focus_named(rec)
        c.wait_fast(lambda: (lambda f: f is not None and f.name == "Received amount")(uia.focused_element()),
                    "focus received", 2, estop=self.estop, safe=False)
        g.clear_named("Received amount", len(cur))
        if want > 0:
            g.type_number_named("Received amount", calc.fmt(want))
        c.wait_fast(lambda: calc.equal((c.by_name(50004, "Received amount").value or "0"), want),
                    "received read-back", 3, estop=self.estop)
        return {"received": c.by_name(50004, "Received amount").value or "0", "changed": True}

    def balance(self) -> str | None:
        o = self.ctl.observe()
        lbl = next((n for n in o.nodes if n.rect[2] > 0 and n.ctype == "Text" and n.name == "Balance"), None)
        if lbl is None:
            return None
        v = [n for n in o.nodes if n.rect[2] > 0 and n.ctype == "Text" and n.rect[0] > lbl.rect[0] + lbl.rect[2]
             and abs(n.rect[1] - lbl.rect[1]) <= 4 and calc.to_dec(n.name) is not None]
        return v[0].name if v else None

    def discard(self, customer: str, total: str) -> dict:
        """Explicit spoken instruction only: discards the open UNSAVED Sale form if it is exactly this bill."""
        from . import bill_state
        self._end()
        r = bill_state.discard(customer, total)
        self.ctl = None          # the form is gone: re-detect on the next action
        return r

    # ------------------------------------------------------------ final verification
    def verify_all(self, customer: str, rows: list, received, payment_type=None) -> dict:
        t = time.perf_counter()
        try:
            return self._verify_all_inner(customer, rows, received, payment_type)
        finally:
            self.t_verify = time.perf_counter() - t      # the whole call is verification

    def _verify_all_inner(self, customer: str, rows: list, received, payment_type=None) -> dict:
        """rows: [{'row', 'name', 'qty', 'rate'}] in bill order. Independent of the parser's own arithmetic."""
        c = self.ctl
        self._safe()
        firm = self.firm()
        allowed = {f.lower() for f in self.guard.get("allowed_firms", [])}
        if self.guard and (firm or "").lower() not in allowed:
            raise AutomationStop("FIRM_NOT_ALLOWED", f"firm {firm!r}")
        if norm(c.val(PARTY)) != norm(customer):
            raise AutomationStop("READBACK_MISMATCH", f"customer reads {c.val(PARTY)!r}, expected {customer}")
        want = {r["row"]: r for r in rows}
        lines, amounts, r = [], [], 0
        while c.find_aid(f"salePurchaseItemDropdown{r}") is not None:
            if r in want:
                w = want[r]
                ln = self._verify_row(r, w["name"], w["qty"], w["rate"], w.get("tax"))
                lines.append(ln)
                amounts.append(ln["expected_amount"])
            elif not self._blank(r):
                raise AutomationStop("READBACK_MISMATCH", f"row {r + 1} has data that is not on the bill")
            r += 1
        if set(want) - set(range(r)):
            raise AutomationStop("READBACK_MISMATCH", "a bill row is missing in Vyapar")
        ro = c.by_name(50002, "Enable or disable round off Round Off")
        exp = calc.invoice_total(amounts, bool(ro and ro.toggle == 1))["total"]
        try:
            c.wait_fast(lambda: calc.equal(c.total_value(), exp), "total settled", 2, estop=self.estop)
        except AutomationStop as e:
            if e.code != "TIMEOUT":
                raise
            raise AutomationStop("CALCULATION_MISMATCH", f"expected total {exp}, Vyapar shows {c.total_value()!r}")
        rec = c.by_name(50004, "Received amount")
        got_rec = calc.to_dec((rec.value if rec else "") or 0)
        if not calc.equal(got_rec, received or 0):
            raise AutomationStop("READBACK_MISMATCH", f"received reads {got_rec}, expected {received or 0}")
        bal = None
        t0 = time.time()
        while time.time() - t0 < 2:
            bal = self.balance()
            if bal is not None and calc.equal(bal, exp - got_rec):
                break
            time.sleep(0.1)
        if bal is not None and not calc.equal(bal, exp - got_rec):
            raise AutomationStop("CALCULATION_MISMATCH", f"balance {bal} != {exp - got_rec}")
        if got_rec > 0 and payment_type:
            o = c.observe()
            lbl = next((n for n in o.nodes if n.rect[2] > 0 and n.ctype == "Text" and n.name == "Payment Type"), None)
            shown = None
            if lbl is not None:
                b = [n for n in o.nodes if n.rect[2] > 0 and n.ctype == "Button" and 0 <= n.rect[1] - lbl.rect[1] < 40
                     and abs(n.rect[0] - lbl.rect[0]) < 40]
                shown = b[0].name if b else None
            if norm(shown) != norm(payment_type):
                raise AutomationStop("PAYMENT_TYPE_MISMATCH", f"Vyapar shows {shown!r}, said {payment_type!r}")
        return {"firm": firm, "customer": c.val(PARTY), "lines": lines, "total": c.total_value(),
                "expected_total": str(exp), "received": str(got_rec), "balance": bal,
                "bill": {"firm": firm, "customer": customer, "total": c.total_value(), "received": str(got_rec),
                         "rows": [[w["name"], str(w["qty"]), str(ln["rate"]), str(ln["amount"])]
                                  for w, ln in zip(rows, lines)]},
                "db": db_audit.snapshot(self.company_file)}
