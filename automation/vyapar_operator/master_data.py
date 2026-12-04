"""Create EXISTING-record-safe master data: Add Party / Add Item.

  prepare(kind, spec) -> opens a BLANK form (ALT+N / ALT+A), fills ONLY the given fields, waits for Vyapar's own
                         reactions (GSTIN auto state/type + online verification), reads every field back and returns
                         a preview + fingerprint. NOTHING is saved; the form stays open for the human to inspect.
  commit(kind, spec, approval_file) -> verifies the human approval, re-reads the open form, requires it to equal the
                         approved preview exactly, presses that form's Save once, waits for it to close and proves the
                         creation in the company file (count +1, exact name).
  discard(kind)       -> closes the unsaved form.

Live evidence (2026-11-25, Vyapar 37.1.0): ALT+N opens Add Party (partyName, gstin, phoneNo, gstTypeDropDown,
search-box-stateDropDown, saveBtn). Typing a GSTIN sets GST type + State immediately and shows
'We could not verify GSTIN' after ~1.5-4 s when Vyapar's online check fails. ALT+A opens Add Item (itemName,
itemHSN, 'Select Unit' -> itemBaseUnit + itemUnitSave, itemSalePrice, itemSalePriceTax, itemTaxRate options
'GST@5%'..., saveItemBtn). Open pickers hide the rest of the form from UIA.
"""
from __future__ import annotations

import json
import os
import re
import time

from . import approval as appr
from . import db_audit, uia
from .safety_guard import AutomationStop, EmergencyStop, InputGate
from .vyapar_controller import VyaparController

TAX_OPTIONS = ["None", "Exempt"] + [f"{p}GST@{r}%" for r in ("0", "0.25", "3", "5", "12", "18", "28", "40") for p in ("", "I")]
UNREGISTERED = "Unregistered/Consumer"
UNIT_RE = re.compile(r"^(?P<full>.+) \((?P<short>[A-Za-z]+)\)$")


def _guard():
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "test_guard.json")
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def validate_spec(kind: str, spec: dict) -> dict:
    if kind == "party":
        name = (spec.get("name") or "").strip()
        if not name or len(name) > 80 or any(c in name for c in "\r\n\t"):
            raise AutomationStop("INVALID_INPUT", "party name is required")
        g = (spec.get("gstin") or "").strip().upper() or None
        if g and not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", g):
            raise AutomationStop("INVALID_INPUT", "GSTIN format is wrong")
        ph = (spec.get("phone") or "").strip() or None
        if ph and not re.fullmatch(r"\d{10}", ph):
            raise AutomationStop("INVALID_INPUT", "phone must be 10 digits")
        address = (spec.get("address") or "").strip() or None
        if address and (len(address) > 200 or any(c in address for c in "\r\n\t")):
            raise AutomationStop("INVALID_INPUT", "address must be one line of at most 200 characters")
        no_gst = bool(spec.get("no_gst"))
        if g and no_gst:
            raise AutomationStop("INVALID_INPUT", "both a GSTIN and 'no GST' were given")
        if not g and not no_gst:
            raise AutomationStop("INVALID_INPUT", "GST status not stated: give a GSTIN or an explicit no-GST answer")
        return {"name": name, "gstin": g, "phone": ph, "no_gst": no_gst, "address": address}
    if kind == "item":
        name = (spec.get("name") or "").strip()
        if not name or len(name) > 80 or any(c in name for c in "\r\n\t"):
            raise AutomationStop("INVALID_INPUT", "item name is required")
        hsn = (spec.get("hsn") or "").strip() or None
        if hsn and not re.fullmatch(r"\d{4}|\d{6}|\d{8}", hsn):
            raise AutomationStop("INVALID_INPUT", "HSN must be 4, 6 or 8 digits")
        tax = spec.get("tax")
        if tax not in TAX_OPTIONS:
            raise AutomationStop("INVALID_INPUT", f"tax must be one of {TAX_OPTIONS}")
        price = spec.get("price")
        if not (isinstance(price, (int, float)) and price > 0):
            raise AutomationStop("INVALID_INPUT", "selling price must be > 0")
        pt = spec.get("price_includes_tax")
        if tax not in ("None", "Exempt") and not str(tax).endswith("@0%") and pt not in (True, False):
            raise AutomationStop("INVALID_INPUT", "say whether the price is with or without tax")
        unit = spec.get("unit")
        if not unit or not UNIT_RE.match(unit):
            raise AutomationStop("INVALID_INPUT", "unit must be a Vyapar unit like 'PIECES (Pcs)'")
        return {"name": name, "hsn": hsn, "tax": tax, "price": price, "price_includes_tax": bool(pt), "unit": unit}
    raise AutomationStop("INVALID_INPUT", f"unknown kind {kind}")


