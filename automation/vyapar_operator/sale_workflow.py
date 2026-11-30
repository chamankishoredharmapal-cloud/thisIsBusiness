"""Sale workflow: structured invoice -> populated, verified, UNSAVED Vyapar Sale form -> READY_FOR_APPROVAL."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime
from types import SimpleNamespace

from . import customer_selector, item_selector, perf, verifier
from . import invoice_calculator as calc
from .safety_guard import AutomationStop, EmergencyStop, InputGate, State, StateMachine
from .vyapar_controller import VyaparController

AUTOMATION_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS_DIR = os.path.join(AUTOMATION_DIR, "runs")


def norm_text(s) -> str:
    import re
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


# ---------------------------------------------------------------- input validation
def load_invoice(path: str) -> dict:
    with open(path, "r", encoding="utf-8-sig") as f:
        data = json.load(f)
    return validate_invoice(data)


def validate_invoice(data) -> dict:
    if not isinstance(data, dict):
        raise AutomationStop("INVALID_INPUT", "invoice must be a JSON object")
    cust = data.get("customer")
    if not isinstance(cust, str) or not cust.strip():
        raise AutomationStop("INVALID_INPUT", "'customer' must be a non-empty string")
    items = data.get("items")
    if not isinstance(items, list) or not items:
        raise AutomationStop("INVALID_INPUT", "'items' must be a non-empty list")
    out = []
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            raise AutomationStop("INVALID_INPUT", f"items[{i}] must be an object")
        name = it.get("name")
        if not isinstance(name, str) or not name.strip():
            raise AutomationStop("INVALID_INPUT", f"items[{i}].name must be a non-empty string")
        q = calc.to_dec(it.get("quantity")) if isinstance(it.get("quantity"), (int, float, str)) else None
        if q is None or q <= 0:
            raise AutomationStop("INVALID_INPUT", f"items[{i}].quantity must be a positive number")
        rate = it.get("rate")
        r = None
        if rate is not None:
            r = calc.to_dec(rate) if isinstance(rate, (int, float, str)) else None
            if r is None or r < 0:
                raise AutomationStop("INVALID_INPUT", f"items[{i}].rate must be a number >= 0")
        out.append({"name": name.strip(), "quantity": q, "rate": r})
    company = data.get("company")
    if company is not None and (not isinstance(company, str) or not company.strip()):
        raise AutomationStop("INVALID_INPUT", "'company' must be a non-empty string when given")
    pay = data.get("payment")
    payment = None
    if pay is not None:
        if not isinstance(pay, dict):
            raise AutomationStop("INVALID_INPUT", "'payment' must be an object")
        rec = pay.get("received", 0)
        if rec == "full":
            received = "full"
        else:
            received = calc.to_dec(rec) if isinstance(rec, (int, float, str)) else None
            if received is None or received < 0:
                raise AutomationStop("INVALID_INPUT", "payment.received must be a number >= 0 or \"full\"")
        ptype = pay.get("type")
        if ptype is not None and (not isinstance(ptype, str) or not ptype.strip()):
            raise AutomationStop("INVALID_INPUT", "payment.type must be a non-empty string when given")
        payment = {"received": received, "type": ptype.strip() if ptype else None}
    return {"customer": cust.strip(), "items": out, "company": company.strip() if company else None,
            "payment": payment}


TEST_GUARD = os.path.join(AUTOMATION_DIR, "config", "test_guard.json")


def master_tax_rates(company_file: str | None) -> dict:
    """item name -> GST rate % from the company file's item master (read-only). {} if unavailable."""
    if not company_file:
        return {}
    import sqlite3
    try:
        con = sqlite3.connect("file:" + company_file.replace("\\", "/") + "?mode=ro", uri=True, timeout=2)
        try:
            rows = con.execute("select i.item_name, coalesce(t.tax_rate, 0) from kb_items i left join kb_tax_code t "
                               "on t.tax_code_id = i.item_tax_id").fetchall()
        finally:
            con.close()
        return {n: float(r) for n, r in rows}
    except Exception:
        return {}


def load_test_guard() -> dict | None:
    """Development-phase guard. If config/test_guard.json exists, the firm shown in Vyapar MUST be one of its
    allowed_firms (the local TEST company's firms); anything else stops the run before any data entry."""
    if not os.path.exists(TEST_GUARD):
        return None
    with open(TEST_GUARD, encoding="utf-8-sig") as f:      # utf-8-sig: tolerate a BOM (file edited in Notepad)
        return json.load(f)


