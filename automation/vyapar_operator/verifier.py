"""Verifier: read-back checks on observations. Pure functions over Observation objects."""
from __future__ import annotations

from . import invoice_calculator as calc
from .safety_guard import AutomationStop, norm


def check_safe(obs, phase: str):
    """Raise if the observed screen is not safe to continue. phase: 'form' | 'selecting'."""
    if not obs.in_front:
        raise AutomationStop("FOREGROUND_CHANGED", "Vyapar is no longer the foreground window")
    if obs.native_dialogs:
        raise AutomationStop("UNEXPECTED_DIALOG", f"native window: {obs.native_dialogs[0]}")
    if obs.dialogs:
        raise AutomationStop("UNEXPECTED_DIALOG", obs.dialogs[0])
    if not obs.sale_open:
        raise AutomationStop("UNEXPECTED_NAVIGATION", "the Sale form is no longer shown")
    if phase != "selecting" and obs.suggestions and obs.focus_aid not in (
            "salePurchasePartyDropdown",) and not obs.focus_aid.startswith("salePurchaseItemDropdown"):
        raise AutomationStop("UNEXPECTED_DIALOG", "a suggestion list is open outside a selection step")


def form_is_blank(obs) -> bool:
    if obs.value("salePurchasePartyDropdown"):
        return False
    for r in obs.rows:
        ln = obs.line(r)
        if ln.item or ln.qty or ln.rate or ln.amount:
            return False
    return not calc.to_dec(obs.total)


def customer_selected(obs, name: str, committed: bool = True) -> dict:
    """Live evidence (2026-11-25): Enter on the highlighted row selects the party at once (list closes, value set,
    Billing Address block appears). The tab rename + 'BAL:' line appear only when the field loses focus
    (commit). A merely TYPED name produces none of these signals."""
    v = norm(obs.value("salePurchasePartyDropdown"))
    sig = {
        "suggestions_closed": not obs.suggestions,
        "value_matches": v == norm(name),
        "billing_address_shown": obs.billing_shown,
        "tab_renamed": norm(obs.tab_title) == norm(name),
        "balance_shown": obs.bal_shown,
    }
    base = sig["suggestions_closed"] and sig["value_matches"]
    if committed:
        sig["verified"] = base and (sig["tab_renamed"] or sig["balance_shown"])
    else:
        sig["verified"] = base and (sig["billing_address_shown"] or sig["tab_renamed"] or sig["balance_shown"])
    return sig


def item_selected(obs, row: int, name: str) -> dict:
    ln = obs.line(row)
    sig = {
        "suggestions_closed": not obs.suggestions,
        "value_matches": norm(ln.item) == norm(name),
        "qty_defaulted": bool(ln.qty),
        "canonical_name": ln.item,
    }
    sig["verified"] = sig["suggestions_closed"] and sig["value_matches"] and sig["qty_defaulted"]
    return sig


def verify_line(ln, req: dict, master_tax=None) -> dict:
    """Compare a read-back line with the request and an INDEPENDENT calculation.
    master_tax: the item's GST rate from the company file's item master (None = not available). When given, the
    expected tax uses it and Vyapar's row tax must equal it. Discounts are never spoken, so any discount shown in
    Vyapar is a mismatch."""
    row = ln.row
    tax = calc.tax_percent(ln.tax_text)
    if master_tax is not None and tax is not None and not calc.equal(tax, master_tax):
        raise AutomationStop("TAX_MISMATCH", f"row {row}: Vyapar shows tax {ln.tax_text!r} but the item master says "
                                             f"{master_tax}%")
    for label, v in (("discount %", ln.discount_pct), ("discount amount", ln.discount_amt)):
        if calc.to_dec(v) not in (None, 0):
            raise AutomationStop("DISCOUNT_UNEXPECTED", f"row {row}: Vyapar shows {label} {v!r}; no discount was asked for")
    res = {"row": row, "item": ln.item, "qty": ln.qty, "rate": ln.rate, "tax": ln.tax_text, "tax_amount": ln.tax_amount,
           "discount_amount": ln.discount_amt, "amount": ln.amount}
    if norm(ln.item) != norm(req["name"]):
        raise AutomationStop("READBACK_MISMATCH", f"row {row} item reads '{ln.item}', expected '{req['name']}'")
    if not calc.equal(ln.qty, req["quantity"]):
        raise AutomationStop("READBACK_MISMATCH", f"row {row} qty reads '{ln.qty}', expected {req['quantity']}")
    if req.get("rate") is not None and not calc.equal(ln.rate, req["rate"]):
        raise AutomationStop("READBACK_MISMATCH", f"row {row} rate reads '{ln.rate}', expected {req['rate']}")
    if tax is None:
        raise AutomationStop("CALCULATION_MISMATCH", f"row {row} tax text not understood: {ln.tax_text!r}")
    rate = req["rate"] if req.get("rate") is not None else ln.rate
    exp = calc.line_amount(req["quantity"], rate, master_tax if master_tax is not None else tax)
    res["tax_source"] = "item master (company file)" if master_tax is not None else "Vyapar row (item master unavailable)"
    res["expected"] = {k: str(v) for k, v in exp.items()}
    if not calc.equal(exp["amount"], ln.amount):
        raise AutomationStop("CALCULATION_MISMATCH", f"row {row}: expected amount {exp['amount']}, Vyapar shows {ln.amount!r}")
    if tax != 0 and not calc.equal(exp["tax"], ln.tax_amount):
        raise AutomationStop("CALCULATION_MISMATCH", f"row {row}: expected tax {exp['tax']}, Vyapar shows {ln.tax_amount!r}")
    res["expected_amount"] = str(exp["amount"])
    res["verified"] = True
    return res


def verify_total(obs, expected_line_amounts) -> dict:
    ro = bool(obs.round_off_on)
    exp = calc.invoice_total(expected_line_amounts, ro)
    res = {"expected_sum": str(exp["sum"]), "expected_round_off": str(exp["round_off"]), "expected_total": str(exp["total"]),
           "round_off_enabled": ro, "vyapar_round_off": obs.round_off_amount, "vyapar_total": obs.total}
    if not calc.equal(exp["total"], obs.total):
        raise AutomationStop("CALCULATION_MISMATCH", f"expected total {exp['total']}, Vyapar shows {obs.total!r}")
    res["verified"] = True
    return res
