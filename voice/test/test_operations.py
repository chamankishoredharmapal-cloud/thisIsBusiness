"""Phase 1 business operations - registry, validator, security levels, executor, read-only queries, master data,
authentication, audit, gated Phase 2 operations, NLU routing and the agent end to end.

  E:\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe test\\test_operations.py

Simulated only: a FIXTURE company file (dashboard\\test\\make_fixtures.py, built in a temp folder, never the real .vyp),
the FakeOperator for Vyapar's UI, and temporary password / audit files. TestOp adds delete_bill / update_payment that
change the FIXTURE file the way Vyapar would - they exist only here, to test the security path and the verification.
Passing here proves the logic offline; it is NOT proof of live Vyapar behaviour.
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _isolation  # noqa: F401,E402  (temporary protected state)
from vvoice import config  # noqa: E402

sys.path.insert(0, config.AUTOMATION_DIR)
sys.path.insert(0, os.path.join(config.PROJECT_DIR, "dashboard", "test"))
import make_fixtures as MF  # noqa: E402
from vvoice import agent_nlu as N  # noqa: E402
from vvoice import audit as A  # noqa: E402
from vvoice import auth as AU  # noqa: E402
from vvoice import commands  # noqa: E402
from vvoice import operations as O  # noqa: E402
from vvoice import ops_nlu  # noqa: E402
from vvoice import parser as P  # noqa: E402
from vvoice.agent import Agent, Halt  # noqa: E402
from vvoice.catalog import Catalog  # noqa: E402
from vvoice.executor import OpExecutor, _Ticket  # noqa: E402
from vvoice.fake_operator import FakeOperator  # noqa: E402

TMP = tempfile.mkdtemp(prefix="vv_ops_")
PW = "s3cret-Pass"
ok = bad = 0
SECTION = ""


def check(name, cond, info=""):
    global ok, bad
    ok += bool(cond)
    bad += not cond
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"   -> {info}"))


def sec(t):
    print("---", t)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class TestOp(FakeOperator):
    """FakeOperator + the Phase 2 engine steps, acting on the FIXTURE file like Vyapar would (tests only)."""

    def __init__(self, cat, fixture, really=True):
        super().__init__(cat)
        self.fixture, self.really = fixture, really
        self.deleted, self.payments, self.firm_selected = [], [], []

    def delete_bill(self, target):
        self.deleted.append(target["sale_id"])
        if self.really:
            db = sqlite3.connect(self.fixture)
            db.execute("delete from kb_lineitems where lineitem_txn_id = ?", (target["sale_id"],))
            db.execute("delete from kb_transactions where txn_id = ?", (target["sale_id"],))
            db.commit()
            db.close()
        return {"done": True}

    def record_payment(self, target, amount, payment_type, approve=None):
        """Simulates ONE Payment-In of `amount` against the invoice (what Vyapar's Receive Payment does). Like the
        real engine it saves only with the signed PAYMENT approval for exactly this form."""
        from vyapar_operator import approval as appr
        preview = {"invoice_no": str(target["invoice_no"]), "firm": target["firm"], "party": target.get("customer"),
                   "balance_due": str(target["balance"]), "received": str(amount),
                   "remaining": str(round(target["balance"] - amount, 2)), "payment_type": payment_type,
                   "linked": [[str(target["invoice_no"]), str(amount)]]}
        preview.update(getattr(self, "form_override", {}))
        path = approve(preview)
        ap = appr.verify(path, "payment", appr.payment_request(target, amount, payment_type))
        assert ap.preview_fp == appr.fingerprint(preview)
        appr.consume(path)
        self.payments.append((target["sale_id"], amount, payment_type))
        if self.really:
            db = sqlite3.connect(self.fixture)
            db.execute("update kb_transactions set txn_current_balance = round(txn_current_balance - ?, 2) "
                       "where txn_id = ?", (amount, target["sale_id"]))
            db.commit()
            db.close()
        return {"done": True}

    def select_firm(self, name):
        self.firm_selected.append(name)
        if self.really:
            self.firm_shown = name
        return {"done": True}


def fixture():
    p = os.path.join(TMP, f"fix{len(os.listdir(TMP))}.vyp.sqlite")
    MF.make_multi_firm(p)
    return p


def catalog():
    return Catalog("fixture", firms=["FIXTURE Alpha", "FIXTURE Beta"],
                   parties=["FIXTURE Shared Customer", "FIXTURE Alpha Only", "FIXTURE Beta Only", "FIXTURE No Sales"],
                   items=[{"name": "FIXTURE Shirt", "price": 500, "tax_id": None},
                          {"name": "FIXTURE Saree", "price": 2000, "tax_id": None},
                          {"name": "FIXTURE Towel", "price": 100, "tax_id": None}])


NO_VYAPAR_DIR = os.path.join(TMP, "no_vyapar")          # no currentDB.txt: the 'running company' check is skipped
os.makedirs(NO_VYAPAR_DIR, exist_ok=True)


def make(live=(), password=True, really=True, op_cls=TestOp, clock=None, register=True, estop=None):
    from vvoice import engine_bridge, integrity as IG
    fx = fixture()
    cat = catalog()
    op = op_cls(cat, fx, really) if issubclass(op_cls, TestOp) else op_cls(cat)
    n = len(os.listdir(TMP))
    ap = os.path.join(TMP, f"auth{n}.json")
    if password:
        AU.set_password(PW, ap, iterations=1000)
    al = A.AuditLog(os.path.join(TMP, f"audit{n}.jsonl"), session="test")
    events = []
    cfg = {"live_operations": {k: True for k in live}, "item_defaults": dict(config.DEFAULTS["item_defaults"]),
           "company_file": fx, "_vyapar_dir": NO_VYAPAR_DIR}
    if register:                                     # the fixture is registered as the ISOLATED test company
        ident = IG.company_identity(fx)
        cfg["mutation_test_company"] = {"path": fx, "id": ident["id"]}
    ex = OpExecutor(operator=op, get_catalog=lambda: cat, reload_catalog=lambda: cat, company_file=fx, cfg=cfg,
                    authenticator=AU.Authenticator(ap, clock=clock or Clock()), audit=al,
                    approval_writer=engine_bridge.write_approval, today=MF.TODAY,
                    out=lambda k, v: events.append((k, v)), clock=clock or Clock(),
                    journal=IG.Journal(os.path.join(TMP, f"journal{n}.jsonl")),
                    write_lock=IG.WriteLock(os.path.join(TMP, f"lock{n}")), estop_active=estop or (lambda: None))
    return ex, op, cat, al, fx, events


def click(ex):
    """The person's APPROVE / CONFIRM click in the window (tests run on the main thread = the Tk thread)."""
    req = ex.approver.open_request()
    if req is None:
        return ex.manual(None)
    return ex.manual(ex.approver.approve(req["request_id"]))


def T(s, firms=("FIXTURE Alpha", "FIXTURE Beta", "rajulu", "ranilu")):
    return ops_nlu.parse(N.protocol_normalize(P.normalize(s)), firms)


# ======================================================================== A registry
sec("A registry and security levels")
need = ["NEW_SALE", "ADD_SALE_ITEM", "MULTI_ITEM_SALE", "REVIEW_SALE", "CANCEL_SALE", "CHANGE_FIRM", "SHOW_CURRENT_FIRM",
        "CREATE_ITEM", "SEARCH_ITEM", "SHOW_ITEM", "REFRESH_BUSINESS_INDEX", "CREATE_CUSTOMER", "SEARCH_CUSTOMER",
        "SHOW_CUSTOMER", "OPEN_BILL", "SEARCH_BILL", "REVIEW_BILL", "DELETE_BILL", "BILL_PAYMENT_STATUS",
        "BILL_PAID_AMOUNT", "BILL_BALANCE", "UPDATE_PAYMENT", "MARK_PAID", "MARK_PARTIAL", "MARK_UNPAID", "TODAY_SALES",
        "OUTSTANDING", "CUSTOMER_BALANCE"]
check("every roadmap / Phase 1+2 operation is registered", all(n in O.REGISTRY for n in need),
      [n for n in need if n not in O.REGISTRY])
check("roadmap aliases resolve (GET_PAYMENT_STATUS, GET_BALANCE_AMOUNT, CURRENT_FIRM)",
      O.lookup("GET_PAYMENT_STATUS").name == "BILL_PAYMENT_STATUS" and O.lookup("GET_BALANCE_AMOUNT").name ==
      "BILL_BALANCE" and O.lookup("CURRENT_FIRM").name == "SHOW_CURRENT_FIRM")
check("DELETE_BILL is AUTH_CONFIRM", O.REGISTRY["DELETE_BILL"].security == O.AUTH_CONFIRM)
check("payment changes need password + manual confirmation (AUTH_CONFIRM, Phase 2.5)",
      all(O.REGISTRY[n].security == O.AUTH_CONFIRM for n in ("UPDATE_PAYMENT", "MARK_PAID", "MARK_PARTIAL",
                                                             "MARK_UNPAID", "DELETE_BILL", "CANCEL_INVOICE")))
check("CREATE_ITEM / CREATE_CUSTOMER are CONFIRM",
      O.REGISTRY["CREATE_ITEM"].security == O.CONFIRM and O.REGISTRY["CREATE_CUSTOMER"].security == O.CONFIRM)
reads = [n for n, o in O.REGISTRY.items() if o.kind == "read"]
check("every read operation is SAFE", all(O.REGISTRY[n].security == O.SAFE for n in reads))
gated = sorted(n for n, o in O.REGISTRY.items() if o.activation == "gated")
check("Phase 2 operations are gated", gated == sorted(["CHANGE_FIRM", "OPEN_BILL", "DELETE_BILL", "UPDATE_PAYMENT",
                                                       "MARK_PAID", "MARK_PARTIAL", "MARK_UNPAID", "CANCEL_INVOICE",
                                                       "RECORD_PAYMENT", "PAYMENT_HISTORY"]),
      gated)
check("gated ops refused with the default config", all(not O.activation(O.REGISTRY[n], config.DEFAULTS, TestOp(catalog(), ""))[0]
                                                       for n in gated))
check("gated op refused when switched on but the engine lacks the step",
      not O.activation(O.REGISTRY["DELETE_BILL"], {"live_operations": {"DELETE_BILL": True}}, FakeOperator(catalog()))[0])
check("the real LiveBill has select_firm, open_bill_preview and record_payment, but NO delete / reversal / history step",
      hasattr(__import__("vyapar_operator.live_bill", fromlist=["LiveBill"]).LiveBill, "select_firm")
      and not any(hasattr(__import__("vyapar_operator.live_bill", fromlist=["LiveBill"]).LiveBill, m)
                  for m in ("delete_bill", "reverse_payment", "payment_history"))
      and all(callable(getattr(__import__("vyapar_operator.live_bill", fromlist=["LiveBill"]).LiveBill, m, None))
              for m in ("open_bill_preview", "record_payment")))
tmpl = json.load(open(config.CONFIG_TEMPLATE, encoding="utf-8"))
check("config template ships every gated operation switched OFF",
      set(tmpl["live_operations"]) == set(gated) and not any(tmpl["live_operations"].values()))
produced = {"NEW_BILL", "NEXT_BILL", "CUSTOMER", "FIRM", "ADD", "SET", "REMOVE", "RESTORE", "PAYMENT", "FINISH",
            "DISCARD_PREVIOUS", "CANCEL", "YES", "NO", "ANSWER", "READBACK", "UNKNOWN", "HELP", "SHOW_CUSTOMERS",
            "SHOW_ITEMS", "REVIEW", "TOTAL", "SAVE_INFO", "PRINT_INFO", "ADD_MORE", "ADD_ASK", "AFFIRM", "GO_BACK",
            "STATUS", "PAUSE", "RESUME", "OP", "OP_CLARIFY"}
check("every intent the NLU can produce is mapped in the registry", all(O.is_known_intent(t) for t in produced),
      [t for t in produced if not O.is_known_intent(t)])
check("every agent handler intent is registered (no unregistered _i_ handler)",
      all(O.is_known_intent(n[3:].upper()) for n in dir(Agent) if n.startswith("_i_")),
      [n for n in dir(Agent) if n.startswith("_i_") and not O.is_known_intent(n[3:].upper())])
check("every non-flow operation has an executor handler",
      all(hasattr(OpExecutor, "_run_" + n.lower()) for n, o in O.REGISTRY.items() if o.activation != "flow"))

# ======================================================================== B validator
sec("B validator")
for name, cmd, frag in [
        ("unknown operation", {"operation": "DROP_TABLES"}, "Unknown operation"),
        ("no operation", {"bill_number": 2}, "no operation"),
        ("extra field 'confirmed'", {"operation": "DELETE_BILL", "bill_number": 2, "confirmed": True}, "not allowed"),
        ("extra field 'security'", {"operation": "MARK_PAID", "bill_number": 2, "security": "SAFE"}, "not allowed"),
        ("extra field 'password'", {"operation": "DELETE_BILL", "bill_number": 2, "password": "x"}, "not allowed"),
        ("bill number as text", {"operation": "BILL_BALANCE", "bill_number": "25"}, "whole bill number"),
        ("bill number 2.5", {"operation": "BILL_BALANCE", "bill_number": 2.5}, "whole bill number"),
        ("bill number 0", {"operation": "BILL_BALANCE", "bill_number": 0}, "whole bill number"),
        ("bill number True", {"operation": "BILL_BALANCE", "bill_number": True}, "whole bill number"),
        ("missing bill number", {"operation": "DELETE_BILL"}, "Bill number is missing"),
        ("partial without amount", {"operation": "MARK_PARTIAL", "bill_number": 2}, "Payment amount is missing"),
        ("partial amount 0", {"operation": "MARK_PARTIAL", "bill_number": 2, "amount_paid": 0}, "more than zero"),
        ("negative amount", {"operation": "UPDATE_PAYMENT", "bill_number": 2, "amount_paid": -5}, "negative"),
        ("3 decimals", {"operation": "UPDATE_PAYMENT", "bill_number": 2, "amount_paid": 1.234}, "decimals"),
        ("unpaid with amount", {"operation": "UPDATE_PAYMENT", "bill_number": 2, "amount_paid": 50, "status": "UNPAID"},
         "unpaid bill cannot"),
        ("bad status", {"operation": "UPDATE_PAYMENT", "bill_number": 2, "amount_paid": 5, "status": "HALF"}, "one of"),
        ("customer with gstin AND no gst", {"operation": "CREATE_CUSTOMER", "name": "X Y", "gstin": "36AAACR1234A1Z4",
                                            "no_gst": True}, "Both"),
        ("customer without gst status", {"operation": "CREATE_CUSTOMER", "name": "X Y"}, "GST status"),
        ("bad hsn", {"operation": "CREATE_ITEM", "name": "Cap", "price": 5, "hsn": "54", "unit": "PIECES (Pcs)",
                     "tax": "IGST@5%"}, "4, 6 or 8"),
        ("bad tax", {"operation": "CREATE_ITEM", "name": "Cap", "price": 5, "unit": "PIECES (Pcs)", "tax": "GST@7%"},
         "tax rate"),
        ("cut-off name", {"operation": "CHANGE_FIRM", "firm": "rani..."}, "not a clear name"),
        ("empty search", {"operation": "SEARCH_BILL"}, "what to search"),
        ("flow op as command", {"operation": "NEW_SALE"}, "sale dialogue")]:
    v = O.validate(cmd)
    check(f"invalid: {name}", not v.ok and any(frag.lower() in e.lower() for e in v.errors), v.errors)
v = O.validate({"operation": "MARK_PARTIAL", "bill_number": 2, "amount_paid": 500, "payment_type": "Cash"})
check("valid MARK_PARTIAL", v.ok and v.command == {"operation": "MARK_PARTIAL", "bill_number": 2, "amount_paid": 500,
                                                   "payment_type": "Cash"})
v = O.validate({"operation": "MARK_PARTIAL", "bill_number": 2, "amount_paid": 500})
check("C03: a payment without a spoken payment type is incomplete (never defaulted)",
      not v.ok and v.missing == ["payment_type"], v)
v = O.validate({"operation": "RECORD_PAYMENT", "bill_number": 2, "amount": 500, "payment_type": "Upi"})
check("C03: a payment type other than Cash is refused with a reason", not v.ok and "only be Cash" in v.errors[0], v)
c = O.complete({"operation": "CREATE_ITEM", "name": "Cap", "price": 10}, {"item_defaults": config.DEFAULTS["item_defaults"]})
check("CREATE_ITEM defaults: Pieces, HSN 5407, IGST 5%; price never defaulted",
      (c["unit"], c["hsn"], c["tax"]) == ("PIECES (Pcs)", "5407", "IGST@5%")
      and "price" not in O.complete({"operation": "CREATE_ITEM", "name": "Cap"}, {}))
check("fingerprint is order independent", O.fingerprint({"a": 1, "b": 2}) == O.fingerprint({"b": 2, "a": 1}))

# ======================================================================== C NLU routing
sec("C NLU routing (roadmap phrases)")
for s, want in [
        ("Change the firm to Rani Lu.", ("OP", "CHANGE_FIRM", {"firm": "rani lu"})),
        ("Switch to Rajulu.", ("OP", "CHANGE_FIRM", {"firm": "rajulu"})),
        ("Use Rani Lu.", ("OP", "CHANGE_FIRM", {"firm": "rani lu"})),
        ("Which firm is this?", ("OP", "SHOW_CURRENT_FIRM", {})),
        # live defect D1 (2026-12-01): these became a sale-flow firm NAMED "currently open"
        ("Which firm is currently open?", ("OP", "SHOW_CURRENT_FIRM", {})),
        ("What is the current firm?", ("OP", "SHOW_CURRENT_FIRM", {})),
        ("Which firm is selected?", ("OP", "SHOW_CURRENT_FIRM", {})),
        ("Which firm are we using?", ("OP", "SHOW_CURRENT_FIRM", {})),
        ("Current firm", ("OP", "SHOW_CURRENT_FIRM", {})),
        # REAL Wispr transcripts, live 2026-12-01 ('firm' written as 'form')
        ("Which form is current? ", ("OP", "SHOW_CURRENT_FIRM", {})),
        ("Which form is currently open? ", ("OP", "SHOW_CURRENT_FIRM", {})),
        ("How much does Stel Ramraju owe us? ", ("OP", "CUSTOMER_BALANCE", {"customer": "ramraju"})),
        ("How much does still customer Ram Raju owe us? ", ("OP", "CUSTOMER_BALANCE", {"customer": "ram raju"})),
        ("What is the pending amount of Ramraju? ", ("OP", "CUSTOMER_BALANCE", {"customer": "ramraju"})),
        ("Show me the bill number 2. ", ("OP", "REVIEW_BILL", {"bill_number": 2})),
        ("Delete bill number 2. ", ("OP", "DELETE_BILL", {"bill_number": 2})),
        ("Mark bill number 2 as paid. ", ("OP", "MARK_PAID", {"bill_number": 2})),
        ("Create new customer Shailaja, GST unregistered. ", ("OP", "CREATE_CUSTOMER", {"name": "Shailaja"})),
        ("Create a new item DOD Sarees.", ("OP", "CREATE_ITEM", {"name": "Dod Sarees"})),
        ("Create item Woollen Cap.", ("OP", "CREATE_ITEM", {"name": "Woollen Cap"})),
        ("Create DOD Sarees, pieces, HSN 5407, 5 percent IGST.",
         ("OP", "CREATE_ITEM", {"name": "Dod Sarees", "unit": "PIECES (Pcs)", "hsn": "5407", "tax": "IGST@5%"})),
        ("Create item Silk Stole, price 450, GST 12 percent", ("OP", "CREATE_ITEM", {"price": 450, "tax": "GST@12%"})),
        ("Create customer Ravi Traders, no GST, phone 9876543210",
         ("OP", "CREATE_CUSTOMER", {"name": "Ravi Traders", "no_gst": True, "phone": "9876543210"})),
        ("Mark bill 25 as paid.", ("OP", "MARK_PAID", {"bill_number": 25})),
        ("Bill 25 is partially paid, I received 10000.", ("OP", "MARK_PARTIAL", {"bill_number": 25, "amount_paid": 10000})),
        ("Mark bill 25 partially paid, 10000 received.", ("OP", "MARK_PARTIAL", {"bill_number": 25, "amount_paid": 10000})),
        ("Mark bill 25 unpaid.", ("OP", "MARK_UNPAID", {"bill_number": 25})),
        ("Mark bill 25 as paid in cash.", ("OP", "MARK_PAID", {"bill_number": 25, "payment_type": "Cash"})),
        ("Mark bill 25 as paid in full.", ("OP", "MARK_PAID", {"bill_number": 25})),
        ("Received 500 cash for bill 12.", ("OP", "RECORD_PAYMENT", {"bill_number": 12, "amount": 500,
                                                                     "payment_type": "Cash"})),
        ("Received 500 for bill 12 of rajulu.", ("OP", "RECORD_PAYMENT", {"bill_number": 12, "amount": 500,
                                                                           "firm": "rajulu"})),
        ("Got 500 by UPI against bill 12.", ("OP", "RECORD_PAYMENT", {"bill_number": 12, "amount": 500,
                                                                      "payment_type": "Upi"})),
        ("Payment history of bill 12.", ("OP", "PAYMENT_HISTORY", {"bill_number": 12})),
        ("How much has Ram Raju paid?", ("OP", "CUSTOMER_BALANCE", {"customer": "ram raju"})),
        ("How much does Ram Raju owe?", ("OP", "CUSTOMER_BALANCE", {"customer": "ram raju"})),
        ("How much is pending on bill 25?", ("OP", "BILL_BALANCE", {"bill_number": 25})),
        ("What is pending on bill 25?", ("OP", "BILL_BALANCE", {"bill_number": 25})),
        ("How much has been paid on bill 25?", ("OP", "BILL_PAID_AMOUNT", {"bill_number": 25})),
        ("Is bill 25 paid?", ("OP", "BILL_PAYMENT_STATUS", {"bill_number": 25})),
        ("Open bill 42.", ("OP", "OPEN_BILL", {"bill_number": 42})),
        ("Show bill 25.", ("OP", "REVIEW_BILL", {"bill_number": 25})),
        ("Delete bill 42.", ("OP", "DELETE_BILL", {"bill_number": 42})),
        ("Delete bill #25.", ("OP", "DELETE_BILL", {"bill_number": 25})),
        ("Show unpaid bills.", ("OP", "SEARCH_BILL", {"status": "UNPAID"})),
        ("Show partially paid bills.", ("OP", "SEARCH_BILL", {"status": "PARTIAL"})),
        ("How much is outstanding?", ("OP", "OUTSTANDING", {})),
        ("Find Ram Raju's latest bill.", ("OP", "SEARCH_BILL", {"customer": "ram raju", "latest": True})),
        ("Open the unpaid bill for Ram Raju.", ("OP", "SEARCH_BILL", {"customer": "ram raju", "status": "UNPAID"})),
        ("Show me today's sales", ("OP", "TODAY_SALES", {})),
        ("Pending on bill 1 of FIXTURE Beta, how much?", ("OP_CLARIFY", "REVIEW_BILL", {})),   # bill, no clear action
        ("How much is pending on bill 1 of fixture beta?", ("OP", "BILL_BALANCE", {"bill_number": 1, "firm": "fixture beta"})),
        ("Search item saree", ("OP", "SEARCH_ITEM", {"query": "saree"})),
        ("Show customer Ram Raju", ("OP", "SHOW_CUSTOMER", {"name": "ram raju"})),
        ("Refresh the business index", ("OP", "REFRESH_BUSINESS_INDEX", {})),
        # must clarify, never act
        ("Delete bill maybe 25.", ("OP_CLARIFY", "DELETE_BILL", {})),
        ("Delete bill 25 or 26.", ("OP_CLARIFY", "DELETE_BILL", {})),
        ("Delete bill 25 and bill 26.", ("OP_CLARIFY", "DELETE_BILL", {})),
        ("Mark it paid.", ("OP_CLARIFY", "UPDATE_PAYMENT", {})),
        ("Change the firm to Rani...", ("OP_CLARIFY", "CHANGE_FIRM", {})),
        ("Give him ten.", ("OP_CLARIFY", "ADD_SALE_ITEM", {})),
        ("Mark bill 25 partially paid.", ("OP_CLARIFY", "MARK_PARTIAL", {})),
        ("Mark bill 25 unpaid, 500 received.", ("OP_CLARIFY", "UPDATE_PAYMENT", {})),
        ("Bill 25 paid 500 and 700.", ("OP_CLARIFY", "UPDATE_PAYMENT", {})),
        ("Create item 5 caps", ("OP_CLARIFY", "CREATE_ITEM", {})),
        ("Create item Rope, 3 metres", ("OP_CLARIFY", "CREATE_ITEM", {})),
        ("Create item Rope, GST 7 percent", ("OP_CLARIFY", "CREATE_ITEM", {})),
        ("How much does he owe?", ("OP_CLARIFY", "CUSTOMER_BALANCE", {})),
        # existing sale-protocol phrases are NOT taken by the business router
        ("Add item dhoti", None), ("Add 2 dhoti at 350", None), ("Delete the bill", None), ("Cancel this bill", None),
        ("Review bill", None), ("Show items", None), ("Show customers", None), ("Fully paid", None), ("New sale", None),
        ("Customer Ram Raju", None), ("Received 500", None), ("Switch to Ram Raju's bill", None),
        ("Create the item DOD sarees and then create the sale: Ram Raju DOD sarees, ₹500 per piece, 20 pieces.", None),
        ("Use the first one", None),
        # nameless creates are the sale dialogue's answer to 'X not found. Create or choose?' (test_recovery)
        ("Create a new party.", None), ("Create new item", None), ("create a new customer please", None),
        ("Create item Silk Rope please, price 120", ("OP", "CREATE_ITEM", {"name": "Silk Rope", "price": 120}))]:
    r = T(s)
    if want is None:
        check(f"not routed: {s!r}", r is None, r)
        continue
    typ, opn, fields = want
    got_op = (r or {}).get("cmd", {}).get("operation") if (r or {}).get("type") == "OP" else (r or {}).get("operation")
    good = r is not None and r["type"] == typ and got_op == opn and \
        all((r.get("cmd") or {}).get(k) == v for k, v in fields.items())
    check(f"{s!r} -> {typ} {opn}", good, r)
for s, want in [("Create item VT Test Item, price 10, pieces, HSN 5407, 5 percent IGST", "VT Test Item"),
                ("Create customer VT Test Customer, no GST", "VT Test Customer"),
                ("Create item DOD Sarees, price 5", "DOD Sarees"),
                ("create item woollen cap, price 5", "Woollen Cap"),
                ("Create customer Sri Lakshmi & Co, no GST", "Sri Lakshmi & Co")]:
    got = N.understand(s)["intents"][0]["cmd"]["name"]
    check(f"new record keeps the spoken spelling (live defect D3): {want!r}", got == want, got)
config_load = config.load
config.load = lambda: dict(config_load(), ignore_name_prefixes=["VT "])
got = N.understand("create item vt test item, price 10")["intents"][0]["cmd"]["name"]
config.load = config_load
check("all-lower-case dictation keeps a configured prefix in capitals ('VT Test Item')", got == "VT Test Item", got)
check("'delete bill 25' no longer reaches the open-draft discard",
      [i["type"] for i in N.understand("Delete bill 25.")["intents"]] == ["OP"])
check("'mark bill 25 as paid' is no longer an item row",
      [i["type"] for i in N.understand("Mark bill 25 as paid.")["intents"]] == ["OP"])
check("'open bill 42' is no longer a new bill + item row",
      [i["type"] for i in N.understand("Open bill 42.")["intents"]] == ["OP"])
for junk in ("Build two.", "Build", "Till Date Number", "Till date bill number 2"):
    ints = N.understand(junk, sale_active=False)["intents"]
    check(f"junk {junk!r} is no action / a clarification, never an item, customer or creation",
          bool(ints) and not any(i["type"] in ("ADD", "CUSTOMER", "NEW_BILL") or
                                 (i["type"] == "OP" and (i.get("cmd") or {}).get("operation", "").startswith("CREATE_"))
                                 for i in ints), ints)
ints = N.understand("create a new customer please", sale_active=False)["intents"]
check("a nameless create is never a customer named 'please'",
      [i["type"] for i in ints] == ["UNKNOWN"] and ints[0].get("no_action"), ints)
ints = N.understand("Create customer Shailaja, GST unregistered.")["intents"]
check("an explicit create keeps its intent and spoken name",
      ints[0]["type"] == "OP" and ints[0]["cmd"] == {"operation": "CREATE_CUSTOMER", "name": "Shailaja",
                                                    "no_gst": True}, ints)

# ======================================================================== D read-only queries
sec("D read-only queries (fixture company file)")
ex, op, cat, al, fx, ev = make()
before = os.stat(fx).st_mtime_ns, open(fx, "rb").read()
r = ex.start({"operation": "BILL_BALANCE", "bill_number": 2, "firm": "fixture alpha"})
check("BILL_BALANCE bill 2 of Alpha = ₹1,060", r.status == "SUCCESS" and "₹1,060" in r.say and "read-only" in r.verification, r)
r = ex.start({"operation": "BILL_PAID_AMOUNT", "bill_number": 2, "firm": "FIXTURE Alpha"})
check("BILL_PAID_AMOUNT = ₹500", r.status == "SUCCESS" and r.say.startswith("₹500"), r.say)
r = ex.start({"operation": "BILL_PAYMENT_STATUS", "bill_number": 2, "firm": "FIXTURE Alpha"})
check("BILL_PAYMENT_STATUS partly paid", r.status == "SUCCESS" and "partly paid" in r.say, r.say)
r = ex.start({"operation": "BILL_PAYMENT_STATUS", "bill_number": 1, "firm": "FIXTURE Alpha"})
check("bill 1 of Alpha fully paid", r.status == "SUCCESS" and "fully paid" in r.say, r.say)
r = ex.start({"operation": "BILL_BALANCE", "bill_number": 1})
check("same number in two firms -> AMBIGUOUS, asks for the firm", r.status == "AMBIGUOUS" and "of" in r.say, r)
r = ex.start({"operation": "BILL_BALANCE", "bill_number": 99})
check("invalid bill -> NOT_FOUND 'Bill 99 was not found.'", r.status == "NOT_FOUND" and r.say == "Bill 99 was not found.", r)
r = ex.start({"operation": "BILL_BALANCE", "bill_number": 2, "firm": "gamma"})
check("invalid firm -> NOT_FOUND", r.status == "NOT_FOUND" and "was not found" in r.say, r)
r = ex.start({"operation": "REVIEW_BILL", "bill_number": 2, "firm": "FIXTURE Alpha"})
check("REVIEW_BILL lists the items", r.status == "SUCCESS" and "FIXTURE Towel" in r.say and "FIXTURE Shirt" in r.say, r.say)
r = ex.start({"operation": "TODAY_SALES"})
check("TODAY_SALES (fixture day) 1 bill ₹1,050", r.status == "SUCCESS" and "1 bill" in r.say and "₹1,050" in r.say, r.say)
r = ex.start({"operation": "TODAY_SALES", "firm": "FIXTURE Beta"})
check("TODAY_SALES for Beta: none", r.status == "SUCCESS" and r.say.startswith("No sales"), r.say)
r = ex.start({"operation": "OUTSTANDING"})
check("OUTSTANDING ₹2,660 on 3 bills, per firm", r.status == "SUCCESS" and "₹2,660" in r.say and "3 bills" in r.say
      and "FIXTURE Beta" in r.say, r.say)
r = ex.start({"operation": "OUTSTANDING", "firm": "FIXTURE Alpha"})
check("OUTSTANDING Alpha ₹1,060", r.status == "SUCCESS" and "₹1,060" in r.say, r.say)
r = ex.start({"operation": "CUSTOMER_BALANCE", "customer": "fixture shared customer"})
check("CUSTOMER_BALANCE paid ₹2,050 pending ₹1,100", r.status == "SUCCESS" and "₹2,050" in r.say and "₹1,100" in r.say, r.say)
r = ex.start({"operation": "CUSTOMER_BALANCE", "customer": "Ram Raju"})
check("invalid customer -> NOT_FOUND", r.status == "NOT_FOUND", r)
r = ex.start({"operation": "CUSTOMER_BALANCE", "customer": "fixture"})
check("ambiguous customer -> AMBIGUOUS (never guessed)", r.status == "AMBIGUOUS", r)
r = ex.start({"operation": "SEARCH_BILL", "status": "UNPAID"})
check("SEARCH_BILL unpaid -> 1 bill (Beta #2)", r.status == "SUCCESS" and r.say.startswith("1 unpaid"), r.say)
r = ex.start({"operation": "SEARCH_BILL", "customer": "fixture shared customer", "latest": True})
check("SEARCH_BILL latest for customer", r.status == "SUCCESS" and "Latest bill" in r.say and "Bill 1" in r.say, r.say)
r = ex.start({"operation": "SHOW_ITEM", "name": "fixture saree"})
check("SHOW_ITEM price/HSN/tax from the company file", r.status == "SUCCESS" and "₹2,000" in r.say and "5407" in r.say, r.say)
r = ex.start({"operation": "SHOW_ITEM", "name": "silk"})
check("SHOW_ITEM unknown -> NOT_FOUND", r.status == "NOT_FOUND", r)
r = ex.start({"operation": "SHOW_CUSTOMER", "name": "FIXTURE Alpha Only"})
check("SHOW_CUSTOMER summary", r.status == "SUCCESS" and "pending ₹1,060" in r.say, r.say)
r = ex.start({"operation": "SEARCH_ITEM", "query": "saree"})
check("SEARCH_ITEM finds FIXTURE Saree", r.status == "SUCCESS" and "FIXTURE Saree" in r.say, r.say)
r = ex.start({"operation": "SEARCH_CUSTOMER", "query": "beta"})
check("SEARCH_CUSTOMER finds FIXTURE Beta Only", r.status == "SUCCESS" and "FIXTURE Beta Only" in r.say, r.say)
r = ex.start({"operation": "SHOW_CURRENT_FIRM"})
check("SHOW_CURRENT_FIRM with no Sale form and no badge: says so", r.status == "SUCCESS" and "no firm I can read" in r.say,
      r.say)
op.default_firm_shown = "Fixture beta"                     # live: the badge shows the default firm, own spelling
r = ex.start({"operation": "SHOW_CURRENT_FIRM"})
check("SHOW_CURRENT_FIRM with no Sale form: the default-firm badge, canonical name (live defect D2)",
      r.status == "SUCCESS" and "default firm is FIXTURE Beta" in r.say, r.say)
op.default_firm_shown = None
op.ensure_sale()
r = ex.start({"operation": "SHOW_CURRENT_FIRM"})
check("SHOW_CURRENT_FIRM reads the Sale form's firm", r.status == "SUCCESS" and "rajulu" in r.say, r.say)
check("reads leave the company file byte-for-byte unchanged", (os.stat(fx).st_mtime_ns, open(fx, "rb").read()) == before)
check("SAFE reads are not audited", al.read() == [])
r = ex.start({"operation": "BILL_BALANCE", "bill_number": 2})
ok_missing = OpExecutor(operator=op, get_catalog=lambda: cat, company_file=os.path.join(TMP, "nope.vyp"),
                        audit=al).start({"operation": "OUTSTANDING"})
check("missing company file -> human error, no crash", ok_missing.status == "EXECUTION_FAILED" and "Setup" in ok_missing.say,
      ok_missing)

# ======================================================================== E CREATE_ITEM
sec("E CREATE_ITEM (spoken yes PREPARES, the manual APPROVE click commits)")
ex, op, cat, al, fx, ev = make()
r = ex.start(T("Create a new item Woollen Cap.")["cmd"])
check("no price -> asks for it (never a zero / made-up price)", r.status == "NEEDS_INPUT" and "price" in r.say, r)
r = ex.answer("make it nice", is_command=False)
check("a non-price answer keeps asking", r.status == "NEEDS_INPUT", r)
r = ex.answer("450")
check("price given -> confirmation with defaults", r.status == "CONFIRMATION_REQUIRED" and "₹450" in r.say
      and "IGST 5%" in r.say and "Pieces" in r.say and "5407" in r.say, r.say)
check("nothing created before yes", op.created == [])
r = ex.answer("yes")
check("spoken yes only PREPARES: form filled, APPROVAL_REQUIRED, nothing saved",
      r.status == "APPROVAL_REQUIRED" and op.master is not None and op.created == [] and "APPROVE" in r.say, r)
for spoken in ("yes", "approve", "yes approve it", "I approve"):
    r = ex.answer(spoken)
    check(f"spoken {spoken!r} at the approval step never saves", r.status == "APPROVAL_REQUIRED" and op.created == [], r)
r = click(ex)
check("manual APPROVE click -> created through the Add Item form, verified in the refreshed index",
      r.status == "SUCCESS" and op.created == [("item", "Woollen Cap")] and "contains it" in r.verification, r)
check("executed command == interpreted command (with defaults)",
      ex.last_executed == {"operation": "CREATE_ITEM", "name": "Woollen Cap", "price": 450, "unit": "PIECES (Pcs)",
                           "hsn": "5407", "tax": "IGST@5%"}, ex.last_executed)
r = ex.start({"operation": "CREATE_ITEM", "name": "woollen cap", "price": 9})
check("duplicate (exact) -> DUPLICATE, nothing created", r.status == "DUPLICATE" and len(op.created) == 1, r)
r = ex.start({"operation": "CREATE_ITEM", "name": "fixture towels", "price": 9})
check("near-duplicate -> refused as existing (normalized name)", r.status == "DUPLICATE", r)
r = ex.start({"operation": "CREATE_ITEM", "name": "Towel Premium", "price": 9})
check("similar name -> asked, with the similar item named", r.status == "CONFIRMATION_REQUIRED", r.say)
r = ex.answer("no")
check("no -> CONFIRMATION_CANCELLED, nothing created", r.status == "CONFIRMATION_CANCELLED" and len(op.created) == 1, r)
r = ex.start({"operation": "CREATE_ITEM", "name": "Cap Two", "price": 9})
ex.answer("hmm")
r = ex.answer("what")
check("two unclear answers -> cancelled", r.status == "CONFIRMATION_CANCELLED" and len(op.created) == 1, r)
r = ex.start({"operation": "CREATE_ITEM", "name": "Cap Six", "price": 9})
ex.answer("yes")
r = ex.answer("cancel")
check("cancel at the approval step -> prepared form discarded, nothing saved",
      r.status == "CONFIRMATION_CANCELLED" and op.master is None and len(op.created) == 1, r)
op.ensure_sale()
r = ex.start({"operation": "CREATE_ITEM", "name": "Cap Three", "price": 9})
check("Sale bill open -> NOT_READY at once (Alt+A would discard it)", r.status == "NOT_READY" and len(op.created) == 1, r)
op.sale_open = False
r = ex.start({"operation": "CREATE_ITEM", "name": "sam at", "price": 9})
check("malformed name -> INVALID_COMMAND", r.status == "INVALID_COMMAND", r)
orig = op.master_prepare_standalone
op.master_prepare_standalone = lambda k, s: dict(orig(k, s), preview=dict(s, name="Wrong", form="Add Item"))
op.master = None
r = ex.start({"operation": "CREATE_ITEM", "name": "Cap Four", "price": 9})
r = ex.answer("yes")
check("form shows something else -> EXECUTION_FAILED at PREPARE, discarded, nothing to approve",
      r.status == "EXECUTION_FAILED" and op.master is None and len(op.created) == 1
      and ex.approver.open_request() is None, r)
op.master_prepare_standalone = orig
real_commit = op.master_commit
op.master_commit = lambda path: {"state": "FAILED", "error": {"code": "SAVE_NOT_PROVEN"}}
r = ex.start({"operation": "CREATE_ITEM", "name": "Cap Five", "price": 9})
ex.answer("yes")
r = click(ex)
check("Vyapar refused the save, company file unchanged -> EXECUTION_FAILED (proven nothing written)",
      r.status == "EXECUTION_FAILED" and "Nothing was created" in r.say, r)
op.master_commit = real_commit
op.master = None
ex2, op2, cat2, al2, *_ = make()
ex2.reload_catalog = lambda: catalog()                           # the refreshed index does NOT contain it
ex2.start({"operation": "CREATE_ITEM", "name": "Ghost Item", "price": 9})
ex2.answer("yes")
r = click(ex2)
check("created but not found afterwards -> UNKNOWN_OUTCOME (never SUCCESS), journalled, writes blocked",
      r.status == "UNKNOWN_OUTCOME" and ex2.journal.unresolved(), r)
r = ex2.start({"operation": "CREATE_ITEM", "name": "Another Item", "price": 9})
check("while an UNKNOWN_OUTCOME is unreconciled every write is BLOCKED", r.status == "BLOCKED", r)
r = ex2.start({"operation": "OUTSTANDING"})
check("... reads still work", r.status == "SUCCESS", r)
ex2.reconcile(ex2.journal.unresolved()[0]["op_id"], "checked in Vyapar: Ghost Item exists")
r = ex2.start({"operation": "CREATE_ITEM", "name": "Another Item", "price": 9})
check("after a person reconciles it, writes are allowed again", r.status == "CONFIRMATION_REQUIRED", r)
recs = [x["result"] for x in al.read() if x.get("operation") == "CREATE_ITEM"]
check("every CREATE_ITEM attempt audited", recs == [
    "SUCCESS", "DUPLICATE", "DUPLICATE", "CONFIRMATION_CANCELLED", "CONFIRMATION_CANCELLED", "CONFIRMATION_CANCELLED",
    "NOT_READY", "INVALID_COMMAND", "EXECUTION_FAILED", "EXECUTION_FAILED"], recs)
check("audit records the manual approval",
      any(x.get("result") == "SUCCESS" and x.get("confirmation") == "manual approval" for x in al.read()))

# ======================================================================== F CREATE_CUSTOMER
sec("F CREATE_CUSTOMER (manual approval)")
ex, op, cat, al, fx, ev = make()
r = ex.start(T("Create customer Ravi Traders")["cmd"])
check("GST status missing -> asks", r.status == "NEEDS_INPUT" and "GSTIN" in r.say, r)
r = ex.answer("no gst")
check("'no gst' -> confirmation", r.status == "CONFIRMATION_REQUIRED" and "no GST" in r.say, r)
r = ex.answer("yes")
check("yes -> form prepared, APPROVAL_REQUIRED", r.status == "APPROVAL_REQUIRED" and op.created == [], r)
r = click(ex)
check("APPROVE click -> created + verified", r.status == "SUCCESS" and op.created == [("party", "Ravi Traders")], r)
r = ex.start({"operation": "CREATE_CUSTOMER", "name": "fixture beta only", "no_gst": True})
check("duplicate customer -> DUPLICATE", r.status == "DUPLICATE", r)
r = ex.start({"operation": "CREATE_CUSTOMER", "name": "Kiran Stores"})
r = ex.answer("36AAACR1234A1Z4")
check("valid GSTIN answer accepted", r.status == "CONFIRMATION_REQUIRED" and "36AAACR1234A1Z4" in r.say, r)
ex.answer("no")
r = ex.start({"operation": "CREATE_CUSTOMER", "name": "Kiran Stores", "gstin": "36AAACR1234A1Z5"})
check("GSTIN with a wrong check character -> INVALID", r.status == "INVALID_COMMAND", r)

# ======================================================================== G DELETE_BILL (AUTH + manual CONFIRM)
sec("G DELETE_BILL (password + manual CONFIRM click; only in the registered test company)")
ex, op, cat, al, fx, ev = make()
r = ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
r0 = ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Alpha"})
check("C04: a bill with a payment received is never deleted by voice (linked money), no password asked",
      r0.status == "INVALID_COMMAND" and "received" in r0.say and not ex.pending and op.deleted == [], r0)
check("default config: identifies the bill, then NOT_ACTIVATED; engine untouched",
      r.status == "NOT_ACTIVATED" and "₹500" in r.say and op.deleted == [], r)
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL"], op_cls=FakeOperator)
r = ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
check("switched on, but the engine has no delete step -> NOT_ACTIVATED", r.status == "NOT_ACTIVATED", r)
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL"], register=False)
r = ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
check("switched on + engine step, but NOT the registered isolated test company -> NOT_ACTIVATED",
      r.status == "NOT_ACTIVATED" and op.deleted == [] and "test company" in str(r.data.get("reason")), r)
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL"], password=False)
r = ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
check("no password set -> AUTH_FAILED, nothing deleted", r.status == "AUTH_FAILED" and op.deleted == [], r)
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL"])
r = ex.start({"operation": "DELETE_BILL", "bill_number": 99})
check("invalid bill -> NOT_FOUND, no password asked", r.status == "NOT_FOUND" and not ex.pending, r)
r = ex.start({"operation": "DELETE_BILL", "bill_number": 1})
check("ambiguous bill -> AMBIGUOUS, no password asked", r.status == "AMBIGUOUS" and not ex.pending, r)
r = ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
check("bill shown + AUTH_REQUIRED", r.status == "AUTH_REQUIRED" and r.needs_password and "FIXTURE Beta Only" in r.say
      and "₹500" in r.say, r)
r = ex.answer("yes")
check("a spoken 'yes' does not skip the password", r.status == "AUTH_REQUIRED" and op.deleted == [], r)
r = ex.answer(PW.lower())
check("a spoken password is not accepted", r.status == "AUTH_REQUIRED" and "password box" in r.say, r)
r = ex.password("")
check("missing password -> still AUTH_REQUIRED", r.status == "AUTH_REQUIRED", r)
r = ex.password("wrong-one")
check("wrong password -> AUTH_REQUIRED, tries left", r.status == "AUTH_REQUIRED" and "1 try left" in r.say, r.say)
r = ex.password(PW)
check("correct password -> APPROVAL_REQUIRED (manual CONFIRM click, bill named)", r.status == "APPROVAL_REQUIRED"
      and "bill 2" in r.say and "CONFIRM" in r.say, r)
r = ex.answer("yes")
check("a spoken yes after the password does NOT delete", r.status == "APPROVAL_REQUIRED" and op.deleted == [], r)
r = ex.answer("no")
check("no -> 'Deletion was cancelled.', Vyapar untouched", r.status == "CONFIRMATION_CANCELLED"
      and r.say == "Deletion was cancelled." and op.deleted == [], r)
ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
ex.password(PW)
r = click(ex)
check("password + CONFIRM click -> deleted through the engine step, verified gone, SUCCESS, journalled",
      r.status == "SUCCESS" and op.deleted and "no longer in" in r.verification
      and [x["state"] for x in ex.journal.records()][-2:] == ["EXECUTING", "SUCCEEDED"], r)
r = ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
check("deleted bill is really gone (re-read)", r.status == "NOT_FOUND", r)
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL"], really=False)
ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
ex.password(PW)
r = click(ex)
check("engine step ran but the bill is still there -> UNKNOWN_OUTCOME (never SUCCESS)", r.status == "UNKNOWN_OUTCOME"
      and ex.journal.unresolved(), r)


class DeleteTwoOp(TestOp):
    def delete_bill(self, target):
        super().delete_bill(target)
        super().delete_bill({"sale_id": 1})                       # Vyapar removed another bill as well


ex, op, cat, al, fx, ev = make(live=["DELETE_BILL"], op_cls=DeleteTwoOp)
ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
ex.password(PW)
r = click(ex)
check("C04: the bill is gone but ANOTHER bill disappeared too -> UNKNOWN_OUTCOME, writes blocked",
      r.status == "UNKNOWN_OUTCOME" and ex._write_blocker() is not None, r)
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL"])
ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
ex.password(PW)
db = sqlite3.connect(fx)
db.execute("update kb_transactions set txn_current_balance = 400 where txn_id = 4")    # a payment arrived meanwhile
db.commit()
db.close()
r = click(ex)
check("C04: a payment arrived after approval -> not deleted", r.status == "CONFIRMATION_CANCELLED" and op.deleted == [], r)
# Owner-declared development company (firms without 'TEST'): MAC-bound, one mutation firm, pre-existing bills protected
from vvoice import integrity as IG2  # noqa: E402
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL", "RECORD_PAYMENT"], register=False)
name = os.path.splitext(os.path.basename(fx))[0]
try:
    IG2.declared_registration(fx, "FIXTURE Beta", "wrong name", [1, 2, 3])
    check("declared registration needs the exact typed company name", False)
except ValueError:
    check("declared registration needs the exact typed company name", True)
reg = IG2.declared_registration(fx, "FIXTURE Beta", name, [1, 2])
ex.cfg["mutation_test_company"] = reg
check("a valid owner-declared registration allows mutations", IG2.mutation_company_ok(ex.cfg, fx, NO_VYAPAR_DIR)[0])
r = ex.start({"operation": "RECORD_PAYMENT", "bill_number": 2, "firm": "FIXTURE Alpha", "amount": 100, "payment_type": "Cash"})
check("a bill of another firm than the mutation firm -> refused before any password", r.status == "NOT_ACTIVATED"
      and "only bills of FIXTURE Beta" in r.say and not ex.pending and op.payments == [], r)
r = ex.start({"operation": "RECORD_PAYMENT", "bill_number": 1, "firm": "FIXTURE Beta", "amount": 100, "payment_type": "Cash"})
check("a protected pre-existing bill -> refused", r.status == "NOT_ACTIVATED" and "protected" in r.say and not ex.pending, r)
r = ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
check("a NEW bill of the mutation firm (not in the protected list) -> password asked", r.status == "AUTH_REQUIRED", r)
ex.abandon("test")
tampered = dict(reg, mutation_firms=["FIXTURE Alpha"])
check("a hand-edited registration (other mutation firm) is refused",
      not IG2.mutation_company_ok(dict(ex.cfg, mutation_test_company=tampered), fx, NO_VYAPAR_DIR)[0])
tampered = dict(reg, protected_sale_ids=[])
check("a hand-edited registration (protected list emptied) is refused",
      not IG2.mutation_company_ok(dict(ex.cfg, mutation_test_company=tampered), fx, NO_VYAPAR_DIR)[0])
forged = {k: v for k, v in reg.items() if k != "mac"}
check("a registration without its MAC is refused",
      not IG2.mutation_company_ok(dict(ex.cfg, mutation_test_company=forged), fx, NO_VYAPAR_DIR)[0])
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL"])
ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
r = None
for _ in range(3):
    r = ex.password("bad-guess")
check("3 wrong passwords -> AUTH_FAILED, operation dropped", r.status == "AUTH_FAILED" and not ex.pending
      and op.deleted == [], r)
ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
r = ex.answer("cancel")
check("cancel during authentication -> cancelled", r.status == "CONFIRMATION_CANCELLED" and op.deleted == [], r)
clk = Clock()
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL"], clock=clk)
for i in range(AU.MAX_FAILURES):
    if not ex.pending:
        ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
    r = ex.password("x" + str(i))
r = ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
check("5 failures -> locked out (even the right password later)", r.status == "AUTH_FAILED" and "Too many" in r.say, r)
clk.t += AU.LOCK_SECONDS + 1
r = ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
check("lock expires", r.status == "AUTH_REQUIRED", r)
text = open(al.path, encoding="utf-8").read()
check("audit never contains a password or a guess", PW not in text and "bad-guess" not in text and "x0" not in text)
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL"])
ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
ex.password("wrong-one")
ex.password(PW)
click(ex)
recs = al.read()
kinds = [(x["event"], x.get("result")) for x in recs]
check("audit: failed + successful auth attempts recorded", ("auth_attempt", "WRONG") in kinds and ("auth_attempt", "OK") in kinds,
      kinds)
last = [x for x in recs if x.get("event") == "operation"][-1]
check("audit: the deletion record has target, auth, manual approval, execution, verification",
      last["operation"] == "DELETE_BILL" and last["result"] == "SUCCESS" and last["target"]["invoice_no"] == "2"
      and last["auth"] == "ok" and last["confirmation"] == "manual approval" and last["execution"] == "executed"
      and "no longer" in last["verification"] and last["session"] == "test", last)
check("audit chain intact", A.verify_chain(al.path)[0])

# ======================================================================== H bypass attempts
sec("H security cannot be bypassed (forged / stale / replayed / wrong target)")
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL", "MARK_PAID"])
cmd = {"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"}
prep = ex._prep_delete_bill(cmd)
forged = _Ticket("DELETE_BILL", O.fingerprint(cmd), O.AUTH_CONFIRM, ex.clock())
forged.confirmed = forged.authenticated = forged.approved = True
r = ex._execute(cmd, prep, forged)
check("forged ticket (not issued here) -> refused, nothing deleted", r.status == "INVALID_COMMAND" and op.deleted == [], r)
ex.start(cmd)
t = ex.pending["ticket"]
r = ex._execute(cmd, prep, t)
check("issued ticket without password/approval -> refused", r.status == "INVALID_COMMAND" and op.deleted == [], r)
ex.pending = None
ex.start(cmd)
t = ex.pending["ticket"]
t.confirmed = t.approved = True
r = ex._execute(cmd, prep, t)
check("approved flag set without authentication -> refused", r.status == "INVALID_COMMAND" and "authenticated" in r.say
      and op.deleted == [], r)
ex.pending = None
ex.start(cmd)
ex.password(PW)
t = ex.pending["ticket"]
r = ex._execute(cmd, prep, t)
check("authenticated but no manual click -> refused", r.status == "INVALID_COMMAND" and "manual approval" in r.say
      and op.deleted == [], r)
ex.pending = None
ex.approver.cancel_all()
ex.start(cmd)
ex.password(PW)
t = ex.pending["ticket"]
t.approved = True
other = dict(cmd, bill_number=1, firm="FIXTURE Beta")
r = ex._execute(other, ex._prep_delete_bill(cmd), t)
check("ticket for bill 2 used for bill 1 -> refused", r.status == "INVALID_COMMAND" and op.deleted == [], r)
ex.pending = None
ex.approver.cancel_all()
# forged manual approvals
ex.start(cmd)
ex.password(PW)
for name, tok in [("no token", None), ("empty dict", {}),
                  ("forged signature", {"binding": ex.pending["binding"], "nonce": "n", "approved_at": 0,
                                        "expires": 9e12, "sig": "00" * 32}),
                  ("transcript text", "yes I approve, confirmed")]:
    r = ex.manual(tok)
    check(f"forged manual approval refused: {name}", r.status == "INVALID_COMMAND" and op.deleted == [], r)
req = ex.approver.open_request()
other_binding = dict(req["binding"], target="different-bill")
ex.approver._requests[req["request_id"]]["binding"] = other_binding     # an approval for a DIFFERENT bill
tok = ex.approver.approve(req["request_id"])
r = ex.manual(tok)
check("approval for a different record / values -> refused", r.status == "INVALID_COMMAND" and op.deleted == [], r)
ex.abandon("test")
import threading as _th  # noqa: E402
ex.start(cmd)
ex.password(PW)
req = ex.approver.open_request()
err = []
th = _th.Thread(target=lambda: err.append(_try(ex.approver.approve, req["request_id"])))


def _try(fn, *a):
    try:
        fn(*a)
        return "approved"
    except PermissionError as e:
        return str(e)


th.start()
th.join()
check("the voice/agent thread can never create a manual approval", err and "button" in err[0], err)
tok = ex.approver.approve(req["request_id"])
tok2 = dict(tok)
r = ex.manual(tok)
check("real click -> deleted", r.status == "SUCCESS" and len(op.deleted) == 1, r)
ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
ex.password(PW)
r = ex.manual(tok2)
check("replayed (used) approval -> refused", r.status == "INVALID_COMMAND" and len(op.deleted) == 1, r)
ex.abandon("test")
clk = Clock()
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL"])
ex.approver._clock = lambda: clk.t
ex.start(cmd)
ex.password(PW)
req = ex.approver.open_request()
tok = ex.approver.approve(req["request_id"])
clk.t += 10_000
r = ex.manual(tok)
check("expired approval -> refused", r.status == "INVALID_COMMAND" and "expired" in r.say and op.deleted == [], r)
ex.abandon("test")
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL"])
ex.start(cmd)
ex.password(PW)
db = sqlite3.connect(fx)
db.execute("update kb_transactions set txn_current_balance = 60 where txn_id = 4")     # the bill changed meanwhile
db.commit()
db.close()
r = click(ex)
check("the bill's money values changed after approval -> NOT done (authorization invalidated)",
      r.status == "CONFIRMATION_CANCELLED" and "changed" in r.say and op.deleted == [], r)
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL"])
ex.start(cmd)
ex.password(PW)
db = sqlite3.connect(fx)
db.execute("update kb_firms set firm_name = 'FIXTURE Gamma' where firm_id = 2")          # company identity changed
db.commit()
db.close()
r = click(ex)
check("company identity changed after approval -> NOT done", r.status in ("CONFIRMATION_CANCELLED", "NOT_ACTIVATED")
      and op.deleted == [], r)
for bad_cmd in ({"operation": "DELETE_BILL", "bill_number": 1, "firm": "FIXTURE Beta", "confirmed": True,
                 "authenticated": True},
                {"operation": "DELETE_BILL", "bill_number": 1, "firm": "FIXTURE Beta", "security": "SAFE"},
                {"operation": "DELETE_BILL", "bill_number": 1, "firm": "FIXTURE Beta", "approval": {"sig": "x"}},
                {"operation": "GET_PAYMENT_STATUS", "bill_number": 1},
                {"operation": "delete_bill", "bill_number": 1}, "DELETE_BILL 1", None):
    r = ex.start(bad_cmd)
    check(f"malformed/malicious command refused: {bad_cmd!r}"[:110], r.status == "INVALID_COMMAND" and not ex.pending, r)
ex, op, cat, al, fx, ev = make(live=["MARK_PAID"])
r = ex.start({"operation": "MARK_PAID", "bill_number": 1, "firm": "FIXTURE Beta", "payment_type": "Cash"})
check("payment op needs the password (never SAFE, never spoken-only)", r.status == "AUTH_REQUIRED" and op.payments == [], r)
ex.abandon("test")
check("abandoned operation audited", al.read()[-1]["result"] == "CONFIRMATION_CANCELLED"
      and "abandoned" in al.read()[-1]["confirmation"])
# concurrency, emergency stop, uncertain outcome
from vvoice import integrity as IG  # noqa: E402
ex, op, cat, al, fx, ev = make(live=["MARK_PAID"])
ex.start({"operation": "MARK_PAID", "bill_number": 1, "firm": "FIXTURE Beta", "payment_type": "Cash"})
ex.password(PW)
other_lock = IG.WriteLock(ex.write_lock.path)
check("(setup) another process holds the write lock", other_lock.acquire())
r = click(ex)
check("concurrent write -> BUSY, nothing changed", r.status == "BUSY" and op.payments == [], r)
other_lock.release()
estop = {"on": None}
ex, op, cat, al, fx, ev = make(live=["MARK_PAID"], estop=lambda: estop["on"])
ex.start({"operation": "MARK_PAID", "bill_number": 1, "firm": "FIXTURE Beta", "payment_type": "Cash"})
ex.password(PW)
estop["on"] = "STOP file present"
r = click(ex)
check("emergency stop active at execution -> BLOCKED, nothing changed", r.status == "BLOCKED" and op.payments == [], r)
estop["on"] = None
ex.start({"operation": "MARK_PAID", "bill_number": 1, "firm": "FIXTURE Beta", "payment_type": "Cash"})
ex.password(PW)
ex.invalidate_all("emergency stop (Pause key)")
check("emergency stop invalidates every pending authorization", ex.pending is None and not ex._issued
      and ex.approver.open_request() is None)
r = ex.start({"operation": "MARK_PAID", "bill_number": 1, "firm": "FIXTURE Beta", "payment_type": "Cash"})
check("... and latches: writes BLOCKED until a person clicks RESUME", r.status == "BLOCKED", r)
ex.resume_after_stop()
r = ex.start({"operation": "MARK_PAID", "bill_number": 1, "firm": "FIXTURE Beta", "payment_type": "Cash"})
check("after RESUME the operation can be asked again", r.status == "AUTH_REQUIRED", r)
ex.abandon("test")


class CrashOp(TestOp):
    def record_payment(self, target, amount, payment_type, approve=None):
        self.payments.append((target["sale_id"], amount / 2, payment_type))   # approved save half-landed, then a crash
        db = sqlite3.connect(self.fixture)
        db.execute("update kb_transactions set txn_current_balance = round(txn_current_balance - ?, 2) where txn_id = ?",
                   (amount / 2, target["sale_id"]))
        db.commit()
        db.close()
        raise RuntimeError("Vyapar window disappeared")


ex, op, cat, al, fx, ev = make(live=["MARK_PAID"], op_cls=CrashOp)
ex.start({"operation": "MARK_PAID", "bill_number": 1, "firm": "FIXTURE Beta", "payment_type": "Cash"})
ex.password(PW)
r = click(ex)
check("crash in the middle of a payment -> UNKNOWN_OUTCOME (never retried)", r.status == "UNKNOWN_OUTCOME"
      and len(op.payments) == 1, r)
r = ex.start({"operation": "MARK_PAID", "bill_number": 1, "firm": "FIXTURE Beta", "payment_type": "Cash"})
check("... every further financial write BLOCKED until reconciled", r.status == "BLOCKED" and len(op.payments) == 1, r)
j = IG.Journal(ex.journal.path)
j.begin("restart-test", "MARK_PAID", {}, {}, "fp")                     # power cut: EXECUTING with no end
check("an EXECUTING record without an end (restart) counts as unresolved",
      any(u["op_id"] == "restart-test" for u in IG.Journal(ex.journal.path).unresolved()))
try:
    ex.reconcile("restart-test", "checked")
    check("reconcile from the main (window) thread works", True)
except PermissionError:
    check("reconcile from the main (window) thread works", False)
err = []
th = _th.Thread(target=lambda: err.append(_try(ex.reconcile, "x", "y")))
th.start()
th.join()
check("the voice/agent thread cannot reconcile", err and "button" in err[0], err)

# ======================================================================== I payments
sec("I payments (password + manual CONFIRM, gated, test company only)")
ex, op, cat, al, fx, ev = make()
r = ex.start({"operation": "MARK_PAID", "bill_number": 2, "firm": "FIXTURE Alpha", "payment_type": "Cash", "payment_type": "Cash"})
check("default config: payment change NOT_ACTIVATED, bill shown", r.status == "NOT_ACTIVATED" and "₹1,560" in r.say
      and op.payments == [], r)
ex, op, cat, al, fx, ev = make(live=["MARK_PARTIAL", "MARK_PAID", "MARK_UNPAID", "UPDATE_PAYMENT"])
r = ex.start({"operation": "MARK_PARTIAL", "bill_number": 2, "firm": "FIXTURE Alpha", "amount_paid": 1000, "payment_type": "Cash", "payment_type": "Cash"})
check("MARK_PARTIAL: password first", r.status == "AUTH_REQUIRED", r.say)
r = ex.password(PW)
check("... then the CONFIRM click, which states old -> new paid and balance",
      r.status == "APPROVAL_REQUIRED" and "₹500 to ₹1,000" in r.say and "balance ₹560" in r.say, r.say)
r = click(ex)
check("click -> verified from the company file: paid ₹1,000, outstanding ₹560",
      r.status == "SUCCESS" and "₹1,000 paid" in r.verification and "₹560" in r.verification, r)
for c, frag in [({"operation": "MARK_PARTIAL", "bill_number": 2, "firm": "FIXTURE Alpha", "amount_paid": 5000, "payment_type": "Cash"}, "more than"),
                ({"operation": "MARK_PARTIAL", "bill_number": 2, "firm": "FIXTURE Alpha", "amount_paid": 1560, "payment_type": "Cash"}, "full total"),
                ({"operation": "MARK_PAID", "bill_number": 2, "firm": "FIXTURE Alpha", "amount_paid": 900, "payment_type": "Cash"}, "Fully paid means"),
                ({"operation": "UPDATE_PAYMENT", "bill_number": 2, "firm": "FIXTURE Alpha", "amount_paid": 1560,
                  "status": "PARTIAL", "payment_type": "Cash"}, "not partly"),
                ({"operation": "UPDATE_PAYMENT", "bill_number": 2, "firm": "FIXTURE Alpha", "amount_paid": 1000, "payment_type": "Cash"}, "already shows"),
                ({"operation": "MARK_UNPAID", "bill_number": 2, "firm": "FIXTURE Beta"}, "already shows")]:
    r = ex.start(c)
    check(f"inconsistent / duplicate payment refused: {frag}", r.status == "INVALID_COMMAND" and frag in r.say
          and not ex.pending, r.say)
r = ex.start({"operation": "MARK_PAID", "bill_number": 99, "payment_type": "Cash"})
check("invalid bill -> NOT_FOUND", r.status == "NOT_FOUND", r)
r = ex.start({"operation": "MARK_PAID", "bill_number": 1, "payment_type": "Cash"})
check("ambiguous bill -> AMBIGUOUS", r.status == "AMBIGUOUS", r)
ex.start({"operation": "UPDATE_PAYMENT", "bill_number": 2, "firm": "FIXTURE Alpha", "amount_paid": 1560, "payment_type": "Cash", "payment_type": "Cash"})
ex.password(PW)
r = click(ex)
check("UPDATE_PAYMENT to the full total -> paid, verified", r.status == "SUCCESS" and "outstanding ₹0" in r.verification, r)
r = ex.start({"operation": "UPDATE_PAYMENT", "bill_number": 2, "firm": "FIXTURE Alpha", "amount_paid": 1560, "payment_type": "Cash", "payment_type": "Cash"})
check("repeating the same payment (replayed transcript) -> refused, nothing changed",
      r.status == "INVALID_COMMAND" and "already shows" in r.say and len(op.payments) == 2, r)
# C01: persistent operation identity and duplicate prevention, decided from the journal right before the write
ex, op, cat, al, fx, ev = make(live=["MARK_PARTIAL"])
ex.start({"operation": "MARK_PARTIAL", "bill_number": 2, "firm": "FIXTURE Alpha", "amount_paid": 1000, "payment_type": "Cash", "payment_type": "Cash"})
ex.password(PW)
ex.journal.begin(ex.pending["ticket"].op_id, "MARK_PARTIAL", {}, {}, "other")    # that op id already ran once
ex.journal.end(ex.pending["ticket"].op_id, "FAILED", "earlier attempt")
r = click(ex)
check("an op id that already began can never run again (replay after restart) -> DUPLICATE, nothing paid",
      r.status == "DUPLICATE" and op.payments == [], r)
ex.start({"operation": "MARK_PARTIAL", "bill_number": 2, "firm": "FIXTURE Alpha", "amount_paid": 1000, "payment_type": "Cash", "payment_type": "Cash"})
ex.password(PW)
p = ex.pending
same_fp = O.fingerprint([p["cmd"], p["prep"].target])
ex.journal.begin("earlier-op", "MARK_PARTIAL", p["cmd"], p["prep"].target, same_fp)
ex.journal.end("earlier-op", "SUCCEEDED", "verified")
r = click(ex)
check("exactly the same payment already SUCCEEDED in the journal -> DUPLICATE, nothing paid",
      r.status == "DUPLICATE" and op.payments == [], r)
check("... and the refusal is audited", any(x.get("result") == "DUPLICATE" for x in al.read()))
ex, op, cat, al, fx, ev = make(live=["MARK_PAID"], really=False)
ex.start({"operation": "MARK_PAID", "bill_number": 2, "firm": "FIXTURE Alpha", "payment_type": "Cash"})
ex.password(PW)
r = click(ex)
check("engine ran but Vyapar shows no change -> UNKNOWN_OUTCOME (never SUCCESS)", r.status == "UNKNOWN_OUTCOME", r)
# C03: payment semantics - one Payment-In of an exact amount, never a reversal, never a default payment type
ex, op, cat, al, fx, ev = make(live=["MARK_UNPAID", "RECORD_PAYMENT", "UPDATE_PAYMENT", "PAYMENT_HISTORY"])
r = ex.start({"operation": "MARK_UNPAID", "bill_number": 2, "firm": "FIXTURE Alpha"})
check("MARK_UNPAID (even switched on) -> refused: no engine reverses payments, nothing deleted",
      r.status == "NOT_ACTIVATED" and "reversal" in r.say and op.payments == [] and not ex.pending, r)
r = ex.start({"operation": "UPDATE_PAYMENT", "bill_number": 2, "firm": "FIXTURE Alpha", "amount_paid": 200,
              "payment_type": "Cash"})
check("lowering the paid amount -> refused as a reversal, nothing changed",
      r.status == "NOT_ACTIVATED" and "reversal" in r.say and op.payments == [], r)
r = ex.start({"operation": "RECORD_PAYMENT", "bill_number": 2, "firm": "FIXTURE Alpha", "amount": 300})
check("no payment type said -> asked (never assumed)", r.status == "NEEDS_INPUT" and "cash" in r.say.lower(), r)
r = ex.answer("by upi")
check("a non-cash payment type -> refused with the reason", r.status == "INVALID_COMMAND" and "Cash" in r.say, r)
r = ex.start({"operation": "RECORD_PAYMENT", "bill_number": 2, "firm": "FIXTURE Alpha", "amount": 300})
r = ex.answer("cash")
check("'cash' -> password asked, then the preview names the new payment and the new balance",
      r.status == "AUTH_REQUIRED", r)
r = ex.password(PW)
check("... preview: payment of 300, paid 500 -> 800, balance 760",
      r.status == "APPROVAL_REQUIRED" and "payment of ₹300" in r.say and "₹500 to ₹800" in r.say and "₹760" in r.say,
      r.say)
r = click(ex)
check("RECORD_PAYMENT -> one Payment-In of exactly 300, verified from the company file, nothing else changed",
      r.status == "SUCCESS" and op.payments == [(3, 300.0, "Cash")] and "no other bill changed" in r.verification, r)
r = ex.start({"operation": "RECORD_PAYMENT", "bill_number": 2, "firm": "FIXTURE Alpha", "amount": 300,
              "payment_type": "Cash"})
check("the same payment again (repeated transcript) -> DUPLICATE before any password", r.status == "DUPLICATE"
      and not ex.pending and len(op.payments) == 1, r)
r = ex.start({"operation": "RECORD_PAYMENT", "bill_number": 2, "firm": "FIXTURE Alpha", "amount": 5000,
              "payment_type": "Cash"})
check("a payment above the balance -> refused", r.status == "INVALID_COMMAND" and "more than" in r.say, r)
r = ex.start({"operation": "PAYMENT_HISTORY", "bill_number": 2, "firm": "FIXTURE Alpha"})
check("PAYMENT_HISTORY -> NOT_ACTIVATED with the verified totals (no unverified payment list)",
      r.status == "NOT_ACTIVATED" and "paid" in r.say.lower(), r)
ex, op, cat, al, fx, ev = make(live=["RECORD_PAYMENT"])
ex.start({"operation": "RECORD_PAYMENT", "bill_number": 2, "firm": "FIXTURE Alpha", "amount": 100, "payment_type": "Cash"})
ex.password(PW)
db = sqlite3.connect(fx)
db.execute("update kb_transactions set txn_current_balance = 900 where txn_id = 3")    # someone paid in Vyapar meanwhile
db.commit()
db.close()
r = click(ex)
ex2, op2, cat2, al2, fx2, ev2 = make(live=["RECORD_PAYMENT"])
op2.form_override = {"linked": [["7", "100"]]}
ex2.start({"operation": "RECORD_PAYMENT", "bill_number": 2, "firm": "FIXTURE Alpha", "amount": 100, "payment_type": "Cash"})
ex2.password(PW)
r2 = click(ex2)
check("C06: Vyapar's Payment-In linked to another bill -> no approval written, nothing saved, not UNKNOWN",
      r2.status == "EXECUTION_FAILED" and op2.payments == [] and not ex2.journal.unresolved(), r2)
check("balance changed after approval -> not paid (fresh re-read before the write)", r.status == "CONFIRMATION_CANCELLED"
      and op.payments == [], r)


class OverPayOp(TestOp):
    def record_payment(self, target, amount, payment_type, approve=None):
        super().record_payment(target, amount, payment_type, approve)
        db = sqlite3.connect(self.fixture)
        db.execute("update kb_transactions set txn_current_balance = 0 where txn_id = 4")    # another bill changed too
        db.commit()
        db.close()
        return {"done": True}


ex, op, cat, al, fx, ev = make(live=["RECORD_PAYMENT"], op_cls=OverPayOp)
ex.start({"operation": "RECORD_PAYMENT", "bill_number": 2, "firm": "FIXTURE Alpha", "amount": 100, "payment_type": "Cash"})
ex.password(PW)
r = click(ex)
check("the payment landed but ANOTHER bill changed too -> UNKNOWN_OUTCOME, writes blocked", r.status == "UNKNOWN_OUTCOME"
      and ex._write_blocker() is not None, r)
ex, op, cat, al, fx, ev = make(live=["CHANGE_FIRM"])
op.ensure_sale()
r = ex.start({"operation": "CHANGE_FIRM", "firm": "fixture beta"})
check("CHANGE_FIRM (activated in test): selected + read back", r.status == "SUCCESS" and "FIXTURE Beta" in r.say, r)
r = ex.start({"operation": "CHANGE_FIRM", "firm": "fixture"})
check("CHANGE_FIRM ambiguous firm -> asks", r.status == "AMBIGUOUS" and "Which one" in r.say, r)
r = ex.start({"operation": "CHANGE_FIRM", "firm": "gamma"})
check("CHANGE_FIRM unknown firm -> NOT_FOUND", r.status == "NOT_FOUND", r)
# C02: Vyapar must have the configured company open (currentDB.txt) for a firm change or any write
other_dir = os.path.join(TMP, "vyapar_other_company")
os.makedirs(other_dir, exist_ok=True)
open(os.path.join(other_dir, "currentDB.txt"), "w", encoding="utf-8").write(os.path.join(TMP, "someone-else.vyp"))
sel_before = list(op.firm_selected)
ex.cfg["_vyapar_dir"] = other_dir
r = ex.start({"operation": "CHANGE_FIRM", "firm": "fixture alpha"})
check("CHANGE_FIRM while Vyapar shows another company -> NOT_READY, nothing selected",
      r.status == "NOT_READY" and op.firm_selected == sel_before, r)
check("... and every persistent write is BLOCKED", ex._write_blocker() is not None and "different company"
      in ex._write_blocker()[1])
open(os.path.join(other_dir, "currentDB.txt"), "w", encoding="utf-8").write(fx)
check("the configured company open in Vyapar -> not blocked", ex._wrong_company() is None)
ex.cfg["_vyapar_dir"] = NO_VYAPAR_DIR
ex, op, cat, al, fx, ev = make()
r = ex.start({"operation": "CHANGE_FIRM", "firm": "fixture beta"})
check("CHANGE_FIRM default config -> NOT_ACTIVATED, nothing selected", r.status == "NOT_ACTIVATED" and op.firm_selected == [], r)
r = ex.start({"operation": "OPEN_BILL", "bill_number": 2, "firm": "FIXTURE Alpha"})
check("OPEN_BILL default -> NOT_ACTIVATED, suggests 'show bill'", r.status == "NOT_ACTIVATED" and "show bill" in r.say, r)
r = ex.start({"operation": "CANCEL_INVOICE", "bill_number": 2, "firm": "FIXTURE Alpha"})
check("CANCEL_INVOICE default -> NOT_ACTIVATED", r.status == "NOT_ACTIVATED", r)

# ======================================================================== J auth + audit modules
sec("J auth and audit modules")
ap = os.path.join(TMP, "authmod.json")
AU.set_password("abcdef1", ap, iterations=1000)
raw = open(ap, encoding="utf-8").read()
check("auth file holds a salted PBKDF2 hash, not the password",
      "abcdef1" not in raw and json.loads(raw)["algorithm"] == "pbkdf2_sha256" and len(json.loads(raw)["salt"]) == 32)
check("check() right / wrong", AU.check("abcdef1", ap) and not AU.check("abcdef2", ap) and not AU.check("", ap))
AU.set_password("abcdef1", ap + "2", iterations=1000)
check("same password, different salt -> different hash",
      json.loads(open(ap + "2", encoding="utf-8").read())["hash"] != json.loads(raw)["hash"])
for badpw in ("short", " spaced ", 12345678):
    try:
        AU.set_password(badpw, ap + "3", iterations=1000)
        check(f"weak password refused: {badpw!r}", False)
    except (ValueError, TypeError):
        check(f"weak password refused: {badpw!r}", True)
check("default iterations >= 600000", AU.ITERATIONS >= 600_000)
check("sanitize drops password-like keys at any depth",
      A.sanitize({"a": 1, "password": "x", "n": {"Passcode": 1, "auth_token": 2, "ok": [{"secret": 3, "pin": 4}]}})
      == {"a": 1, "n": {"ok": [{}]}})
lp = os.path.join(TMP, "chain.jsonl")
L = A.AuditLog(lp, session="s")
for i in range(3):
    L.record("operation", operation="X", n=i, password="never")
check("audit records written without the password field", "never" not in open(lp, encoding="utf-8").read())
check("chain verifies", A.verify_chain(lp) == (True, "chain intact"))
lines = open(lp, encoding="utf-8").read().splitlines()
open(lp, "w", encoding="utf-8").write("\n".join([lines[0], lines[2]]) + "\n")
check("removed record detected", not A.verify_chain(lp)[0])
t = json.loads(lines[1])
t["result"] = "FORGED"
open(lp, "w", encoding="utf-8").write("\n".join([lines[0], json.dumps(t), lines[2]]) + "\n")
check("edited record detected", not A.verify_chain(lp)[0])

# ======================================================================== K agent end to end
sec("K agent end to end (simulated Vyapar, fixture company file)")


def agent(live=()):
    ex, op, cat, al, fx, ev = make(live=live)
    said, outs = [], []

    def out(k, v):
        outs.append((k, v))
        if k == "say":
            said.append(v)
    ag = Agent(cat, op, out)
    ag.cfg = dict(ag.cfg, **ex.cfg)
    ag.ops = ag._make_executor(ag.cfg, company_file=fx, authenticator=ex.auth, audit=al, today=MF.TODAY,
                               journal=ex.journal, write_lock=ex.write_lock, estop_active=lambda: None)
    return ag, op, al, said, outs


def ag_click(ag):
    """The person's APPROVE / CONFIRM click (main thread), delivered like the window does."""
    req = ag.approver.open_request()
    ag.handle_manual(ag.approver.approve(req["request_id"]) if req else None)


check("an agent on the SIMULATED Vyapar never writes the real audit trail",
      Agent(catalog(), FakeOperator(catalog()), lambda k, v: None).ops.audit.path.endswith("audit-simulated.jsonl"))
ag, op, al, said, outs = agent()
ag.handle("How much is pending on bill 2 of fixture alpha?")
tr = [v for k, v in outs if k == "pipeline"][-1]
check("voice query answered from the company file", "₹1,060" in said[-1], said[-1])
check("pipeline command == executed command",
      tr["command"] == {"operation": "BILL_BALANCE", "bill_number": 2, "firm": "fixture alpha"}
      and tr["op"]["executed_command"] == tr["command"] and tr["op"]["status"] == "SUCCESS", tr.get("op"))
check("UI got an op event with status + verification",
      any(k == "op" and v["status"] == "SUCCESS" and v["verification"] for k, v in outs))
ag5, op5, al5, said5, outs5 = agent()
ag5.handle("Sale for fixture shared customer, add 2 widget cloth at 10.")   # opens a sale question (new item?)
check("(setup) a sale question is open", (ag5.pending or {}).get("kind") not in (None, "op"), ag5.pending)
rows_before = [dict(r) for r in op5.rows]
ag5.handle("Delete bill number 2 of fixture beta.")
check("live D5: a business command while a sale question is open reaches the executor (not taken as an answer)",
      any(r.get("operation") == "DELETE_BILL" and r.get("result") == "NOT_ACTIVATED" for r in al5.read())
      and "isn't switched on" in said5[-1] and (ag5.pending or {}).get("kind") != "create", said5[-1])
check("... and the pending sale draft is not modified or discarded", op5.sale_open and op5.rows == rows_before
      and not op5.discarded, op5.rows)
ag.handle("How much does fixture shared custmer owe us?")          # a misheard name, like real Wispr 'Stel Ramraju'
check("read with one similar name -> 'Did you mean X? Yes or no.' (nothing guessed)",
      "Did you mean FIXTURE Shared Customer? Yes or no." in said[-1] and (ag.pending or {}).get("kind") == "op", said[-1])
ag.handle("Yes.")
check("yes -> the same read for the suggested name", "FIXTURE Shared Customer: 2 bills" in said[-1] and not ag.pending,
      said[-1])
ag.handle("How much does fixture shared custmer owe us?")
ag.handle("No.")
check("no -> nothing answered, question closed", "₹" not in said[-1] and not ag.pending, said[-1])
ag.handle("How much does fixture shared custmer owe us?")
ag.handle("How much is outstanding?")
check("a new read while 'Did you mean' waits: answered", "₹2,660" in said[-1], said[-1])
ag.ops.pending = None
ag.pending = None
ag.handle("Delete bill maybe 2.")
check("hedged delete -> clarification, audited, nothing pending", "can't safely tell" in said[-1] and not ag.pending
      and al.read()[-1]["result"] == "AMBIGUOUS" and al.read()[-1]["operation"] == "DELETE_BILL", said[-1])
ag.handle("Mark it paid.")
check("'mark it paid' -> asks which bill", "Which saved bill" in said[-1] and not ag.pending, said[-1])
ag.handle("Delete bill 2 of fixture beta.")
check("delete (not activated) -> explained, Vyapar untouched", "isn't switched on" in said[-1], said[-1])
ag.handle("Change the firm to Rani Lu.")
check("change firm (not activated / unknown here) -> no switch", op.firm_shown == "rajulu" and said[-1], said[-1])
ag.handle("Create a new item Woollen Cap.")
check("create item asks the price (pending)", "selling price" in said[-1] and (ag.pending or {}).get("kind") == "op",
      said[-1])
ag.handle("How much is outstanding?")
check("a read while a question waits: answered and the question kept", "₹2,660" in said[-1] and "Now:" in said[-1]
      and (ag.pending or {}).get("kind") == "op", said[-1])
ag.handle("450")
check("price answer -> confirmation", "Yes or no" in said[-1], said[-1])
ag.handle("Yes.")
check("spoken yes -> form prepared, APPROVE click asked, nothing saved", op.created == [] and "APPROVE" in said[-1]
      and (ag.pending or {}).get("stage") == "APPROVAL_REQUIRED", said[-1])
ag.handle("Approve.")
check("spoken 'Approve.' never saves", op.created == [] and "doesn't save" in said[-1], said[-1])
ag_click(ag)
check("APPROVE click -> created", op.created == [("item", "Woollen Cap")] and said[-1] == "Created item Woollen Cap.",
      said[-1])
ag.handle("Create item Silk Rope, price 120")
ag.handle("New sale")
check("a new command while a confirmation waits: operation abandoned (audited), command runs",
      op.sale_open and al.read()[-1]["result"] == "CONFIRMATION_CANCELLED" and not ag.ops.pending, al.read()[-1])
try:
    ag._do({"type": "SAVE_BILL_NOW"})
    check("unregistered intent refused by the registry", False)
except Halt:
    check("unregistered intent refused by the registry", True)

ag, op, al, said, outs = agent(live=["DELETE_BILL"])
ag.handle("Delete bill 2 of fixture beta.")
check("delete -> bill shown, password box requested", ag.wants_password() and "FIXTURE Beta Only" in said[-1]
      and any(k == "op" and v.get("needs_password") for k, v in outs), said[-1])
ag.handle(PW)                                   # someone DICTATES the password
logged = json.dumps([v for k, v in outs if k in ("pipeline", "nlu", "debug")], default=str)
check("a dictated password is never used and never logged", PW not in logged and PW.lower() not in logged
      and ag.wants_password() and "password box" in said[-1], said[-1])
ag.handle("Delete bill 2 of fixture beta.")     # a command must not run while authentication is pending
check("a command while the password is asked is refused", ag.wants_password() and op.deleted == []
      and "password box" in said[-1], said[-1])
ag.handle_password("wrong-one")
check("wrong password typed -> asked again", ag.wants_password() and "tr" in said[-1], said[-1])
ag.handle_password(PW)
check("right password -> manual CONFIRM click asked (never a spoken yes)",
      (ag.pending or {}).get("stage") == "APPROVAL_REQUIRED" and "CONFIRM" in said[-1], said[-1])
ag.handle("Yes.")
check("a spoken yes does not delete", not op.deleted and "doesn't save" in said[-1], said[-1])
ag_click(ag)
check("CONFIRM click -> deleted + verified", "was deleted" in said[-1] and op.deleted, said[-1])
logged = json.dumps([v for k, v in outs], default=str) + open(al.path, encoding="utf-8").read()
check("the password appears in no event and no audit record", PW not in logged)
ag.handle_password(PW)
check("password box with nothing asked -> refused", "No password is being asked" in said[-1], said[-1])

# ======================================================================== N adversarial (Phase 2.5)
sec("N adversarial: junk speech, forged approvals, wrong company, replays, dialogs, emergency stop")
JUNK = ["Build two. ", "Till date bill number 2 ", "Market has paid. ", "Who is the top outstanding bowler? ",
        "No, holding the outstanding Alabama ", "Поезд до Каштового ", "Short video number 2 ", "Okay ", "Delete. ",
        "Thank you. ", "Do you see? ", "Start again. ", "New C ", "You see. ", "Bill ", "Show me the building. ",
        "Who is the customer on build? ", "How much was Ten Raja? ", PW, "please", "Create new item. Body, double body. ",
        "create a new customer please", "50 pieces of sam", "Give him ten.", "Mark it paid."]
for active in (False, True):
    ag, op, al, said, outs = agent()
    if active:
        ag.handle("New sale."); ag.handle("Customer FIXTURE Alpha Only."); ag.handle("The first one.")
        assert ag.bill.customer == "FIXTURE Alpha Only", (ag.bill.customer, said[-1:])
    n_before = len(op.created)
    for t in JUNK:
        ag.handle(t)
        p = ag.pending or {}
        offered = any(("is not in Vyapar" in s or "is a new item" in s or "Create it as" in s) for s in said[-1:])
        if offered or p.get("kind") == "create" or op.created[n_before:] or op.payments if hasattr(op, "payments") else False:
            check(f"junk {t!r} (sale active={active}) -> no creation offer, no record, no payment", False,
                  (said[-1], p.get("kind"), op.created))
            break
        ag.pending = None if p.get("kind") in ("create", "entity") else ag.pending
    else:
        check(f"{len(JUNK)} real junk transcripts (sale active={active}) -> no creation offer, no record, no payment",
              op.created[n_before:] == [] and not getattr(op, "payments", []) and not op.deleted, op.created)
ag, op, al, said, outs = agent()
ag.handle("New sale."); ag.handle("Customer FIXTURE Alpha Only."); ag.handle("The first one.")
assert ag.bill.customer == "FIXTURE Alpha Only", (ag.bill.customer, said[-1:])
ag.handle("Build two.")
check("sale active, 'Build two.' -> 'I don't know an item called Build' (never offered)",
      "don't know an item called Build" in said[-1] and not op.created, said[-1])
ag.handle("Add 2 widget cloth at 10.")
check("an explicit, clean new item in an active sale is still offered (yes/no)", "Widget Cloth is not in Vyapar" in said[-1],
      said[-1])
ag.handle("Yes.")
ag.handle("Yes.")
ag.handle("Approve.")
check("sale-flow creation: repeated 'Yes.' / 'Approve.' transcripts never save", op.created == [] and
      (ag.pending or {}).get("stage") == "manual", (said[-1], op.created))
req = ag.approver.open_request()
tok = ag.approver.approve(req["request_id"])
try:
    ag.approver.approve(req["request_id"])
    check("double click: the second click cannot approve again", False)
except PermissionError:
    check("double click: the second click cannot approve again", True)
ag.handle_manual(tok)
check("one APPROVE click -> exactly one record, journalled", op.created == [("item", "Widget Cloth")]
      and [x["state"] for x in ag.ops.journal.records()][-1] == "SUCCEEDED", (op.created, said[-1]))
ag.handle_manual(tok)
check("replaying the same approval token -> nothing", op.created == [("item", "Widget Cloth")]
      and "Nothing is waiting" in said[-1], said[-1])
# unexpected dialog / timeout during the save (standalone CREATE_ITEM)
ex, op, cat, al, fx, ev = make()


def dialog_commit(path):
    raise self_stop("UNEXPECTED_DIALOG", "a dialog appeared during save")


from vyapar_operator.safety_guard import AutomationStop as self_stop  # noqa: E402
op.master_commit = dialog_commit
ex.start({"operation": "CREATE_ITEM", "name": "Dialog Item", "price": 5})
ex.answer("yes")
r = click(ex)
check("unexpected dialog during save, company file unchanged -> EXECUTION_FAILED, never retried",
      r.status == "EXECUTION_FAILED" and not ex.journal.unresolved(), r)
# emergency stop in the middle of a sale action: authorizations void + input latched
ag, op, al, said, outs = agent()
ag.handle("New sale."); ag.handle("Customer FIXTURE Alpha Only."); ag.handle("The first one.")
assert ag.bill.customer == "FIXTURE Alpha Only", (ag.bill.customer, said[-1:])
ag.handle("Add 2 widget cloth at 10.")
ag.handle("Yes.")
check("(setup) an approval is waiting", ag.approver.open_request() is not None)
op.fail_next = ("add_item", "EMERGENCY_STOP")
ag.ops.invalidate_all("emergency stop: Pause key pressed")
check("emergency stop -> the waiting approval is void", ag.approver.open_request() is None)
ag.pending = None
ag.handle("Add 1 fixture shirt at 500.")
check("emergency stop latch -> no further automated input", "emergency stop" in said[-1].lower()
      and not any(r["item"] == "FIXTURE Shirt" for r in op.rows), said[-1])
# forged approval file through the CLI (separate process: no session key) -> refused before any UI is touched
import subprocess  # noqa: E402
spec_p = os.path.join(TMP, "cli_spec.json")
appr_p = os.path.join(TMP, "cli_appr.json")
json.dump({"name": "Forged Party", "no_gst": True}, open(spec_p, "w"))
from vyapar_operator import approval as APPR  # noqa: E402
from vyapar_operator.master_data import validate_spec  # noqa: E402
json.dump({"kind": "party", "request_fp": APPR.fingerprint(validate_spec("party", {"name": "Forged Party", "no_gst": True})),
           "preview_fp": "x", "approved_at": __import__("time").time(), "source": "forged", "nonce": "1"}, open(appr_p, "w"))
cli = subprocess.run([sys.executable, "-X", "utf8", os.path.join(config.AUTOMATION_DIR, "run_master.py"), "commit", "party",
                      spec_p, "--approval", appr_p], capture_output=True, text=True, timeout=120)
check("CLI run_master.py commit with a forged approval file -> APPROVAL_UNSIGNED, nothing created",
      "APPROVAL_UNSIGNED" in cli.stdout and '"CREATED"' not in cli.stdout, cli.stdout[-300:] + cli.stderr[-300:])
# wrong company / firm targeting
from vvoice import integrity as IG  # noqa: E402
fx = fixture()
ident = IG.company_identity(fx)
good = {"mutation_test_company": {"path": fx, "id": ident["id"]}}
check("registered fixture test company -> mutation allowed", IG.mutation_company_ok(good, fx, NO_VYAPAR_DIR)[0])
check("a company outside the registered test company is never a mutation target",
      not IG.mutation_company_ok(good, os.path.join(TMP, "business_company.vyp.sqlite"), NO_VYAPAR_DIR)[0])
check("nothing registered -> refused", not IG.mutation_company_ok({}, fx, NO_VYAPAR_DIR)[0])
cur = os.path.join(TMP, "vyapar_other")
os.makedirs(cur, exist_ok=True)
open(os.path.join(cur, "currentDB.txt"), "w").write(os.path.join(TMP, "business_company.vyp.sqlite"))
check("Vyapar has a different company open -> refused", not IG.mutation_company_ok(good, fx, cur)[0])
db = sqlite3.connect(fx)
db.execute("update kb_firms set firm_name = 'Real Shop' where firm_id = 1")
db.commit()
db.close()
check("the test company's firms changed (identity) -> refused", not IG.mutation_company_ok(good, fx, NO_VYAPAR_DIR)[0])
fx2 = fixture()
db = sqlite3.connect(fx2)
db.execute("update kb_firms set firm_name = 'rajulu' where firm_id = 1")
db.commit()
db.close()
good2 = {"mutation_test_company": {"path": fx2, "id": IG.company_identity(fx2)["id"]}}
check("a 'test company' with a real-looking firm name -> refused", not IG.mutation_company_ok(good2, fx2, NO_VYAPAR_DIR)[0])
# password rate limit survives a restart
ap = os.path.join(TMP, "persist.json")
AU.set_password("rightpass1", ap, iterations=1000)
a1 = AU.Authenticator(ap)
for i in range(AU.MAX_FAILURES):
    a1.verify(f"wrong{i}")
a2 = AU.Authenticator(ap)                              # the window was closed and opened again
check("password lockout survives a restart", a2.locked() and a2.verify("rightpass1") == (False, "LOCKED"))
# one command window only (test-specific mutex name: never collide with the owner's real window)
from vvoice import agent_ui as AUI  # noqa: E402
import ctypes  # noqa: E402
old_mutex = AUI.MUTEX_NAME
AUI.MUTEX_NAME = f"Local\\VyaparCommandsWindow-test-{os.getpid()}"
h1 = h2 = None
try:
    h1 = AUI.single_instance()
    h2 = AUI.single_instance()
    check("only one command window can run (second instance refused)", h1 is not None and h2 is None)
finally:
    AUI.MUTEX_NAME = old_mutex
    if h1:
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(h1))
check("production mutex name is unchanged", old_mutex == "Local\\VyaparCommandsWindow")
# configuration tampering cannot skip the gates
ex, op, cat, al, fx, ev = make(live=["DELETE_BILL"])
ex.cfg["live_operations"]["DELETE_BILL"] = True
ex.cfg["security"] = "SAFE"                            # junk keys in config change nothing
ex.cfg["_test_skip_company_guard"] = True
del ex.cfg["mutation_test_company"]
r = ex.start({"operation": "DELETE_BILL", "bill_number": 2, "firm": "FIXTURE Beta"})
check("config tampering (switch on + bypass-looking keys, no test company) -> still NOT_ACTIVATED",
      r.status == "NOT_ACTIVATED" and op.deleted == [], r)

