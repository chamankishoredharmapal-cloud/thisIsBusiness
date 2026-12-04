"""Offline tests of the saved-bill engine (saved_bill.py) and its InputGate methods - no Vyapar, no input sent.

    E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe -X utf8 test\\test_saved_bill_offline.py

The screens are synthetic copies of the structure captured live (2026-12-01, test company): the invoice preview's
text order, the Payment-In form layout and the link dialog rows. Values are invented. Proves the parsers, the
fail-closed comparisons, and that record_payment can only press Save with a signed PAYMENT approval for exactly the
form it read back - and discards the unsaved form on every refusal.
"""
import os
import sys
import tempfile
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
os.environ.setdefault("VV_STATE_DIR", tempfile.mkdtemp(prefix="vv_state_"))   # never the real protected state

from vyapar_operator import approval as appr  # noqa: E402
from vyapar_operator import safety_guard as SG  # noqa: E402
from vyapar_operator import uia  # noqa: E402
from vyapar_operator.safety_guard import AutomationStop  # noqa: E402
from vyapar_operator.saved_bill import SavedBills, money  # noqa: E402

ok = bad = 0


def check(name, cond, info=""):
    global ok, bad
    ok += bool(cond)
    bad += not cond
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"   -> {info}"))


def code(fn):
    try:
        fn()
    except AutomationStop as e:
        return e.code
    return "NO_STOP"


def N(name="", ctype="Text", aid="", rect=(0, 0, 10, 10), value=None, enabled=True, readonly=None, cls=""):
    return uia.Node(idx=0, aid=aid, name=name, ctype=ctype, cls=cls, rect=rect, focus=False, enabled=enabled,
                    value=value, readonly=readonly, toggle=None, offscreen=False, pid=1)


TARGET = {"sale_id": 21, "invoice_no": "7", "firm": "ranilu", "customer": "VT Test Customer", "total": 1050.0,
          "balance": 1050.0, "paid": 0.0}


def preview_nodes(firm="ranilu", inv="7", cust="VT Test Customer", total="₹ 1,050.00", received="₹ 0.00",
                  balance="₹ 1,050.00"):
    t = ["Sale Invoices", "7", "Tax Invoice", "Tax Invoice", firm, "Some Street", "Bill To:", "Invoice Details:", cust,
         "Invoice No.:\xa0", " ", inv, "Date:\xa0", " ", "01/12/2026", "Total", "TOTAL", "Sub Total", "₹ 1,000.00",
         "Total", total, "Invoice Amount in Words:", "One Thousand Fifty Rupees only", "Received", ":", received,
         "Balance", ":", balance, "Preview"]
    return [N(x) for x in t] + [N("×", "Button", "closeIcon")]


class Fake(SavedBills):
    def __init__(self, nodes):
        super().__init__(None)
        self._fake = nodes

    def _nodes(self):
        return self._fake


print("--- parsing")
check("money parses rupee strings", money("₹ 1,15,500") == Decimal("115500.00") and money("46,022.00") ==
      Decimal("46022.00") and money("abc") is None and money("") is None)
pv = Fake(preview_nodes()).read_preview()
check("preview: invoice no, date, total, received, balance", pv["invoice_no"] == "7" and pv["date"] == "01/12/2026"
      and pv["total"] == Decimal("1050.00") and pv["received"] == Decimal("0.00") and pv["balance"] ==
      Decimal("1050.00"), pv)
check("preview matching the bill -> no problem", Fake(preview_nodes()).check_preview(pv, TARGET) == [])
for label, kw, frag in [("another firm", {"firm": "rajulu"}, "firm"), ("another customer", {"cust": "Someone"}, "customer"),
                        ("another number", {"inv": "17"}, "invoice no"), ("another total", {"total": "₹ 1,500.00"}, "total"),
                        ("another balance", {"balance": "₹ 50.00"}, "balance")]:
    f = Fake(preview_nodes(**kw))
    probs = f.check_preview(f.read_preview(), TARGET)
    check(f"preview showing {label} is refused", any(frag in p for p in probs), probs)
check("no preview on screen -> READBACK_FAILED", code(lambda: Fake([N("Sale Invoices")]).read_preview()) == "READBACK_FAILED")
link = [N("01/12/2026 Sale 7 1,050.00 1,050.00 400.00", "50029"), N("30/11/2026 4 ramraju Sale Cash ₹ 1,15,500 ₹ 1,15,500", "50029")]
check("link dialog rows parsed; sale-list rows ignored", Fake(link).read_link() == [("7", Decimal("400.00"))],
      Fake(link).read_link())

FORM = (171, 74, 937, 524)


