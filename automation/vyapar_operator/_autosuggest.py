"""Deterministic autosuggest selection shared by customer_selector and item_selector.

    focus field -> type name -> wait for a STABLE list belonging to our text -> drop "Add Party/Item" rows
    -> exact (case/space-insensitive) match -> require exactly ONE -> move the keyboard highlight onto it
    (verified after every Down) -> gated Enter -> read back and verify the selection.

Never 'type -> Down -> Enter' blindly. UIA Invoke on rows and UIA SetValue on these inputs are NOT used:
both were proven (2026-11-25) to close the list without selecting / leave React in a stuck state.

Speed: every wait reads only the field value, the focused element and the suggestion ListItems (targeted UIA
queries, ~15 ms per poll) instead of re-walking the whole Vyapar tree (~150 ms per poll).
"""
from __future__ import annotations

import time

from . import perf
from .safety_guard import AutomationStop, norm


def resolve(suggestions, requested: str, kind: str) -> dict:
    """Pure decision. Returns {'code', 'choice', 'counts'}."""
    req = norm(requested)
    valid = [s for s in suggestions if not s.is_add_row]
    exact = [s for s in valid if norm(s.first_text) == req]
    similar = [s.first_text for s in valid if req in norm(s.first_text) and norm(s.first_text) != req]
    counts = {"total": len(suggestions), "add_rows": len(suggestions) - len(valid), "valid": len(valid),
              "exact": len(exact), "similar": similar}
    if not req:
        return {"code": "INVALID_REQUEST", "choice": None, "counts": counts}
    if len(exact) > 1:
        return {"code": "AMBIGUOUS_MATCH", "choice": None, "counts": counts}
    if not exact:
        return {"code": f"{kind}_NOT_FOUND", "choice": None, "counts": counts}
    return {"code": "OK", "choice": exact[0], "counts": counts}


def own_list_rows(ctl, aid: str):
    """If UIA reports a suggestion ROW as focused (aria-activedescendant: keyboard highlight or the mouse hovering
    over the open list - seen live 2026-11-26), return the visible rows when that list belongs to `aid`
    (item list has an 'Add Item' row, customer list an 'Add Party' row); else None."""
    from .safety_guard import SUGGESTION_ROW
    f = ctl.focus_aid()
    if not SUGGESTION_ROW.match(f or ""):
        return None
    rows = ctl.suggestions(with_texts=True)
    want = "add item" if aid.startswith("salePurchaseItemDropdown") else "add party" if aid == "salePurchasePartyDropdown" else None
    if want and rows and any(r.is_add_row and want in (r.first_text or "").lower() for r in rows) and f in {r.aid for r in rows}:
        return {r.aid for r in rows}
    return None


def ensure_focus(ctl, gate, estop, aid: str, attempts: int = 3):
    """UIA focus on an allow-listed field, re-read until UIA reports it focused. Vyapar sometimes moves focus by
    itself right after a selection commits (party -> Phone No.), so a lost focus is re-applied (focus is not an
    action in Vyapar)."""
    for _ in range(attempts):
        if ctl.focus_aid() == aid or own_list_rows(ctl, aid) is not None:
            return
        node = ctl.node(aid)
        if node is None:
            raise AutomationStop("FIELD_NOT_FOUND", aid)
        gate.focus(node)
        try:
            ctl.wait_fast(lambda: ctl.focus_aid() == aid or own_list_rows(ctl, aid) is not None, f"focus {aid}", 1.0,
                          estop=estop, safe=False)
            return
        except AutomationStop as e:
            if e.code != "TIMEOUT":
                raise
    raise AutomationStop("FOCUS_FAILED", f"{aid} did not keep keyboard focus")


def _sig(rows):
    return tuple((s.aid, norm(s.name)) for s in rows)


