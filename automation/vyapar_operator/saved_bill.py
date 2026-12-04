"""Saved sale bills in Vyapar's Sale Invoices list: find ONE bill exactly, show its preview, record ONE Payment-In
against it (C06, controls captured live in the test company 2026-12-01).

Evidence used (nothing guessed):
  * navigation  LEFT_NAV_SALE_ACCORDION (expand) -> LEFT_NAV_TXN_TYPE_SALE; search icon
    saleInvoice-tableHeader-searchUtil-searchIcon -> Edit 'Search Transaction' (substring filter only)
  * rows        ag-grid rows; cells in order: date, invoice no, party, type, payment type, amount, balance;
                row menu button Image contextMenuDots-<N> (no keyboard / UIA-pattern route: one proven click)
  * row menu    MenuItems preview, receivePayment, delete, ... (AutomationIds)
  * preview     'Tax Invoice' header with the firm name, 'Bill To:', 'Invoice No.:', 'Date:', Total, Received,
                Balance; close button closeIcon. Never View/Edit; a row double-click (opens Edit) is never used.
  * Payment-In  SalePurchaseFormDialogRef: party locked (salePurchasePartyDropdown, disabled), Payment Type select
                (label = type), 'Balance Due', 'Received' Edit (no id, pre-filled with the full balance),
                'Remaining Balance', LINK PAYMENT (dialog: Ref/Inv No., Linked Amount; CANCEL), submit = Save.
                Opened from a bill's Receive Payment it is already linked to that bill.

Identification is fail-closed: the list search only narrows the list; a row is used only when exactly one row has
the exact invoice number, customer and total, and its preview then shows exactly that firm, number, customer and
total. Saving a payment or deleting a bill needs a signed single-use approval (approval.py) bound to the exact bill
and amount; nothing here can save without it.
"""
from __future__ import annotations

import re
import time
from decimal import Decimal, InvalidOperation

from . import approval as appr
from . import uia
from .safety_guard import AutomationStop, norm

PARTY = "salePurchasePartyDropdown"
SEARCH_ICON = "saleInvoice-tableHeader-searchUtil-searchIcon"
SEARCH_BAR = "saleInvoice-tableHeader-searchUtil-searchBar"
FORM = "SalePurchaseFormDialogRef"
_DATAITEM, _TEXT, _EDIT, _BUTTON, _IMAGE, _MENUITEM = 50029, 50020, 50004, 50000, 50006, 50011


def money(s) -> Decimal | None:
    t = re.sub(r"[₹,\s\xa0]", "", str(s or ""))
    try:
        return Decimal(t).quantize(Decimal("0.01")) if re.fullmatch(r"-?\d+(\.\d+)?", t) else None
    except InvalidOperation:
        return None


def _amt(v) -> Decimal:
    return Decimal(str(round(float(v), 2))).quantize(Decimal("0.01"))


