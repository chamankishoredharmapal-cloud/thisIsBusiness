"""Central operation registry, security levels and command validator (Phase 1, 2026-11-30).

Every voice command ends up as ONE strict command dict  {"operation": NAME, <declared fields only>}.
This module is the single source of truth for:
  * which operations exist (REGISTRY) and which existing sale-flow intents they cover (INTENT_OPS),
  * each operation's SECURITY level (SAFE / CONFIRM / AUTH_CONFIRM) - taken from here by the executor, NEVER from
    the command itself (a command that carries extra fields such as "confirmed" or "security" is INVALID),
  * each operation's ACTIVATION: "flow" (the existing sale engine), "enabled" (Phase 1 executor), or "gated"
    (designed + validated, but refused until the local config switches it on AND the engine has the capability -
    live discovery / supervised test still pending),
  * deterministic validation of the command fields (types, ranges, cross-field consistency).

Nothing here touches Vyapar. The executor (executor.py) is the only consumer that acts on a validated command.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

SAFE = "SAFE"
CONFIRM = "CONFIRM"
AUTH_CONFIRM = "AUTH_CONFIRM"
LEVELS = (SAFE, CONFIRM, AUTH_CONFIRM)

# ---- result states (roadmap section 15 + the conservative ones this implementation needs)
STATES = ("IDLE", "TRANSCRIPT_RECEIVED", "INTERPRETING", "COMMAND_READY", "VALIDATING", "NEEDS_INPUT", "AUTH_REQUIRED",
          "CONFIRMATION_REQUIRED", "EXECUTING", "VERIFYING", "SUCCESS",
          "AMBIGUOUS", "INVALID_COMMAND", "NOT_FOUND", "DUPLICATE", "NOT_ACTIVATED", "NOT_READY", "AUTH_FAILED",
          "CONFIRMATION_CANCELLED", "EXECUTION_FAILED", "VERIFICATION_FAILED",
          "APPROVAL_REQUIRED", "UNKNOWN_OUTCOME", "BLOCKED", "BUSY")
# APPROVAL_REQUIRED = waiting for the MANUAL click in the command window (Phase 2.5: voice prepares, a person commits)
WAITING = ("NEEDS_INPUT", "AUTH_REQUIRED", "CONFIRMATION_REQUIRED", "APPROVAL_REQUIRED")
FAILED = ("AMBIGUOUS", "INVALID_COMMAND", "NOT_FOUND", "DUPLICATE", "NOT_ACTIVATED", "NOT_READY", "AUTH_FAILED",
          "CONFIRMATION_CANCELLED", "EXECUTION_FAILED", "VERIFICATION_FAILED", "UNKNOWN_OUTCOME", "BLOCKED", "BUSY")

PAY_STATUS = ("PAID", "PARTIAL", "UNPAID")
# Payment types a voice payment may name. Only Cash: it exists in every Vyapar company (kb_paymentTypes id 1) and is
# the Payment-In form's own type; choosing a bank/UPI account in that form has not been verified. Never defaulted:
# the person must say it (C03, 2026-12-01).
PAY_TYPES = ("Cash",)

import sys as _sys                                                   # noqa: E402
from . import config as _config                                      # noqa: E402
if _config.AUTOMATION_DIR not in _sys.path:
    _sys.path.insert(0, _config.AUTOMATION_DIR)
from vyapar_operator.master_data import TAX_OPTIONS, UNIT_RE         # noqa: E402  (the engine's own rules, not a copy)

GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


@dataclass(frozen=True)
class Operation:
    name: str
    category: str
    security: str
    activation: str                       # "flow" | "enabled" | "gated"
    kind: str                             # "read" | "write" | "destructive" | "context"
    required: dict = field(default_factory=dict)     # field -> type
    optional: dict = field(default_factory=dict)
    capability: str | None = None         # operator method a gated op needs before it can run live
    gate_reason: str = ""
    summary: str = ""

    @property
    def audited(self) -> bool:
        """Sensitive = anything that is not a plain read: every attempt leaves an audit record."""
        return self.kind != "read" or self.security != SAFE


def _op(name, category, security, activation, kind, required=None, optional=None, capability=None, gate_reason="",
        summary=""):
    return Operation(name, category, security, activation, kind, dict(required or {}), dict(optional or {}),
                     capability, gate_reason, summary)


_DISCOVERY = "waits for a supervised live discovery of this Vyapar screen"
_SAVE = ("waits for: the automatic SMS/WhatsApp setting handled in the test company, the invoice/payment relation "
         "understood, a disposable test invoice, a full supervised update+verify test, and your explicit authorization")
_DELETE = "waits for: a disposable test bill, a supervised live run of Vyapar's delete flow, and your explicit authorization"
_REVERSAL = ("lowering a bill's paid amount needs Vyapar's payment reversal or deleting a Payment-In, which has never "
             "been verified - it stays off (do it in Vyapar yourself)")
_HISTORY = ("listing individual payments needs the company file's Payment-In / invoice-link meaning, which is not "
            "verified yet (paid and balance totals are available)")

_LIST = [
    # ---------------------------------------------------------------- existing sale flow (agent intents, LiveBill)
    _op("NEW_SALE", "Sales", SAFE, "flow", "context", summary="open a blank Sale tab (never closes another bill)"),
    _op("SET_CUSTOMER", "Sales", SAFE, "flow", "write", summary="choose the customer of the open (unsaved) bill"),
    _op("ADD_SALE_ITEM", "Sales", SAFE, "flow", "write", summary="add/change/remove rows of the open (unsaved) bill"),
    _op("MULTI_ITEM_SALE", "Sales", SAFE, "flow", "write", summary="several items in one sentence (same engine)"),
    _op("SET_RECEIVED", "Sales", SAFE, "flow", "write", summary="received amount on the OPEN, unsaved bill only"),
    _op("REVIEW_SALE", "Sales", SAFE, "flow", "read", summary="read the open bill back from Vyapar"),
    _op("FINISH_SALE", "Sales", SAFE, "flow", "read", summary="verify every row -> READY_FOR_APPROVAL (never saves)"),
    _op("CANCEL_SALE", "Sales", CONFIRM, "flow", "write",
        summary="discard the open unsaved bill; confirmed in the dialogue by a standalone yes naming the bill"),
    _op("SALE_NAVIGATION", "Sales", SAFE, "flow", "context", summary="pause / resume / go back / list open bills"),
    _op("CHECK_SALE_FIRM", "Sales", SAFE, "flow", "read", summary="'for firm X' inside a sale: checks Vyapar's firm"),
    _op("CONVERSATION", "Sales", SAFE, "flow", "read", summary="yes/no/answers/help/lists - no Vyapar change"),
    # ---------------------------------------------------------------- firm
    _op("SHOW_CURRENT_FIRM", "Firm", SAFE, "enabled", "read", summary="firm shown on the open Sale form (UI read)"),
    _op("CHANGE_FIRM", "Firm", SAFE, "gated", "context", {"firm": "name"}, capability="select_firm",
        gate_reason=_DISCOVERY, summary="select the firm on the Sale form, then read it back"),
    # ---------------------------------------------------------------- item master
    _op("CREATE_ITEM", "Item Master", CONFIRM, "enabled", "write", {"name": "name", "price": "amount"},
        {"unit": "unit", "hsn": "hsn", "tax": "tax"}, capability="master_prepare_standalone",
        summary="Add Item form (no bill open) -> read back -> save after yes -> proven in the company file"),
    _op("SEARCH_ITEM", "Item Master", SAFE, "enabled", "read", {"query": "name"}),
    _op("SHOW_ITEM", "Item Master", SAFE, "enabled", "read", {"name": "name"}),
    _op("REFRESH_BUSINESS_INDEX", "Item Master", SAFE, "enabled", "read"),
    # ---------------------------------------------------------------- customer master
    _op("CREATE_CUSTOMER", "Customer Master", CONFIRM, "enabled", "write", {"name": "name"},
        {"gstin": "gstin", "no_gst": "bool", "phone": "phone", "address": "text"}, capability="master_prepare_standalone",
        summary="Add Party form (no bill open) -> read back -> save after yes -> proven in the company file"),
    _op("SEARCH_CUSTOMER", "Customer Master", SAFE, "enabled", "read", {"query": "name"}),
    _op("SHOW_CUSTOMER", "Customer Master", SAFE, "enabled", "read", {"name": "name"}),
    # ---------------------------------------------------------------- bills
    _op("REVIEW_BILL", "Bills", SAFE, "enabled", "read", {"bill_number": "bill_number"}, {"firm": "name"},
        summary="saved bill read from the company file (read-only)"),
    _op("SEARCH_BILL", "Bills", SAFE, "enabled", "read", {}, {"customer": "name", "status": "pay_status",
                                                             "latest": "bool", "firm": "name"}),
    _op("OPEN_BILL", "Bills", SAFE, "gated", "context", {"bill_number": "bill_number"}, {"firm": "name"},
        capability="open_bill_preview", gate_reason=_DISCOVERY,
        summary="open the saved bill's read-only PREVIEW in Vyapar (never View/Edit)"),
    _op("CANCEL_INVOICE", "Bills", AUTH_CONFIRM, "gated", "destructive", {"bill_number": "bill_number"}, {"firm": "name"},
        capability="cancel_invoice", gate_reason=_DELETE,
        summary="row menu Cancel Invoice (record kept, status cancelled) - designed only, never observed live"),
    _op("DELETE_BILL", "Bills", AUTH_CONFIRM, "gated", "destructive", {"bill_number": "bill_number"}, {"firm": "name"},
        capability="delete_bill", gate_reason=_DELETE,
        summary="identify -> show -> password -> confirm -> Vyapar row menu Delete -> prove the bill is gone"),
    # ---------------------------------------------------------------- payments (read)
    _op("BILL_PAYMENT_STATUS", "Payments", SAFE, "enabled", "read", {"bill_number": "bill_number"}, {"firm": "name"}),
    _op("BILL_PAID_AMOUNT", "Payments", SAFE, "enabled", "read", {"bill_number": "bill_number"}, {"firm": "name"}),
    _op("BILL_BALANCE", "Payments", SAFE, "enabled", "read", {"bill_number": "bill_number"}, {"firm": "name"}),
    _op("PAYMENT_HISTORY", "Payments", SAFE, "gated", "read", {"bill_number": "bill_number"}, {"firm": "name"},
        capability="payment_history", gate_reason=_HISTORY,
        summary="list the Payment-In entries linked to a saved bill (blocked: link meaning not verified)"),
    # ---------------------------------------------------------------- payments (write)
    # C03 (2026-12-01): every payment write is ONE new Payment-In of an exact amount against one invoice (Vyapar's row
    # menu 'Receive Payment'); never 'set the paid field', never a reversal. amount = this payment; amount_paid = the
    # TOTAL the bill should show afterwards (the difference is recorded as one payment).
    _op("RECORD_PAYMENT", "Payments", AUTH_CONFIRM, "gated", "write",
        {"bill_number": "bill_number", "amount": "amount", "payment_type": "pay_type"}, {"firm": "name"},
        capability="record_payment", gate_reason=_SAVE,
        summary="one new Payment-In of the amount against the bill; balance re-read before and after"),
    _op("UPDATE_PAYMENT", "Payments", AUTH_CONFIRM, "gated", "write",
        {"bill_number": "bill_number", "amount_paid": "amount0", "payment_type": "pay_type"},
        {"status": "pay_status", "firm": "name"}, capability="record_payment", gate_reason=_SAVE),
    _op("MARK_PAID", "Payments", AUTH_CONFIRM, "gated", "write", {"bill_number": "bill_number", "payment_type": "pay_type"},
        {"amount_paid": "amount", "firm": "name"}, capability="record_payment", gate_reason=_SAVE),
    _op("MARK_PARTIAL", "Payments", AUTH_CONFIRM, "gated", "write",
        {"bill_number": "bill_number", "amount_paid": "amount", "payment_type": "pay_type"},
        {"firm": "name"}, capability="record_payment", gate_reason=_SAVE),
    _op("MARK_UNPAID", "Payments", AUTH_CONFIRM, "gated", "write", {"bill_number": "bill_number"}, {"firm": "name"},
        capability="reverse_payment", gate_reason=_REVERSAL,
        summary="would need a payment reversal: disabled (never deletes payments to make a bill unpaid)"),
    # ---------------------------------------------------------------- dashboard queries (read-only company file)
    _op("TODAY_SALES", "Dashboard", SAFE, "enabled", "read", {}, {"firm": "name"}),
    _op("OUTSTANDING", "Dashboard", SAFE, "enabled", "read", {}, {"firm": "name"}),
    _op("CUSTOMER_BALANCE", "Dashboard", SAFE, "enabled", "read", {"customer": "name"}),
]
REGISTRY: dict[str, Operation] = {o.name: o for o in _LIST}

# roadmap names that mean the same operation (accepted by lookup(), never inside a strict command)
ALIASES = {"GET_PAYMENT_STATUS": "BILL_PAYMENT_STATUS", "BILL_STATUS": "BILL_PAYMENT_STATUS",
           "GET_PAID_AMOUNT": "BILL_PAID_AMOUNT", "GET_BALANCE_AMOUNT": "BILL_BALANCE", "CURRENT_FIRM": "SHOW_CURRENT_FIRM",
           "ADD_SALE_ITEMS": "ADD_SALE_ITEM", "CURRENT_TRANSACTION": "REVIEW_SALE"}

# every intent the existing agent can execute -> the registered operation it belongs to. The agent refuses any
# intent that is not listed here (Agent._do), so the registry gates the sale flow too.
INTENT_OPS = {
    "NEW_BILL": "NEW_SALE", "NEXT_BILL": "NEW_SALE", "CUSTOMER": "SET_CUSTOMER", "ADD": "ADD_SALE_ITEM",
    "ADD_MORE": "ADD_SALE_ITEM", "ADD_ASK": "ADD_SALE_ITEM", "SET": "ADD_SALE_ITEM", "REMOVE": "ADD_SALE_ITEM",
    "RESTORE": "ADD_SALE_ITEM", "PAYMENT": "SET_RECEIVED", "REVIEW": "REVIEW_SALE", "TOTAL": "REVIEW_SALE",
    "READBACK": "REVIEW_SALE", "FINISH": "FINISH_SALE", "DISCARD_PREVIOUS": "CANCEL_SALE", "CANCEL": "CANCEL_SALE",
    "GO_BACK": "SALE_NAVIGATION", "STATUS": "SALE_NAVIGATION", "PAUSE": "SALE_NAVIGATION", "RESUME": "SALE_NAVIGATION",
    "FIRM": "CHECK_SALE_FIRM", "YES": "CONVERSATION", "NO": "CONVERSATION", "ANSWER": "CONVERSATION",
    "AFFIRM": "CONVERSATION", "UNKNOWN": "CONVERSATION", "HELP": "CONVERSATION", "SHOW_CUSTOMERS": "CONVERSATION",
    "SHOW_ITEMS": "CONVERSATION", "SAVE_INFO": "CONVERSATION", "PRINT_INFO": "CONVERSATION",
    # the business-operation intents: their command carries its own registered operation
    "OP": None, "OP_CLARIFY": None,
}


def lookup(name: str | None) -> Operation | None:
    if not name:
        return None
    return REGISTRY.get(ALIASES.get(name, name))


def for_intent(intent_type: str) -> Operation | None:
    name = INTENT_OPS.get(intent_type, "?")
    return REGISTRY.get(name) if name else None


def is_known_intent(intent_type: str) -> bool:
    return intent_type in INTENT_OPS


# ---------------------------------------------------------------- activation
def activation(op: Operation, cfg: dict | None, operator=None) -> tuple[bool, str]:
    """(available, reason). A gated operation needs BOTH: the local config switch
    live_operations[<name>] == true, AND the Vyapar engine capability (an operator method). Missing either -> refused."""
    if op.activation in ("flow", "enabled"):
        if op.capability and operator is not None and not callable(getattr(operator, op.capability, None)):
            return False, f"the Vyapar engine has no '{op.capability}' step"
        return True, ""
    switches = (cfg or {}).get("live_operations") or {}
    if switches.get(op.name) is not True:
        return False, op.gate_reason or "not switched on"
    if operator is None or not callable(getattr(operator, op.capability or "", None)):
        return False, f"the Vyapar engine has no '{op.capability}' step yet"
    if op.kind in ("write", "destructive"):
        # Phase 2.5: gated money/record mutations only ever run in the registered ISOLATED test company (no bypass)
        from . import integrity
        ok, why = integrity.mutation_company_ok(cfg, (cfg or {}).get("company_file"),
                                                (cfg or {}).get("_vyapar_dir"))
        if not ok:
            return False, why
    return True, ""


# ---------------------------------------------------------------- validation
@dataclass
class Validation:
    ok: bool
    op: Operation | None
    errors: list
    missing: list
    command: dict


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return v


def _check_type(t: str, v):
    """-> error text or None."""
    if t == "name":
        if not isinstance(v, str) or not v.strip():
            return "must be a name"
        if len(v) > 80 or any(c in v for c in "\r\n\t") or "..." in v or "…" in v:
            return "is not a clear name"
        return None
    if t == "bill_number":
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0 or v > 10**9:
            return "must be a whole bill number"
        return None
    if t in ("amount", "amount0"):
        n = _num(v)
        if n is None or n != n or n > 10**10:
            return "must be an amount"
        if n < 0 or (t == "amount" and n <= 0):
            return "must be more than zero" if t == "amount" else "cannot be negative"
        if round(n, 2) != n:
            return "has more than 2 decimals"
        return None
    if t == "pay_status":
        return None if v in PAY_STATUS else f"must be one of {', '.join(PAY_STATUS)}"
    if t == "pay_type":
        return None if v in PAY_TYPES else ("can only be Cash for now (other payment types are not verified in "
                                            "Vyapar's Payment-In form)")
    if t == "bool":
        return None if isinstance(v, bool) else "must be true or false"
    if t == "hsn":
        return None if isinstance(v, str) and re.fullmatch(r"\d{4}|\d{6}|\d{8}", v) else "must be 4, 6 or 8 digits"
    if t == "tax":
        return None if v in TAX_OPTIONS else "is not a Vyapar tax rate"
    if t == "unit":
        return None if isinstance(v, str) and UNIT_RE.match(v) else "must be a Vyapar unit like 'PIECES (Pcs)'"
    if t == "gstin":
        return None if isinstance(v, str) and GSTIN_RE.match(v) else "is not a valid GSTIN"
    if t == "phone":
        return None if isinstance(v, str) and re.fullmatch(r"\d{10}", v) else "must be 10 digits"
    if t == "text":
        return None if (isinstance(v, str) and v.strip() and len(v) <= 200
                        and not any(c in v for c in "\r\n\t")) else "must be text of at most 200 characters"
    return f"has unknown type {t}"


FIELD_SAY = {"bill_number": "Bill number", "amount_paid": "Payment amount", "price": "Selling price", "name": "Name",
             "firm": "Firm", "customer": "Customer", "query": "Search text", "status": "Payment status",
             "amount": "Payment amount", "payment_type": "Payment type"}


def validate(cmd) -> Validation:
    """Strict, deterministic. Unknown operation, unknown field, wrong type or inconsistent fields -> not ok."""
    errors, missing = [], []
    if not isinstance(cmd, dict) or not isinstance(cmd.get("operation"), str):
        return Validation(False, None, ["The command has no operation."], [], {})
    op = REGISTRY.get(cmd["operation"])
    if op is None:
        return Validation(False, None, [f"Unknown operation {cmd['operation']}."], [], dict(cmd))
    if op.activation == "flow":
        return Validation(False, op, [f"{op.name} runs only inside the sale dialogue."], [], dict(cmd))
    allowed = set(op.required) | set(op.optional)
    for k in cmd:
        if k != "operation" and k not in allowed:
            errors.append(f"Field '{k}' is not allowed for {op.name}.")
    for k, t in op.required.items():
        if cmd.get(k) is None:
            missing.append(k)
            errors.append(f"{FIELD_SAY.get(k, k)} is missing.")
        else:
            e = _check_type(t, cmd[k])
            if e:
                errors.append(f"{FIELD_SAY.get(k, k)} {e}.")
    for k, t in op.optional.items():
        if cmd.get(k) is not None:
            e = _check_type(t, cmd[k])
            if e:
                errors.append(f"{FIELD_SAY.get(k, k)} {e}.")
    # ---- cross-field rules
    if op.name == "UPDATE_PAYMENT" and cmd.get("status") == "UNPAID" and _num(cmd.get("amount_paid")):
        errors.append("An unpaid bill cannot have a paid amount.")
    if op.name == "UPDATE_PAYMENT" and cmd.get("status") == "PARTIAL" and _num(cmd.get("amount_paid")) == 0:
        errors.append("A partly paid bill needs the amount paid.")
    if op.name == "CREATE_CUSTOMER":
        has_g, no_g = bool(cmd.get("gstin")), cmd.get("no_gst") is True
        if has_g and no_g:
            errors.append("Both a GSTIN and 'no GST' were given.")
        if not has_g and not no_g:
            missing.append("gst")
            errors.append("GST status is missing: say the GSTIN, or no GST.")
    if op.name == "SEARCH_BILL" and not any(cmd.get(k) for k in ("customer", "status", "latest")):
        errors.append("Say what to search for: a customer, paid / unpaid / partly paid, or latest.")
    clean = {"operation": op.name}
    clean.update({k: cmd[k] for k in cmd if k in allowed and cmd[k] is not None})
    return Validation(not errors, op, errors, missing, clean)


def complete(cmd, cfg: dict | None):
    """Fill the documented defaults (never a price, never a name) BEFORE the command is logged and validated, so the
    logged command is exactly the executed one. CREATE_ITEM: unit / HSN / tax from config item_defaults."""
    if not isinstance(cmd, dict):
        return cmd
    c = dict(cmd)
    if c.get("operation") == "CREATE_ITEM":
        d = (cfg or {}).get("item_defaults") or {}
        for k, dv in (("unit", "PIECES (Pcs)"), ("hsn", "5407"), ("tax", "IGST@5%")):
            if c.get(k) is None:
                c[k] = d.get(k, dv)
    return c


def fingerprint(cmd: dict) -> str:
    return hashlib.sha256(json.dumps(cmd, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def describe() -> list[dict]:
    """The registry as plain data (docs, the command window, tests)."""
    return [{"operation": o.name, "category": o.category, "security": o.security, "activation": o.activation,
             "kind": o.kind, "required": list(o.required), "optional": list(o.optional),
             "gate_reason": o.gate_reason, "summary": o.summary} for o in _LIST]