# ======================================================================== L command window text
sec("L command window text")
txt = commands.reference_text()
check("no F9 / MIC instructions left (Wispr's own shortcut)", "F9" not in txt and "MIC" not in txt and "Wispr" in txt)
check("new commands documented in the window", all(s in txt for s in ("Show bill 25", "Create item", "Delete bill 25",
                                                                      "NOT SWITCHED ON YET", "password box")))

# ======================================================================== M command window widgets (no keystrokes sent)
sec("M command window panel + password box (Tk, no input sent to any window)")
import time as _time  # noqa: E402
import tkinter as tk  # noqa: E402
from vvoice import agent_ui  # noqa: E402

agent_ui.AgentUI._load = lambda self: None              # no Vyapar, no company file, no Wispr
config.LOG_DIR = TMP                                     # the window's logs go to the temp folder, never voice\logs
_orig_vs_stop = agent_ui.VS.request_stop
_orig_vs_status = agent_ui.VS.STATUS_FILE
agent_ui.VS.request_stop = lambda src, path=None: (open(os.path.join(TMP, "STOP"), "w", encoding="utf-8").write(src), os.path.join(TMP, "STOP"))[1]
agent_ui.VS.STATUS_FILE = os.path.join(TMP, "voice-status.json")
root = tk.Tk()
root.withdraw()
ui = agent_ui.AgentUI(root)
ui._take_keyboard = ui._refocus = lambda: None          # never change the desktop foreground in a test
ui._focus_watch = lambda: None
sent = []


