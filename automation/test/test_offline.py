"""Offline tests (no Vyapar needed):  python test\\test_offline.py
Calculator, exact-match resolver, state machine (SAVE blocked), input validation, input policy, and a static
scan proving that only safety_guard can send input and that no save/print/share path exists."""
import os
import re
import sys
from types import SimpleNamespace as NS

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import tempfile as _tf  # noqa: E402
os.environ.setdefault("VV_STATE_DIR", _tf.mkdtemp(prefix="vv_state_"))   # never the real protected state

from vyapar_operator import invoice_calculator as calc  # noqa: E402
from vyapar_operator._autosuggest import resolve  # noqa: E402
from vyapar_operator.safety_guard import (AutomationStop, ApprovalToken, State, StateMachine,  # noqa: E402
                                          assert_allowed)
from vyapar_operator.sale_workflow import validate_invoice  # noqa: E402

passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print("FAIL:", name)


def raises(code, fn):
    try:
        fn()
    except AutomationStop as e:
        return e.code == code
    return False


# calculator
check("2x100", calc.line_amount(2, 100)["amount"] == 200)
check("tax 5%", calc.line_amount(20, 1500, 5)["amount"] == calc.to_dec("31500.00"))
check("discount amt", calc.line_amount(10, 900, 0, discount_amt=500)["amount"] == 8500)
check("total 2 rows", calc.invoice_total([200, 300], False)["total"] == 500)
check("round off", calc.invoice_total(["100.40", "0.20"], True)["total"] == 101)
check("tax NONE", calc.tax_percent("NONE") == 0)
check("tax GST@18%", calc.tax_percent("GST@18%") == 18)
check("tax unknown", calc.tax_percent("weird") is None)
check("fmt 2.50", calc.fmt(2.5) == "2.5" and calc.fmt(20) == "20")
check("parse 1,500.00", calc.to_dec("1,500.00") == 1500)


# resolver
def S(text, add=False):
    return NS(aid="r-" + text, name=text, first_text=text, is_add_row=add, highlighted=False)


rows = [S("Add Item", True), S("DOD"), S("DOD sarees"), S("2D sarees")]
check("exact unique", resolve(rows, "dod", "ITEM")["code"] == "OK")
check("exact picks DOD", resolve(rows, " DOD ", "ITEM")["choice"].first_text == "DOD")
check("not found", resolve(rows, "DO", "ITEM")["code"] == "ITEM_NOT_FOUND")
check("add row never chosen", resolve([S("Add Item", True)], "Add Item", "ITEM")["code"] == "ITEM_NOT_FOUND")
check("ambiguous", resolve([S("Rajesh"), S("rajesh")], "Rajesh", "CUSTOMER")["code"] == "AMBIGUOUS_MATCH")

# state machine
sm = StateMachine()
for st in [State.SALE_OPEN, State.CUSTOMER_SELECTED, State.ITEM_ENTRY, State.LINE_VERIFIED, State.ITEM_ENTRY,
           State.LINE_VERIFIED, State.TOTAL_VERIFIED, State.READY_FOR_APPROVAL]:
    sm.go(st)
check("reached READY", sm.state == State.READY_FOR_APPROVAL)
check("SAVED blocked", raises("SAVE_BLOCKED", lambda: sm.go(State.SAVED)))
check("no approval token", raises("APPROVAL_NOT_IMPLEMENTED", lambda: ApprovalToken()))
check("illegal skip", raises("ILLEGAL_TRANSITION", lambda: StateMachine().go(State.TOTAL_VERIFIED)))

# input validation
check("valid", validate_invoice({"customer": "A", "items": [{"name": "X", "quantity": 2, "rate": 100}]})["items"][0]["quantity"] == 2)
check("no items", raises("INVALID_INPUT", lambda: validate_invoice({"customer": "A", "items": []})))
check("qty 0", raises("INVALID_INPUT", lambda: validate_invoice({"customer": "A", "items": [{"name": "X", "quantity": 0}]})))
check("neg rate", raises("INVALID_INPUT", lambda: validate_invoice({"customer": "A", "items": [{"name": "X", "quantity": 1, "rate": -1}]})))

# policy
for aid in ["submit", "submitSend", "submitPrint", "submitNew", "generateEinvoice", "settingsTab", "firstPartyAddBtn"]:
    check(f"deny {aid}", raises("INPUT_DENIED", lambda a=aid: assert_allowed(a, "", "t")))
