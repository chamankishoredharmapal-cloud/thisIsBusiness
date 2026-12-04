"""Regression (no Vyapar needed): Add Item over the bill on a row Vyapar has JUST created.

  ..\\voice\\.venv\\Scripts\\python.exe test\\test_inline_master_focus.py

Live failure 2026-11-27 ('Woollen Cap'): Vyapar's add-row button opens the new row with its item suggestion list
open; UIA reports the highlighted suggestion row (react-autowhatever-...-item-N) as focused, not the field.
MasterRun._open_inline required focus_aid() == 'salePurchaseItemDropdownN' -> TIMEOUT 'focus ...Dropdown2'.
Fixed by using the item-selection focus rule (field, or a row of the field's OWN list carrying 'Add Item').
This test replays that exact UIA state with a fake controller/gate and checks:
  1. the state that failed live now proceeds: name typed into the field, 'Add Item' row entered;
  2. a FOREIGN list (no 'Add Item' row) still blocks: nothing typed (FOCUS_FAILED);
  3. a field that really has focus still works (the old path).
"""
import os
import sys
import time
from types import SimpleNamespace as NS

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from vyapar_operator.master_data import MasterRun  # noqa: E402
from vyapar_operator.safety_guard import AutomationStop  # noqa: E402

AID = "salePurchaseItemDropdown2"
ROW = "react-autowhatever-1-section-0-item-{}"
SPEC = {"name": "Diag Probe Item", "hsn": "5407", "tax": "IGST@5%", "price": 10.0, "price_includes_tax": False,
        "unit": "PIECES (Pcs)"}
ok = bad = 0


def check(name, cond, info=""):
    global ok, bad
    ok += bool(cond)
    bad += not cond
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"   -> {info}"))


class FakeCtl:
    """UIA as seen live: focus on a suggestion row of the new row's own list until the field gets text."""

    def __init__(self, focus, rows_have_add=True):
        self.focus = focus
        self.text = ""
        self.rows_have_add = rows_have_add
        self.calls = []

    def log(self, *a):
        pass

    def node(self, aid):
        return NS(aid=aid, name="Item name field", value=self.text, ctype="Edit", rect=(63, 429, 487, 34),
                  enabled=True)

    def val(self, aid):
        return self.text if aid == AID else ""

    def focus_aid(self):
        return self.focus

    def suggestions(self, with_texts=False):
        rows = [NS(aid=ROW.format(i), highlighted=(i == 4 and not self.text) or (i == 0 and bool(self.text)),
                   is_add_row=(i == 0 and self.rows_have_add),
                   first_text=("Add Item" if i == 0 and self.rows_have_add else f"Item {i}"), name=f"Item {i}")
                for i in range(6)]
        return rows

    def wait_fast(self, pred, what, timeout=4.0, poll=0.02, estop=None, safe=True):
        t0 = time.perf_counter()
        while True:
            r = pred()
            if r:
                return r
            if time.perf_counter() - t0 > min(timeout, 0.3):
                raise AutomationStop("TIMEOUT", f"waiting for: {what}")
            time.sleep(poll)


class FakeGate:
    def __init__(self, ctl):
        self.ctl = ctl
        self.calls = []

    def focus(self, node):
        self.calls.append(("focus", node.aid))          # live: UIA SetFocus did NOT move focus off the list row

    def type_text(self, aid, text, active_rows=None):
        f = self.ctl.focus_aid()
        if f != aid and not (active_rows and f in active_rows):
            raise AutomationStop("INPUT_DENIED", "focus is not on the field or its own list")
        self.calls.append(("type", aid, text))
        self.ctl.text = text

    def key_down(self, aid, rows):
        self.calls.append(("down", aid))

    def enter_on_add_row(self, aid, kind, fresh):
        self.calls.append(("enter_add_row", aid, kind))

    def clear_field(self, aid, n):
        self.calls.append(("clear", aid))


def run(ctl):
    m = MasterRun("item", SPEC, log=lambda *a: None)
    m.kind, m.row = "item", 2
    gate = FakeGate(ctl)
    try:
        m._open_inline(ctl, gate, NS(check=lambda: None), 2)
        return gate.calls, None
    except AutomationStop as e:
        return gate.calls, e.code


calls, err = run(FakeCtl(focus=ROW.format(4)))
check("new row with its own list open (the live failure): no TIMEOUT", err is None, (err, calls))
check("  the item name is typed into the field", ("type", AID, SPEC["name"]) in calls, calls)
check("  the 'Add Item' row is entered", ("enter_add_row", AID, "item") in calls, calls)

calls, err = run(FakeCtl(focus=ROW.format(4), rows_have_add=False))
check("a foreign list (no 'Add Item' row) still blocks: nothing typed", err == "FOCUS_FAILED" and
      not any(c[0] == "type" for c in calls), (err, calls))

calls, err = run(FakeCtl(focus=AID))
check("field really focused (old path) still works", err is None and ("type", AID, SPEC["name"]) in calls, (err, calls))

calls, err = run(FakeCtl(focus="search-box-taxPercent1"))
check("focus elsewhere in the form (tax box): nothing typed", err == "FOCUS_FAILED" and
      not any(c[0] == "type" for c in calls), (err, calls))
print(f"\n{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
