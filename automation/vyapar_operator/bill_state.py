"""Between bills: what is the ACTUAL state of the previous bill? Never assumed.

status()  - read-only: is a Sale form open (customer, total, filled rows)? any dialog/extra window? latest saved
            sale in the company file (number, customer, total, received, rows) and record counts.
discard() - ONLY on an explicit human instruction: re-checks that the open Sale form is the expected bill
            (customer + total), then Esc + Vyapar's own 'changes will be discarded' OK. Never saves.
"""
from __future__ import annotations

import sqlite3

from . import db_audit, item_selector
from . import invoice_calculator as calc
from .safety_guard import AutomationStop, EmergencyStop, InputGate, norm
from .vyapar_controller import VyaparController


def last_saved_sale(company_file: str) -> dict | None:
    con = sqlite3.connect("file:" + company_file.replace("\\", "/") + "?mode=ro", uri=True, timeout=2)
    try:
        r = con.execute("select t.txn_id, t.txn_ref_number_char, coalesce(n.full_name,''), "
                        "t.txn_cash_amount + t.txn_balance_amount, t.txn_cash_amount, t.txn_balance_amount, "
                        "coalesce(f.firm_name,''), t.txn_date_created from kb_transactions t "
                        "left join kb_names n on n.name_id = t.txn_name_id left join kb_firms f on f.firm_id = t.txn_firm_id "
                        "where t.txn_type = 1 order by t.txn_id desc limit 1").fetchone()
        if not r:
            return None
        rows = con.execute("select coalesce(i.item_name,''), l.quantity, l.priceperunit, l.total_amount from kb_lineitems l "
                           "left join kb_items i on i.item_id = l.item_id where l.lineitem_txn_id = ? "
                           "order by l.lineitem_id", (r[0],)).fetchall()
    finally:
        con.close()
    return {"txn_id": r[0], "invoice_no": r[1], "customer": r[2], "total": r[3], "received": r[4], "balance": r[5],
            "firm": r[6], "created": r[7], "rows": [list(x) for x in rows]}


def status(company_file: str | None) -> dict:
    ctl = VyaparController(lambda *a: None).detect()
    o = ctl.observe()
    out = {"sale_open": o.sale_open, "dialogs": o.dialogs, "native_windows": o.native_dialogs,
           "master_form_open": bool(ctl.find_aid("partyName") or ctl.find_aid("itemName")),
           "counts": db_audit.snapshot(company_file), "last_saved": last_saved_sale(company_file) if company_file else None}
    if o.sale_open:
        rows = []
        for r in o.rows:
            ln = o.line(r)
            if ln.item:
                rows.append([ln.item, ln.qty, ln.rate, ln.amount])
        out.update(customer=o.value("salePurchasePartyDropdown") or "", total=o.total or "", rows=rows,
                   blank=not (o.value("salePurchasePartyDropdown") or rows or calc.to_dec(o.total)))
    return out


def compare_saved(expected: dict, saved: dict | None, counts_before: dict | None, counts_now: dict | None) -> dict:
    """Is `saved` (latest saved sale) exactly the bill we prepared? Requires exactly one new transaction."""
    if not saved or not counts_before or not counts_now or "error" in counts_before or "error" in counts_now:
        return {"verified": False, "reason": "company file not readable"}
    new = counts_now["transactions"][0] - counts_before["transactions"][0]
    if new == 0:
        return {"verified": False, "new_transactions": 0, "reason": "no new transaction was saved"}
    diffs = []
    if new != 1:
        diffs.append(f"{new} new transactions since the bill was prepared (expected 1)")
    if norm(saved["customer"]) != norm(expected["customer"]):
        diffs.append(f"customer {saved['customer']!r} != {expected['customer']!r}")
    if not calc.equal(saved["total"], expected["total"]):
        diffs.append(f"total {saved['total']} != {expected['total']}")
    if not calc.equal(saved["received"], expected.get("received") or 0):
        diffs.append(f"received {saved['received']} != {expected.get('received') or 0}")
    er = expected["rows"]
    if len(saved["rows"]) != len(er):
        diffs.append(f"{len(saved['rows'])} rows saved, {len(er)} prepared")
    else:
        for k, (s, e) in enumerate(zip(saved["rows"], er)):
            if norm(s[0]) != norm(e[0]) or not calc.equal(s[1], e[1]) or not calc.equal(s[2], e[2]) or not calc.equal(s[3], e[3]):
                diffs.append(f"row {k + 1}: saved {s} != prepared {e}")
    return {"verified": not diffs, "new_transactions": new, "invoice_no": saved["invoice_no"], "diffs": diffs}