def select(ctl, gate, estop, field_aid: str, name: str, kind: str, verify_fn, log) -> dict:
    k = kind.lower()
    perf.mark(f"locate {k} field", "held UIA reference (FindFirst once)")
    ctl.check_fast(estop)
    if ctl.ref(field_aid) is None:
        raise AutomationStop("FIELD_NOT_FOUND", field_aid)
    if ctl.val(field_aid):
        raise AutomationStop("FIELD_NOT_EMPTY", f"{field_aid} already contains text")

    perf.mark(f"focus {k} field", "UIA SetFocus + focused-element poll")
    ensure_focus(ctl, gate, estop, field_aid)
    perf.mark(f"type {k}", "SendInput unicode (gated)")
    gate.type_text(field_aid, name, own_list_rows(ctl, field_aid))

    perf.mark(f"wait {k} suggestions", "poll field value + ListItem query")

    def our_list():
        if norm(ctl.val(field_aid)) != norm(name):
            return None
        rows = ctl.suggestions()
        return rows or None

    try:
        rows = ctl.wait_fast(our_list, f"{k} suggestions", 5, estop=estop)
    except AutomationStop as e:
        if e.code == "TIMEOUT":
            if norm(ctl.val(field_aid)) == norm(name):
                raise AutomationStop(f"{kind}_NOT_FOUND", f"Vyapar shows no suggestion for '{name}'")
            raise AutomationStop("READBACK_MISMATCH", f"typed text did not appear in {field_aid}")
        raise

    # stable: two consecutive identical lists (filtering is asynchronous)
    prev = _sig(rows)
    for _ in range(40):
        time.sleep(0.03)
        ctl.check_fast(estop)
        cur_rows = our_list()
        if not cur_rows:
            continue
        if _sig(cur_rows) == prev:
            break
        prev = _sig(cur_rows)
    else:
        raise AutomationStop("SUGGESTIONS_UNSTABLE", "suggestion list kept changing")

    perf.mark(f"select {k}", "exact match + verified Down highlight + gated Enter")
    rows = ctl.suggestions(with_texts=True)
    if norm(ctl.val(field_aid)) != norm(name):
        raise AutomationStop("READBACK_MISMATCH", f"{field_aid} changed while reading suggestions")
    dec = resolve(rows, name, kind)
    log("resolve", f"{kind} '{name}': {dec['code']} {dec['counts']}")
    if dec["code"] != "OK":
        raise AutomationStop(dec["code"], f"{k} '{name}': {dec['counts']}")
    pick = dec["choice"]

    # move the keyboard highlight onto the chosen row, verifying after every key
    for _ in range(len(rows) + 1):
        hl = [s for s in rows if s.highlighted]
        if len(hl) == 1 and hl[0].aid == pick.aid:
            break
        if len(hl) > 1:
            raise AutomationStop("AMBIGUOUS_MATCH", "more than one highlighted suggestion")
        before = tuple(s.aid for s in hl)
        gate.key_down(field_aid, {s.aid for s in rows})

        def moved():
            cur = ctl.suggestions()
            same = [s for s in cur if s.aid == pick.aid and norm(s.name) == norm(pick.name)]
            if len(same) != 1:
                raise AutomationStop("SELECTION_NOT_CONFIRMED", "the chosen row disappeared or changed")
            return cur if tuple(s.aid for s in cur if s.highlighted) != before else None

        rows = ctl.wait_fast(moved, "highlight moved", 2, estop=estop)
    else:
        raise AutomationStop("HIGHLIGHT_NOT_REACHED", "keyboard highlight never reached the chosen row; Enter not sent")

    # gated Enter re-reads the live rows (with texts) immediately before the key
    gate.enter_on_highlighted(field_aid, pick.aid, pick.first_text, lambda: ctl.suggestions(with_texts=True))

    perf.mark(f"verify {k}", "poll value + list closed (+ kind-specific signals)")
    try:
        sig = ctl.wait_fast(lambda: (lambda s: s if s["verified"] else None)(verify_fn()),
                            f"{k} selection confirmed", 4, estop=estop)
    except AutomationStop as e:
        if e.code == "TIMEOUT":
            raise AutomationStop("SELECTION_NOT_CONFIRMED", f"{verify_fn()}")
        raise
    return {"requested": name, "selected_row": pick.aid, "selected_text": pick.first_text, "counts": dec["counts"],
            "signals": sig}
