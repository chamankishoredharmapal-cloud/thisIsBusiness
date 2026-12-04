"""Safety guard: state machine, emergency stop, allow/deny policy and the ONLY gated input path.

Nothing outside this module may send input to Vyapar. Every input call re-checks, immediately before the key:
  1. emergency stop (Scroll Lock ON, Pause key, STOP file, Ctrl+C)
  2. Vyapar main window is the foreground window
  3. the focused element belongs to a Vyapar process and IS the expected target AutomationId
  4. the target is on the allow-list and not on the deny-list
"""
from __future__ import annotations

import os
import re
import threading
import time

import ctypes as _ctypes
from ctypes import wintypes as _wintypes

from . import _keyboard as kb
from . import uia


# ---------------------------------------------------------------- errors
class AutomationStop(Exception):
    """Any stop. `code` is a stable machine-readable reason."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


# ---------------------------------------------------------------- state machine
class State:
    IDLE = "IDLE"
    SALE_OPEN = "SALE_OPEN"
    CUSTOMER_SELECTED = "CUSTOMER_SELECTED"
    ITEM_ENTRY = "ITEM_ENTRY"
    LINE_VERIFIED = "LINE_VERIFIED"
    TOTAL_VERIFIED = "TOTAL_VERIFIED"
    READY_FOR_APPROVAL = "READY_FOR_APPROVAL"
    SAVED = "SAVED"
    FAILED = "FAILED"
    ABORTED = "ABORTED"


_TRANSITIONS = {
    State.IDLE: {State.SALE_OPEN},
    State.SALE_OPEN: {State.CUSTOMER_SELECTED},
    State.CUSTOMER_SELECTED: {State.ITEM_ENTRY},
    State.ITEM_ENTRY: {State.LINE_VERIFIED},
    State.LINE_VERIFIED: {State.ITEM_ENTRY, State.TOTAL_VERIFIED},
    State.TOTAL_VERIFIED: {State.READY_FOR_APPROVAL},
    State.READY_FOR_APPROVAL: {State.SAVED},  # only with an ApprovalToken (none exists in this version)
    State.SAVED: set(),
    State.FAILED: set(),
    State.ABORTED: set(),
}
_TERMINAL = {State.SAVED, State.FAILED, State.ABORTED}


class ApprovalToken:
    """Placeholder for a FUTURE explicit human-approval mechanism. Cannot be constructed in this version."""

    def __init__(self, *a, **k):
        raise AutomationStop("APPROVAL_NOT_IMPLEMENTED", "saving is disabled in this version")


class StateMachine:
    def __init__(self, log=None):
        self.state = State.IDLE
        self.history = [State.IDLE]
        self._log = log or (lambda *a: None)

    def go(self, new: str, approval: ApprovalToken | None = None):
        if self.state in _TERMINAL:
            raise AutomationStop("ILLEGAL_TRANSITION", f"{self.state} is terminal")
        if new == State.SAVED:
            # Hard block: this version has no approval mechanism, so SAVED is unreachable.
            if not isinstance(approval, ApprovalToken):
                raise AutomationStop("SAVE_BLOCKED", "automatic save is not permitted")
        if new not in (State.FAILED, State.ABORTED) and new not in _TRANSITIONS[self.state]:
            raise AutomationStop("ILLEGAL_TRANSITION", f"{self.state} -> {new}")
        self.state = new
        self.history.append(new)
        self._log("state", new)


# ---------------------------------------------------------------- emergency stop
VK_SCROLL = 0x91
VK_PAUSE = 0x13
_AUTOMATION_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STOP_FILE = os.path.join(_AUTOMATION_DIR, "STOP")


class EmergencyStop:
    """Watches (every 15 ms, in a background thread) for: Pause key press, Scroll Lock ON, or a file
    automation\\STOP. Once tripped it stays tripped for the whole run."""

    def __init__(self, use_scroll_lock=True):
        self.use_scroll_lock = use_scroll_lock
        self.reason: str | None = None
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._watch, daemon=True)

    def start(self):
        if self.use_scroll_lock and uia.user32.GetKeyState(VK_SCROLL) & 1:
            raise AutomationStop("SCROLL_LOCK_ON", "turn Scroll Lock OFF before starting (it is the emergency stop)")
        if os.path.exists(STOP_FILE):
            raise AutomationStop("STOP_FILE_PRESENT", f"delete {STOP_FILE} before starting")
        uia.user32.GetAsyncKeyState(VK_PAUSE)  # clear the 'pressed since last call' bit
        self._t.start()
        return self

    def _watch(self):
        while not self._stop.is_set() and self.reason is None:
            self.poll()
            time.sleep(0.015)

    def poll(self):
        if self.reason:
            return self.reason
        if uia.user32.GetAsyncKeyState(VK_PAUSE) & 0x8001:
            self.reason = "Pause key pressed"
        elif self.use_scroll_lock and uia.user32.GetKeyState(VK_SCROLL) & 1:
            self.reason = "Scroll Lock turned ON"
        elif os.path.exists(STOP_FILE):
            self.reason = "STOP file present"
        return self.reason

    def trip(self, reason: str):
        self.reason = self.reason or reason

    def check(self):
        r = self.poll()
        if r:
            raise AutomationStop("EMERGENCY_STOP", r)

    def close(self):
        self._stop.set()


# ---------------------------------------------------------------- policy
DENY_IDS = {
    "submit", "submitSend", "submitPrint", "submitNew", "generateEinvoice", "generateEWB", "settingIcon",
    "settingBtn", "settingsTab", "close", "formCloseIcon", "closeAdjustmentDialog", "delete", "cancelInvoice",
    "closeFinancialYear", "upload-bill-cta", "saveBtn", "saveAndNewBtn", "saveItemBtn", "saveAndNewItemFormBtn",
    "firstPartyAddBtn", "firstProductAddBtn", "TallyExport", "exportItems",
}
DENY_NAME = re.compile(r"(?i)\b(save|print|share|e-?invoice|e-?way|delete|cancel|close|settings?|import|export|"
                       r"backup|restore|add party|add item|send|whatsapp)\b")
# Typing targets
TYPE_IDS = re.compile(r"^(salePurchasePartyDropdown|salePurchaseItemDropdown\d+|qty\d+|priceUnit\d+"
                      r"|partyName|gstin|phoneNo|itemName|itemHSN|itemSalePrice|search-box-taxPercent\d+)$")  # sale form + master-data forms
# master-data pickers (ExpandCollapse) and their option rows; in-form buttons that do NOT save a record
PICKER_IDS = {"itemTaxRate", "itemSalePriceTax", "itemBaseUnit", "gstTypeDropDown"}
FORM_BUTTON_IDS = {"itemUnitSave"}   # applies the chosen unit to the open Add Item form only
# the ONLY record-creating buttons, each usable only with a MasterApproval of the matching kind
COMMIT_IDS = {"party": "saveBtn", "item": "saveItemBtn"}
AUTOSUGGEST_IDS = re.compile(r"^(salePurchasePartyDropdown|salePurchaseItemDropdown\d+)$")
# UIA Invoke targets (buttons only, never suggestion rows: Invoke on rows closes the list WITHOUT selecting)
INVOKE_IDS = {"btn-sale-form-add-row"}
SUGGESTION_ROW = re.compile(r"^react-autowhatever-\d+-section-\d+-item-\d+$")
# Numeric fields without an AutomationId that may be typed into (identified by exact UIA Name + Edit + empty aid)
NAMED_NUMERIC_FIELDS = {"Received amount"}
# saved bills (C06, captured live 2026-12-01)
SALE_LIST_NAV = {"LEFT_NAV_SALE_ACCORDION", "LEFT_NAV_TXN_TYPE_SALE", "saleInvoice-tableHeader-searchUtil-searchIcon"}
ROW_MENU_ID = re.compile(r"^contextMenuDots-\d+$")
ROW_MENU_ITEMS = {"preview", "receivePayment", "delete"}
ADD_ROW_TEXT = re.compile(r"^\s*\+?\s*Add (Party|Item)\b", re.I)


def assert_allowed(aid: str, name: str, purpose: str):
    if aid in DENY_IDS:
        raise AutomationStop("INPUT_DENIED", f"'{aid}' is deny-listed ({purpose})")
    if aid not in INVOKE_IDS and DENY_NAME.search(name or ""):
        raise AutomationStop("INPUT_DENIED", f"control name matches deny pattern ({purpose})")


# ---------------------------------------------------------------- gated input
class InputGate:
    """The only object that can send input. Bound to one verified Vyapar main window."""

    def __init__(self, estop: EmergencyStop, main_hwnd: int, vyapar_pids: set[int], log):
        self.estop = estop
        self.hwnd = main_hwnd
        self.pids = vyapar_pids
        self.log = log
        self.count = 0

    # -- pre-checks --------------------------------------------------------
    def _common(self, allow_vyapar_popup: bool = False):
        self.estop.check()
        fg = uia.foreground_hwnd()
        if allow_vyapar_popup and fg and uia.hwnd_pid(fg) in self.pids:
            return  # Vyapar's own confirmation prompt is a separate window of the Vyapar process
        if fg != self.hwnd:
            self.estop.trip("foreground left Vyapar")
            raise AutomationStop("FOREGROUND_CHANGED", f"foreground hwnd {fg} is not the Vyapar window {self.hwnd}")

    def _focused(self, expected_aid: str | None, active_rows=None):
        """`active_rows`: for autosuggest inputs only - the live visible suggestion row ids of that input. Chromium
        reports the keyboard-highlighted row (aria-activedescendant) as the UIA focus while DOM focus stays in the
        input (seen live on the item list 2026-11-25); that row is accepted, nothing else."""
        f = uia.focused_element()
        if f is None or f.pid not in self.pids:
            raise AutomationStop("FOREGROUND_CHANGED", "keyboard focus is not inside Vyapar")
        if expected_aid is not None and f.aid != expected_aid:
            if not (active_rows is not None and AUTOSUGGEST_IDS.match(expected_aid) and SUGGESTION_ROW.match(f.aid)
                    and f.aid in active_rows):
                raise AutomationStop("FOCUS_MISMATCH", f"focused '{f.aid}' but target is '{expected_aid}'")
        return f

    # -- named numeric field (no AutomationId): ONLY the "Received amount" Edit ------------------------
    def _focused_named(self, name: str):
        f = uia.focused_element()
        if f is None or f.pid not in self.pids:
            raise AutomationStop("FOREGROUND_CHANGED", "keyboard focus is not inside Vyapar")
        if not (f.ctype == "Edit" and f.aid == "" and f.name == name):
            raise AutomationStop("FOCUS_MISMATCH", f"focused '{f.aid or f.name}' but target is '{name}'")
        return f

    def focus_named(self, node: uia.Node):
        self._common()
        if node.name not in NAMED_NUMERIC_FIELDS or node.ctype != "Edit" or node.aid:
            raise AutomationStop("INPUT_DENIED", f"focus target '{node.name}' not allowed")
        uia.set_focus(node)
        self.log("input", f"focus [{node.name}]")

    def clear_named(self, name: str, length: int):
        if name not in NAMED_NUMERIC_FIELDS:
            raise AutomationStop("INPUT_DENIED", f"clearing '{name}' not allowed")
        if length <= 0:
            return
        self._common()
        self._focused_named(name)
        kb.key("END")
        kb.key("BACKSPACE", min(length, 40))
        self.count += 1
        self.log("input", f"clear [{name}] x{length}")

    def type_number_named(self, name: str, text: str):
        if name not in NAMED_NUMERIC_FIELDS:
            raise AutomationStop("INPUT_DENIED", f"typing into '{name}' not allowed")
        if not re.fullmatch(r"\d+(\.\d+)?", text):
            raise AutomationStop("INPUT_DENIED", "only a plain number may be typed into a named field")
        self._common()
        self._focused_named(name)
        kb.text(text)
        self.count += 1
        self.log("input", f"type [{name}] len={len(text)}")

    # -- primitives --------------------------------------------------------
    def open_sale_shortcut(self):
        """ALT+S, only while no text field has focus (so it cannot type into anything)."""
        self._common()
        f = self._focused(None)
        if f.ctype == "Edit":
            raise AutomationStop("FOCUS_MISMATCH", "a text field has focus; ALT+S refused")
        kb.chord("ALT", "S")
        self.count += 1
        self.log("input", "ALT+S")

    def focus(self, node: uia.Node):
        self._common()
        if not TYPE_IDS.match(node.aid):
            raise AutomationStop("INPUT_DENIED", f"focus target '{node.aid}' not allowed")
        assert_allowed(node.aid, node.name, "focus")
        uia.set_focus(node)
        self.log("input", f"focus {node.aid}")

    def type_text(self, aid: str, text: str, active_rows=None):
        if not TYPE_IDS.match(aid):
            raise AutomationStop("INPUT_DENIED", f"typing into '{aid}' not allowed")
        if any(c in text for c in "\r\n\t"):
            raise AutomationStop("INPUT_DENIED", "control characters in text")
        self._common()
        f = self._focused(aid, active_rows)
        # if UIA focus is a highlighted/hovered row of this field's own list (verified by _focused), the deny-name
        # check applies to the field itself - not to the row (it can be the "Add Item" row; seen live)
        assert_allowed(aid, f.name if f.aid == aid else "", "type")
        kb.text(text)
        self.count += 1
        self.log("input", f"type {aid} len={len(text)}")

    def clear_field(self, aid: str, length: int):
        """End + Backspace x length (proven on qty0). Never Ctrl+A (page-level select-all risk)."""
        if not TYPE_IDS.match(aid):
            raise AutomationStop("INPUT_DENIED", f"clearing '{aid}' not allowed")
        if length <= 0:
            return
        self._common()
        self._focused(aid)
        kb.key("END")
        kb.key("BACKSPACE", min(length, 40))
        self.count += 1
        self.log("input", f"clear {aid} x{length}")

    def key_down(self, aid: str, active_rows=None):
        if not AUTOSUGGEST_IDS.match(aid):
            raise AutomationStop("INPUT_DENIED", "Down is only allowed in an autosuggest field")
        self._common()
        self._focused(aid, active_rows)
        kb.key("DOWN")
        self.count += 1
        self.log("input", f"DOWN {aid}")

    def enter_on_highlighted(self, input_aid: str, row_aid: str, expected_text: str, fresh_rows):
        """Gated Enter. `fresh_rows()` must return the live suggestion rows re-read right now.
        Sent only if exactly ONE row is highlighted, it is `row_aid`, its first text equals `expected_text`,
        and it is not an 'Add Party/Item' row."""
        if not AUTOSUGGEST_IDS.match(input_aid):
            raise AutomationStop("INPUT_DENIED", "Enter is only allowed in an autosuggest field")
        self._common()
        rows = fresh_rows()
        self._focused(input_aid, {r.aid for r in rows})
        hl = [r for r in rows if r.highlighted]
        if len(hl) != 1 or hl[0].aid != row_aid:
            raise AutomationStop("HIGHLIGHT_NOT_VERIFIED", f"highlighted={[r.aid for r in hl]} expected {row_aid}")
        r = hl[0]
        if r.is_add_row or ADD_ROW_TEXT.match(r.first_text):
            raise AutomationStop("INPUT_DENIED", "highlighted row is an 'Add ...' row")
        if norm(r.first_text) != norm(expected_text):
            raise AutomationStop("HIGHLIGHT_NOT_VERIFIED", "highlighted row text changed")
        self.estop.check()
        kb.key("ENTER")
        self.count += 1
        self.log("input", f"ENTER on {row_aid}")

    def enter_on_add_row(self, input_aid: str, kind: str, fresh_rows):
        """Master-data flow ONLY (never used by sale filling): Enter on the Sale form's own 'Add Party' / 'Add Item'
        suggestion row, which opens Vyapar's blank Add form OVER the open bill (Alt+N/Alt+A would discard the bill;
        seen live 2026-11-26). Opening the form creates nothing; saving it still needs a MasterApproval."""
        want = {"party": "Add Party", "item": "Add Item"}.get(kind)
        ok_field = (kind == "party" and input_aid == "salePurchasePartyDropdown") or \
                   (kind == "item" and re.fullmatch(r"salePurchaseItemDropdown\d+", input_aid or ""))
        if not want or not ok_field:
            raise AutomationStop("INPUT_DENIED", f"'Add' row not allowed for {kind} in '{input_aid}'")
        self._common()
        rows = fresh_rows()
        self._focused(input_aid, {r.aid for r in rows})
        hl = [r for r in rows if r.highlighted]
        if len(hl) != 1 or not hl[0].is_add_row or not (hl[0].first_text or hl[0].name).strip().lower().lstrip("+ ").startswith(want.lower()):
            raise AutomationStop("HIGHLIGHT_NOT_VERIFIED", f"highlighted row is not '{want}': {[r.name for r in hl]}")
        self.estop.check()
        kb.key("ENTER")
        self.count += 1
        self.log("input", f"ENTER on '{want}' row of {input_aid}")

    # -- master-data forms ------------------------------------------------------------------------------
    def open_master_shortcut(self, kind: str):
        """ALT+N (Add Party) / ALT+A (Add Item): opens a BLANK form. Only while no text field has focus."""
        if kind not in ("party", "item"):
            raise AutomationStop("INPUT_DENIED", f"unknown form '{kind}'")
        self._common()
        f = self._focused(None)
        if f.ctype == "Edit":
            raise AutomationStop("FOCUS_MISMATCH", "a text field has focus; shortcut refused")
        kb.chord("ALT", "N" if kind == "party" else "A")
        self.count += 1
        self.log("input", "ALT+N" if kind == "party" else "ALT+A")

    def expand_picker(self, node: uia.Node):
        self._common()
        if node.aid not in PICKER_IDS:
            raise AutomationStop("INPUT_DENIED", f"picker '{node.aid}' not allowed")
        uia.expand(node)
        self.log("input", f"open picker {node.aid}")

    def choose_option(self, node: uia.Node, expected: str):
        """Invoke one option row of an open picker; its text must equal `expected` exactly."""
        self._common()
        if node.ctype != "ListItem" or node.name != expected:
            raise AutomationStop("INPUT_DENIED", f"option '{node.name}' is not the expected '{expected}'")
        assert_allowed(node.aid, node.name, "option")
        uia.invoke(node)
        self.count += 1
        self.log("input", f"choose option '{expected}'")

    def invoke_form_button(self, node: uia.Node):
        """In-form buttons that do not create a record: 'Select Unit' (opens the unit dialog) and the unit
        dialog's SAVE (itemUnitSave: applies the unit to the open form)."""
        self._common()
        ok = (node.aid in FORM_BUTTON_IDS) or (node.aid == "" and node.ctype == "Button" and node.name == "Select Unit")
        if not ok:
            raise AutomationStop("INPUT_DENIED", f"form button '{node.aid or node.name}' not allowed")
        uia.invoke(node)
        self.count += 1
        self.log("input", f"invoke form button {node.aid or node.name}")

    # -- Add Party billing address (unnamed multiline Edit + its in-form Save) ---------------------------
    @staticmethod
    def _address_ok(node: uia.Node, form: uia.Node, *, edit: bool):
        if not (node.ctype == ("Edit" if edit else "Button") and node.aid == "" and node.visible
                and form.contains(node)):
            return False
        if edit:
            return node.readonly is False
        return node.name == "Save billing address" and node.enabled

    def focus_address(self, node: uia.Node, form: uia.Node):
        """The Add Party billing-address Edit has no AutomationId; allow ONLY that Edit inside the open form."""
        self._common()
        if not self._address_ok(node, form, edit=True):
            raise AutomationStop("INPUT_DENIED", "address focus target is not the open Add Party address field")
        uia.set_focus(node)
        self.log("input", "focus [billing address]")

    def type_address(self, node: uia.Node, form: uia.Node, text: str):
        if not text or len(text) > 200 or any(c in text for c in "\r\n\t"):
            raise AutomationStop("INPUT_DENIED", "address text is empty, too long or has control characters")
        self._common()
        if not self._address_ok(node, form, edit=True):
            raise AutomationStop("INPUT_DENIED", "address target is not the open Add Party address field")
        f = uia.focused_element()
        if not (f is not None and f.pid in self.pids and f.ctype == "Edit" and f.aid == ""
                and f.rect == node.rect and form.contains(f)):
            raise AutomationStop("FOCUS_MISMATCH", "keyboard focus is not the Add Party billing-address field")
        kb.text(text)
        self.count += 1
        self.log("input", f"type [billing address] len={len(text)}")

    def save_address(self, node: uia.Node, form: uia.Node):
        """Vyapar's in-form 'Save billing address': applies the address to the OPEN form only, never the record."""
        self._common()
        if not self._address_ok(node, form, edit=False):
            raise AutomationStop("INPUT_DENIED", "button is not the open Add Party 'Save billing address'")
        uia.invoke(node)
        self.count += 1
        self.log("input", "invoke [Save billing address]")

    def open_firm_dropdown(self, node: uia.Node):
        """Open the Sale form's firm-selection dropdown (ExpandCollapse only, selects nothing)."""
        self._common()
        if node.ctype != "Button" or node.aid != "" or node.name != "Open firm selection dropdown" or not node.visible:
            raise AutomationStop("INPUT_DENIED", f"'{node.aid or node.name}' is not the firm selection dropdown")
        uia.expand(node)
        self.count += 1
        self.log("input", "open firm dropdown")

    def choose_firm_option(self, node: uia.Node, expected: str):
        """Invoke one firm row from the open firm-selection menu; its text must match expected."""
        self._common()
        if node.ctype != "MenuItem" or node.aid != "" or not node.visible or not expected or norm(node.name) != norm(expected):
            raise AutomationStop("INPUT_DENIED", f"firm option '{node.name}' does not match '{expected}'")
        assert_allowed(node.aid, node.name, "firm option")
        uia.invoke(node)
        self.count += 1
        self.log("input", f"choose firm '{expected}'")

    def close_picker(self):
        """Esc, ONLY while keyboard focus is inside an open picker list (closes the list, selects nothing)."""
        self._common()
        f = uia.focused_element()
        if f is None or f.pid not in self.pids or f.ctype not in ("ListItem", "List", "Menu", "MenuItem"):
            return False
        kb.key("ESC")
        self.count += 1
        self.log("input", "ESC (close open picker list)")
        return True

    def esc_close_sale(self):
        """Esc on an open Sale form -> Vyapar asks 'changes will be discarded'. Used ONLY by bill_state.discard,
        which runs only on an explicit human instruction after re-checking the form is the expected bill."""
        self._common()
        f = uia.focused_element()
        if f is None or f.pid not in self.pids:
            raise AutomationStop("FOREGROUND_CHANGED", "keyboard focus is not inside Vyapar")
        kb.key("ESC")
        self.count += 1
        self.log("input", "ESC (close Sale tab; Vyapar will ask to discard)")

    # -- transaction tabs: '+' (new Sale tab) and switching; the tab CLOSE icons stay denied ------------
    def new_sale_tab(self, node: uia.Node):
        """Vyapar's '+' beside the transaction tabs: opens ANOTHER Sale tab and keeps the current one open."""
        self._common()
        if node.ctype != "Button" or node.name != "Open new transaction tab":
            raise AutomationStop("INPUT_DENIED", f"'{node.name}' is not the new-tab button")
        uia.invoke(node)
        self.count += 1
        self.log("input", "invoke 'Open new transaction tab' (+)")

    def switch_tab(self, node: uia.Node):
        self._common()
        if not node.name.startswith("Switch transaction tab to ") or node.ctype != "Group":
            raise AutomationStop("INPUT_DENIED", f"'{node.name}' is not a tab")
        uia.invoke(node)
        self.count += 1
        self.log("input", f"invoke '{node.name}'")

    def choose_tax(self, node: uia.Node, label: str):
        """Pick one row-tax option ('Tax percentage GST@5%') - its text must match exactly."""
        self._common()
        if node.ctype != "ListItem" or not re.fullmatch(r"item-label-taxPercent\d+", node.aid or "") \
                or node.name != f"Tax percentage {label}":
            raise AutomationStop("INPUT_DENIED", f"option '{node.name}' is not 'Tax percentage {label}'")
        uia.default_action(node)      # tax options support only LegacyIAccessible ('Double Click'), verified live
        self.count += 1
        self.log("input", f"choose tax {label}")

    def commit_master(self, node: uia.Node, approval):
        """Press Save on a master-data form. Requires a MasterApproval built from a verified approval file."""
        from .approval import MasterApproval
        if not isinstance(approval, MasterApproval):
            raise AutomationStop("APPROVAL_MISSING", "creating a record needs explicit human approval")
        want = COMMIT_IDS.get(approval.kind)
        if node.aid != want or node.ctype != "Button":
            raise AutomationStop("INPUT_DENIED", f"'{node.aid}' is not the {approval.kind} save button")
        self._common()
        uia.invoke(node)
        self.count += 1
        self.log("input", f"COMMIT {approval.kind}: invoke {node.aid} (approved via {approval.source})")

    def discard_master(self, node: uia.Node, kind: str):
        """Close an UNSAVED master form: its close button, or 'Ok' on Vyapar's 'changes will be discarded' prompt."""
        self._common(allow_vyapar_popup=(kind == "prompt"))
        ok = (kind == "party" and node.aid == "close" and node.name == "Close Add Party dialog") or \
             (kind == "item" and node.aid == "formCloseIcon") or \
             (kind == "prompt" and node.ctype == "Button" and (node.name.lower() == "ok" or (node.aid == "cnfModalConfirmBtn" and node.name.lower() in ("ok", "close")))) or              (kind == "unitdialog" and node.ctype == "Button" and node.name == "Close")
        if not ok:
            raise AutomationStop("INPUT_DENIED", f"discard via '{node.aid or node.name}' not allowed")
        uia.invoke(node)
        self.count += 1
        self.log("input", f"discard ({kind}) via {node.aid or node.name}")

    def invoke_button(self, node: uia.Node):
        self._common()
        if node.aid not in INVOKE_IDS or node.ctype != "Button":
            raise AutomationStop("INPUT_DENIED", f"invoke on '{node.aid}' not allowed")
        assert_allowed(node.aid, node.name, "invoke")
        uia.invoke(node)
        self.count += 1
        self.log("input", f"invoke {node.aid}")

    # -- saved bills: sale list, row menu, preview, Payment-In (controls captured live 2026-12-01) ---------------
    def nav_sale_list(self, node: uia.Node):
        """Left navigation to Sale Invoices and the list's search icon. Navigation only."""
        self._common()
        if node.ctype != "Button" or node.aid not in SALE_LIST_NAV:
            raise AutomationStop("INPUT_DENIED", f"navigation via '{node.aid}' not allowed")
        if node.aid == "LEFT_NAV_SALE_ACCORDION":
            uia.expand(node)
        else:
            uia.invoke(node)
        self.count += 1
        self.log("input", f"navigate {node.aid}")

    def type_list_search(self, node: uia.Node, bar: uia.Node, text: str):
        """The Sale list's search box: the only Edit (no AutomationId) inside
        saleInvoice-tableHeader-searchUtil-searchBar. Digits only - it only filters the list."""
        if not re.fullmatch(r"\d{1,9}", text or ""):
            raise AutomationStop("INPUT_DENIED", "only a bill number may be typed into the list search")
        if node.ctype != "Edit" or node.aid or bar.aid != "saleInvoice-tableHeader-searchUtil-searchBar"                 or not bar.contains(node):
            raise AutomationStop("INPUT_DENIED", "target is not the Sale list search box")
        self._common()
        same = lambda f: f is not None and uia.automation().CompareElements(f.el, node.el)  # noqa: E731
        f = uia.focused_element()
        if not same(f):
            uia.set_focus(node)
            f = uia.focused_element()
            if not same(f):
                raise AutomationStop("FOCUS_MISMATCH", "the list search box does not have the keyboard focus")
        cur = uia.live_value(node) or ""
        if len(cur) > 20:
            raise AutomationStop("INPUT_DENIED", "unexpected text in the list search box")
        kb.key("END")
        if cur:
            kb.key("BACKSPACE", len(cur))
        kb.text(text)
        self.count += 1
        self.log("input", f"list search '{text}'")

    def open_row_menu(self, img: uia.Node):
        """The ONE mouse click in the engine: a sale-list row's menu button (contextMenuDots-<N>), which has no
        keyboard or UIA-pattern route. Proven before clicking: fresh UIA rectangle inside the Vyapar window, and the
        Windows hit-test at its centre returns that button (or its wrapper)."""
        if img.ctype != "Image" or not ROW_MENU_ID.match(img.aid or ""):
            raise AutomationStop("INPUT_DENIED", f"'{img.aid}' is not a sale-row menu button")
        self._common()
        r = img.el.CurrentBoundingRectangle
        w, h = r.right - r.left, r.bottom - r.top
        if not (4 <= w <= 60 and 4 <= h <= 60):
            raise AutomationStop("INPUT_DENIED", "row menu button has an unexpected size")
        cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        wr = _wintypes.RECT()
        uia.user32.GetWindowRect(self.hwnd, _ctypes.byref(wr))
        if not (wr.left < cx < wr.right and wr.top < cy < wr.bottom):
            raise AutomationStop("INPUT_DENIED", "row menu button is outside the Vyapar window")
        A = uia.automation()
        hit = A.ElementFromPoint(_wintypes.POINT(cx, cy))
        parent = A.RawViewWalker.GetParentElement(img.el)
        if hit is None or not (A.CompareElements(hit, img.el) or A.CompareElements(hit, parent)):
            raise AutomationStop("INPUT_DENIED", "something else is on top of the row menu button")
        kb.click_point(cx, cy)
        self.count += 1
        self.log("input", f"click row menu {img.aid}")

    def choose_row_menu(self, node: uia.Node, approval=None):
        """A row-menu entry. Preview and Receive Payment only open a view / an unsaved form; Delete needs a signed
        single-use DELETE approval for exactly this bill."""
        self._common()
        if node.ctype != "MenuItem" or node.aid not in ROW_MENU_ITEMS:
            raise AutomationStop("INPUT_DENIED", f"row menu entry '{node.aid}' not allowed")
        if node.aid == "delete":
            from .approval import MasterApproval
            if not isinstance(approval, MasterApproval) or approval.kind != "delete":
                raise AutomationStop("APPROVAL_MISSING", "deleting a bill needs explicit human approval")
        uia.invoke(node)
        self.count += 1
        self.log("input", f"row menu {node.aid}" + (f" (approved via {approval.source})" if approval else ""))

    def close_preview(self, node: uia.Node):
        self._common(allow_vyapar_popup=True)
        if node.ctype != "Button" or node.aid != "closeIcon":
            raise AutomationStop("INPUT_DENIED", "not the preview close button")
        uia.invoke(node)
        self.count += 1
        self.log("input", "close preview")

    def set_payment_received(self, node: uia.Node, dialog: uia.Node, label: uia.Node, text: str):
        """The Payment-In form's Received amount (Edit without AutomationId, on the 'Received' label's row)."""
        if not re.fullmatch(r"\d+(\.\d{1,2})?", text or ""):
            raise AutomationStop("INPUT_DENIED", "only a plain amount may be typed into Received")
        if node.ctype != "Edit" or node.aid or node.readonly or not dialog.contains(node) or label.name != "Received" \
                or not dialog.contains(label) or abs((node.rect[1] + node.rect[3] / 2) - (label.rect[1] + label.rect[3] / 2)) > 20:
            raise AutomationStop("INPUT_DENIED", "target is not the Payment-In Received field")
        self._common()
        uia.set_focus(node)
        f = uia.focused_element()
        if f is None or not uia.automation().CompareElements(f.el, node.el):
            raise AutomationStop("FOCUS_MISMATCH", "the Received field does not have the keyboard focus")
        cur = uia.live_value(node) or ""
        if len(cur) > 15 or not re.fullmatch(r"[\d.,]*", cur):
            raise AutomationStop("INPUT_DENIED", "unexpected text in the Received field")
        kb.key("END")
        if cur:
            kb.key("BACKSPACE", len(cur))
        kb.text(text)
        self.count += 1
        self.log("input", f"Payment-In received len={len(text)}")

    def payment_link_dialog(self, node: uia.Node, dialog: uia.Node):
        """Open (LINK PAYMENT) or close without change (CANCEL) the read-only check of the invoice link."""
        self._common()
        if node.ctype != "Button" or node.name not in ("LINK PAYMENT", "CANCEL") or not dialog.contains(node):
            raise AutomationStop("INPUT_DENIED", f"'{node.name}' is not allowed here")
        uia.invoke(node)
        self.count += 1
        self.log("input", f"link dialog {node.name}")

    def esc_close_form(self, dialog: uia.Node):
        """Esc on an UNSAVED Payment-In form (Vyapar then asks to discard)."""
        self._common()
        if dialog.aid != "SalePurchaseFormDialogRef":
            raise AutomationStop("INPUT_DENIED", "no Payment-In form to close")
        kb.key("ESC")
        self.count += 1
        self.log("input", "ESC (close unsaved Payment-In)")

    def commit_payment(self, node: uia.Node, approval):
        """Save on the Payment-In form. Requires a signed, single-use PAYMENT approval for exactly this payment."""
        from .approval import MasterApproval
        if not isinstance(approval, MasterApproval) or approval.kind != "payment":
            raise AutomationStop("APPROVAL_MISSING", "recording a payment needs explicit human approval")
        if node.aid != "submit" or node.ctype != "Button":
            raise AutomationStop("INPUT_DENIED", f"'{node.aid}' is not the Payment-In save button")
        self._common()
        uia.invoke(node)
        self.count += 1
        self.log("input", f"COMMIT payment: invoke submit (approved via {approval.source})")


def norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()
