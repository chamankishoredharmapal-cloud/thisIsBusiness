"""Item rows: find/add the target row, select an EXISTING item, set quantity and rate, read back."""
from __future__ import annotations

from . import _autosuggest, perf
from . import invoice_calculator as calc
from .safety_guard import AutomationStop, norm
from .vyapar_controller import Line

ADD_ROW_BUTTON = "btn-sale-form-add-row"


def item_field(row: int) -> str:
    return f"salePurchaseItemDropdown{row}"


def read_line(ctl, r: int) -> Line:
    v = ctl.val
    return Line(r, v(f"salePurchaseItemDropdown{r}"), v(f"qty{r}"), v(f"priceUnit{r}"), v(f"search-box-taxPercent{r}"),
                v(f"taxAmount{r}"), v(f"discountPercent{r}"), v(f"discountAmount{r}"), v(f"amount{r}"))


def target_row(ctl, gate, estop, last_used: int, log) -> int:
    """The row right after `last_used`. If it exists it must be empty; if it does not exist, press the add-row
    button and wait for exactly that new row. AutomationIds are looked up live after every change."""
    perf.mark("locate item row", "FindFirst by AutomationId")
    ctl.check_fast(estop)
    want = last_used + 1
    if ctl.find_aid(item_field(want)) is not None:
        if ctl.val(item_field(want)):
            raise AutomationStop("ROW_NOT_EMPTY", f"row {want} already has an item")
        return want
    if ctl.find_aid(item_field(want + 1)) is not None:
        raise AutomationStop("ROW_NOT_IDENTIFIED", f"row {want} missing but row {want + 1} exists")
    perf.mark("add row", "UIA Invoke btn-sale-form-add-row + wait new row")
    btn = ctl.node(ADD_ROW_BUTTON)
    if btn is None:
        raise AutomationStop("FIELD_NOT_FOUND", ADD_ROW_BUTTON)
    gate.invoke_button(btn)
    ctl.wait_fast(lambda: ctl.find_aid(item_field(want)) is not None, f"new row {want}", 4, estop=estop)
    if ctl.find_aid(item_field(want + 1)) is not None:
        raise AutomationStop("ROW_NOT_IDENTIFIED", "add-row created more than one row")
    ln = read_line(ctl, want)
    if ln.item or ln.qty or ln.rate:
        raise AutomationStop("ROW_NOT_IDENTIFIED", f"new row {want} is not empty")
    log("row", f"added row {want}")
    return want


def select_item(ctl, gate, estop, row: int, name: str, log) -> dict:
    def verify():
        ln_item = ctl.val(item_field(row))
        sig = {"suggestions_closed": not ctl.suggestions(), "value_matches": norm(ln_item) == norm(name),
               "qty_defaulted": bool(ctl.val(f"qty{row}")), "canonical_name": ln_item}
        sig["verified"] = sig["suggestions_closed"] and sig["value_matches"] and sig["qty_defaulted"]
        return sig

    return _autosuggest.select(ctl, gate, estop, item_field(row), name, "ITEM", verify, log)


def _set_number(ctl, gate, estop, aid: str, value, row: int, log) -> dict:
    """Replace the numeric content of qty{row}/priceUnit{row} by `value` and wait until it reads back."""
    want = calc.fmt(value)
    perf.mark(f"enter {'quantity' if aid.startswith('qty') else 'rate'} row {row}",
              "UIA focus + End/Backspace + SendInput, wait value + amount")
    ctl.check_fast(estop)
    node = ctl.node(aid)
    if node is None:
        raise AutomationStop("FIELD_NOT_FOUND", aid)
    if calc.equal(node.value, want):
        return {"field": aid, "requested": want, "read_back": node.value, "changed": False}
    if node.readonly:
        raise AutomationStop("FIELD_READ_ONLY", aid)
    q, r = ctl.val(f"qty{row}"), ctl.val(f"priceUnit{row}")
    exp_amount = None
    if aid.startswith("qty") and calc.to_dec(r) is not None:
        exp_amount = calc.to_dec(want) * calc.to_dec(r)
    elif not aid.startswith("qty") and calc.to_dec(q) is not None:
        exp_amount = calc.to_dec(q) * calc.to_dec(want)
    amount_before = ctl.val(f"amount{row}")
    _autosuggest.ensure_focus(ctl, gate, estop, aid)
    cur = ctl.val(aid) or ""
    gate.clear_field(aid, len(cur))
    ctl.wait_fast(lambda: not (ctl.val(aid) or ""), f"{aid} cleared", 2, estop=estop)
    gate.type_text(aid, want)

    def done():
        if not calc.equal(ctl.val(aid), want):
            return False
        a = ctl.val(f"amount{row}")
        return a != amount_before or (exp_amount is not None and calc.equal(a, exp_amount))

    try:
        ctl.wait_fast(done, f"{aid}={want} and amount recalculated", 3, estop=estop)
    except AutomationStop as e:
        if e.code != "TIMEOUT":
            raise
        if not calc.equal(ctl.val(aid), want):
            raise AutomationStop("READBACK_MISMATCH", f"{aid} reads {ctl.val(aid)!r}, wanted {want}")
        # value right but amount unchanged: the line verification that follows decides.
    return {"field": aid, "requested": want, "read_back": ctl.val(aid), "changed": True}


def set_quantity(ctl, gate, estop, row: int, qty, log) -> dict:
    return _set_number(ctl, gate, estop, f"qty{row}", qty, row, log)


def set_rate(ctl, gate, estop, row: int, rate, log) -> dict:
    return _set_number(ctl, gate, estop, f"priceUnit{row}", rate, row, log)