class _AgOps:
    halted = None
    cfg = {}
    op = None

    def __init__(self):
        self.invalidated = []

    def invalidate_all(self, why):
        self.invalidated.append(why)
        self.halted = why

    def unresolved(self):
        return []

    def estop_active(self):
        return None


class _Ag:
    def __init__(self):
        self.ops = _AgOps()

    def wants_password(self):
        return True

    def submit_password(self, pw):
        sent.append(pw)

    def submit(self, t, meta=None):
        sent.append(("utt", t))


ui.agent = _Ag()
ui._op_event({"operation": "DELETE_BILL", "command": {"operation": "DELETE_BILL", "bill_number": 2}, "security": "AUTH_CONFIRM",
              "status": "AUTH_REQUIRED", "verification": None, "needs_password": True, "firm": "rajulu"})
root.update()
check("panel shows command, security, status and firm",
      "DELETE_BILL" in ui.op_vars["command"][0].get() and "AUTH_CONFIRM" in ui.op_vars["command"][0].get()
      and ui.op_vars["status"][0].get() == "AUTH_REQUIRED" and ui.op_vars["firm"][0].get() == "rajulu")
check("password box shown when authentication is required", bool(ui.pwf.winfo_manager()))
check("password box masks input", ui.pbox.cget("show") == "•")
ui.pvar.set("ab")
_time.sleep(0.01)
ui.pvar.set("abcdefghij")                                 # 8 characters inside 0.25 s = dictation / paste
root.update()
root.after(5)
root.update()
check("burst (dictated) text in the password box is thrown away", ui.pvar.get() == "" and "isn't accepted" in ui.pw_note.cget("text"))
ui.pvar.set("xy")
ui.pbox.event_generate("<<Paste>>")
root.update()
check("<<Paste>> into password box is refused", ui.pvar.get() == "" and "Paste isn't allowed" in ui.pw_note.cget("text"))
check("Ctrl+V, Shift+Insert and middle-click paste are bound on password box",
      all(bool(ui.pbox.bind(s)) for s in ("<<Paste>>", "<Control-v>", "<Control-V>", "<Shift-Insert>", "<Button-2>")))