def form_nodes(party="VT Test Customer", due="1050", received="1050", remaining="0", ptype="Cash", locked=True):
    return [N("", "Group", "SalePurchaseFormDialogRef", FORM), N("Payment-In", rect=(195, 89, 89, 21)),
            N("Party *", "Edit", "salePurchasePartyDropdown", (195, 145, 181, 35), party, enabled=not locked),
            N("Payment Type", rect=(209, 201, 73, 14)), N(ptype, "Button", rect=(195, 207, 140, 39)),
            N("Balance Due", rect=(806, 393, 64, 14)), N(due, rect=(1032, 391, 38, 17)),
            N("Received", rect=(806, 439, 47, 14)), N("", "Edit", rect=(913, 431, 157, 31), value=received, readonly=False),
            N("Remaining Balance", rect=(806, 484, 131, 19)), N(remaining, rect=(1062, 485, 8, 17)),
            N("LINK PAYMENT", "Button", rect=(195, 544, 149, 35)), N("Save transaction", "Button", "submit", (971, 544, 114, 35))]


f = Fake(form_nodes()).read_payment_form()
check("Payment-In: party, locked, balance due, received, remaining, type, Received field", f["party"] ==
      "VT Test Customer" and f["party_locked"] and f["balance_due"] == Decimal("1050.00") and f["received"] ==
      Decimal("1050.00") and f["remaining"] == Decimal("0.00") and f["payment_type"] == "Cash"
      and f["received_node"] is not None, f)
check("not the Payment-In form -> READBACK_FAILED", code(lambda: Fake([N("x")]).read_payment_form()) == "READBACK_FAILED")

print("--- record_payment (simulated screens, recorded gate)")


class Gate:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *a, **k: self.calls.append(name)


class Flow(Fake):
    """record_payment with the screens scripted: form before, after typing, link dialog contents."""

    def __init__(self, before, after, links, link_received="400"):
        super().__init__([])
        self.lb = type("LB", (), {"gate": Gate(), "log": lambda *a: None})()
        self.forms = [before, after, after]
        self.links, self.link_received = links, link_received
        self.discarded = 0

    def open_preview(self, target, leave_open):
        return {"img": N("", "Image", "contextMenuDots-21"), "cells": [], "preview": {}}

    def _menu(self, img, item, approval=None):
        self.lb.gate.calls.append(f"menu:{item}")

    def _wait(self, pred, what, timeout=5.0):
        return True

    def read_payment_form(self):
        nodes = self.forms.pop(0) if len(self.forms) > 1 else self.forms[0]
        self._fake = nodes + [N("", "Edit", "paymentLinkCashReceived", value=self.link_received),
                              N("CANCEL", "Button", rect=(877, 538, 83, 35))]
        return SavedBills.read_payment_form(self)

    def read_link(self):
        return self.links

    def discard_payment_form(self):
        self.discarded += 1


appr.set_session_key(b"saved-bill-offline-test-key-32b!")
TMP = tempfile.mkdtemp(prefix="vv_saved_bill_")


def approver(target, amount, tamper=None):
    def approve(preview):
        pfp = appr.fingerprint(dict(preview, **(tamper or {})))
        return appr.write(os.path.join(TMP, f"a{len(os.listdir(TMP))}.json"), "payment",
                          appr.payment_request(target, amount, "Cash"), pfp, "offline test")
    return approve


good_after = form_nodes(received="400", remaining="650")
fl = Flow(form_nodes(), good_after, [("7", Decimal("400.00"))])
r = fl.record_payment(TARGET, 400, "Cash", approver(TARGET, 400))
check("matching form + link + approval -> Received typed, link checked, ONE commit_payment",
      r["done"] and fl.lb.gate.calls.count("commit_payment") == 1 and "set_payment_received" in fl.lb.gate.calls
      and fl.lb.gate.calls.count("payment_link_dialog") == 2 and fl.discarded == 0, fl.lb.gate.calls)
cases = [
    ("party differs", Flow(form_nodes(party="Someone"), good_after, [("7", Decimal("400.00"))]), approver(TARGET, 400)),
    ("party not locked", Flow(form_nodes(locked=False), good_after, [("7", Decimal("400.00"))]), approver(TARGET, 400)),
    ("balance due differs", Flow(form_nodes(due="900"), good_after, [("7", Decimal("400.00"))]), approver(TARGET, 400)),
    ("payment type not Cash", Flow(form_nodes(ptype="UPI"), good_after, [("7", Decimal("400.00"))]), approver(TARGET, 400)),
    ("Received did not take the amount", Flow(form_nodes(), form_nodes(received="1050", remaining="0"),
                                              [("7", Decimal("400.00"))]), approver(TARGET, 400)),
    ("linked to another bill", Flow(form_nodes(), good_after, [("8", Decimal("400.00"))]), approver(TARGET, 400)),
    ("linked to two bills", Flow(form_nodes(), good_after, [("7", Decimal("200.00")), ("8", Decimal("200.00"))]),
     approver(TARGET, 400)),
    ("approval for another preview", Flow(form_nodes(), good_after, [("7", Decimal("400.00"))]),
     approver(TARGET, 400, tamper={"received": "999"})),
    ("approval for another amount", Flow(form_nodes(), good_after, [("7", Decimal("400.00"))]), approver(TARGET, 500)),
]
for label, flow, ap in cases:
    c = code(lambda: flow.record_payment(TARGET, 400, "Cash", ap))
    check(f"{label} -> refused ({c}), unsaved form discarded, no commit",
          c != "NO_STOP" and "commit_payment" not in flow.lb.gate.calls and flow.discarded == 1, (c, flow.lb.gate.calls))