class SavedBills:
    def __init__(self, lb):
        self.lb = lb

    # ------------------------------------------------------------ plumbing
    @property
    def ctl(self):
        return self.lb.ctl

    @property
    def gate(self):
        return self.lb.gate

    def _check(self):
        self.lb.estop.check()
        fg = uia.foreground_hwnd()
        if fg != self.ctl.hwnd and uia.hwnd_pid(fg) not in self.ctl.pids:   # Vyapar's own popups are allowed
            raise AutomationStop("FOREGROUND_CHANGED", "Vyapar is no longer the foreground window")

    def _nodes(self):
        return [n for n in uia.snapshot(self.ctl.root) if n.visible]

    def _wait(self, pred, what, timeout=5.0):
        t0 = time.perf_counter()
        while True:
            self._check()
            r = pred()
            if r:
                return r
            if time.perf_counter() - t0 > timeout:
                raise AutomationStop("TIMEOUT", f"waiting for: {what}")
            time.sleep(0.08)

    def _one(self, nodes, **kw):
        hits = [n for n in nodes if all(getattr(n, k) == v for k, v in kw.items())]
        if len(hits) != 1:
            raise AutomationStop("FIELD_NOT_FOUND", f"{len(hits)} matches for {kw}")
        return hits[0]

    # ------------------------------------------------------------ list
    def ensure_list(self):
        self._check()
        if self.ctl.find_aid(PARTY) is not None:
            raise AutomationStop("PRECONDITION_FAILED", "a Sale form is open; finish or close it first")
        if self.ctl.native_dialogs() or self.ctl.dom_dialogs():
            raise AutomationStop("UNEXPECTED_DIALOG", "a dialog is open in Vyapar")
        nodes = self._nodes()                    # always re-enter the list: it resets the search to closed
        if not any(n.aid == "LEFT_NAV_TXN_TYPE_SALE" for n in nodes):
            self.gate.nav_sale_list(self._one(nodes, aid="LEFT_NAV_SALE_ACCORDION"))
            self._wait(lambda: any(n.aid == "LEFT_NAV_TXN_TYPE_SALE" for n in self._nodes()), "Sale menu")
        self.gate.nav_sale_list(self._one(self._nodes(), aid="LEFT_NAV_TXN_TYPE_SALE"))
        self._wait(lambda: self.ctl.find_aid(SEARCH_ICON) is not None, "Sale Invoices list")
        time.sleep(0.4)

    def _search_edit(self, nodes):
        bar = [n for n in nodes if n.aid == SEARCH_BAR]
        if len(bar) != 1:
            return None
        eds = [n for n in nodes if n.ctype == "Edit" and not n.aid and n.name in ("", "Search Transaction")
               and bar[0].contains(n)]
        return (eds[0], bar[0]) if len(eds) == 1 else None

    def search(self, invoice_no: str):
        self.gate.nav_sale_list(self._one(self._nodes(), aid=SEARCH_ICON))
        ed, bar = self._wait(lambda: self._search_edit(self._nodes()), "list search box")
        self.gate.type_list_search(ed, bar, str(invoice_no))
        self._wait(lambda: uia.live_value(ed) == str(invoice_no), "search text")
        time.sleep(0.5)

    def row_cells(self, img) -> list:
        A = uia.automation()
        w = A.RawViewWalker
        row = img.el
        for _ in range(6):
            row = w.GetParentElement(row)
            if row is None or re.search(r"(^|\s)ag-row(\s|$)", row.CurrentClassName or ""):
                break
        if row is None or not re.search(r"(^|\s)ag-row(\s|$)", row.CurrentClassName or ""):
            raise AutomationStop("FIELD_NOT_FOUND", "row structure not as captured")
        arr = row.FindAllBuildCache(uia.TreeScope_Children, A.CreatePropertyCondition(uia.P_CTYPE, _DATAITEM),
                                    uia._cache)
        return [uia._to_node(i, arr.GetElement(i)).name.strip() for i in range(arr.Length)]

    def find_row(self, target: dict):
        """Exactly one row: invoice number, customer and total equal. Returns the row's menu button node."""
        self.ensure_list()
        self.search(str(target["invoice_no"]))
        prev = {"ids": None}

        def stable():
            ids = tuple(sorted(n.aid for n in self._nodes() if n.ctype == "Image"
                               and re.fullmatch(r"contextMenuDots-\d+", n.aid)))
            ok = ids and ids == prev["ids"]
            prev["ids"] = ids
            return ok
        self._wait(stable, "filtered bill list", 6)
        hits = []
        for img in [n for n in self._nodes() if n.ctype == "Image" and re.fullmatch(r"contextMenuDots-\d+", n.aid)]:
            c = self.row_cells(img)
            if len(c) < 7:
                continue
            if c[1] == str(target["invoice_no"]) and norm(c[2]) == norm(target.get("customer") or "") \
                    and money(c[5]) == _amt(target["total"]):
                hits.append((img, c))
        if len(hits) != 1:
            raise AutomationStop("AMBIGUOUS" if hits else "NOT_FOUND",
                                 f"{len(hits)} list rows match bill {target['invoice_no']} exactly")
        img, cells = hits[0]
        if "sale_id" in target and img.aid != f"contextMenuDots-{int(target['sale_id'])}":
            self.lb.log("evidence", f"row menu id {img.aid} != sale id {target.get('sale_id')}")
        return img, cells

    def _menu(self, img, item: str, approval=None):
        self.gate.open_row_menu(img)
        mi = self._wait(lambda: next((n for n in self._nodes() if n.ctype == "MenuItem" and n.aid == item), None),
                        f"row menu '{item}'")
        self.gate.choose_row_menu(mi, approval)

    # ------------------------------------------------------------ preview (read-only)
    def read_preview(self) -> dict:
        nodes = self._nodes()
        texts = [n.name for n in nodes if n.ctype == "Text"]
        try:
            a = texts.index("Tax Invoice")
            z = len(texts) - 1 - texts[::-1].index("Preview")
        except ValueError:
            raise AutomationStop("READBACK_FAILED", "the invoice preview is not shown")
        t = [x.replace("\xa0", " ").strip() for x in texts[a:z]]

        def after(label, pred=lambda s: bool(s), last=False):
            idx = [i for i, s in enumerate(t) if s == label]
            if not idx:
                return None
            i = idx[-1] if last else idx[0]
            return next((s for s in t[i + 1:i + 6] if s not in (":", "") and pred(s)), None)
        try:
            bill_to = t.index("Bill To:")
        except ValueError:
            raise AutomationStop("READBACK_FAILED", "preview has no 'Bill To:'")
        rec_i = max(i for i, s in enumerate(t) if s == "Received") if "Received" in t else len(t)
        tot = [i for i, s in enumerate(t[:rec_i]) if s == "Total"]
        return {"header": t[:bill_to], "after_bill_to": t[bill_to:bill_to + 8],
                "invoice_no": after("Invoice No.:"), "date": after("Date:"),
                "total": money(next((s for s in t[tot[-1] + 1:tot[-1] + 4] if "₹" in s), None)) if tot else None,
                "received": money(after("Received", lambda s: "₹" in s, last=True)),
                "balance": money(after("Balance", lambda s: "₹" in s, last=True))}

    def check_preview(self, pv: dict, target: dict) -> list:
        bad = []
        if pv["invoice_no"] != str(target["invoice_no"]):
            bad.append(f"invoice no {pv['invoice_no']!r}")
        if norm(target["firm"]) not in [norm(x) for x in pv["header"]]:
            bad.append("firm not shown in the invoice header")
        if norm(target.get("customer") or "") not in [norm(x) for x in pv["after_bill_to"]]:
            bad.append("customer not shown under Bill To")
        if pv["total"] != _amt(target["total"]):
            bad.append(f"total {pv['total']}")
        if "balance" in target and pv["balance"] != _amt(target["balance"]):
            bad.append(f"balance {pv['balance']}")
        return bad

    def _close_preview(self):
        btn = self._one(self._nodes(), aid="closeIcon", ctype="Button")
        self.gate.close_preview(btn)
        self._wait(lambda: not any(n.aid == "closeIcon" for n in self._nodes()), "preview closed")

    def open_preview(self, target: dict, leave_open: bool) -> dict:
        img, cells = self.find_row(target)
        self._menu(img, "preview")
        self._wait(lambda: any(n.aid == "closeIcon" for n in self._nodes()), "invoice preview", 8)
        time.sleep(0.4)
        pv = self.read_preview()
        bad = self.check_preview(pv, target)
        if bad or not leave_open:
            self._close_preview()
        if bad:
            raise AutomationStop("READBACK_MISMATCH", "preview shows " + "; ".join(bad))
        return {"img": img, "cells": cells, "preview": pv}

    # ------------------------------------------------------------ Payment-In
    def _form(self, nodes):
        f = [n for n in nodes if n.aid == FORM]
        return f[0] if len(f) == 1 else None

    def read_payment_form(self) -> dict:
        nodes = self._nodes()
        form = self._form(nodes)
        if form is None or not any(n.ctype == "Text" and n.name == "Payment-In" and form.contains(n) for n in nodes):
            raise AutomationStop("READBACK_FAILED", "the Payment-In form is not shown")
        inside = [n for n in nodes if form.contains(n)]
        party = next((n for n in inside if n.aid == PARTY), None)

        def text_right_of(label):
            lab = next((n for n in inside if n.ctype == "Text" and n.name == label), None)
            if lab is None:
                return None, None
            cy = lab.rect[1] + lab.rect[3] / 2
            same = [n for n in inside if n is not lab and abs(n.rect[1] + n.rect[3] / 2 - cy) <= 20
                    and n.rect[0] > lab.rect[0] + lab.rect[2]]
            return lab, same
        lab_rec, rec_row = text_right_of("Received")
        rec = [n for n in (rec_row or []) if n.ctype == "Edit" and not n.aid]
        _, due_row = text_right_of("Balance Due")
        _, rem_row = text_right_of("Remaining Balance")
        ptype_lab = next((n for n in inside if n.ctype == "Text" and n.name == "Payment Type"), None)
        ptype = [n for n in inside if n.ctype == "Button" and ptype_lab is not None
                 and 0 < n.rect[1] - ptype_lab.rect[1] < 40 and abs(n.rect[0] - ptype_lab.rect[0]) < 40]
        return {"form": form, "received_node": rec[0] if len(rec) == 1 else None, "received_label": lab_rec,
                "party": (party.value if party else None), "party_locked": bool(party and not party.enabled),
                "balance_due": money(next((n.name for n in (due_row or []) if n.ctype == "Text" and money(n.name) is not None), None)),
                "received": money(rec[0].value) if len(rec) == 1 else None,
                "remaining": money(next((n.name for n in (rem_row or []) if n.ctype == "Text" and money(n.name) is not None), None)),
                "payment_type": ptype[0].name if len(ptype) == 1 else None}

    LINK_ROW = re.compile(r"^(\d{2}/\d{2}/\d{4}) Sale (\S+) ([\d,]+\.\d{2}) ([\d,]+\.\d{2}) ([\d,]+\.\d{2})$")

    def read_link(self) -> list:
        """Rows of 'Link Payment to Txns' (date, Sale, ref/inv no, total, balance, linked amount) ->
        [(ref/inv no, linked amount)]."""
        out = []
        for n in self._nodes():
            m = self.LINK_ROW.match(n.name.replace(" ", " ").strip()) if n.ctype in ("50029", "DataItem") else None
            if m:
                out.append((m.group(2), money(m.group(5))))
        return out

    def discard_payment_form(self):
        nodes = self._nodes()
        form = self._form(nodes)
        if form is None:
            return
        self.gate.esc_close_form(form)
        prompt = self._wait(lambda: next((n for n in self._nodes() if n.ctype == "Button" and n.name == "Ok") if any(
            "Current changes will be discarded" in n.name for n in self._nodes()) else None, None),
            "discard prompt", 4)
        self.gate.discard_master(prompt, "prompt")
        self._wait(lambda: self._form(self._nodes()) is None, "Payment-In closed", 4)

    def record_payment(self, target: dict, amount, payment_type: str, approve) -> dict:
        """ONE Payment-In of `amount` against exactly this bill. `approve(preview) -> approval file` is called only
        with the form fully read back; Save needs the signed single-use PAYMENT approval for exactly these values."""
        amount = _amt(amount)
        if payment_type != "Cash":
            raise AutomationStop("INPUT_DENIED", "only Cash payments are supported")
        if not (Decimal("0") < amount <= _amt(target["balance"])):
            raise AutomationStop("INVALID_INPUT", "payment must be more than 0 and at most the balance")
        got = self.open_preview(target, leave_open=False)
        self._menu(got["img"], "receivePayment")
        self._wait(lambda: self._form(self._nodes()) is not None, "Payment-In form", 8)
        time.sleep(0.5)
        try:
            f = self.read_payment_form()
            bad = []
            if norm(f["party"] or "") != norm(target.get("customer") or "") or not f["party_locked"]:
                bad.append(f"party {f['party']!r}")
            if f["balance_due"] != _amt(target["balance"]):
                bad.append(f"balance due {f['balance_due']}")
            if f["payment_type"] != payment_type:
                bad.append(f"payment type {f['payment_type']!r}")
            if f["received_node"] is None:
                bad.append("Received field not found")
            if bad:
                raise AutomationStop("READBACK_MISMATCH", "Payment-In shows " + "; ".join(bad))
            txt = format(amount.normalize(), "f") if amount == amount.to_integral() else format(amount, "f")
            self.gate.set_payment_received(f["received_node"], f["form"], f["received_label"], txt)
            time.sleep(0.4)
            f = self.read_payment_form()
            if f["received"] != amount or f["remaining"] != _amt(target["balance"]) - amount:
                raise AutomationStop("READBACK_MISMATCH", f"Received reads {f['received']}, remaining {f['remaining']}")
            link_btn = self._one([n for n in self._nodes() if f["form"].contains(n)], ctype="Button", name="LINK PAYMENT")
            self.gate.payment_link_dialog(link_btn, f["form"])
            self._wait(lambda: any(n.aid == "paymentLinkCashReceived" for n in self._nodes()), "link dialog")
            time.sleep(0.4)
            links = [x for x in self.read_link() if x[1]]
            link_rec = money(next((n.value for n in self._nodes() if n.aid == "paymentLinkCashReceived"), None))
            cancel = self._one(self._nodes(), ctype="Button", name="CANCEL")
            self.gate.payment_link_dialog(cancel, f["form"])
            self._wait(lambda: not any(n.aid == "paymentLinkCashReceived" for n in self._nodes()), "link dialog closed")
            if links != [(str(target["invoice_no"]), amount)] or link_rec != amount:
                raise AutomationStop("READBACK_MISMATCH", f"link shows {links} / received {link_rec}")
            f = self.read_payment_form()
            if f["received"] != amount:
                raise AutomationStop("READBACK_MISMATCH", "Received changed after the link check")
            preview = {"invoice_no": str(target["invoice_no"]), "firm": target["firm"], "party": f["party"],
                       "balance_due": str(f["balance_due"]), "received": str(f["received"]),
                       "remaining": str(f["remaining"]), "payment_type": f["payment_type"],
                       "linked": [[a, str(b)] for a, b in links]}
            path = approve(preview)
            ap = appr.verify(path, "payment", appr.payment_request(target, amount, payment_type))
            if ap.preview_fp != appr.fingerprint(preview):
                raise AutomationStop("PREVIEW_CHANGED", "the form is not what was approved")
            appr.consume(path)
            submit = self._one([n for n in self._nodes() if f["form"].contains(n)], aid="submit", ctype="Button")
        except Exception:
            try:
                self.discard_payment_form()
            except Exception as e2:
                self.lb.log("discard", f"Payment-In discard failed: {e2}")
            raise
        self.gate.commit_payment(submit, ap)
        self._wait(lambda: self._form(self._nodes()) is None, "Payment-In saved and closed", 10)
        return {"done": True, "preview": preview}
