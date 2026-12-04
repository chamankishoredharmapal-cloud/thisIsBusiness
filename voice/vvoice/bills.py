"""Previous-bill decision between consecutive bills. Pure function over the engine's 'check' result.
Never assumes the previous bill was saved and never discards anything by itself."""
from __future__ import annotations


def _same(a, b):
    try:
        return abs(float(a) - float(b)) < 0.005
    except (TypeError, ValueError):
        return False


def decide(chk: dict, pending: dict) -> dict:
    """-> {'state', 'resolved', 'say', 'discard': (customer, total) | None, 'needs_ack'}"""
    bill = pending.get("bill") or {}
    sc = chk.get("saved_check") or {}
    if chk.get("dialogs") or chk.get("native_windows"):
        return {"state": "DIALOG_OPEN", "resolved": False, "discard": None,
                "say": "A Vyapar dialog or extra window is open (for example the invoice preview). Close it in Vyapar, "
                       "then say 'next bill'."}
    if chk.get("master_form_open"):
        return {"state": "OTHER_FORM", "resolved": False, "discard": None,
                "say": "An Add Party or Add Item form is open in Vyapar. Finish or close it first."}
    if sc.get("verified"):
        return {"state": "SAVED_VERIFIED", "resolved": True, "discard": None,
                "say": f"Previous bill verified: saved as invoice {sc['invoice_no']} exactly as prepared."}
    if sc.get("new_transactions", 0) >= 1:
        return {"state": "SAVED_DIFFERENT", "resolved": True, "needs_ack": True, "discard": None,
                "say": f"A bill was saved as invoice {sc.get('invoice_no')}, but it differs from what I prepared: "
                       + "; ".join(sc.get("diffs") or []) + ". Please check it in Vyapar. Say 'next bill' to continue."}
    if chk.get("sale_open") and not chk.get("blank"):
        cust, tot = chk.get("customer"), chk.get("total")
        if bill and cust and cust.lower() == str(bill.get("customer", "")).lower() and _same(tot, bill.get("total")):
            return {"state": "UNSAVED", "resolved": False, "discard": (cust, tot),
                    "say": f"The previous bill ({cust}, total {tot}) is still open and NOT saved. Save it in Vyapar "
                           "and say 'next bill', or say 'discard the previous bill'."}
        return {"state": "OTHER_SALE_OPEN", "resolved": False,
                "discard": (cust, tot) if pending.get("failed") else None,
                "say": f"An unsaved Sale form is open in Vyapar (customer {cust or '-'}, total {tot or '-'}). "
                       + ("Say 'discard the previous bill' to close it, or close it yourself." if pending.get("failed")
                          else "Save or close it in Vyapar first.")}
    if pending.get("failed"):
        return {"state": "CLEAR", "resolved": True, "discard": None, "say": "Vyapar is clear. Ready for the next bill."}
    return {"state": "NOT_SAVED_CLOSED", "resolved": True, "discard": None,
            "say": "The previous bill was closed WITHOUT saving (no new invoice in Vyapar). Ready for the next bill."}