for nm in ["Save transaction", "Print", "Share", "Add Party", "Add Item", "Save or share transaction"]:
    check(f"deny name {nm}", raises("INPUT_DENIED", lambda n=nm: assert_allowed("x", n, "t")))

# static scan of the engine source
src = {f: open(os.path.join(ROOT, "vyapar_operator", f), encoding="utf-8").read()
       for f in os.listdir(os.path.join(ROOT, "vyapar_operator")) if f.endswith(".py")}
importers = [f for f, t in src.items() if re.search(r"\b_keyboard\b", t) and f not in ("_keyboard.py",)]
check(f"only safety_guard imports _keyboard ({importers})", importers == ["safety_guard.py"])
check("no mouse input outside _keyboard", not any(re.search(r"(?i)mouse_event|SetCursorPos|MOUSEEVENTF|left_click|click_point", t)
                                for f, t in src.items() if f not in ("_keyboard.py", "safety_guard.py")))
check("the one mouse primitive is used only by InputGate.open_row_menu",
      src["safety_guard.py"].count("click_point") == 1 and "def open_row_menu" in src["safety_guard.py"]
      and src["safety_guard.py"].index("def open_row_menu") < src["safety_guard.py"].index("kb.click_point")
      < src["safety_guard.py"].index("def choose_row_menu"))
check("the Payment-In save and Delete need approvals", "def commit_payment" in src["safety_guard.py"]
      and 'approval.kind != "payment"' in src["safety_guard.py"] and 'approval.kind != "delete"' in src["safety_guard.py"])
check("no Ctrl+S / Enter outside gate", not re.search(r'chord\("CTRL"', src["safety_guard.py"]))
# Enter exists in exactly two gated methods: an EXISTING suggestion row (never an 'Add' row), and - master-data
# flow only - Vyapar's own 'Add Party'/'Add Item' row that opens the blank form over the bill (saving needs approval)
_sg = src["safety_guard.py"]
_enter_fns = [m.group(1) for m in re.finditer(r"\n    def (\w+)\(", _sg)
              if 'kb.key("ENTER")' in _sg[m.end():(_sg.find("\n    def ", m.end()) % (len(_sg) + 1)) or len(_sg)]]
check(f"ENTER only in gated methods ({_enter_fns})", _sg.count('kb.key("ENTER")') == 2
      and sorted(_enter_fns) == ["enter_on_add_row", "enter_on_highlighted"])
check("no SAVED transition in workflow", "State.SAVED" not in src["sale_workflow.py"])
check("no sleeps >= 1s", not any(re.search(r"time\.sleep\(\s*[1-9]", t) for t in src.values()))

# named numeric field gate (Received amount only, digits only) + company/payment validation
from vyapar_operator.safety_guard import InputGate, NAMED_NUMERIC_FIELDS  # noqa: E402
g = InputGate(None, 0, set(), lambda *a: None)
check("named fields whitelist", NAMED_NUMERIC_FIELDS == {"Received amount"})
check("named: other field denied", raises("INPUT_DENIED", lambda: g.type_number_named("Total transaction amount", "5")))
check("named: text denied", raises("INPUT_DENIED", lambda: g.type_number_named("Received amount", "5{ENTER}")))
check("named: letters denied", raises("INPUT_DENIED", lambda: g.type_number_named("Received amount", "abc")))
v = validate_invoice({"company": "rajulu", "customer": "A", "items": [{"name": "X", "quantity": 1, "rate": 1}],
                      "payment": {"received": "full", "type": "Cash"}})
check("company kept", v["company"] == "rajulu" and v["payment"]["received"] == "full")
check("bad payment", raises("INVALID_INPUT", lambda: validate_invoice({"customer": "A", "items": [{"name": "X", "quantity": 1}],
                                                                       "payment": {"received": -5}})))
check("test guard template present", os.path.exists(os.path.join(ROOT, "config", "guard.template.json")))