class MasterRun:
    def __init__(self, kind: str, spec: dict, log=print):
        self.kind = kind
        self.spec = validate_spec(kind, spec)
        self.log = log
        self.result: dict = {"kind": kind, "spec": self.spec}

    # ------------------------------------------------------------ plumbing
    def _setup(self, estop):
        ctl = VyaparController(self.log).detect()
        ctl.bring_to_front()
        gate = InputGate(estop, ctl.hwnd, ctl.pids, self.log)
        return ctl, gate

    def _form_open(self, ctl) -> bool:
        return ctl.find_aid("partyName" if self.kind == "party" else "itemName") is not None

    def _type(self, ctl, gate, estop, aid, text):
        n = ctl.node(aid)
        if n is None:
            raise AutomationStop("FIELD_NOT_FOUND", aid)
        if n.value:
            raise AutomationStop("FIELD_NOT_EMPTY", f"{aid} already has a value")
        gate.focus(n)
        ctl.wait_fast(lambda: ctl.focus_aid() == aid, f"focus {aid}", 2, estop=estop, safe=False)
        gate.type_text(aid, text)
        ctl.wait_fast(lambda: (ctl.val(aid) or "") == text, f"{aid} read-back", 3, estop=estop, safe=False)

    def _check_window(self, ctl, estop):
        estop.check()
        if not ctl.is_foreground():
            raise AutomationStop("FOREGROUND_CHANGED", "Vyapar is no longer the foreground window")
        nd = ctl.native_dialogs()
        if nd:
            raise AutomationStop("UNEXPECTED_DIALOG", nd[0])

    @staticmethod
    def _address_view(nodes):
        forms = [n for n in nodes if n.ctype == "Group" and n.cls.startswith("billingAddressDiv") and n.visible]
        if len(forms) != 1:
            return None
        form = forms[0]
        boxes = [n for n in nodes if n.ctype == "Group" and n.cls.startswith("userAddressContainer")
                 and n.visible and form.contains(n)]
        if len(boxes) != 1:
            return None
        box = boxes[0]
        edits = [n for n in nodes if n.ctype == "Edit" and n.aid == "" and n.visible and box.contains(n)]
        saves = [n for n in nodes if n.ctype == "Button" and n.aid == "" and n.name == "Save billing address"
                 and n.visible and form.contains(n)]
        if len(edits) > 1 or len(saves) > 1:
            return None
        return {"form": form, "box": box, "edit": edits[0] if edits else None,
                "save": saves[0] if saves else None}

    @staticmethod
    def _address_focused(edit, form) -> bool:
        f = uia.focused_element()
        return bool(f is not None and f.ctype == "Edit" and f.aid == "" and f.rect == edit.rect and form.contains(f))

    def _address_value(self, ctl):
        v = self._address_view(ctl.observe().nodes)
        return (v["edit"].value or "").strip() if v and v["edit"] else None

    def _address_applied(self, ctl) -> bool:
        v = self._address_view(ctl.observe().nodes)
        return bool(v and (v["edit"] is None or (v["save"] is not None and not v["save"].enabled)))

    # ------------------------------------------------------------ preview (read-back)
    def read_preview(self, ctl) -> dict:
        if self.kind == "party":
            title = ctl.node("add-edit-party-dialog-title")
            o = ctl.observe()
            note = [n.name for n in o.nodes if n.ctype == "Text" and "verify" in n.name.lower() and n.rect[2] > 0]
            req = [n.name.rstrip(" *").strip() for n in o.nodes if n.ctype == "Text" and n.rect[2] > 0
                   and n.name.strip().endswith("*")]
            addr = self._address_view(o.nodes)
            return {"form": title.name if title else None, "required_fields": req,
                    "name": ctl.val("partyName"), "gstin": ctl.val("gstin"),
                    "phone": ctl.val("phoneNo"), "gst_type": ctl.val("gstTypeDropDown"),
                    "state": ctl.val("search-box-stateDropDown"), "gstin_check": note[0] if note else None,
                    "address": (addr["edit"].value or "").strip() if addr and addr["edit"] else None}
        tr = ctl.node("itemTaxRate")
        sp = ctl.node("itemSalePriceTax")
        o = ctl.observe()
        # the chosen unit is shown as a short code ('PCS') in a Text right under the 'Select Unit' button
        unit = None
        btn = [n for n in o.nodes if n.ctype == "Button" and n.name == "Select Unit" and n.rect[2] > 0]
        if len(btn) == 1:
            bx, by, bw, bh = btn[0].rect
            under = [n for n in o.nodes if n.ctype == "Text" and n.rect[2] > 0 and n.name.strip()
                     and bx <= n.rect[0] <= bx + bw and by + bh - 2 <= n.rect[1] <= by + bh + 20]
            unit = under[0].name.strip() if len(under) == 1 else None
        title = [n.name for n in o.nodes if n.ctype == "Text" and n.name in ("Add Item", "Edit Item")]
        return {"form": title[0] if title else None, "name": ctl.val("itemName"), "hsn": ctl.val("itemHSN"),
                "unit": unit, "price": ctl.val("itemSalePrice"),
                "price_tax_mode": sp.name if sp else None,
                "tax": (tr.name.replace("Tax Rate ", "", 1) if tr else None)}

    # ------------------------------------------------------------ prepare
    def prepare(self, inline: bool = False, row: int | None = None) -> dict:
        """inline=False: no Sale form may be open; ALT+N / ALT+A opens the blank form.
        inline=True: a Sale bill is open and must be KEPT. Alt+N/Alt+A there would discard it (seen live
        2026-11-26), so the form is opened from the bill's own field: the name is typed into the customer field
        (party) or into the EMPTY item field of `row` (item) and Vyapar's 'Add Party' / 'Add Item' row is chosen."""
        estop = EmergencyStop().start()
        self.inline, self.row = inline, row
        try:
            ctl, gate = self._setup(estop)
            self._check_window(ctl, estop)
            o = ctl.observe()
            if inline:
                if not o.sale_open or o.dialogs or ctl.find_aid("partyName") or ctl.find_aid("itemName"):
                    raise AutomationStop("PRECONDITION_FAILED", "inline creation needs the Sale form open with no "
                                                                "other form or dialog")
                self._open_inline(ctl, gate, estop, row)
            else:
                if o.sale_open or o.dialogs or ctl.find_aid("partyName") or ctl.find_aid("itemName"):
                    raise AutomationStop("PRECONDITION_FAILED", "close the open form/dialog in Vyapar first "
                                                                "(a Sale form or another dialog is open)")
                gate.open_master_shortcut(self.kind)
            ctl.wait_fast(lambda: self._form_open(ctl), f"blank Add {self.kind} form", 5, estop=estop, safe=False)
            if self.kind == "party":
                self._prepare_party(ctl, gate, estop)
            else:
                self._prepare_item(ctl, gate, estop)
            self._check_window(ctl, estop)
            prev = self.read_preview(ctl)
            self._compare(prev)
            self.result.update(state="READY_FOR_APPROVAL", preview=prev, preview_fp=appr.fingerprint(prev),
                               request_fp=appr.fingerprint(self.spec))
            self.log("done", f"Add {self.kind} form filled and read back; NOT saved. Waiting for human approval.")
        except AutomationStop as e:
            self.result.update(state="FAILED", error={"code": e.code, "detail": e.detail})
            self.log("STOP", f"{e.code}: {e.detail}")
        finally:
            estop.close()
        return self.result

    def _open_inline(self, ctl, gate, estop, row):
        aid = "salePurchasePartyDropdown" if self.kind == "party" else f"salePurchaseItemDropdown{row}"
        if self.kind == "item" and row is None:
            raise AutomationStop("INVALID_INPUT", "inline item creation needs the target row")
        node = ctl.node(aid)
        if node is None:
            raise AutomationStop("FIELD_NOT_FOUND", aid)
        cur = node.value or ""
        if self.kind == "item" and (cur or ctl.val(f"qty{row}")):
            raise AutomationStop("FIELD_NOT_EMPTY", f"row {row} is not empty")
        # A row that Vyapar has just created (add-row button) opens with ITS item suggestion list already open; UIA
        # then reports the highlighted suggestion row as focused (aria-activedescendant), not the field, while typing
        # still goes into the field. Requiring focus_aid() == aid here timed out (live 2026-11-27, 'Woollen Cap' on a
        # new row 1/2; 'Silk Stole'/'Wool Shawl' worked only because their blank row already existed). Use the same
        # focus rule as normal item selection: the field itself, or a row of the field's OWN list (verified by its
        # 'Add Item' row) - nothing else.
        from ._autosuggest import ensure_focus, own_list_rows
        ensure_focus(ctl, gate, estop, aid)
        if cur:
            gate.clear_field(aid, len(cur))
            ctl.wait_fast(lambda: not (ctl.val(aid) or ""), f"{aid} cleared", 2, estop=estop, safe=False)
        gate.type_text(aid, self.spec["name"], own_list_rows(ctl, aid))
        ctl.wait_fast(lambda: (ctl.val(aid) or "") == self.spec["name"], f"{aid} read-back", 3, estop=estop, safe=False)
        last = [None]

        def add_rows():      # the list must be stable on two reads and carry exactly one 'Add' row
            rows = ctl.suggestions(with_texts=True)
            sig = tuple((r.aid, r.highlighted) for r in rows)
            ok = rows and sig == last[0] and len([r for r in rows if r.is_add_row]) == 1
            last[0] = sig
            return rows if ok else None

        rows = ctl.wait_fast(add_rows, f"'Add {self.kind}' row offered", 3, estop=estop, safe=False)
        add = [r for r in rows if r.is_add_row][0]
        for _ in range(len(rows) + 1):
            hl = [r for r in rows if r.highlighted]
            if len(hl) == 1 and hl[0].aid == add.aid:
                break
            before = tuple(r.aid for r in hl)
            gate.key_down(aid, {r.aid for r in rows})
            rows = ctl.wait_fast(lambda: (lambda cur: cur if tuple(r.aid for r in cur if r.highlighted) != before
                                          else None)(ctl.suggestions(with_texts=True)), "highlight moved", 2,
                                 estop=estop, safe=False)
        else:
            raise AutomationStop("HIGHLIGHT_NOT_REACHED", f"'Add {self.kind}' row never highlighted")
        gate.enter_on_add_row(aid, self.kind, lambda: ctl.suggestions(with_texts=True))

    def sale_after(self, ctl) -> dict:
        """Inline mode: what the bill shows after the Add form closed (Vyapar may put the new record into it)."""
        out = {"customer": ctl.val("salePurchasePartyDropdown")}
        if self.row is not None:
            out.update(row=self.row, item=ctl.val(f"salePurchaseItemDropdown{self.row}"), qty=ctl.val(f"qty{self.row}"),
                       rate=ctl.val(f"priceUnit{self.row}"))
        return out

    def _prepare_party(self, ctl, gate, estop):
        sp = self.spec
        if ctl.node("add-edit-party-dialog-title").name != "Add Party":
            raise AutomationStop("UNEXPECTED_DIALOG", "the party form is not 'Add Party' (an existing party is open?)")
        self._type(ctl, gate, estop, "partyName", sp["name"])
        if sp["gstin"]:
            self._type(ctl, gate, estop, "gstin", sp["gstin"])
            # Vyapar derives GST type + state at once and runs its own online check (result text after 1.5-4 s)
            ctl.wait_fast(lambda: bool(ctl.val("search-box-stateDropDown")), "state derived from GSTIN", 3,
                          estop=estop, safe=False)
            t0 = time.time()
            res = None
            while time.time() - t0 < 8:
                o = ctl.observe()
                txt = [n.name for n in o.nodes if n.ctype == "Text" and n.rect[2] > 0 and "verif" in n.name.lower()]
                if txt:
                    res = txt[0]
                    break
                time.sleep(0.25)
            self.result["gstin_online_check"] = res or "no verification message shown within 8 s"
        if sp["no_gst"]:
            # Vyapar's options (live): Unregistered/Consumer | Registered Business - Regular | ... - Composition.
            # Read the actual value; select the exact option only if it differs; verified again in _compare.
            if ctl.val("gstTypeDropDown") != UNREGISTERED:
                self._pick(ctl, gate, estop, "gstTypeDropDown", UNREGISTERED)
            self.result["gst_type_read_back"] = ctl.val("gstTypeDropDown")
        if sp["phone"]:
            self._type(ctl, gate, estop, "phoneNo", sp["phone"])
        if sp["address"]:
            addr = self._address_view(ctl.observe().nodes)
            if not addr or addr["edit"] is None:
                raise AutomationStop("FIELD_NOT_FOUND", "Add Party billing address field")
            if (addr["edit"].value or "").strip():
                raise AutomationStop("FIELD_NOT_EMPTY", "the billing address field already has a value")
            gate.focus_address(addr["edit"], addr["form"])
            ctl.wait_fast(lambda: self._address_focused(addr["edit"], addr["form"]), "focus billing address", 2,
                          estop=estop, safe=False)
            gate.type_address(addr["edit"], addr["form"], sp["address"])
            ctl.wait_fast(lambda: self._address_value(ctl) == sp["address"], "billing address read-back", 3,
                          estop=estop, safe=False)
            save = ctl.wait_fast(lambda: (lambda v: v["save"] if v and v["save"] and v["save"].enabled else None)
                                 (self._address_view(ctl.observe().nodes)), "'Save billing address' ready", 3,
                                 estop=estop, safe=False)
            gate.save_address(save, addr["form"])
            ctl.wait_fast(lambda: self._address_applied(ctl), "billing address applied", 3, estop=estop, safe=False)
            self.result["address_saved"] = True

    @staticmethod
    def _rows(ctl):
        return [n for n in ctl.observe().nodes if n.ctype == "ListItem" and n.rect[2] > 0]

    def _pick(self, ctl, gate, estop, picker_aid, option_text):
        node = ctl.node(picker_aid)
        if node is None:
            raise AutomationStop("FIELD_NOT_FOUND", picker_aid)
        base = {(n.name, n.rect) for n in self._rows(ctl)}     # e.g. the left menu's own list rows
        gate.expand_picker(node)
        last = [None]

        def opts():   # only rows that appeared after opening, and the same on two consecutive reads
            new = [n for n in self._rows(ctl) if (n.name, n.rect) not in base]
            sig = tuple(n.name for n in new)
            ok = bool(new) and sig == last[0]
            last[0] = sig
            return new if ok else None

        rows = ctl.wait_fast(opts, f"{picker_aid} options", 3, estop=estop, safe=False)
        hit = [n for n in rows if n.name == option_text]
        if len(hit) != 1:
            raise AutomationStop("OPTION_NOT_FOUND", f"'{option_text}' not offered by {picker_aid} "
                                                     f"({len(hit)} matches among {len(rows)} options)")
        gate.choose_option(hit[0], option_text)
        is_open = lambda: bool([n for n in self._rows(ctl) if (n.name, n.rect) not in base])
        try:
            ctl.wait_fast(lambda: not is_open(), f"{picker_aid} closed", 1.0, estop=estop, safe=False)
        except AutomationStop as e:
            if e.code != "TIMEOUT":
                raise
            # seen live: Invoke selects the row but MUI leaves the list open -> close it (Esc keeps the value)
            gate.close_picker()
            ctl.wait_fast(lambda: not is_open(), f"{picker_aid} closed", 2, estop=estop, safe=False)
        shown = self._picker_value(ctl, picker_aid)
        if shown != option_text:
            raise AutomationStop("READBACK_MISMATCH", f"{picker_aid} shows {shown!r} after choosing {option_text!r}")

    @staticmethod
    def _picker_value(ctl, aid):
        n = ctl.node(aid)
        if n is None:
            return None
        if n.ctype == "ComboBox":
            return n.value
        return {"itemTaxRate": n.name.replace("Tax Rate ", "", 1)}.get(aid, n.name)

    def _prepare_item(self, ctl, gate, estop):
        sp = self.spec
        pre = ctl.val("itemName") or ""
        if pre and pre != sp["name"]:          # inline: Vyapar pre-fills the name typed in the bill's item field
            gate.focus(ctl.node("itemName"))
            ctl.wait_fast(lambda: ctl.focus_aid() == "itemName", "focus itemName", 2, estop=estop, safe=False)
            gate.clear_field("itemName", len(pre))
            ctl.wait_fast(lambda: not (ctl.val("itemName") or ""), "itemName cleared", 2, estop=estop, safe=False)
            pre = ""
        if pre != sp["name"]:
            self._type(ctl, gate, estop, "itemName", sp["name"])
        if sp["hsn"]:
            self._type(ctl, gate, estop, "itemHSN", sp["hsn"])
            ctl.wait_fast(lambda: not ctl.suggestions(), "no HSN suggestion list", 1.5, estop=estop, safe=False) \
                if ctl.suggestions() else None
        # unit: 'Select Unit' -> base unit option -> unit dialog SAVE (applies to this form only)
        o = ctl.observe()
        btn = [n for n in o.nodes if n.ctype == "Button" and n.name == "Select Unit" and n.rect[2] > 0]
        if len(btn) != 1:
            raise AutomationStop("FIELD_NOT_FOUND", "Select Unit button")
        gate.invoke_form_button(btn[0])
        ctl.wait_fast(lambda: ctl.find_aid("itemBaseUnit") is not None, "unit dialog", 3, estop=estop, safe=False)
        self._pick(ctl, gate, estop, "itemBaseUnit", sp["unit"])
        ctl.wait_fast(lambda: ctl.val("itemBaseUnit") == sp["unit"] or ctl.val("itemBaseUnit") == UNIT_RE.match(sp["unit"]).group("full"),
                      "base unit read-back", 3, estop=estop, safe=False)
        self.result["unit_dialog_value"] = ctl.val("itemBaseUnit")
        gate.invoke_form_button(ctl.node("itemUnitSave"))
        ctl.wait_fast(lambda: ctl.find_aid("itemBaseUnit") is None, "unit dialog closed", 3, estop=estop, safe=False)
        # price, price-with/without-tax, tax rate
        self._type(ctl, gate, estop, "itemSalePrice", _num(sp["price"]))
        mode = "With Tax" if sp["price_includes_tax"] else "Without Tax"
        if ctl.node("itemSalePriceTax").name != mode:
            self._pick(ctl, gate, estop, "itemSalePriceTax", mode)
        if sp["tax"] != "None":
            self._pick(ctl, gate, estop, "itemTaxRate", sp["tax"])

    def _compare(self, prev: dict):
        sp = self.spec
        bad = []
        if self.kind == "party":
            if prev.get("form") != "Add Party":
                bad.append("form is not 'Add Party'")
            if prev.get("name") != sp["name"]:
                bad.append(f"name reads {prev.get('name')!r}")
            if (prev.get("gstin") or None) != sp["gstin"]:
                bad.append(f"GSTIN reads {prev.get('gstin')!r}")
            if (prev.get("phone") or None) != sp["phone"]:
                bad.append(f"phone reads {prev.get('phone')!r}")
            if (prev.get("address") or None) != sp["address"]:
                bad.append("address does not read back as entered")
            if sp["no_gst"] and prev.get("gst_type") != UNREGISTERED:
                bad.append(f"GST type reads {prev.get('gst_type')!r}, expected {UNREGISTERED!r}")
            # inline: the Sale form behind the panel shows a lone '*' (Customer) -> empty label, ignore it
            extra = [r for r in prev.get("required_fields") or [] if r and r.lower() not in ("party name", "customer")]
            if extra:
                raise AutomationStop("REQUIRED_FIELD_MISSING", "Vyapar marks these fields required: " + ", ".join(extra))
        else:
            if prev.get("form") != "Add Item":
                bad.append(f"form is {prev.get('form')!r}, not 'Add Item'")
            if prev.get("name") != sp["name"]:
                bad.append(f"name reads {prev.get('name')!r}")
            if (prev.get("hsn") or None) != sp["hsn"]:
                bad.append(f"HSN reads {prev.get('hsn')!r}")
            if (prev.get("unit") or "").lower() != UNIT_RE.match(sp["unit"]).group("short").lower():
                bad.append(f"unit reads {prev.get('unit')!r}")
            try:
                if abs(float(prev.get("price") or "nan") - float(sp["price"])) > 0.005:
                    bad.append(f"price reads {prev.get('price')!r}")
            except ValueError:
                bad.append(f"price reads {prev.get('price')!r}")
            if prev.get("tax") != sp["tax"]:
                bad.append(f"tax reads {prev.get('tax')!r}")
            if prev.get("price_tax_mode") != ("With Tax" if sp["price_includes_tax"] else "Without Tax"):
                bad.append(f"price mode reads {prev.get('price_tax_mode')!r}")
        if bad:
            raise AutomationStop("READBACK_MISMATCH", "; ".join(bad))

    # ------------------------------------------------------------ commit
    def commit(self, approval_file: str) -> dict:
        estop = EmergencyStop().start()
        guard = _guard()
        before = db_audit.snapshot(guard.get("company_file"))
        try:
            ap = appr.verify(approval_file, self.kind, self.spec)
            ctl, gate = self._setup(estop)
            self._check_window(ctl, estop)
            if not self._form_open(ctl):
                raise AutomationStop("PRECONDITION_FAILED", f"the Add {self.kind} form is no longer open")
            prev = self.read_preview(ctl)
            self._compare(prev)
            if appr.fingerprint(prev) != ap.preview_fp:
                raise AutomationStop("PREVIEW_CHANGED", "the form no longer shows exactly what was approved")
            if "error" in (before or {}) or not before:
                raise AutomationStop("AUDIT_UNAVAILABLE", "cannot read the company file to prove the creation")
            appr.consume(approval_file)  # single use, even if the save below fails
            gate.commit_master(ctl.node(appr_button(self.kind)), ap)
            ctl.wait_fast(lambda: not self._form_open(ctl), "form closed after save", 8, estop=estop, safe=False)
            after = db_audit.snapshot(guard.get("company_file"))
            key = "parties" if self.kind == "party" else "items"
            proof = self._prove(guard.get("company_file"), before, after, key)
            self.result.update(state="CREATED", preview=prev, proof=proof)
            if getattr(self, "inline", False):
                time.sleep(0.3)
                self.result["sale_after"] = self.sale_after(ctl)
            self.log("done", f"{self.kind} '{self.spec['name']}' created and proven in the company file")
        except AutomationStop as e:
            self.result.update(state="FAILED", error={"code": e.code, "detail": e.detail})
            self.log("STOP", f"{e.code}: {e.detail}")
        finally:
            estop.close()
            self.result["db_audit"] = db_audit.diff(before, db_audit.snapshot(guard.get("company_file")))
        return self.result

    def _prove(self, path, before, after, key):
        import sqlite3
        if after[key][0] != before[key][0] + 1:
            raise AutomationStop("CREATION_NOT_PROVEN", f"{key} count {before[key][0]} -> {after[key][0]}")
        con = sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True)
        try:
            if key == "parties":
                row = con.execute("select name_id, full_name, coalesce(name_gstin_number,''), name_state "
                                  "from kb_names where name_id > ? order by name_id", (before[key][1],)).fetchall()
            else:
                row = con.execute("select item_id, item_name, coalesce(item_hsn_sac_code,''), item_sale_unit_price, "
                                  "item_tax_id from kb_items where item_id > ? order by item_id",
                                  (before[key][1],)).fetchall()
        finally:
            con.close()
        if len(row) != 1 or row[0][1] != self.spec["name"]:
            raise AutomationStop("CREATION_NOT_PROVEN", f"new row(s) {row} do not match '{self.spec['name']}'")
        return {"new_row": list(row[0]), "counts_before": before, "counts_after": after}

    # ------------------------------------------------------------ discard
    def discard(self) -> dict:
        estop = EmergencyStop().start()
        try:
            ctl, gate = self._setup(estop)
            if not self._form_open(ctl):
                gate.close_picker()          # an open picker hides the form from UIA
                time.sleep(0.4)
            if not self._form_open(ctl):
                self.result.update(state="NOTHING_OPEN")
                return self.result
            if ctl.find_aid("itemBaseUnit") is not None:   # unit dialog open: close it first (no change applied)
                o = ctl.observe()
                cl = [n for n in o.nodes if n.ctype == "Button" and n.name == "Close" and n.rect[2] > 0]
                if len(cl) == 1:
                    gate.discard_master(cl[0], "unitdialog")
                    ctl.wait_fast(lambda: ctl.find_aid("itemBaseUnit") is None, "unit dialog closed", 3,
                                  estop=estop, safe=False)
            if self.kind == "party":
                gate.discard_master(ctl.node("close"), "party")
            else:
                gate.discard_master(ctl.node("formCloseIcon"), "item")

            def prompt_ok():
                o = ctl.observe()
                if "discarded" not in " ".join(n.name for n in o.nodes if n.ctype == "Text").lower():
                    return None
                b = [n for n in o.nodes if n.ctype == "Button" and n.name == "Ok" and n.rect[2] > 0]
                return b[0] if len(b) == 1 else None

            t0 = time.time()
            while self._form_open(ctl) and time.time() - t0 < 4:
                b = prompt_ok()
                if b is not None:
                    gate.discard_master(b, "prompt")
                    break
                time.sleep(0.1)
            ctl.wait_fast(lambda: not self._form_open(ctl), "form closed", 4, estop=estop, safe=False)
            self.result.update(state="DISCARDED")
        except AutomationStop as e:
            self.result.update(state="FAILED", error={"code": e.code, "detail": e.detail})
        finally:
            estop.close()
        return self.result


def appr_button(kind):
    from .safety_guard import COMMIT_IDS
    return COMMIT_IDS[kind]


def _num(x) -> str:
    s = f"{float(x):.2f}".rstrip("0").rstrip(".")
    return s