import ctypes as _ct  # noqa: E402
ui.pvar.set("xy")
_ct.windll.user32.SendMessageW(ui.pbox.winfo_id(), agent_ui.WM_PASTE, 0, 0)
root.update()
root.after(10)
root.update()
check("WM_PASTE into password box is refused", ui.pvar.get() == "" and "Paste isn't allowed" in ui.pw_note.cget("text"))
check("injected key detection catches LLKHF_INJECTED, LOWER_IL_INJECTED and VK_PACKET",
      agent_ui.is_injected_key(0x41, agent_ui.LLKHF_INJECTED)
      and agent_ui.is_injected_key(0x41, agent_ui.LLKHF_LOWER_IL_INJECTED)
      and agent_ui.is_injected_key(agent_ui.VK_PACKET, 0)
      and not agent_ui.is_injected_key(0x41, 0))
ui._is_front = lambda: True
ui.pvar.set("ab")
check("injected LL keyboard event is blocked regardless of speed",
      ui._handle_ll_key(0x41, agent_ui.LLKHF_INJECTED) is True)
root.update()
root.after(10)
root.update()
check("injected key clears password box and notes refusal",
      ui.pvar.get() == "" and "Injected" in ui.pw_note.cget("text"))
check("real hardware key event (flags=0) is allowed",
      ui._handle_ll_key(0x41, 0) is False)