# master-data approval gate
import json as _json, tempfile, time as _time  # noqa: E401,E402
from vyapar_operator import approval as appr  # noqa: E402
from vyapar_operator.master_data import validate_spec  # noqa: E402
spec = validate_spec("party", {"name": "Test Party", "gstin": None, "phone": None, "no_gst": True})
check("MasterApproval not constructible", raises("APPROVAL_INVALID", lambda: appr.MasterApproval("party", "a", "b", "x")))
check("commit without approval", raises("APPROVAL_MISSING", lambda: g.commit_master(None, None)))
td = tempfile.mkdtemp()
appr.set_session_key(None)
check("no session key -> an approval cannot even be written", raises("APPROVAL_UNSIGNED", lambda: appr.write(
    os.path.join(td, "x.json"), "party", spec, "pfp", "test")))
_unsigned = os.path.join(td, "u.json")
_json.dump({"kind": "party", "request_fp": appr.fingerprint(spec), "preview_fp": "pfp", "approved_at": _time.time(),
            "source": "forged", "nonce": "1"}, open(_unsigned, "w"))
appr.set_session_key(os.urandom(32))                 # the command window's in-memory key
check("forged / unsigned approval file (e.g. from the CLI) refused", raises("APPROVAL_UNSIGNED",
      lambda: appr.verify(_unsigned, "party", spec)))
_other = appr.write(os.path.join(td, "o.json"), "party", spec, "pfp", "test")
appr.set_session_key(os.urandom(32))                 # another process / an old session
check("approval signed by another session refused", raises("APPROVAL_UNSIGNED", lambda: appr.verify(_other, "party", spec)))
ap = appr.write(os.path.join(td, "a.json"), "party", spec, "pfp", "test")
check("valid approval verifies", isinstance(appr.verify(ap, "party", spec), appr.MasterApproval))
check("wrong kind", raises("APPROVAL_INVALID", lambda: appr.verify(ap, "item", spec)))
check("other details", raises("APPROVAL_INVALID", lambda: appr.verify(ap, "party", dict(spec, name="X"))))
rec = _json.load(open(ap)); rec["approved_at"] = _time.time() - 999; _json.dump(rec, open(ap, "w"))
check("edited approval file (time changed) refused", raises("APPROVAL_UNSIGNED", lambda: appr.verify(ap, "party", spec)))
rec.pop("sig"); rec = appr.sign(rec); _json.dump(rec, open(ap, "w"))
check("expired", raises("APPROVAL_EXPIRED", lambda: appr.verify(ap, "party", spec)))
ap2 = appr.write(os.path.join(td, "b.json"), "party", spec, "pfp", "test"); appr.consume(ap2)
check("single use", raises("APPROVAL_MISSING", lambda: appr.verify(ap2, "party", spec)) or
      raises("APPROVAL_USED", lambda: appr.verify(ap2, "party", spec)))
check("item spec needs price mode when taxed", raises("INVALID_INPUT", lambda: validate_spec("item", {
    "name": "X", "hsn": "5407", "tax": "GST@5%", "price": 10, "unit": "PIECES (Pcs)"})))
check("item spec rejects bad HSN", raises("INVALID_INPUT", lambda: validate_spec("item", {
    "name": "X", "hsn": "54", "tax": "None", "price": 10, "unit": "PIECES (Pcs)"})))
check("item spec rejects unknown tax", raises("INVALID_INPUT", lambda: validate_spec("item", {
    "name": "X", "hsn": None, "tax": "GST@7%", "price": 10, "unit": "PIECES (Pcs)"})))
sg = src["safety_guard.py"]
check("saveBtn/saveItemBtn only via COMMIT_IDS", sg.count('"saveBtn"') == 2 and sg.count('"saveItemBtn"') == 2)
check("save buttons still deny-listed for everything else", "saveBtn" in sg.split("DENY_IDS")[1][:900])
check("commit_master checks MasterApproval", "isinstance(approval, MasterApproval)" in sg)
check("ESC only in close_picker + esc_close_sale + esc_close_form", sg.count('kb.key("ESC")') == 3
      and all(sg.rfind("    def ", 0, i) in [sg.find(f"    def {f}(") for f in ("close_picker", "esc_close_sale", "esc_close_form")]
              for i in [m.start() for m in re.finditer(r'kb\.key\("ESC"\)', sg)]))
check("esc_close_sale only used by bill_state",
      [f for f, t in src.items() if "esc_close_sale(" in t and f != "safety_guard.py"] == ["bill_state.py"])
check("sale workflow never discards", "esc_close_sale" not in src["sale_workflow.py"])
check("only master_data commits", [f for f, t in src.items() if "commit_master(" in t and f not in ("safety_guard.py",)] == ["master_data.py"])
check("sale workflow cannot commit masters", "commit_master" not in src["sale_workflow.py"])