# ---------------------------------------------------------------- run
class SaleRun:
    def __init__(self, invoice: dict, verbose=True):
        self.invoice = invoice
        self.tax_rates = master_tax_rates((load_test_guard() or {}).get("company_file"))
        self.verbose = verbose
        self.events = []
        self.t0 = time.perf_counter()
        self.sm = StateMachine(self.log)
        self.result = {"customer": None, "lines": [], "total": None}
        self.error = None

    def log(self, kind, msg):
        ms = int((time.perf_counter() - self.t0) * 1000)
        self.events.append({"ms": ms, "kind": kind, "msg": str(msg)})
        if self.verbose or kind in ("STOP", "done"):
            print(f"[{ms:6d} ms] {kind:<10} {msg}", flush=True)

    def run(self) -> str:
        from . import db_audit
        guard = load_test_guard() or {}
        db_before = db_audit.snapshot(guard.get("company_file"))
        try:
            return self._run_guarded()
        finally:
            db_after = db_audit.snapshot(guard.get("company_file"))
            audit = db_audit.diff(db_before, db_after)
            self.result["db_audit"] = audit
            self.result["db_counts_after"] = db_after
            if audit.get("changed"):
                self.log("STOP", f"SAVE_DETECTED: company data changed during this run: {audit['changed']}")
                if self.error is None:
                    self.error = {"code": "SAVE_DETECTED", "detail": str(audit["changed"])}

    def _run_guarded(self) -> str:
        estop = EmergencyStop()
        try:
            estop.start()
            self._run(estop)
        except AutomationStop as e:
            self.error = {"code": e.code, "detail": e.detail}
            self.log("STOP", f"{e.code}: {e.detail}")
            perf.end(ok=False)
            self.sm.go(State.ABORTED if e.code in ("EMERGENCY_STOP", "FOREGROUND_CHANGED") else State.FAILED)
        except KeyboardInterrupt:
            perf.end(ok=False)
            self.error = {"code": "EMERGENCY_STOP", "detail": "Ctrl+C"}
            self.log("STOP", "Ctrl+C")
            self.sm.go(State.ABORTED)
        except Exception as e:  # unexpected: stop, never continue
            perf.end(ok=False)
            self.error = {"code": "INTERNAL_ERROR", "detail": f"{type(e).__name__}: {e}"}
            self.log("STOP", self.error["detail"])
            self.sm.go(State.FAILED)
        finally:
            estop.close()
        return self.sm.state

    def _run(self, estop: EmergencyStop):
        inv = self.invoice
        perf.reset()
        perf.mark("detect Vyapar", "toolhelp + UIA root windows")
        ctl = VyaparController(self.log).detect()                                   # 1 detect
        perf.mark("bring Vyapar foreground", "SetForegroundWindow / verify")
        ctl.bring_to_front()                                                        # 2 bring forward
        if not ctl.is_foreground():                                                 # 3 verify foreground
            raise AutomationStop("FOREGROUND_FAILED", "Vyapar is not the foreground window")
        gate = InputGate(estop, ctl.hwnd, ctl.pids, self.log)

        # 4-5 open + verify Sale. ONE full observe here: complete precondition check of the whole window.
        perf.mark("open Sale", "safety check, ALT+S, poll party field (FindFirst)")
        ctl.check_fast(estop, expect_form=False)  # foreground, native + in-page dialogs
        if ctl.find_aid("salePurchasePartyDropdown") is not None:
            self.log("sale", "a Sale form is already open: adopting it only if completely blank (checked below)")
        else:
            gate.open_sale_shortcut()
            ctl.wait_fast(lambda: ctl.find_aid("salePurchasePartyDropdown") is not None, "Sale form", 25,
                          estop=estop, safe=False)
        perf.mark("verify Sale form", "poll rows + total field, safety check")
        ctl.wait_fast(lambda: ctl.find_aid("salePurchaseItemDropdown0") is not None and ctl.total_value() is not None,
                      "Sale form complete", 5, estop=estop)
        if ctl.val("salePurchasePartyDropdown") or any(
                getattr(item_selector.read_line(ctl, r), f) for r in (0, 1) for f in ("item", "qty", "rate", "amount")):
            raise AutomationStop("PRECONDITION_FAILED", "the opened Sale form is not empty")
        perf.mark("verify firm", "read firm selector text")
        self.result["firm"] = self._check_firm(ctl)
        self.sm.go(State.SALE_OPEN)

        # 6-7 customer
        self.result["customer"] = customer_selector.select_customer(ctl, gate, estop, inv["customer"], self.log)
        self.sm.go(State.CUSTOMER_SELECTED)

        # 8-14 items
        last_row = -1
        expected_amounts = []
        for i, it in enumerate(inv["items"]):
            self.sm.go(State.ITEM_ENTRY)
            row = item_selector.target_row(ctl, gate, estop, last_row, self.log)
            self.log("item", f"#{i + 1} '{it['name']}' -> row {row}")
            sel = item_selector.select_item(ctl, gate, estop, row, it["name"], self.log)
            q = item_selector.set_quantity(ctl, gate, estop, row, it["quantity"], self.log)
            r = None
            if it["rate"] is not None:
                r = item_selector.set_rate(ctl, gate, estop, row, it["rate"], self.log)
            perf.mark(f"read + verify line row {row}", "targeted reads of the row's fields + calc")
            ctl.check_fast(estop)
            line = verifier.verify_line(item_selector.read_line(ctl, row), it, self.tax_rates.get(it["name"]))
            line.update({"selection": sel, "qty_entry": q, "rate_entry": r})
            self.result["lines"].append(line)
            expected_amounts.append(line["expected_amount"])
            self.log("line", f"row {row}: qty {line['qty']} x rate {line['rate']} tax {line['tax']} = "
                             f"{line['amount']} (expected {line['expected_amount']}) OK")
            last_row = row
            self.sm.go(State.LINE_VERIFIED)

        # 15-17 total. ONE full observe: re-verifies every line, every row, dialogs, round-off and the total.
        perf.mark("read total", "targeted: total + round-off + every row re-read")
        ctl.check_fast(estop)
        ro = ctl.by_name(50002, "Enable or disable round off Round Off")
        if ro is None:
            raise AutomationStop("FIELD_NOT_FOUND", "round-off checkbox")
        want_total = calc.invoice_total(expected_amounts, ro.toggle == 1)["total"]
        # Vyapar recalculates the footer total asynchronously after the last line changes (seen live: total still
        # 200 ~30 ms after row 1 read 300). Wait for it to settle on the independent figure; if it never does,
        # the comparison below reports CALCULATION_MISMATCH with the value actually shown.
        try:
            ctl.wait_fast(lambda: calc.equal(ctl.total_value(), want_total), "total settled", 2, estop=estop)
        except AutomationStop as e:
            if e.code != "TIMEOUT":
                raise
        total = ctl.total_value()
        ro_amt = ctl.by_name(50004, "Round off amount")
        perf.mark("verify total", "re-verify all lines, no extra filled rows, independent calc")
        for k, (ln, it) in enumerate(zip(self.result["lines"], inv["items"])):   # nothing changed meanwhile
            if ln["row"] != k:
                raise AutomationStop("ROW_ORDER_MISMATCH", f"item {k + 1} '{it['name']}' is in row {ln['row'] + 1}")
            verifier.verify_line(item_selector.read_line(ctl, ln["row"]), it, self.tax_rates.get(it["name"]))
        filled, r = [], 0
        while ctl.find_aid(item_selector.item_field(r)) is not None:     # every row that exists
            if ctl.val(item_selector.item_field(r)):
                filled.append(r)
            r += 1
        if sorted(filled) != sorted(ln["row"] for ln in self.result["lines"]):
            raise AutomationStop("READBACK_MISMATCH", f"rows with items {filled} differ from rows entered")
        view = SimpleNamespace(total=total, round_off_on=(ro.toggle == 1), round_off_amount=ro_amt.value if ro_amt else None)
        input_total = calc.invoice_total(
            [calc.line_amount(it["quantity"], it["rate"] if it["rate"] is not None else ln["rate"])["amount"]
             for it, ln in zip(inv["items"], self.result["lines"])], view.round_off_on)
        tot = verifier.verify_total(view, expected_amounts)
        tot["input_total_before_tax"] = str(input_total["total"])
        self.result["total"] = tot
        self.log("total", f"expected {tot['expected_total']} | Vyapar {tot['vyapar_total']} -> MATCH")
        ctl.check_fast(estop)
        self.sm.go(State.TOTAL_VERIFIED)

        if norm_text(ctl.val("salePurchasePartyDropdown")) != norm_text(inv["customer"]):
            raise AutomationStop("READBACK_MISMATCH", f"customer now reads {ctl.val('salePurchasePartyDropdown')!r}")
        # payment: always verified. Not mentioned = nothing entered, so Received must be empty and balance = total.
        perf.mark("payment", "verify / enter Received amount + balance")
        self.result["payment"] = self._payment(ctl, gate, estop, calc.to_dec(total))
        self.result["bill"] = {"firm": (self.result.get("firm") or {}).get("shown"), "customer": inv["customer"],
                               "rows": [[it["name"], str(it["quantity"]), str(ln["rate"]), str(ln["amount"])]
                                        for it, ln in zip(inv["items"], self.result["lines"])],
                               "total": str(total),
                               "received": (self.result["payment"] or {}).get("received_read_back", "0")}
        ctl.check_fast(estop)

        # 18 stop for approval. Never saves.
        perf.end()
        self.result["input_events"] = gate.count
        self.sm.go(State.READY_FOR_APPROVAL)
        self.log("done", "READY_FOR_APPROVAL - invoice is populated and UNSAVED. Review it in Vyapar.")

    # ---------------------------------------------------------------- firm
    def _check_firm(self, ctl) -> dict:
        from . import uia
        btn = ctl.by_name(50000, "Select business firm")
        shown = None
        if btn is not None:
            texts = uia.children_texts(btn)
            shown = texts[-1] if texts else None
        guard = load_test_guard()
        want = self.invoice.get("company")
        res = {"shown": shown, "requested": want, "guard": bool(guard)}
        if guard is not None:
            allowed = {s.strip().lower() for s in guard.get("allowed_firms", [])}
            if shown is None or shown.strip().lower() not in allowed:
                raise AutomationStop("FIRM_NOT_ALLOWED", f"firm shown in Vyapar ({shown!r}) is not a TEST firm "
                                                         f"{sorted(allowed)}; nothing was entered")
        if want is not None:
            if shown is None:
                raise AutomationStop("FIRM_NOT_VERIFIABLE", "no firm selector shown; cannot verify the company")
            if norm_text(shown) != norm_text(want):
                raise AutomationStop("FIRM_MISMATCH", f"Vyapar has firm '{shown}' selected but the bill is for "
                                                      f"'{want}'. Switch the firm in Vyapar yourself, then retry "
                                                      f"(firm switching is not automated)")
        self.log("firm", f"firm shown: {shown!r} (requested {want!r}) OK")
        return res

    # ---------------------------------------------------------------- payment
    def _payment(self, ctl, gate, estop, total) -> dict | None:
        pay = self.invoice.get("payment")
        if pay is None:
            pay = {"received": 0, "type": None, "not_mentioned": True}
        rec = ctl.by_name(50004, "Received amount")
        full = ctl.by_name(50002, "Mark transaction as fully paid")
        if rec is None or full is None:
            raise AutomationStop("FIELD_NOT_FOUND", "Received amount / fully-paid controls")
        if full.toggle == 1:
            raise AutomationStop("PRECONDITION_FAILED", "'fully paid' is already ticked in Vyapar")
        want = total if pay["received"] == "full" else calc.to_dec(pay["received"])
        if want > total:
            raise AutomationStop("INVALID_INPUT", f"received {want} is more than the total {total}")
        # payment type: read the button under the 'Payment Type' label; never changed automatically
        obs = ctl.observe()
        lbl = next((n for n in obs.nodes if n.visible and n.ctype == "Text" and n.name == "Payment Type"), None)
        ptype = None
        if lbl is not None:
            below = [n for n in obs.nodes if n.visible and n.ctype == "Button" and n.rect[1] >= lbl.rect[1]
                     and n.rect[1] - lbl.rect[1] < 40 and abs(n.rect[0] - lbl.rect[0]) < 40]
            ptype = below[0].name if below else None
        res = {"requested_received": str(want), "payment_type_shown": ptype, "payment_type_requested": pay["type"],
               "payment_mentioned": not pay.get("not_mentioned")}
        if want > 0 and pay["type"] and norm_text(pay["type"]) != norm_text(ptype or ""):
            raise AutomationStop("PAYMENT_TYPE_MISMATCH", f"Vyapar shows payment type {ptype!r}, requested "
                                                          f"{pay['type']!r}; changing it is not automated")
        cur = rec.value or ""
        if want == 0:
            if calc.to_dec(cur) not in (None, 0):
                raise AutomationStop("READBACK_MISMATCH", f"Received amount shows {cur!r}, expected nothing received")
            res["received_read_back"] = cur or "0"
            self._check_balance(ctl, total, res)
            self.log("payment", "no payment received: Received amount empty - OK")
            return res
        gate.focus_named(rec)
        from . import uia

        def rec_focused():
            f = uia.focused_element()
            return f is not None and f.ctype == "Edit" and f.name == "Received amount"

        ctl.wait_fast(rec_focused, "focus Received amount", 2, estop=estop)
        gate.clear_named("Received amount", len(cur))
        gate.type_number_named("Received amount", calc.fmt(want))

        def ok():
            n = ctl.by_name(50004, "Received amount")
            return n is not None and calc.equal(n.value, want)

        try:
            ctl.wait_fast(ok, "received amount read-back", 3, estop=estop)
        except AutomationStop as e:
            if e.code == "TIMEOUT":
                raise AutomationStop("READBACK_MISMATCH", "Received amount did not read back as requested")
            raise
        if not calc.equal(ctl.total_value(), total):
            raise AutomationStop("CALCULATION_MISMATCH", "total changed after entering the received amount")
        res["received_read_back"] = ctl.by_name(50004, "Received amount").value
        res["expected_balance"] = str(total - want)
        self._check_balance(ctl, total - want, res)
        self.log("payment", f"received {want} ({ptype}) read back OK; balance {total - want}")
        return res

    def _check_balance(self, ctl, expected, res):
        """Vyapar's own 'Balance' figure (Text right of the 'Balance' label) must equal total - received."""
        def read():
            obs = ctl.observe()
            lbl = next((n for n in obs.nodes if n.rect[2] > 0 and n.ctype == "Text" and n.name == "Balance"), None)  # footer may be off-screen
            if lbl is None:
                return None
            vals = [n for n in obs.nodes if n.rect[2] > 0 and n.ctype == "Text" and n.rect[0] > lbl.rect[0] + lbl.rect[2]
                    and abs(n.rect[1] - lbl.rect[1]) <= 4 and calc.to_dec(n.name) is not None]
            return vals[0].name if vals else None

        try:
            shown = ctl.wait_fast(lambda: (lambda v: v if v is not None and calc.equal(v, expected) else None)(read()),
                                  "balance settled", 2)
        except AutomationStop as e:
            if e.code != "TIMEOUT":
                raise
            shown = read()
            if shown is None:
                res["balance_shown"] = None
                self.log("payment", "Balance not displayed (nothing to compare)")
                return
            raise AutomationStop("CALCULATION_MISMATCH", f"Vyapar balance {shown!r} != expected {expected}")
        res["balance_shown"] = shown
        self.log("payment", f"balance {shown} = expected {expected} OK")

    def report(self) -> dict:
        def clean(o):
            if isinstance(o, dict):
                return {k: clean(v) for k, v in o.items()}
            if isinstance(o, list):
                return [clean(v) for v in o]
            if hasattr(o, "as_tuple"):
                return str(o)
            return o

        return clean({"time": datetime.now().isoformat(timespec="seconds"), "final_state": self.sm.state,
                      "state_history": self.sm.history, "error": self.error, "timings": perf.OPS, "elapsed_ms":
                          int((time.perf_counter() - self.t0) * 1000), "invoice": self.invoice,
                      "result": self.result, "events": self.events})

    def save_report(self) -> str:
        os.makedirs(RUNS_DIR, exist_ok=True)
        p = os.path.join(RUNS_DIR, datetime.now().strftime("run-%Y%m%d-%H%M%S.json"))
        with open(p, "w", encoding="utf-8") as f:
            json.dump(self.report(), f, indent=2)
        return p
