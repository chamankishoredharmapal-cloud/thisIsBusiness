"""Select an EXISTING customer in the Sale form (never creates one).

Live evidence (2026-11-25): Enter on the verified highlighted row closes the list and puts the canonical party
name in the field. Vyapar commits the party when the field loses focus: the transaction tab is renamed to the party
('Close transaction tab to <party>') and a 'BAL:' line appears. A merely typed name never renames the tab, so the
tab rename is the hard proof of selection.
"""
from __future__ import annotations

from . import _autosuggest, perf
from .safety_guard import AutomationStop, norm

PARTY_FIELD = "salePurchasePartyDropdown"


def _pending(ctl, name):
    sig = {"suggestions_closed": not ctl.suggestions(), "value_matches": norm(ctl.val(PARTY_FIELD)) == norm(name)}
    sig["verified"] = sig["suggestions_closed"] and sig["value_matches"]
    return sig


def select_customer(ctl, gate, estop, name: str, log) -> dict:
    res = _autosuggest.select(ctl, gate, estop, PARTY_FIELD, name, "CUSTOMER", lambda: _pending(ctl, name), log)
    canonical = res["selected_text"]

    # Commit: moving UIA focus to the first item field only blurs the party field (not an action in Vyapar).
    perf.mark("commit + verify customer", "UIA focus item0, wait tab renamed to party")
    row0 = ctl.node("salePurchaseItemDropdown0")
    if row0 is None:
        raise AutomationStop("FIELD_NOT_FOUND", "salePurchaseItemDropdown0")
    gate.focus(row0)
    tab_name = "Close transaction tab to " + canonical

    def committed():
        if ctl.suggestions():
            return None
        tab = ctl.by_name(50006, tab_name)  # Image control carrying the tab title
        if tab is None or not tab.visible:
            return None
        if norm(ctl.val(PARTY_FIELD)) != norm(name):
            raise AutomationStop("READBACK_MISMATCH", "party field changed during commit")
        return {"suggestions_closed": True, "value_matches": True, "tab_renamed": True, "verified": True}

    try:
        sig = ctl.wait_fast(committed, "customer committed (tab renamed)", 4, estop=estop)
    except AutomationStop as e:
        if e.code == "TIMEOUT":
            raise AutomationStop("SELECTION_NOT_CONFIRMED", "tab was not renamed to the party after commit")
        raise
    res["signals"] = sig
    res["selected_value"] = ctl.val(PARTY_FIELD)
    return res