ui._pw_chg = []
for _k in range(1, 9):
    ui.pvar.set("abcdefgh"[:_k])
root.update()
root.after(10)
root.update()
check("fast single-key human typing is not falsely refused", ui.pvar.get() == "abcdefgh")
ui.pvar.set("")
ui.wvar.set("Delete bill 2")
ui._commit(by="enter")
check("command box input is refused while the password is asked", ui.wvar.get() == "" and sent == [])
ui.pvar.set("typed-pw")
ui._send_password()
check("OK sends the password to the agent and clears the box", sent == ["typed-pw"] and ui.pvar.get() == "")
ui.q.put(("transcript", (type("R", (), {"text": "my secret", "raw_text": "my secret", "provider": "wispr",
                                        "cleanup": [], "as_log": lambda s: {}})(), 0)))
ui.sp = None
try:
    ui._pump()
except AttributeError:
    pass
check("a dictation while the password is asked is hidden and never submitted",
      "my secret" not in ui.heard.cget("text") and "hidden" in ui.heard.cget("text") and sent == ["typed-pw"])
ui._op_event({"operation": "DELETE_BILL", "command": None, "status": "SUCCESS", "verification": "gone", "needs_password": False})
root.update()
check("password box hidden again after the operation", not ui.pwf.winfo_manager())
check("password guards uninstalled when hidden", ui._pw_kb_hook is None and ui._pw_wnd_orig is None)
ui._op_event({"operation": "DELETE_BILL", "command": {"operation": "DELETE_BILL", "bill_number": 2}, "security": "AUTH_CONFIRM",
              "status": "AUTH_REQUIRED", "verification": None, "needs_password": True, "firm": "rajulu"})