def discard(expect_customer: str, expect_total: str) -> dict:
    """Explicit human instruction only. Discards the open UNSAVED Sale form if it is exactly the expected bill."""
    estop = EmergencyStop().start()
    try:
        ctl = VyaparController(lambda *a: None).detect()
        ctl.bring_to_front()
        gate = InputGate(estop, ctl.hwnd, ctl.pids, lambda *a: None)
        o = ctl.observe()
        if not o.sale_open:
            return {"state": "NOTHING_OPEN"}
        if o.dialogs or o.native_dialogs:
            raise AutomationStop("UNEXPECTED_DIALOG", (o.dialogs + o.native_dialogs)[0])
        cust, tot = o.value("salePurchasePartyDropdown") or "", o.total
        if norm(cust) != norm(expect_customer) or not calc.equal(tot or 0, expect_total or 0):
            raise AutomationStop("NOT_THE_EXPECTED_BILL", f"open Sale form shows customer {cust!r}, total {tot!r}; "
                                                          f"expected {expect_customer!r}, {expect_total}. Not discarded.")
        # Esc only closes the tab when focus is INSIDE the form (seen live: Esc from the page root or the
        # Received-amount field does nothing). Put focus on a row's quantity field first and verify it.
        first = next((f"qty{r}" for r in o.rows if ctl.find_aid(f"qty{r}") is not None), None)
        if first is None:
            raise AutomationStop("FIELD_NOT_FOUND", "no row field to focus before Esc")
        gate.focus(ctl.node(first))
        ctl.wait_fast(lambda: ctl.focus_aid() == first, f"focus {first}", 2, estop=estop, safe=False)
        from .live_bill import LiveBill as _LB
        _lb = _LB()
        _lb.ctl = ctl
        n_tabs = _lb.tab_count()
        gate.esc_close_sale()

        def prompt_ok():
            # one tab: "Current changes will be discarded" [Cancel | OK]
            # several tabs: "Close Sale - ... close this tab? Your sale will not be saved" [Cancel | Close]
            oo = ctl.observe()
            txt = " ".join(n.name for n in oo.nodes if n.ctype == "Text").lower()
            if "discarded" not in txt and "will not be saved" not in txt:
                return None
            b = [n for n in oo.nodes if n.ctype == "Button" and n.rect[2] > 0 and
                 (n.name.lower() == "ok" or (n.aid == "cnfModalConfirmBtn" and n.name.lower() in ("ok", "close")))]
            return b[0] if len(b) == 1 else None

        b = ctl.wait_fast(prompt_ok, "discard prompt", 3, estop=estop, safe=False)
        gate.discard_master(b, "prompt")
        # one tab: the form disappears; several tabs: the next tab becomes active, so count the tabs instead
        from .live_bill import LiveBill
        lb = LiveBill()
        lb.ctl = ctl
        ctl.wait_fast(lambda: ctl.find_aid("salePurchasePartyDropdown") is None or 0 <= lb.tab_count() < n_tabs,
                      "Sale tab closed", 4, estop=estop, safe=False)
        return {"state": "DISCARDED", "customer": cust, "total": tot}
    except AutomationStop as e:
        return {"state": "FAILED", "error": {"code": e.code, "detail": e.detail}}
    finally:
        estop.close()