# no-GST party requests (2026-11-25 fix)
check("party needs explicit GST status", raises("INVALID_INPUT", lambda: validate_spec("party", {"name": "A"})))
check("party no_gst accepted", validate_spec("party", {"name": "A", "no_gst": True})["no_gst"] is True)
check("party gstin + no_gst rejected", raises("INVALID_INPUT", lambda: validate_spec("party", {"name": "A", "gstin": "36AAACR1234A1Z4", "no_gst": True})))
check("party gstin accepted", validate_spec("party", {"name": "A", "gstin": "36AAACR1234A1Z4"})["no_gst"] is False)
rm = open(os.path.join(ROOT, "run_master.py"), encoding="utf-8").read()
ph = 'spec = ({"name": "x", "no_gst": True} if kind == "party"' in rm
check("discard placeholder valid for party", bool(ph) and validate_spec("party", {"name": "x", "no_gst": True})["name"] == "x")
check("gstTypeDropDown is a picker", "gstTypeDropDown" in src["safety_guard.py"])

# transaction tabs + row tax (2026-11-26)
from types import SimpleNamespace as _N  # noqa: E402
_g = InputGate(None, 0, set(), lambda *a: None)
_g._common = lambda *a, **k: None
check("+ requires exact name", raises("INPUT_DENIED", lambda: _g.new_sale_tab(_N(ctype="Button", name="Close transaction tab to Sale #1"))))
check("tab close icon is not a tab", raises("INPUT_DENIED", lambda: _g.switch_tab(_N(ctype="Image", name="Close transaction tab to Sale #1"))))
check("switch requires 'Switch transaction tab to'", raises("INPUT_DENIED", lambda: _g.switch_tab(_N(ctype="Group", name="Close transaction window"))))
check("tax option must match exactly", raises("INPUT_DENIED", lambda: _g.choose_tax(_N(ctype="ListItem", aid="item-label-taxPercent0", name="Tax percentage IGST@5%"), "GST@5%")))
check("no Alt+S in new_sale_tab path", "open_sale_shortcut" not in src["live_bill.py"].split("def new_sale_tab")[1].split("def switch_tab")[0])
_ct = [l.strip() for l in src["live_bill.py"].splitlines() if "Close transaction tab" in l]
check("Close transaction tab only read (startswith), never invoked",
      all('startswith("Close transaction tab to ")' in l and "invoke" not in l and "gate" not in l for l in _ct))

# firm-dropdown gate (T3)
from vyapar_operator import uia as _uia  # noqa: E402
check("InputGate has open_firm_dropdown and choose_firm_option",
      hasattr(InputGate, "open_firm_dropdown") and hasattr(InputGate, "choose_firm_option"))
check("firm dropdown denies wrong button",
      raises("INPUT_DENIED", lambda: _g.open_firm_dropdown(_N(ctype="Button", aid="", name="Save", visible=True))))
check("firm dropdown denies wrong control type",
      raises("INPUT_DENIED", lambda: _g.open_firm_dropdown(_N(ctype="MenuItem", aid="", name="Open firm selection dropdown", visible=True))))
check("firm option denies mismatch",
      raises("INPUT_DENIED", lambda: _g.choose_firm_option(_N(ctype="MenuItem", aid="", name="rajulu", visible=True), "ranilu")))
check("firm option denies non-MenuItem",
      raises("INPUT_DENIED", lambda: _g.choose_firm_option(_N(ctype="Button", aid="", name="ranilu", visible=True), "ranilu")))
_firm_calls = []
_orig_expand, _orig_invoke = _uia.expand, _uia.invoke
_uia.expand = lambda node: _firm_calls.append(("expand", node.name))
_uia.invoke = lambda node: _firm_calls.append(("invoke", node.name))
try:
    _g.open_firm_dropdown(_N(ctype="Button", aid="", name="Open firm selection dropdown", visible=True))
    _g.choose_firm_option(_N(ctype="MenuItem", aid="", name="ranilu", visible=True), "RaniLu")
finally:
    _uia.expand, _uia.invoke = _orig_expand, _orig_invoke
check("firm dropdown expand and exact option invoke allowed",
      _firm_calls == [("expand", "Open firm selection dropdown"), ("invoke", "ranilu")])

print(f"{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