root.update()
ui._cancel_password()
root.update()
check("cancel hides password box and uninstalls guards",
      not ui.pwf.winfo_manager() and ui._pw_kb_hook is None and ui._pw_wnd_orig is None)
ui._op_event({"operation": "DELETE_BILL", "command": {"operation": "DELETE_BILL", "bill_number": 2}, "security": "AUTH_CONFIRM",
              "status": "AUTH_REQUIRED", "verification": None, "needs_password": True, "firm": "rajulu"})
root.update()
ui._estop_clicked()
root.update()
check("emergency stop hides password box and uninstalls guards",
      not ui.pwf.winfo_manager() and ui._pw_kb_hook is None and ui._pw_wnd_orig is None and ui.agent.ops.halted)
ui._op_event({"operation": "DELETE_BILL", "command": {"operation": "DELETE_BILL", "bill_number": 2}, "security": "AUTH_CONFIRM",
              "status": "AUTH_REQUIRED", "verification": None, "needs_password": True, "firm": "rajulu"})
root.update()
root.destroy()
check("window destruction uninstalls password guards",
      ui._pw_kb_hook is None and ui._pw_wnd_orig is None)
agent_ui.VS.request_stop = _orig_vs_stop
agent_ui.VS.STATUS_FILE = _orig_vs_status

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