check("non-Cash payment refused before anything is opened",
      code(lambda: Flow(form_nodes(), good_after, []).record_payment(TARGET, 400, "UPI", approver(TARGET, 400)))
      == "INPUT_DENIED")
check("amount above the balance refused before anything is opened",
      code(lambda: Flow(form_nodes(), good_after, []).record_payment(TARGET, 2000, "Cash", approver(TARGET, 2000)))
      == "INVALID_INPUT")
fl2 = Flow(form_nodes(), good_after, [("7", Decimal("400.00"))])
ap = approver(TARGET, 400)
paths = []
fl2.record_payment(TARGET, 400, "Cash", lambda pv: paths.append(ap(pv)) or paths[-1])
check("a used payment approval cannot be used again", code(lambda: appr.verify(paths[0], "payment",
                                                                                appr.payment_request(TARGET, 400, "Cash")))
      == "APPROVAL_USED")

print("--- InputGate saved-bill methods (no input is sent)")


class Stop:
    def check(self):
        return None

    def trip(self, r):
        pass


uia.foreground_hwnd = lambda: 4242                 # the 'Vyapar' window for these checks; nothing is sent
g = SG.InputGate(Stop(), 4242, {1}, lambda *a: None)
check("row menu: only contextMenuDots-<n> images", code(lambda: g.open_row_menu(N("", "Image", "delete"))) == "INPUT_DENIED"
      and code(lambda: g.open_row_menu(N("", "Button", "contextMenuDots-3"))) == "INPUT_DENIED")
check("row menu entries: edit / duplicate / cancelInvoice refused",
      all(code(lambda a=a: g.choose_row_menu(N(a, "MenuItem", a))) == "INPUT_DENIED"
          for a in ("edit", "duplicate", "cancelInvoice", "print", "openPDF", "rtn")))
check("Delete entry without a DELETE approval refused", code(lambda: g.choose_row_menu(N("Delete", "MenuItem", "delete")))
      == "APPROVAL_MISSING")
pay_ap = appr.verify(appr.write(os.path.join(TMP, "p.json"), "payment", {"x": 1}, "fp", "t"), "payment", {"x": 1})
check("Delete entry with a PAYMENT approval refused",
      code(lambda: g.choose_row_menu(N("Delete", "MenuItem", "delete"), pay_ap)) == "APPROVAL_MISSING")
check("Payment-In save without approval refused", code(lambda: g.commit_payment(N("Save", "Button", "submit"), None))
      == "APPROVAL_MISSING")
check("Payment-In save on another button refused",
      code(lambda: g.commit_payment(N("Share", "Button", "submitSend"), pay_ap)) == "INPUT_DENIED")
bar = N("", "Group", "saleInvoice-tableHeader-searchUtil-searchBar", (900, 350, 300, 40))
ed = N("", "Edit", rect=(981, 363, 171, 15))
check("list search: digits only", all(code(lambda t=t: g.type_list_search(ed, bar, t)) == "INPUT_DENIED"
                                      for t in ("3{ENTER}", "abc", "", "1 2", "1234567890")))
check("list search: only the Edit inside the search bar", code(lambda: g.type_list_search(
    N("", "Edit", rect=(10, 10, 5, 5)), bar, "3")) == "INPUT_DENIED")
dlg = N("", "Group", "SalePurchaseFormDialogRef", FORM)
lab = N("Received", rect=(806, 439, 47, 14))
rec = N("", "Edit", rect=(913, 431, 157, 31), readonly=False)
check("Received: plain amount only", all(code(lambda t=t: g.set_payment_received(rec, dlg, lab, t)) == "INPUT_DENIED"
                                         for t in ("1,000", "-5", "5.123", "12{TAB}", "")))
check("Received: only the Edit on the 'Received' row", code(lambda: g.set_payment_received(
    N("", "Edit", rect=(913, 300, 157, 31), readonly=False), dlg, lab, "400")) == "INPUT_DENIED")
check("link dialog: only LINK PAYMENT / CANCEL", code(lambda: g.payment_link_dialog(N("DONE", "Button", rect=(978, 538, 67, 35)),
                                                                                       dlg)) == "INPUT_DENIED")
check("navigation: only the Sale list ids", code(lambda: g.nav_sale_list(N("", "Button", "settingsTab"))) == "INPUT_DENIED")

print(f"\n{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
