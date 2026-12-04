"""Live billing agent: conversation state + computer state -> one verified action at a time.

States:  LISTENING -> UNDERSTANDING -> INSPECTING_SCREEN -> (CLARIFYING) -> EXECUTING -> VERIFYING
         -> LISTENING | READY_FOR_APPROVAL | WAITING_FOR_HUMAN | RECOVERING
Conversation state, PER OPEN SALE TAB (Bill): customer, rows with their Vyapar row index, payment, the most recent
row/field ("actually three", "that one"), the ONE open question with everything still waiting on it (the exact
interrupted step), unresolved items, removed rows (undo). The active tab's Bill is `self.bill`; every other open
Sale tab keeps its own Bill in `self.other_tabs`, so one bill's problem never touches another bill.

Exceptions (not found / ambiguous / missing / duplicate / dialog) stop only that step and ask ONE short question
whose answers are understood in context (create, choose, retry, skip, wait, cancel bill, next bill). Creating a
party or item fills Vyapar's own Add form OVER the paused bill, reads it back, and saves it only after the spoken
word 'approve' (approval file bound to that exact preview); then the paused step resumes with the original values.

Speech is short and only after the action was read back from Vyapar ("Done." is never said on an unverified state).
Everything else goes to the debug stream. The agent never saves a bill, prints, shares or deletes; a bill draft is
discarded only after 'cancel this bill' AND a spoken yes to the confirmation naming that bill.
"""
from __future__ import annotations

import queue
import re
import threading
import time
from dataclasses import dataclass, field

from . import config, validate

import sys as _sys
if config.AUTOMATION_DIR not in _sys.path:
    _sys.path.insert(0, config.AUTOMATION_DIR)
from .agent_nlu import ORDW, R_CONFIRM_NO, R_CONFIRM_YES, R_RESUME, decide, understand

STATES = ("LISTENING", "UNDERSTANDING", "INSPECTING_SCREEN", "CLARIFYING", "EXECUTING", "VERIFYING",
          "READY_FOR_APPROVAL", "WAITING_FOR_HUMAN", "RECOVERING")
RECOVERABLE = {"TIMEOUT", "READBACK_MISMATCH", "ROW_CHANGED", "FOCUS_FAILED", "FOCUS_MISMATCH", "SELECTION_NOT_CONFIRMED",
               "HIGHLIGHT_NOT_REACHED", "SUGGESTIONS_UNSTABLE"}
COMMANDS = {"ADD", "SET", "REMOVE", "RESTORE", "PAYMENT", "FINISH", "NEXT_BILL", "NEW_BILL", "CUSTOMER", "FIRM",
            "DISCARD_PREVIOUS", "GO_BACK", "STATUS", "READBACK", "ADD_MORE", "ADD_ASK"}
# speaking protocol V1: informational commands - answered in any state, the open question stays open
INFO = {"HELP", "SHOW_CUSTOMERS", "SHOW_ITEMS", "REVIEW", "TOTAL", "SAVE_INFO", "PRINT_INFO"}
ASK_QTY = "How many pieces?"
ASK_RATE = "What is the rate per piece?"
ASK_CUSTOMER = "Which customer is this bill for?"
NOT_UNDERSTOOD = "I didn't understand. Try: add 2 dhoti at 350, review bill, or help."
NO_BILL = "Say new sale to start a bill."
# Phase 2.5: words that are never part of an item a person wants to create (real Wispr junk 2026-12-01: 'Build two.',
# 'Till date bill number 2', 'Market has paid.', a dictated password ...)
JUNK_NAME_WORDS = {
    "bill", "bills", "build", "invoice", "number", "date", "till", "delete", "remove", "show", "mark", "marked",
    "paid", "pay", "payment", "pending", "balance", "total", "outstanding", "firm", "form", "customer", "party",
    "sale", "sales", "okay", "ok", "yes", "no", "thank", "thanks", "please", "how", "much", "what", "who", "which",
    "where", "when", "why", "is", "are", "was", "were", "the", "to", "for", "me", "you", "it", "this", "that",
    "cancel", "save", "print", "share", "approve", "create", "new", "item", "items", "product", "password", "pass",
    "secret", "hello", "hi", "help", "stop", "wait", "start", "again", "see", "do", "did", "does", "has",
    "have", "had", "can", "could", "will", "would", "should", "rate", "price", "quantity", "qty"}
REDACTED = "[not logged: a password was being asked for]"
UNITS_SHORT = lambda u: re.sub(r"^.*\((\w+)\)$", r"\1", u or "")


class Clarify(Exception):
    def __init__(self, say, pending):
        super().__init__(say)
        self.say, self.pending = say, pending


class Halt(Exception):
    """Stop this utterance; `say` is spoken. The agent stays consistent with the screen."""

    def __init__(self, say, state="LISTENING", code=None):
        super().__init__(say)
        self.say, self.state, self.code = say, state, code


@dataclass
class Row:
    id: int
    name: str
    qty: str
    rate: str
    vrow: int | None = None
    removed: bool = False
    amount: str = ""
    tax: str = "GST@5%"              # the row tax REQUESTED for this bill (spoken, else the default)
    touched: int = 0                 # utterance number that last added/changed this row ('add 1 more' target)


@dataclass
class Bill:
    customer: str | None = None
    firm: str | None = None
    rows: list = field(default_factory=list)
    received: object = None          # None = not said; Decimal-like str; 0
    ptype: str | None = None
    tab: str | None = None           # Vyapar tab title ('Sale #2', or the customer once chosen)
    status: str = "EMPTY"            # EMPTY | BUILDING | READY
    last_row: int | None = None      # Row.id
    last_field: str | None = None    # 'qty' | 'rate' | 'payment' | 'customer'
    removed: list = field(default_factory=list)
    ready: dict | None = None        # verification result when READY
    db_at_ready: dict | None = None
    next_id: int = 1
    pending: dict | None = None      # the open question of this bill while another tab is active
    paused: bool = False
    unresolved: list = field(default_factory=list)   # items left 'for later' (asked again before READY)
    skipped: list = field(default_factory=list)      # items the user explicitly skipped (debug / recall)

    def live(self):
        return [r for r in self.rows if not r.removed]

    def row(self, rid):
        return next((r for r in self.rows if r.id == rid), None)

    def label(self):
        return self.customer or self.tab or "this bill"


def _n(x):
    try:
        f = float(str(x).replace(",", ""))
        return int(f) if f == int(f) else f
    except (TypeError, ValueError):
        return None


def money(x):
    v = _n(x)
    if v is None:
        return str(x)
    return f"{v:,.0f}" if v == int(v) else f"{v:,.2f}"


def _title(s):
    s = (s or "").strip(" .,")
    for p in config.load().get("ignore_name_prefixes", ["VT "]):      # 'vt zebra traders' -> 'VT Zebra Traders'
        if s.lower().startswith(p.lower()) and len(s) > len(p):
            return p + _title(s[len(p):])
    return " ".join(w if (w.isupper() and len(w) > 1) else (w[:1].upper() + w[1:]) for w in s.split()) if s else s


def _key(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


FILLER = re.compile(r"(?:h+m+|u+m+|u+h+|e+r+|a+h+|o+h+|maybe|what|sorry|pardon|i don'?t know|not sure|one sec|"
                    r"let me (?:see|think)|well|so|hello|hi)")


def _same_words(a, b):
    """'DODs' vs 'DOD sarees': one name's words contained in the other's (a likely mishearing of the same record)."""
    sa, sb = validate._swords(a), validate._swords(b)
    return bool(sa and sb and (sa <= sb or sb <= sa)) or validate.key_sound(a) == validate.key_sound(b)


def suggest(spoken, names, n=2):
    """Weak suggestions for a NOT_FOUND name (shared word or loose spelling). Offered only, never applied."""
    import difflib
    pref = {p.strip().lower() for p in config.load().get("ignore_name_prefixes", ["VT "])}
    sw = {w for w in validate._swords(spoken) if len(w) >= 3 and w not in pref}
    out = []
    for nm in names:
        nw = {w for w in validate._swords(nm) if len(w) >= 3 and w not in pref}
        if sw & nw:
            out.append(nm)
    keys = {validate.key_norm(x): x for x in names}
    for k in difflib.get_close_matches(validate.key_norm(spoken), list(keys), n=3, cutoff=0.6):
        if keys[k] not in out:
            out.append(keys[k])
    return out[:n]


class Agent:
    def __init__(self, catalog, operator, out, reload_catalog=None):
        self.cat = catalog
        self.op = operator
        self.out = out                          # out(kind, payload): 'say' | 'state' | 'debug' | 'bill' | 'timing'
        self.reload_catalog = reload_catalog
        self.bill = Bill()
        self.pending: dict | None = None        # the active bill's open question
        self.state = "LISTENING"
        self.q: queue.Queue = queue.Queue()
        self.alive = True
        self.watch = {"dialog": False, "sale_open": None, "busy": False}
        self.t = None
        self.timing = {}
        cfg = config.load()
        # default row tax for a NEW sale row (user decision 2026-11-26): independent of the party's GST status
        self.default_tax = cfg.get("default_sale_tax", "IGST@5%")
        self.item_defaults = cfg.get("item_defaults", {"unit": "PIECES (Pcs)", "hsn": "5407", "tax": "IGST@5%"})
        # user decision 2026-11-27: a dictated item that does not exist is created through Vyapar's Add Item form
        # with the defaults above (no 'approve' question); similar / unclear names are still asked, never guessed
        self.auto_create_items = bool(cfg.get("auto_create_items", True))
        self.other_tabs: list = []       # Bills in the other open Sale tabs ('next bill' never closes them)
        self.interrupted = None          # intents stopped by an unexpected dialog (offered again once it closes)
        self.utt_no = 0                  # utterance counter (current-item rule for 'add 1 more' / 'change rate to')
        self.cfg = cfg
        from .manual_auth import ManualApprover
        self.approver = ManualApprover()          # the window's APPROVE / CONFIRM button is the ONLY way to approve
        self.ops = self._make_executor(cfg)

    def _make_executor(self, cfg, **kw):
        """Business operations (registry -> validation -> security -> engine -> verification -> audit)."""
        from .executor import OpExecutor
        from . import engine_bridge

        def writer(kind, rfp, pfp, note):       # always a SIGNED approval file (vyapar_operator.approval)
            return engine_bridge.write_approval(kind, rfp, pfp, note)

        def reload():
            if self.reload_catalog:
                self.cat = self.reload_catalog()
            return self.cat

        def on_firm(f):
            if f and self.bill.status != "EMPTY":
                self.bill.firm = f
        args = dict(operator=self.op, get_catalog=lambda: self.cat, reload_catalog=reload, approver=self.approver,
                    company_file=cfg.get("company_file"), cfg=cfg, out=self.out, approval_writer=writer,
                    on_firm=on_firm)
        if getattr(self.op, "simulated", False):   # a SIMULATED Vyapar never writes the real audit trail / journal / lock
            import os
            import tempfile
            from .audit import AuditLog
            from . import integrity as IG
            sim = tempfile.mkdtemp(prefix="vv_simulated_")          # per process: a simulation never persists state
            args["audit"] = AuditLog(os.path.join(sim, "audit-simulated.jsonl"))
            args["journal"] = IG.Journal(os.path.join(sim, "operations-journal-simulated.jsonl"))
            args["write_lock"] = IG.WriteLock(os.path.join(sim, "write-simulated.lock"))
        args.update(kw)
        return OpExecutor(**args)

    # ------------------------------------------------------------ thread
    def start(self):
        self.t = threading.Thread(target=self._loop, daemon=True)
        self.t.start()
        return self

    def submit(self, text, meta=None):
        self.q.put(("utt", text, meta or {}))

    def submit_manual(self, token):
        """From the command window's APPROVE / CONFIRM button (created on the Tk thread by ManualApprover.approve)."""
        self.q.put(("manual", token, {}))

    def submit_password(self, pw):
        """From the command window's password box (typed by hand). Never logged, never kept."""
        self.q.put(("auth", pw, {}))

    def wants_password(self) -> bool:
        return self.ops.waiting_for_password()

    def stop(self):
        self.alive = False
        self.q.put(("quit", None, None))

    def _loop(self):
        try:
            self.op.connect()
            self._startup_sync()
        except Exception as e:  # Vyapar not running etc.
            self._say(f"Vyapar not found. {getattr(e, 'detail', '') or e}"[:80])
        while self.alive:
            try:
                kind, text, meta = self.q.get(timeout=0.5)
            except queue.Empty:
                try:
                    self._tick()
                except Exception as e:           # never let the watcher kill the assistant
                    self._crash("watch", e)
                continue
            if kind == "quit":
                break
            if kind == "auth":
                try:
                    self.handle_password(text)
                except Exception as e:
                    self._crash("auth", e)
                text = None                      # drop the only reference to the password
                continue
            if kind == "manual":
                try:
                    self.handle_manual(text)
                except Exception as e:
                    self._crash("manual", e)
                continue
            try:
                self.handle(text, meta)
            except Exception as e:               # never let one utterance kill the assistant
                self._crash("handle", e)
                try:
                    self._emit_trace()
                except Exception:
                    pass

    def _crash(self, where, e):
        """An unexpected error: say so, log it, re-read the screen, keep running. Never claims success."""
        import traceback
        self._dbg("ERROR", where, f"{type(e).__name__}: {e}", traceback.format_exc()[-1200:])
        tr = getattr(self, "trace", None)
        if tr is not None and where == "handle":
            tr["error"] = f"{type(e).__name__}: {e}"
        now = time.perf_counter()
        if where == "handle" or now - getattr(self, "_last_crash_say", 0) > 30:
            self._last_crash_say = now
            self._say("Something went wrong. Check Vyapar.")
        self._set_state("WAITING_FOR_HUMAN")
        try:
            self._resync(quiet=True)
        except Exception:
            pass
        try:
            self._publish()
        except Exception:
            pass

    # ------------------------------------------------------------ output helpers
    def _set_state(self, s):
        self.state = s
        self.out("state", s)

    def _say(self, s):
        if s:
            tr = getattr(self, "trace", None)
            if tr is not None:
                tr["says"].append(s)
            self.out("say", s)

    def _dbg(self, *kv):
        self.out("debug", "  ".join(str(x) for x in kv))

    def _publish(self):
        b = self.bill
        self.out("bill", {"customer": b.customer, "firm": b.firm, "status": b.status, "received": b.received,
                          "rows": [{"n": i + 1, "name": r.name, "qty": r.qty, "rate": r.rate, "amount": r.amount,
                                    "vrow": r.vrow} for i, r in enumerate(b.live())],
                          "removed": [r.name for r in b.removed], "total": (b.ready or {}).get("total"),
                          "last": b.last_row, "pending": (self.pending or {}).get("say"),
                          "tab": b.tab, "unresolved": [x.get("name") for x in b.unresolved],
                          "tabs": self.tab_summary()})

    def asr_hint(self) -> str:
        """Speech-recognition context for the open question (read by the UI thread before transcribing)."""
        p = self.pending or {}
        k = p.get("kind")
        if k == "create" and p.get("stage") == "collect" and p.get("what") == "customer":
            return ("GSTIN, or no GST? No GST. No GST number. Not registered. Unregistered. "
                    "GST number is 36AAACR1234A1Z4.")
        if k == "create" and p.get("stage") in ("preview", "manual"):
            return "Approve. Cancel. HSN 6006. Price 300. GST 12 percent."
        if k == "create":
            return "Selling price 250."
        if k == "need":
            return "2 pieces. Quantity 3. Rate 350. 1500 rupees each."
        if k in ("entity", "unresolved", "dup", "confirm_discard"):
            return ("Create it. Add new. Skip it. Leave it for now. Use the first one. Choose another. "
                    "Cancel this bill. Next bill. Yes. No. Keep both.")
        return ""

    def tab_summary(self):
        out = []
        for b in self.other_tabs + [self.bill]:
            if b is self.bill and not (b.tab or b.customer or b.live() or self.pending):
                continue
            p = self.pending if b is self.bill else b.pending
            st = "needs decision" if p else ("paused" if b.paused else ("ready" if b.status == "READY" else
                                                                         "open" if b.live() or b.customer else "new"))
            out.append({"tab": b.label(), "state": st, "active": b is self.bill, "question": (p or {}).get("say")})
        return out

    # ------------------------------------------------------------ main entry
    def handle(self, text, meta=None):
        meta = meta or {}
        T = {"t0": time.perf_counter(), "speech_end": meta.get("speech_end"), "asr_ms": meta.get("asr_ms")}
        self.timing = T
        if self.wants_password() and meta.get("control") != "cancel":
            T["intent"] = time.perf_counter()
            self.utt_no += 1
            self._set_state("WAITING_FOR_HUMAN")
            self._dbg("HEARD", repr(REDACTED))
            self._dbg("AUTH", "command or dictation refused while the password box is required")
            self.out("nlu", {"heard": REDACTED, "normalized": REDACTED, "intents": [], "entities": [],
                             "pending": "op", "redacted": True, "status": "auth_required"})
            self.trace = {"utt": self.utt_no, "provider": meta.get("provider"), "raw_transcript": REDACTED,
                          "transcript": REDACTED, "cleanup": [], "normalized": REDACTED, "intents": [],
                          "entities": [], "nlu_status": "auth_required", "unclear": [],
                          "pending_before": (self.pending or {}).get("say"), "before": self._snap(), "says": [],
                          "command": {"redacted": True}}
            self._say("A password is being asked for. Type it in the password box; commands and dictation are not accepted.")
            return self._finish_utt()
        self._set_state("UNDERSTANDING")
        # while a password is being asked for, a dictated sentence may BE the password: it is never logged or shown
        secret = self.wants_password()
        sale_active = self.bill.status != "EMPTY" or bool(self.bill.live() or self.bill.customer)
        nlu = understand(text, self.pending, firms=list(getattr(self.cat, "firms", []) or []), sale_active=sale_active)
        self._utt_sale_context = any(i["type"] in ("NEW_BILL", "CUSTOMER") for i in nlu["intents"])
        from . import operations as OPS
        for i in nlu["intents"]:
            if i["type"] == "OP":
                i["cmd"] = OPS.complete(i["cmd"], self.cfg)     # defaults filled BEFORE logging = what executes
        self._structure(nlu)
        try:
            nlu["command"] = self._command(nlu)
        except Exception as e:                       # the log must never stop a command
            nlu["command"] = {"error": f"{type(e).__name__}: {e}"}
        T["intent"] = time.perf_counter()
        self.utt_no += 1
        self._raw = text or ""                 # exactly what speech recognition wrote ('1.50' before it becomes '1.5')
        types = [i["type"] for i in nlu["intents"]]
        ents = [{k: v for k, v in i.items() if k != "type"} for i in nlu["intents"]]
        shown, norm, unclear, command, raw = text, nlu["text"], nlu["unclear"], nlu.get("command"), meta.get("raw", text)
        if secret:                     # nothing of this utterance's text reaches a log, the debug pane or the trace
            shown = norm = raw = REDACTED
            ents, unclear, command = [], [], {"redacted": True}
        self._dbg("HEARD", repr(shown))
        self._dbg("INTENTS", types if secret else nlu["intents"], ("UNCLEAR " + "; ".join(unclear)) if unclear else "")
        # one record per utterance through every stage (speech -> normalisation -> intent -> validation -> execution)
        self.trace = {"utt": self.utt_no, "provider": meta.get("provider"), "raw_transcript": raw,
                      "transcript": shown, "cleanup": [] if secret else (meta.get("cleanup") or []), "normalized": norm,
                      "intents": types, "entities": ents,
                      "nlu_status": "unclear" if nlu["unclear"] else ("unknown" if types in ([], ["UNKNOWN"]) else "ok"),
                      "unclear": unclear, "pending_before": (self.pending or {}).get("say"),
                      "before": self._snap(), "says": [], "command": command}
        # intent recognition log, kept apart from speech recognition (the UI logs the ASR side)
        self.out("nlu", {"heard": shown, "normalized": norm, "intents": types, "entities": ents,
                         "pending": (self.pending or {}).get("kind"), "redacted": secret,
                         "status": "unclear" if nlu["unclear"] else ("unknown" if types in ([], ["UNKNOWN"]) else "ok")})
        if types and all(t in INFO or self._is_read_op(i) for t, i in zip(types, nlu["intents"])):
            try:
                r = self._do(nlu["intents"][0])
                q = (self.pending or {}).get("say")
                self._say((r or "") + (f" Now: {q}" if q else ""))
                if self.pending:
                    self._set_state("CLARIFYING")
            except Clarify as c:            # a read asking 'Did you mean X? Yes or no.' (live Wispr 2026-12-01)
                self._ask(c)
            except Halt as h:
                self._say(h.say)
            return self._finish_utt()
        try:
            if self.interrupted and not (self.pending and self.pending.get("kind") == "resume_interrupted"):
                self._dbg("INTERRUPTED dropped (new instruction)", self.interrupted["intents"])
                self.interrupted = None
            biz = bool(nlu["intents"]) and nlu["intents"][0]["type"] in ("OP", "OP_CLARIFY")
            if self.pending is not None and biz and self.pending.get("kind") != "op":
                # live D5 (2026-12-01): 'Delete bill number 2.' was taken as the ANSWER to an open sale question
                # ('... is a new item. What is the rate?') -> 'Not created.'; the command never reached the executor.
                # A business command is never an answer to a sale question: the question is left (its items kept).
                self._leave_pending(nlu)
            elif self.pending is not None:
                if self._answer(nlu):
                    return self._finish_utt()
                if self.pending is not None:         # _answer may already have closed the question
                    self._leave_pending(nlu)
            if self.bill.paused and nlu["intents"] and nlu["intents"][0]["type"] not in ("PAUSE",):
                self.bill.paused = False
            if nlu["unclear"]:
                m = re.search(r"([\d.]+)% is not a GST rate", " ".join(nlu["unclear"]))
                first = nlu["unclear"][0]
                if m:
                    say = f"{m.group(1)}% isn't a GST rate. Which rate?"
                elif first.startswith("ITEM: "):
                    say = first[6:] + " Nothing was added. Say that item again, like: 20 dod sarees at 500 each."
                elif first.startswith("ASK: "):
                    say = first[5:]
                else:
                    say = "I didn't catch the item. Say it like: add 2 dhoti at 350."
                raise Clarify(say, {"kind": "repeat", "say": say})
            self._run_intents(nlu["intents"])
        except Clarify as c:
            self._ask(c)
        except Halt as h:
            self._set_state(h.state)
            self._say(h.say)
        return self._finish_utt()

    # ------------------------------------------------------------ structured interpretation (with the catalog)
    def _party_exact(self, name):
        if not name:
            return None
        canon = self.cat.resolve_alias("customer", name) if hasattr(self.cat, "resolve_alias") else None
        if canon:
            return canon
        r = validate.match(name, self.cat.parties)
        return r["match"] if r["status"] in ("EXACT", "NORMALIZED") else None

    def _structure(self, nlu):
        """Customer / item separation with the company's own names, then one clear question per broken item.
        Nothing here executes anything; broken items keep a 'problem' and are never added or created."""
        from . import items as IT
        ints = nlu["intents"]
        adds = [i for i in ints if i["type"] == "ADD"]
        if not adds:
            return
        cust = next((i for i in ints if i["type"] == "CUSTOMER"), None)
        for add in adds:
            keep = []
            for x in add["items"]:
                name = (x.get("name") or "").strip()
                words = name.split()
                if cust is None and name and not x.get("qty") and not x.get("rate") and self._party_exact(name):
                    cust = {"type": "CUSTOMER", "name": name}          # 'Ramraju, DOD sarees, ...'
                    ints.insert(ints.index(add), cust)
                    continue
                if cust is None and len(words) > 1 and not self._match_item_exact(name):
                    for k in range(len(words) - 1, 0, -1):            # 'ramraju devoti sarees' -> ramraju | devoti sarees
                        if self._party_exact(" ".join(words[:k])):
                            cust = {"type": "CUSTOMER", "name": " ".join(words[:k])}
                            ints.insert(ints.index(add), cust)
                            x["name"] = " ".join(words[k:])
                            break
                keep.append(x)
            add["items"] = keep
        nameless = [x for a in adds for x in a["items"] if not (x.get("name") or "").strip()]
        if cust is not None and nameless and not self._party_exact(cust["name"]):
            words = cust["name"].split()
            for k in range(len(words) - 1, 0, -1):    # 'sita mahalakshmi series dod sarees: 500 pieces at 2'
                if self._party_exact(" ".join(words[:k])):
                    nameless[0]["name"] = " ".join(words[k:])
                    cust["name"] = " ".join(words[:k])
                    break
            else:
                for x in nameless:
                    x["problem"] = "customer_merged"
        # re-check every item and rebuild the questions
        nlu["unclear"] = [u for u in nlu["unclear"] if not u.startswith("ITEM: ")]
        for a in adds:
            for x in a["items"]:
                if x.get("problem") == "customer_merged":
                    nlu["unclear"].append(f"ASK: I heard '{_title(cust['name'])}' as the customer, and an item with no "
                                          f"name. Nothing was added. Say the customer first, then the item, like: "
                                          f"sale for Ram Raju, 20 dod sarees at 500 each.")
                    continue
                why = IT.name_problem(x.get("name")) or IT.number_problem(x.get("qty"), "quantity") or \
                    IT.number_problem(x.get("rate"), "rate")
                if why and not x.get("problem"):
                    x["problem"] = why
                elif not why and x.get("problem") == "no item name":
                    x.pop("problem")
                if x.get("problem"):
                    nlu["unclear"].append(f"ITEM: {_title(x.get('name') or 'An item')}: {x['problem']}.")
        nlu["intents"] = [i for i in ints if not (i["type"] == "ADD" and not i["items"])]

    def _resolve_name(self, kind, spoken):
        """-> (canonical or None, status) using the Business Index: exact / alias / prefix-alias only.
        A similar-sounding name is NEVER substituted here (the existing matcher asks)."""
        if not spoken:
            return None, "missing"
        names = self.cat.parties if kind == "customer" else (self.cat.item_names if kind == "item" else self.cat.firms)
        canon = self.cat.resolve_alias(kind, spoken) if hasattr(self.cat, "resolve_alias") else None
        if canon:
            return canon, "alias"
        r = validate.match(spoken, names)
        if r["status"] in ("EXACT", "NORMALIZED"):
            return r["match"], "exact"
        pref = [p.lower() for p in config.load().get("ignore_name_prefixes", [])]
        hits = [n for n in names if any(n.lower().startswith(p_) and validate.key_norm(n[len(p_):]) ==
                                        validate.key_norm(spoken) for p_ in pref)]
        if len(hits) == 1:
            return hits[0], "alias"
        if r["status"] in ("CONFIRM", "AMBIGUOUS") and r.get("options"):
            return None, "similar: " + " / ".join(r["options"][:4])
        return None, "not found"

    def _command(self, nlu):
        """The strict command JSON (logged with every utterance; what the safety layer and the engine act on)."""
        ints = nlu["intents"]
        types = [i["type"] for i in ints]
        biz = next((i for i in ints if i["type"] in ("OP", "OP_CLARIFY")), None)
        if biz is not None:            # business operation: the logged command IS the command handed to the executor
            if biz["type"] == "OP":
                return dict(biz["cmd"])
            return {"operation": biz["operation"], "needs_clarification": True, "blocked": True,
                    "clarification_reason": biz.get("reason")}
        cust = next((i for i in ints if i["type"] == "CUSTOMER"), None)
        firm = next((i for i in ints if i["type"] == "FIRM"), None)
        op = "NEW_SALE" if "NEW_BILL" in types else ("ADD_ITEMS" if "ADD" in types else
                                                       (types[0] if types else "UNKNOWN"))
        reasons = [u.split(": ", 1)[1] if u.startswith(("ITEM: ", "ASK: ")) else u for u in nlu["unclear"]]
        c_name, c_status = self._resolve_name("customer", cust["name"]) if cust else (None, None)
        f_name, f_status = self._resolve_name("firm", firm["name"]) if firm else (self.bill.firm, "current")
        if cust and c_name is None:
            reasons.append(f"customer '{cust['name']}': {c_status}")
        if firm and f_name is None:
            reasons.append(f"firm '{firm['name']}': {f_status}")
        items = []
        for a in (i for i in ints if i["type"] == "ADD"):
            for x in a["items"]:
                canon, st = self._resolve_name("item", x.get("name"))
                info = (getattr(self.cat, "item_info", {}) or {}).get(canon or "", {})
                unit = info.get("unit_short") or info.get("unit") or (
                    UNITS_SHORT(self.item_defaults.get("unit", "PIECES (Pcs)")) if canon is None else None)
                items.append({"name": canon or x.get("name"), "spoken": x.get("name"), "match": st,
                              "new_item": st == "not found", "quantity": _n(x.get("qty")),
                              "rate": _n(x.get("rate")), "unit": unit, "problem": x.get("problem")})
                if st.startswith("similar"):
                    reasons.append(f"item '{x.get('name')}': {st}")
                if x.get("qty") is None and not x.get("problem"):
                    reasons.append(f"item '{x.get('name')}': quantity missing")
                if x.get("rate") is None and not x.get("problem"):
                    reasons.append(f"item '{x.get('name')}': rate missing")
        return {"operation": op, "firm": f_name, "customer": c_name if cust else None,
                "customer_spoken": cust["name"] if cust else None, "items": items,
                "other": [i for i in ints if i["type"] not in ("NEW_BILL", "CUSTOMER", "FIRM", "ADD")],
                "needs_clarification": bool(reasons), "clarification_reason": "; ".join(reasons) or None,
                "blocked": bool(nlu["unclear"])}

    def _match_item_exact(self, name):
        r = validate.match(name, self.cat.item_names)
        return r["status"] in ("EXACT", "NORMALIZED")

    def _ask(self, c):
        self.pending = c.pending
        self.pending.setdefault("say", c.say)
        self._set_state("CLARIFYING")
        self._say(c.say)

    def _leave_pending(self, nlu):
        """A full new command replaces the open question. Never silently drop an unresolved item: keep it on the
        bill's 'unresolved' list (asked again before the bill can be READY). Bill-switching commands keep the
        question itself with its bill."""
        p = self.pending
        first = nlu["intents"][0]["type"] if nlu["intents"] else None
        if first in ("NEXT_BILL", "NEW_BILL", "GO_BACK", "STATUS", "PAUSE") and p.get("kind") not in ("repeat", "confirm_discard"):
            return                                   # kept; moved with its bill by the tab change
        self.pending = None
        if p.get("kind") == "create" and p.get("stage") in ("preview", "manual"):
            self._master_discard_quiet()
        xs = []
        if p.get("x") and p.get("what", "item") == "item" and not p["x"].get("_done"):
            xs.append(p["x"])
        bx = (p.get("back") or {}).get("x") if p.get("kind") == "create" else None
        if bx and p.get("what") == "item" and not bx.get("_done"):     # a new-item question replaced by a command
            xs.append(bx)
        if p.get("kind") == "need" and p.get("item"):
            xs.append(p["item"])
        xs += list(p.get("resume_items") or [])
        for x in xs:
            if x not in self.bill.unresolved:
                self.bill.unresolved.append(x)
        if xs:
            self._dbg("UNRESOLVED kept", [x.get("name") for x in xs])

    def _finish_utt(self):
        T = self.timing
        now = time.perf_counter()
        T["end"] = now
        rec = {"asr_ms": T.get("asr_ms"), "intent_ms": round((T["intent"] - T["t0"]) * 1000, 1)}
        if T.get("first_action"):
            rec["to_first_action_ms"] = round((T["first_action"] - T["t0"]) * 1000, 1)
            rec["action_verified_ms"] = round((T.get("verified", now) - T["first_action"]) * 1000, 1)
        rec["total_after_asr_ms"] = round((now - T["t0"]) * 1000, 1)
        for k in ("screen_ms", "action_ms", "verify_ms"):
            rec[k] = round(T.get(k, 0), 1)
        rec["ops"] = T.get("ops", [])
        if getattr(self, "self_check", False):
            rec["state_check"] = self._state_check()
        self.out("timing", rec)
        if self.state in ("UNDERSTANDING", "EXECUTING", "VERIFYING", "INSPECTING_SCREEN", "RECOVERING"):
            self._set_state("READY_FOR_APPROVAL" if self.bill.status == "READY" else "LISTENING")
        self._publish()
        self._emit_trace(rec)

    def _snap(self):
        b = self.bill
        return {"tab": b.tab, "customer": b.customer, "received": b.received, "status": b.status,
                "rows": [[r.name, r.qty, r.rate] for r in b.live()]}

    def _emit_trace(self, timing=None):
        """VALIDATED COMMAND = what the safety/state layer accepted (the bill change it allowed, or the question
        it asked instead); EXECUTION RESULT = what is on the bill afterwards (read back from Vyapar) + timings."""
        tr = getattr(self, "trace", None)
        if not tr:
            return
        self.trace = None
        before, after = tr.pop("before"), self._snap()
        ch = {}
        for k in ("tab", "customer", "received"):
            if before[k] != after[k]:
                ch[k] = [before[k], after[k]]
        if before["rows"] != after["rows"]:
            ch["rows"] = {"before": before["rows"], "after": after["rows"]}
        q = (self.pending or {}).get("say")
        if tr.get("error"):
            outcome = "error"
        elif tr["nlu_status"] != "ok" and not ch:
            outcome = "not_understood"
        elif tr["intents"] and all(t in INFO for t in tr["intents"]):
            outcome = "info"
        elif q and q != tr["pending_before"]:
            outcome = "applied_then_clarify" if ch else "clarify"
        elif ch:
            outcome = "applied"
        elif self.state == "WAITING_FOR_HUMAN":
            outcome = "stopped"
        else:
            outcome = "no_change"
        tr["validated"] = {"outcome": outcome, "changes": ch,
                           "question": q if outcome in ("clarify", "applied_then_clarify") else None}
        tr["execution"] = {"state": self.state, "bill_after": after,
                           "verified_total": (self.bill.ready or {}).get("total"),
                           "ops": (timing or {}).get("ops"), "after_asr_ms": (timing or {}).get("total_after_asr_ms"),
                           "error": tr.get("error")}
        self.out("pipeline", tr)

    def _run_intents(self, intents):
        spoken = []
        intents = list(intents)
        while intents:
            it = intents.pop(0)
            try:
                r = self._do(it)
            except Clarify as c:
                c.pending["resume"] = list(c.pending.get("resume") or []) + intents
                c.pending.setdefault("current", it)
                raise
            except Halt as h:
                if h.code == "UNEXPECTED_DIALOG":
                    self.interrupted = {"intents": [it] + intents, "sig": self._sig()}
                raise
            if r:
                spoken.append(r)
        if spoken:
            self._say(spoken[-1])          # one short reply for the whole utterance

    # ------------------------------------------------------------ operator calls (verified, with recovery)
    def _screen(self):
        t = time.perf_counter()
        s = self.op.screen()
        self.timing["screen_ms"] = self.timing.get("screen_ms", 0) + (time.perf_counter() - t) * 1000
        return s

    def _op(self, name, *a, retry=True):
        if self.ops.halted:                       # emergency-stop latch: no automated input until RESUME is clicked
            raise Halt("Stopped by the emergency stop. Click RESUME in the window when it is safe.",
                       "WAITING_FOR_HUMAN", "EMERGENCY_STOP")
        T = self.timing
        T.setdefault("first_action", time.perf_counter())
        self._set_state("EXECUTING")
        t = time.perf_counter()
        try:
            return self._op_inner(name, a, retry, t)
        finally:
            dt = (time.perf_counter() - t) * 1000
            v = getattr(self.op, "t_verify", 0) * 1000
            T["verify_ms"] = T.get("verify_ms", 0) + v
            T["action_ms"] = T.get("action_ms", 0) + max(0.0, dt - v)
            T.setdefault("ops", []).append([name, round(dt), round(v)])

    def _op_inner(self, name, a, retry, t):
        T = self.timing
        from vyapar_operator.safety_guard import AutomationStop
        try:
            r = self.op.run(getattr(self.op, name), *a)
            T["verified"] = time.perf_counter()
            self._dbg("ACTION", name, a, "->", self._short(r), f"VERIFY: PASS ({int((time.perf_counter() - t) * 1000)} ms)")
            return r
        except AutomationStop as e:
            self._dbg("ACTION", name, a, f"VERIFY: FAIL {e.code}: {e.detail}")
            if e.code == "EMERGENCY_STOP":            # every pending authorization is void; input latched off
                self.ops.invalidate_all(f"emergency stop: {e.detail}")
                if self.pending and self.pending.get("kind") == "create" and self.pending.get("stage") == "manual":
                    self.pending = self.pending.get("back")
                raise Halt("Emergency stop. Nothing more will be typed. Click RESUME in the window when it is safe.",
                           "WAITING_FOR_HUMAN", "EMERGENCY_STOP")
            if e.code in RECOVERABLE and retry:
                self._set_state("RECOVERING")
                self._say("It didn't change. One second.")
                self._resync(quiet=True)
                return self._op_inner(name, a, False, time.perf_counter())
            # never continue on a model that may not match the screen (e.g. Vyapar did open the tab after all)
            try:
                self._resync(quiet=True)
            except Exception:
                pass
            raise Halt(self._stop_phrase(e), "WAITING_FOR_HUMAN" if e.code in ("UNEXPECTED_DIALOG", "FOREGROUND_CHANGED",
                                                                             "EMERGENCY_STOP") else "LISTENING", e.code)

    @staticmethod
    def _short(r):
        if isinstance(r, dict):
            return {k: v for k, v in r.items() if k in ("row", "amount", "customer", "received", "total", "firm",
                                                         "opened", "blank", "changed", "balance", "tab", "new")}
        return r

    def _stop_phrase(self, e):
        c, d = e.code, e.detail or ""
        if c == "UNEXPECTED_DIALOG":
            return "There's a dialog open."
        if c == "FOREGROUND_CHANGED":
            return "Paused. Vyapar lost focus."
        if c == "EMERGENCY_STOP":
            return "Stopped."
        if c in ("FIRM_MISMATCH", "FIRM_NOT_ALLOWED"):
            return f"Wrong firm. {d.split(';')[0][:60]}"
        if c in ("CALCULATION_MISMATCH", "TAX_MISMATCH", "DISCOUNT_UNEXPECTED", "PAYMENT_TYPE_MISMATCH"):
            return "Mismatch on screen. Check Vyapar."
        if c in ("ITEM_NOT_FOUND", "CUSTOMER_NOT_FOUND", "AMBIGUOUS_MATCH"):
            return "Vyapar didn't find that exactly."
        if c == "INVALID_INPUT" and "more than the total" in d:
            return "That's more than the total."
        if c == "PRECONDITION_FAILED":
            return "Another form is open in Vyapar."
        if c == "TAB_NOT_FOUND":
            return "Couldn't find that tab. Check Vyapar."
        return "Couldn't do that. Check Vyapar."

    # ------------------------------------------------------------ computer state
    def _startup_sync(self):
        s = self._screen()
        self._dbg("SCREEN", {k: s.get(k) for k in ("sale_open", "customer", "total", "dialogs", "focus")})
        self.watch["sale_open"] = s.get("sale_open")
        self.watch["db"] = s.get("db")
        if s.get("sale_open") and not s.get("blank"):
            self._adopt(s)
            self._dbg("STARTUP", "continuing the bill already open in Vyapar")   # no speech at start-up

    def _sig_of(self, customer, rows):
        return ((customer or "").lower(), tuple(sorted((r[0], (r[1] or "").lower(), str(_n(r[2])), str(_n(r[3])))
                                                     for r in rows)))

    def _sig(self, b=None):
        b = b or self.bill
        return self._sig_of(b.customer, [(r.vrow, r.name, r.qty, r.rate) for r in b.live()])

    def _screen_sig(self, s):
        return self._sig_of(s.get("customer"), [(x["row"], x["item"], x["qty"], x["rate"]) for x in s.get("filled", [])])

    def _adopt(self, s):
        """Make the model equal to what the screen shows (used at start-up and after the screen changed)."""
        old = self.bill
        b = Bill(customer=s.get("customer") or None, status="BUILDING" if s.get("filled") or s.get("customer") else "EMPTY",
                 firm=old.firm, tab=old.tab, unresolved=old.unresolved, skipped=old.skipped, paused=old.paused)
        for x in s.get("filled", []):
            if x["item"]:
                b.rows.append(Row(b.next_id, x["item"], x["qty"], x["rate"], x["row"], amount=x["amount"],
                                  tax=x.get("tax") if x.get("tax") and x.get("tax") != "Select" else "NONE"))
                b.next_id += 1
        b.received = s.get("received") or None
        b.last_row = b.rows[-1].id if b.rows else None
        b.removed = [r for r in old.removed if r.vrow is not None and r.vrow not in {x.vrow for x in b.rows}]
        self.bill = b

    def _state_check(self):
        """TEST MODE: does the bill model equal what Vyapar shows right now? (not counted in timings)"""
        try:
            s = self.op.screen()
        except Exception as e:
            return {"ok": None, "error": str(e)}
        if not s.get("sale_open"):
            return {"ok": not self.bill.live(), "screen": "no sale form"}
        rec_ok = _n(self.bill.received or 0) == _n(s.get("received") or 0)
        ok = self._sig() == self._screen_sig(s) and rec_ok
        return {"ok": ok, **({} if ok else {"model": self._sig(), "screen": self._screen_sig(s), "received_ok": rec_ok})}

    def _resync(self, quiet=False):
        self._set_state("INSPECTING_SCREEN")
        s = self._screen()
        self._dbg("RESYNC", {k: s.get(k) for k in ("sale_open", "customer", "total")},
                  [(x["row"], x["item"], x["qty"], x["rate"]) for x in s.get("filled", [])])
        if not s.get("sale_open"):
            return s
        if self._sig() != self._screen_sig(s):
            self._adopt(s)
            if not quiet:
                self._say("Bill changed on screen. Updated.")
        return s

    def _tick(self):
        """Watcher: cheap screen/DB events between utterances (same thread as all UI Automation)."""
        if self.state in ("EXECUTING", "VERIFYING"):
            return
        b = self.bill
        try:
            w = self.op.watch()
        except Exception as e:
            self._dbg("WATCH error", e)
            return
        sale, dlg, db = w.get("sale"), w.get("dialogs") or [], w.get("db")
        if not (sale or b.status != "EMPTY"):
            dlg = []
        n_before, n_now = self._txn_count(self.watch.get("db")), self._txn_count(db)
        if n_now is not None:
            self.watch["db"] = db
        # saved? (READY bill + a new transaction in the company file)
        if b.status == "READY" and b.db_at_ready and db and "error" not in db and "error" not in b.db_at_ready \
                and db["transactions"][0] > b.db_at_ready["transactions"][0]:
            from vyapar_operator import bill_state
            saved = self._last_saved()
            chk = {}
            if saved is not None:
                try:
                    chk = bill_state.compare_saved(b.ready["bill"], saved, b.db_at_ready, db)
                except Exception as e:
                    self._dbg("compare_saved failed", e)
            self._dbg("EVENT saved", chk or saved)
            if chk.get("verified"):
                self._say(f"Saved. Invoice {chk['invoice_no']}.")
            elif chk.get("invoice_no"):
                self._say(f"Saved as invoice {chk.get('invoice_no')}, but it differs. Check it.")
            else:
                self._say("A bill was saved in Vyapar. I couldn't check it. Check it in Vyapar.")
            self.bill = Bill()
            self.pending = None
            self._set_state("LISTENING")
            self._publish()
            self.watch.update(sale_open=sale, dialog=bool(dlg), closed_at=None)
            return
        if n_before is not None and n_now is not None and n_now > n_before:
            self._saved_by_hand(sale)            # saved in Vyapar while the bill was not READY (or another tab)
            self.watch.update(sale_open=sale, dialog=bool(dlg), closed_at=None)
            return
        creating = bool(self.pending and self.pending.get("kind") == "create" and self.pending.get("stage") in ("preview", "manual"))
        if dlg and not self.watch["dialog"] and not creating:
            self._dbg("EVENT dialog", dlg)
            if b.status != "EMPTY":
                self._say("There's a dialog open.")
                self._set_state("WAITING_FOR_HUMAN")
        elif not dlg and self.watch["dialog"]:
            self._dbg("EVENT dialog closed")
            if self.state == "WAITING_FOR_HUMAN":
                self._set_state("READY_FOR_APPROVAL" if b.status == "READY" else "LISTENING")
            if self.interrupted:
                self._offer_resume()
        # form disappeared: announce "without saving" only after the company file still shows no new transaction
        # one second later (a save writes the file; never say "not saved" while that is still possible)
        if self.watch["sale_open"] and not sale and b.status in ("BUILDING", "READY") and not self.other_tabs:
            self.watch["closed_at"] = time.perf_counter()
            self._dbg("EVENT form closed (confirming)", db)
        if sale:
            self.watch["closed_at"] = None
        elif self.watch.get("closed_at") and time.perf_counter() - self.watch["closed_at"] >= 1.0 \
                and n_now is not None:
            self.watch["closed_at"] = None
            self._dbg("EVENT form closed without a new transaction", db)
            self._say("Bill closed without saving.")
            self.bill = Bill()
            self.pending = None
            self._set_state("LISTENING")
            self._publish()
        self.watch.update(sale_open=sale, dialog=bool(dlg))

    @staticmethod
    def _txn_count(db):
        try:
            return int(db["transactions"][0])
        except Exception:
            return None

    def _last_saved(self):
        f = getattr(self.op, "last_saved_sale", None)
        try:
            if f:
                return f()
            from vyapar_operator import bill_state
            return bill_state.last_saved_sale(self.op.company_file)
        except Exception as e:
            self._dbg("last saved sale unreadable", e)
            return None

    def _saved_by_hand(self, sale):
        """A new transaction appeared that the assistant did not see coming (bill not READY, or another tab).
        Report the fact from the company file and re-model the screen; never claim more than that."""
        saved = self._last_saved()
        inv = (saved or {}).get("invoice_no")
        self._dbg("EVENT saved in Vyapar", saved)
        msg = f"Saved in Vyapar as invoice {inv}." if inv else "A bill was saved in Vyapar."
        if not sale:
            self.bill, self.pending, self.other_tabs = Bill(), None, []
            self.watch["sale_open"] = False
        else:
            s = self._screen()
            sig = self._screen_sig(s)
            hit = [x for x in self.other_tabs if self._sig(x) == sig]
            if len(hit) == 1 and sig != self._sig():
                self.bill = hit[0]
                self.other_tabs.remove(hit[0])
                self.pending, self.bill.pending = self.bill.pending, None
                msg += f" Now {self.bill.label()}."
            elif sig != self._sig():
                self.pending = None
                self._adopt(s)
                self.bill.status = "BUILDING" if (self.bill.live() or self.bill.customer) else "EMPTY"
                msg += " Check the open bill." if (self.bill.live() or self.bill.customer) else ""
        self._say(msg)
        self._set_state("LISTENING")
        self._publish()

    def _offer_resume(self):
        """After an unexpected dialog closed: continue the stopped step only if the screen still equals the model."""
        it = self.interrupted
        try:
            s = self._screen()
        except Exception as e:
            self._dbg("RESUME check failed", e)
            return
        if s.get("sale_open") and self._screen_sig(s) == it["sig"] and self._sig() == it["sig"]:
            self.pending = {"kind": "resume_interrupted", "say": "Dialog closed. Continue?"}
            self._set_state("CLARIFYING")
            self._say("Dialog closed. Continue?")
        else:
            self.interrupted = None
            self._resync(quiet=True)
            self._say("Dialog closed. The bill changed. Check it.")
        self._publish()

    # ------------------------------------------------------------ intents
    def _do(self, it):
        from . import operations as OPS
        t = it["type"]
        if not OPS.is_known_intent(t):           # the registry decides what may run; anything else is refused
            self._dbg("REFUSED unregistered intent", t)
            raise Halt(NOT_UNDERSTOOD)
        reg = OPS.for_intent(t)
        tr = getattr(self, "trace", None)
        if tr is not None:
            tr.setdefault("operations", []).append(reg.name if reg else (it.get("cmd") or {}).get("operation")
                                                    or it.get("operation"))
        self._dbg("DO", t, {k: v for k, v in it.items() if k != "type"})
        return getattr(self, "_i_" + t.lower())(it)

    # ------------------------------------------------------------ business operations (executor.py)
    @staticmethod
    def _is_read_op(it):
        from . import operations as OPS
        if it.get("type") != "OP":
            return False
        op = OPS.lookup((it.get("cmd") or {}).get("operation"))
        return op is not None and op.kind == "read" and op.security == OPS.SAFE

    def _op_result(self, r):
        self.out("op", dict(r.event(), firm=self.bill.firm))
        self._dbg("OP", r.operation, r.status, r.command, r.verification or "")
        tr = getattr(self, "trace", None)
        if tr is not None:
            tr["op"] = {"operation": r.operation, "status": r.status, "security": r.security,
                        "executed_command": self.ops.last_executed if r.status in ("SUCCESS", "VERIFICATION_FAILED",
                                                                                     "EXECUTION_FAILED") else None,
                        "verification": r.verification}
        if r.waiting:
            raise Clarify(r.say, {"kind": "op", "say": r.say, "stage": r.status})
        return r.say

    def _i_op(self, it):
        return self._op_result(self.ops.start(it["cmd"]))

    def _i_op_clarify(self, it):
        return self._op_result(self.ops.clarified(it["operation"], it["say"], it.get("reason", "")))

    def _answer_op(self, nlu) -> bool:
        ints = nlu["intents"]
        is_cmd = any(i["type"] not in ("YES", "NO", "ANSWER", "UNKNOWN", "CANCEL", "AFFIRM") for i in ints)
        r = self.ops.answer(nlu["text"], is_command=is_cmd)
        if r is None:                            # a new command: the waiting operation is cancelled (audited)
            self.ops.abandon("new command")
            self.pending = None
            return False
        self.pending = None
        try:
            say = self._op_result(r)
            self._set_state("LISTENING")
        except Clarify as c:
            self._ask(c)
            return True
        self._say(say)
        return True

    def handle_manual(self, token):
        """The APPROVE / CONFIRM click. Verified against EXACTLY the open request (single use, unexpired, same
        operation / record / values / company); anything else changes nothing."""
        self.timing = {"t0": time.perf_counter(), "intent": time.perf_counter()}
        p = self.pending
        if p and p.get("kind") == "op":
            r = self.ops.manual(token)
            self.pending = None
            try:
                say = self._op_result(r)
                self._set_state("LISTENING")
                self._say(say)
            except Clarify as c:
                self._ask(c)
        elif p and p.get("kind") == "create" and p.get("stage") == "manual":
            ok, why = self.approver.verify(token, p.get("binding") or {})
            if not ok:
                self._dbg("MANUAL refused", why)
                self._say(f"Not saved: {why}.")
                self._publish()
                return
            self.pending = None
            c = dict(p, _manual_ok=True)
            for k in ("resume_items", "resume"):          # the rest of the sentence waited on this question
                if c.get(k):
                    c["back"][k] = list(c["back"].get(k) or []) + [v for v in c[k] if v not in (c["back"].get(k) or [])]
            try:
                self._commit_master(c, resume=True)
            except Clarify as cl:
                self._ask(cl)
            except Halt as h:
                self._set_state(h.state)
                self._say(h.say)
        else:
            self._say("Nothing is waiting for approval.")
        self._publish()

    def handle_password(self, pw):
        """The password box. The value goes ONLY to the executor's authenticator; nothing about it is logged."""
        self.timing = {"t0": time.perf_counter(), "intent": time.perf_counter()}
        if not (self.pending and self.pending.get("kind") == "op"):
            self._say("No password is being asked for right now.")
            return
        r = self.ops.password(pw)
        pw = None                                  # noqa: F841
        self._dbg("AUTH", r.status)
        self.pending = None
        try:
            say = self._op_result(r)
            self._set_state("LISTENING")
            self._say(say)
        except Clarify as c:
            self._ask(c)
        self._publish()

    def _ensure_form(self):
        if self.bill.status == "READY":
            self.bill.status = "BUILDING"       # editing a verified bill: it must be verified again
            self.bill.ready = None
        if self.bill.status == "EMPTY" or self.watch.get("sale_open") is False or not self.bill.firm:
            r = self._op("ensure_sale", None)
            self.bill.firm = r.get("firm")
            self.bill.status = "BUILDING"
            self.watch["sale_open"] = True
            if not self.bill.tab and not self.other_tabs:
                try:
                    t = self.op.tab_titles()
                    self.bill.tab = t[0] if len(t) == 1 else None
                except Exception:
                    pass

    def _check_clear(self, s):
        if s.get("dialogs") or s.get("native_windows"):
            raise Halt("There's a dialog open.", "WAITING_FOR_HUMAN", "UNEXPECTED_DIALOG")
        if s.get("master_form"):
            raise Halt("An Add Party or Add Item form is open.", "WAITING_FOR_HUMAN")

    def _park_current(self):
        """The active bill goes to the background with its open question (its Vyapar tab stays open)."""
        b = self.bill
        b.pending, self.pending = self.pending, None
        if b.customer:
            b.tab = b.customer
        self.other_tabs = [x for x in self.other_tabs if x is not b] + [b]

    def _next_sale_tab(self):
        """INSPECT_CURRENT_TAB -> ACTIVATE_NEW_SALE_TAB -> VERIFY_NEW_TAB -> NEW_BILL_READY.
        The current bill stays open in its tab. Never Alt+S, never closes/discards; no fallback on failure."""
        self._set_state("INSPECTING_SCREEN")
        self._dbg("STATE", "INSPECT_CURRENT_TAB")
        s = self._screen()
        self._dbg("SCREEN", {k: s.get(k) for k in ("sale_open", "customer", "total", "blank", "dialogs")})
        self._check_clear(s)
        keep = self.pending is not None or self.bill.paused or self.bill.unresolved
        if not s.get("sale_open"):            # no Sale tab at all: the first bill
            if keep and not (self.bill.tab or self.bill.customer or self.bill.live()):
                # only an unanswered fragment (e.g. '50 pieces of sam' -> 'rate?') and no bill on screen: the user
                # started a real bill instead. Say what was left out; never add it silently.
                p = self.pending or {}
                px = p.get("x") or (p.get("back") or {}).get("x") or p.get("item")
                left = [x.get("name") for x in self.bill.unresolved + ([px] if px else []) if x and x.get("name")]
                if left:
                    self._say(f"Not added: {', '.join(_title(n) for n in left)}.")
                keep = False
            if keep:
                raise Halt("No Sale tab is open. Check Vyapar.", "WAITING_FOR_HUMAN")
            self.bill = Bill()
            self.pending = None
            self._ensure_form()
            return
        if s.get("blank") and not keep:       # the current tab already is a blank Sale: use it
            if self.bill.live() or self.bill.customer:
                self._park_current()
            self.bill = Bill(status="BUILDING", tab=self.bill.tab if not self.bill.customer else None)
            self.pending = None
            r = self._op("ensure_sale", None)
            self.bill.firm = r.get("firm")
            return
        if (self.bill.status == "EMPTY" or not self.bill.live()) and not s.get("blank"):
            self._adopt(s)                    # model the bill we are leaving exactly as the screen shows it
        self._dbg("STATE", "ACTIVATE_NEW_SALE_TAB")
        try:
            r = self._op("new_sale_tab", retry=False)
        except Halt:
            raise Halt("Couldn't open a new Sale tab.", "WAITING_FOR_HUMAN")
        self._dbg("STATE", "VERIFY_NEW_TAB", r)
        if not self.bill.customer and not self.bill.tab:
            free = [t for t in (r.get("kept") or []) if t not in {b.tab for b in self.other_tabs}]
            self.bill.tab = free[-1] if len(free) == 1 else self.bill.tab
        self._park_current()
        self.bill = Bill(firm=r.get("firm"), status="BUILDING", tab=r.get("new"))
        self.watch["sale_open"] = True
        self._dbg("STATE", "NEW_BILL_READY", {"tabs": r.get("tabs"), "kept": r.get("kept")})

    def _i_new_bill(self, it):
        self._next_sale_tab()
        return "Ready."

    def _i_next_bill(self, it):
        paused = self.pending is not None or self.bill.unresolved
        if paused:
            self.bill.paused = True
        self._next_sale_tab()
        return "Bill paused. Ready." if paused else "Ready."

    def _i_firm(self, it):
        canon = self.cat.resolve_alias("firm", it["name"]) if hasattr(self.cat, "resolve_alias") else None
        r = {"status": "EXACT", "match": canon} if canon else validate.match(it["name"], self.cat.firms)
        if r["status"] not in ("EXACT", "NORMALIZED"):
            opts = r.get("options") or []
            say = f"Firm {_title(it['name'])} not found." + (f" {opts[0]}?" if len(opts) == 1 else " Which firm?")
            raise Clarify(say, {"kind": "firm", "options": opts or list(self.cat.firms)})
        self._ensure_form()
        if (self.bill.firm or "").lower() != r["match"].lower():
            raise Halt(f"Vyapar firm is {self.bill.firm}. Switch it in Vyapar first.")
        return None

    # ---- names: exact -> apply; similar -> 'Which one?'; not found -> create / choose / skip ...
    def _pick(self, kind, spoken, names, apply, label, x=None):
        canon = self.cat.resolve_alias(kind, spoken) if hasattr(self.cat, "resolve_alias") else None
        if canon:                                    # Business Index alias -> its canonical name (never fuzzy)
            self._dbg("MATCH", kind, repr(spoken), "INDEX ALIAS ->", canon)
            return apply(canon)
        r = validate.match(spoken, names)
        pref = [p.lower() for p in config.load().get("ignore_name_prefixes", ["VT "])]
        if r["status"] not in ("EXACT", "NORMALIZED") and pref:
            alias = {}
            for n in names:
                for p_ in pref:
                    if n.lower().startswith(p_):
                        alias.setdefault(n[len(p_):], []).append(n)
            ra = validate.match(spoken, list(alias))
            if ra["status"] in ("EXACT", "NORMALIZED") and len(alias[ra["match"]]) == 1 \
                    and validate.match(spoken, names)["status"] not in ("AMBIGUOUS",):
                full = alias[ra["match"]][0]
                if not any(validate.key_norm(n) == validate.key_norm(ra["match"]) for n in names):
                    self._dbg("MATCH", kind, repr(spoken), "ALIAS ->", full)
                    return apply(full)
        self._dbg("MATCH", kind, repr(spoken), r["status"], r.get("match") or r.get("options"))
        if r["status"] in ("EXACT", "NORMALIZED"):
            return apply(r["match"])
        base = {"what": kind, "spoken": spoken, "apply": apply, "label": label, "x": x}
        if kind == "item" and r["status"] == "NOT_FOUND":
            ok, why = self._may_create_item(spoken, x)
            if not ok:              # Phase 2.5: never offer to create an item from a fragment / junk / no sale
                self._dbg("NO CREATE OFFER", repr(spoken), why)
                raise Halt(f"I don't know an item called {_title(spoken)}. Nothing was added.")
        if kind == "customer" and r["status"] in ("NOT_FOUND", "CONFIRM") and self._junk_name(spoken):
            # Phase 2.5 (adversarial test): 'Build two.' answered to a customer question became a new-customer offer
            self._dbg("NO CUSTOMER OFFER", repr(spoken))
            raise Halt(f"I didn't catch the customer's name. Say: customer, then the name.")
        if kind == "item" and self.auto_create_items and r["status"] == "NOT_FOUND":
            if _unclear_item_name(spoken):
                say = "I didn't catch the item name. Say it again."
                raise Clarify(say, dict(base, kind="entity", options=[], found=False, say=say))
            return self._auto_create_item(dict(base, kind="entity", options=[], found=False))
        if r["status"] == "CONFIRM" and r["options"] and not _same_words(spoken, r["options"][0]):
            # a loosely similar DIFFERENT name ('Kumar Traders' ~ 'Kumar Sarees'): not found; offer it + create
            opts = list(dict.fromkeys(r["options"] + suggest(spoken, names)))[:2]
            raise Clarify(self._missing_say(kind, spoken, opts),
                          dict(base, kind="entity", options=opts, found=False))
        if r["status"] in ("CONFIRM", "AMBIGUOUS") and r["options"]:
            opts = r["options"][:4]
            words = ["One", "Two", "Three", "Four"]
            say = ("Did you mean " + opts[0] + "?") if len(opts) == 1 else \
                ("Which one? " + " ".join(f"{words[i]}: {o}." for i, o in enumerate(opts)))
            raise Clarify(say, dict(base, kind="entity", options=opts, found=False, similar=True))
        raise Clarify(self._missing_say(kind, spoken, suggest(spoken, names)),
                      dict(base, kind="entity", options=suggest(spoken, names), found=False))

    @staticmethod
    def _missing_say(kind, spoken, opts):
        nm = _title(spoken)
        if kind == "customer":
            if opts:
                return f"{nm} not found. {' or '.join(opts[:2])}? Or create."
            return f"{nm} not found. Create or choose?"
        if opts:
            return f"{nm} not found. {' or '.join(opts[:2])}? Or create, or skip."
        return f"{nm} not found. Create, choose or skip?"

    def _i_customer(self, it):
        def apply(name):
            self._ensure_form()
            self._op("set_customer", name)
            self.bill.customer = name
            self.bill.tab = name                  # Vyapar renames the tab to the party (verified by set_customer)
            self.bill.last_field = "customer"
            return "Got it."
        if self.bill.status == "EMPTY":
            self._ensure_form()                   # the bill gets its own Sale tab even while a question is open
        return self._pick("customer", it["name"], self.cat.parties, apply, "Customer")

    def _i_add(self, it):
        items = list(it["items"])
        while items:
            x = items.pop(0)
            try:
                self._add_one(x)
            except Clarify as c:
                c.pending["resume_items"] = items + list(c.pending.get("resume_items") or [])
                raise
        return "Done."

    def _add_one(self, x):
        if x.get("problem"):
            say = f"{_title(x.get('name') or 'An item')}: {x['problem']}. Say that item again."
            raise Clarify(say, {"kind": "repeat", "say": say})

        def apply(name):
            x["resolved"] = name
            return self._add_resolved(x)
        if x.get("resolved"):
            return self._add_resolved(x)
        return self._pick("item", x["name"], self.cat.item_names, apply, "Item", x=x)

    def _add_resolved(self, x):
        name = x["resolved"]
        if not x.get("qty"):
            raise Clarify(ASK_QTY, {"kind": "need", "field": "qty", "item": x})
        if not x.get("rate"):
            raise Clarify(ASK_RATE, {"kind": "need", "field": "rate", "item": x})
        dup = [r for r in self.bill.live() if r.name == name]
        if dup and not x.get("dup_ok"):
            raise Clarify(f"{name} is already on the bill. Add again or update?",
                          {"kind": "dup", "item": x, "row": dup[-1].id})
        self._ensure_form()
        after = max([r.vrow for r in self.bill.rows if r.vrow is not None] or [-1])
        tax = x.get("tax") or self.default_tax
        before = {rw.vrow for rw in self.bill.live()}
        try:
            r = self._op("add_item", after, name, x["qty"], x["rate"], tax, retry=False)
        except Halt as h:
            if h.code not in RECOVERABLE:
                raise
            # the failed attempt may have left the row half-done in Vyapar (resync adopted it): finish THAT row,
            # never add the item a second time (seen live 2026-11-26: retry duplicated the row)
            new = [rw for rw in self.bill.live() if rw.vrow not in before and rw.name == name]
            self._set_state("RECOVERING")
            self._say("It didn't change. One second.")
            if len(new) > 1:
                raise Halt("Check the last rows in Vyapar.", "WAITING_FOR_HUMAN")
            if new:
                rw = new[0]
                self.bill.rows.remove(rw)
                if _n(rw.qty) != _n(x["qty"]):
                    self._op("set_qty", rw.vrow, name, x["qty"], rw.rate, None)
                if _n(rw.rate) != _n(x["rate"]):
                    self._op("set_rate", rw.vrow, name, x["qty"], x["rate"], None)
                r = self._op("set_tax", rw.vrow, name, x["qty"], x["rate"], tax)
                r["row"] = rw.vrow
            else:
                r = self._op("add_item", after, name, x["qty"], x["rate"], tax, retry=False)
        row = Row(self.bill.next_id, name, str(x["qty"]), str(x["rate"]), r["row"], amount=r.get("amount", ""), tax=tax,
                  touched=self.utt_no)
        self.bill.next_id += 1
        self.bill.rows.append(row)
        self.bill.last_row, self.bill.last_field = row.id, "qty"
        x["_done"] = True
        if x in self.bill.unresolved:
            self.bill.unresolved.remove(x)
        return "Done."

    def _resolve_row(self, ref, field=None, old=None, bare=False):
        live = self.bill.live()
        if not live:
            raise Halt("No items yet.")
        if old is not None:
            cands = [(r, f) for r in live for f in ((field,) if field else ("qty", "rate"))
                     if _n(getattr(r, f)) == _n(old)]
            if len(cands) == 1:
                return cands[0]
            if not cands:
                raise Halt(f"Nothing is {money(old)}.")
            raise Clarify(self._which(c[0] for c in cands), {"kind": "row", "rows": [c[0].id for c in cands],
                                                              "field": field or cands[0][1]})
        if ref is None:
            if bare and self.bill.last_row and self.bill.row(self.bill.last_row) and not self.bill.row(self.bill.last_row).removed:
                return self.bill.row(self.bill.last_row), field or (self.bill.last_field if self.bill.last_field in ("qty", "rate") else "qty")
            if len(live) == 1:
                return live[0], field or "qty"
            cur = self._current_row()
            if cur is not None:
                return cur, field or "qty"
            raise Clarify(self._which(live), {"kind": "row", "rows": [r.id for r in live], "field": field or "qty"})
        k = ref["kind"]
        if k == "that":
            r = self.bill.row(self.bill.last_row) if self.bill.last_row else None
            if r is None or r.removed:
                raise Clarify(self._which(live), {"kind": "row", "rows": [x.id for x in live], "field": field or "qty"})
            return r, field or "qty"
        if k == "last":
            return live[-1], field or "qty"
        if k == "ordinal":
            if 1 <= ref["n"] <= len(live):
                return live[ref["n"] - 1], field or "qty"
            raise Halt(f"There are {len(live)} items.")
        names = [r.name for r in live]
        m = validate.match(ref["name"], names)
        if m["status"] == "NOT_FOUND":
            pref = [p.lower() for p in config.load().get("ignore_name_prefixes", ["VT "])]
            m2 = validate.match(ref["name"], [re.sub("^(?:" + "|".join(map(re.escape, pref)) + ")", "", n, flags=re.I)
                                              for n in names]) if pref else m
            if m2.get("match"):
                m = {"status": m2["status"], "match": next(n for n in names if n.lower().endswith(m2["match"].lower()))}
        hits = [r for r in live if r.name == m.get("match")] if m.get("match") else \
            [r for r in live if r.name in (m.get("options") or [])]
        if not hits:
            raise Clarify(self._which(live), {"kind": "row", "rows": [r.id for r in live], "field": field or "qty"})
        if len(hits) == 1:
            return hits[0], field or "qty"
        raise Clarify(self._which(hits), {"kind": "row", "rows": [r.id for r in hits], "field": field or "qty"})

    def _which(self, rows):
        rows = list(rows)
        words = ["One", "Two", "Three", "Four", "Five", "Six"]
        live = self.bill.live()
        return "Which one? " + " ".join(f"{words[live.index(r)] if live.index(r) < 6 else live.index(r) + 1}: {r.name}."
                                         for r in rows)

    def _i_set(self, it):
        if it.get("maybe_add"):
            names = [r.name for r in self.bill.live()]
            if not names or validate.match(it["ref"]["name"], names)["status"] == "NOT_FOUND":
                return self._i_add({"items": [{"name": it["ref"]["name"], "qty": None, "rate": it["value"]}]})
        try:
            row, field = self._resolve_row(it.get("ref"), it.get("field"), it.get("old"), it.get("bare"))
        except Clarify as c:
            if c.pending["kind"] == "row":
                c.pending["op"] = {"type": "SET", "field": c.pending.get("field") or it.get("field"), "value": it["value"]}
            raise
        if it.get("value") is None:
            say = "New rate?" if field == "rate" else "New quantity?"
            raise Clarify(say, {"kind": "need_value", "row": row.id, "field": field})
        return self._apply_set(row, field, it["value"])

    def _apply_set(self, row, field, value):
        self._ensure_form()
        qty = value if field == "qty" else row.qty
        rate = value if field == "rate" else row.rate
        if field == "tax":
            qty, rate = row.qty, row.rate
        self._dbg("TARGET_ROW", self.bill.live().index(row) + 1, "FIELD", field, "OLD", getattr(row, field), "NEW", value)
        if field == "tax":
            r = self._op("set_tax", row.vrow, row.name, row.qty, row.rate, value)
            row.tax, row.amount = value, r.get("amount", row.amount)
            self.bill.last_row = row.id
            return "Done."
        r = self._op("set_qty" if field == "qty" else "set_rate", row.vrow, row.name, qty, rate, row.tax)
        row.qty, row.rate, row.amount = str(qty), str(rate), r.get("amount", row.amount)
        row.touched = self.utt_no
        self._dbg("READBACK", field, r.get("qty") if field == "qty" else r.get("rate"), "AMOUNT", r.get("amount"))
        self.bill.last_row, self.bill.last_field = row.id, field
        return "Done."

    def _i_remove(self, it):
        try:
            row, _ = self._resolve_row(it.get("ref"))
        except Clarify as c:
            if c.pending["kind"] == "row":
                c.pending["op"] = {"type": "REMOVE"}
            raise
        return self._remove_row(row)

    def _remove_row(self, row):
        """Removes ONE item row of the active bill (never the bill)."""
        self._ensure_form()
        self._op("clear_row", row.vrow, row.name)
        row.removed = True
        self.bill.removed.append(row)
        self.bill.last_row = row.id
        return "Done."

    def _i_restore(self, it):
        if not self.bill.removed:
            raise Halt("Nothing to put back.")
        row = self.bill.removed.pop()
        self._ensure_form()
        self._op("fill_row", row.vrow, row.name, row.qty, row.rate, row.tax)
        row.removed = False
        self.bill.last_row, self.bill.last_field = row.id, "qty"
        return "Done."

    def _i_payment(self, it):
        if not self.bill.live():
            raise Halt("Add an item first.")
        self._ensure_form()
        amt = it["received"]
        if amt == "full":
            s = self._screen()
            amt = s.get("total")
        self._op("set_received", amt)
        self.bill.received = str(amt) if _n(amt) else 0
        self.bill.ptype = it.get("ptype") or self.bill.ptype
        self.bill.last_field = "payment"
        return "Done."

    def _i_finish(self, it):
        b = self.bill
        if b.status == "READY":
            return f"Ready. Total {money(b.ready['total'])}."
        if b.unresolved:
            x = b.unresolved[0]
            raise Clarify(f"{_title(x.get('resolved') or x['name'])} isn't added yet. Add or skip?",
                          {"kind": "unresolved", "item": x})
        if not b.customer:
            raise Clarify(ASK_CUSTOMER, {"kind": "need_customer"})
        self._resync()                    # inspect before verifying: the user may have edited Vyapar by hand
        b = self.bill
        if not b.customer:
            raise Clarify(ASK_CUSTOMER, {"kind": "need_customer"})
        if not b.live():
            raise Halt("No items yet.")
        self._set_state("VERIFYING")
        rows = [{"row": r.vrow, "name": r.name, "qty": r.qty, "rate": r.rate, "tax": r.tax} for r in b.live()]
        res = self._op("verify_all", b.customer, rows, b.received or 0, b.ptype)
        b.ready, b.status, b.db_at_ready = res, "READY", res.get("db")
        for r, ln in zip(b.live(), res["lines"]):
            r.amount = ln.get("amount", r.amount)
        self._dbg("READY", {k: res[k] for k in ("firm", "customer", "total", "expected_total", "received", "balance")})
        self._set_state("READY_FOR_APPROVAL")
        return f"Ready. Total {money(res['total'])}."

    def _i_readback(self, it):
        b = self.bill
        if not b.live():
            return "No items yet."
        s = self._screen()
        return f"{b.customer or 'No customer'}. {len(b.live())} items. Total {money(s.get('total'))}."

    # ---- bills / tabs
    def _i_status(self, it):
        parts = []
        for t in self.tab_summary():
            parts.append(("This one" if t["active"] else t["tab"]) + ": " + t["state"])
        return (". ".join(parts) + ".") if parts else "No bills open."

    def _i_pause(self, it):
        self.bill.paused = True
        self._set_state("WAITING_FOR_HUMAN")
        raise Halt("Bill paused.", "WAITING_FOR_HUMAN")

    def _i_resume(self, it):
        self.bill.paused = False
        if self.pending:
            raise Clarify(self.pending["say"], self.pending)
        if self.bill.unresolved:
            return self._i_finish(it)
        return "Go ahead."

    def _i_go_back(self, it):
        if not self.other_tabs:
            raise Halt("No other bill is open.")
        tgt = it.get("target")
        if tgt:
            k = _key(tgt).replace("sale", "sale")
            hits = [b for b in self.other_tabs if _key(b.label()) == k or _key(b.tab) == k]
            if not hits:
                m = validate.match(tgt, [b.label() for b in self.other_tabs])
                hits = [b for b in self.other_tabs if b.label() == m.get("match")] or \
                    [b for b in self.other_tabs if b.label() in (m.get("options") or [])]
            if not hits:
                hits = [b for b in self.other_tabs if _key(tgt) and _key(tgt) in _key(b.label())]
            if not hits:
                raise Halt(f"No open bill for {_title(tgt)}.")
            if len(hits) > 1:
                raise Clarify("Which bill? " + " or ".join(b.label() for b in hits) + "?",
                              {"kind": "which_bill", "bills": hits})
            target = hits[0]
        else:
            target = self.other_tabs[-1]
        return self._switch_to(target)

    def _switch_to(self, target):
        self._set_state("INSPECTING_SCREEN")
        s = self._screen()
        self._check_clear(s)
        if not target.tab:
            raise Halt("I don't know that bill's tab. Switch in Vyapar.")
        cur = self.bill
        self._op("switch_tab", target.tab)
        if cur.customer:
            cur.tab = cur.customer
        cur.pending, self.pending = self.pending, None
        self.other_tabs = [b for b in self.other_tabs if b is not target] + [cur]
        self.bill = target
        self.pending, target.pending = target.pending, None
        target.paused = False
        s = self._screen()                           # verify: the tab must show exactly this bill
        if not s.get("sale_open") or self._screen_sig(s) != self._sig(target):
            self._dbg("SWITCH mismatch", self._screen_sig(s), self._sig(target))
            self._adopt(s)
            self.bill.tab = target.tab
            self.pending = None
            raise Halt(f"{self.bill.label()} looks different on screen. Check it.", "WAITING_FOR_HUMAN")
        self.watch["sale_open"] = True
        if self.pending:
            raise Clarify(f"{target.label()}. {self.pending['say']}", self.pending)
        if target.unresolved:
            x = target.unresolved[0]
            raise Clarify(f"{target.label()}. {_title(x.get('resolved') or x['name'])} isn't added yet. Add or skip?",
                          {"kind": "unresolved", "item": x})
        if target.status == "READY":
            return f"{target.label()}. Ready. Total {money(target.ready['total'])}."
        return f"{target.label()}."

    def _i_discard_previous(self, it):
        """'cancel this bill': the ACTIVE bill only, after a spoken confirmation naming it."""
        s = self._screen()
        self._check_clear(s)
        if not s.get("sale_open"):
            return "No bill is open."
        b = self.bill
        name = b.customer or s.get("customer") or b.tab or "this bill"
        raise Clarify(f"Cancel the {name} bill? Yes or no.",
                      {"kind": "confirm_discard", "customer": s.get("customer") or "", "total": s.get("total") or "0",
                       "back": self.pending, "label": name})

    def _discard_confirmed(self, p):
        s = self._screen()
        self._check_clear(s)
        if (s.get("customer") or "") != p["customer"] or _n(s.get("total") or 0) != _n(p["total"] or 0):
            raise Halt("The bill changed. Not cancelled.")
        self._set_state("EXECUTING")
        r = self.op.discard(p["customer"], s.get("total") or "0")
        self._dbg("DISCARD", r)
        if r.get("state") != "DISCARDED":
            raise Halt("Couldn't cancel. Check Vyapar.", "WAITING_FOR_HUMAN")
        self.bill = Bill()
        self.pending = None
        s = self._screen()
        if not s.get("sale_open"):
            self.watch["sale_open"] = False
            return "Bill cancelled."
        # several tabs: Vyapar activates another one - find which of our bills it is
        sig = self._screen_sig(s)
        hit = [b for b in self.other_tabs if self._sig(b) == sig]
        if len(hit) == 1:
            self.bill = hit[0]
            self.other_tabs.remove(hit[0])
            self.pending, self.bill.pending = self.bill.pending, None
        else:
            self._adopt(s)
        self.bill.status = "BUILDING" if self.bill.status == "EMPTY" and (self.bill.live() or self.bill.customer) else self.bill.status
        return f"Bill cancelled. Now {self.bill.label()}."

    def _i_cancel(self, it):
        if self.pending is not None:
            self.pending = None
            return "Okay."
        if self.bill.live() or self.bill.customer:
            return self._i_discard_previous(it)       # asks 'Cancel the X bill? Yes or no.'
        return "There's no bill to cancel."

    def _i_affirm(self, it):
        b = self.bill
        if b.status == "READY":
            return "The bill is ready. Check it in Vyapar and save it yourself."
        if b.live() or b.customer:
            return "Nothing to confirm. Say items complete when the bill is done."
        if b.status != "EMPTY":
            return "The bill is open. Say customer and the name."
        return NO_BILL

    def _i_yes(self, it):
        return self._i_finish(it) if self.bill.status == "BUILDING" else None

    def _i_no(self, it):
        return "Okay."

    def _i_answer(self, it):
        return self._i_unknown({"text": it["text"], "bare": it["text"]})

    def _i_unknown(self, it):
        bare = (it.get("bare") or "").strip()
        if bare and not self.bill.customer and len(bare.split()) <= 4:
            r = validate.match(bare, self.cat.parties)
            if r["status"] != "NOT_FOUND":
                return self._i_customer({"name": bare})
        b = self.bill
        if not (b.live() or b.customer or self.other_tabs) and b.status == "EMPTY":
            raise Halt("I didn't understand. " + NO_BILL)
        if not (b.live() or b.customer):
            raise Halt("I didn't understand. Say customer and the name, or help.")
        raise Halt(NOT_UNDERSTOOD)

    # ------------------------------------------------------------ speaking protocol V1: informational commands
    def _i_help(self, it):
        from .commands import HELP_SPOKEN
        self.out("help", None)
        return HELP_SPOKEN

    def _i_show_customers(self, it):
        names = list(self.cat.parties)
        self.out("list", {"title": "Customers", "names": names})
        if not names:
            return "There are no customers yet."
        head = ", ".join(_title(n) for n in names[:5])
        return f"{len(names)} customers: {head}" + (f", and {len(names) - 5} more on the screen." if len(names) > 5 else ".")

    def _i_show_items(self, it):
        names = list(self.cat.item_names)
        self.out("list", {"title": "Items", "names": names})
        if not names:
            return "There are no items yet."
        head = ", ".join(_title(n) for n in names[:5])
        return f"{len(names)} items: {head}" + (f", and {len(names) - 5} more on the screen." if len(names) > 5 else ".")

    def _i_review(self, it):
        b = self.bill
        live = b.live()
        if not (live or b.customer):
            return "No bill yet. " + NO_BILL
        who = _title(b.customer) if b.customer else "No customer yet"
        if not live:
            return f"{who}. No items yet."
        parts = [f"{r.qty} {_title(r.name)} at {money(r.rate)}" for r in live[:3]]
        more = f", and {len(live) - 3} more" if len(live) > 3 else ""
        total = self._screen().get("total")
        return f"{who}. {len(live)} item{'s' if len(live) != 1 else ''}: {'; '.join(parts)}{more}. Total {money(total)}."

    def _i_total(self, it):
        if not self.bill.live():
            return "No items yet."
        return f"Total {money(self._screen().get('total'))}."

    def _i_save_info(self, it):
        b = self.bill
        if b.status == "READY":
            return f"I never save bills. Total {money(b.ready['total'])}. Check it in Vyapar and press Save yourself."
        if b.live():
            return "I never save bills. Say items complete, check the bill, then press Save in Vyapar yourself."
        return "I never save bills. " + NO_BILL

    def _i_print_info(self, it):
        return "I can't print or share bills. Do that in Vyapar yourself."

    # ------------------------------------------------------------ speaking protocol V1: adding
    def _current_row(self):
        """The item the user is working on: the only row, or the row added/changed in this or the previous
        utterance. None = not clear (the caller asks which item)."""
        live = self.bill.live()
        if len(live) == 1:
            return live[0]
        r = self.bill.row(self.bill.last_row) if self.bill.last_row else None
        if r is not None and not r.removed and r.touched >= self.utt_no - 1 \
                and not any(x is not r and x.touched == r.touched for x in live):   # several rows said together
            return r
        return None

    def _i_add_ask(self, it):
        raise Clarify("Which item?", {"kind": "need_item"})

    def _i_add_more(self, it):
        live = self.bill.live()
        n = it["qty"]
        if not live:
            raise Halt("No items yet. Say: add 2 dhoti at 350.")
        if it.get("name"):
            names = [r.name for r in live]
            m = validate.match(it["name"], names)
            if m["status"] == "NOT_FOUND":
                pref = [p.lower() for p in config.load().get("ignore_name_prefixes", ["VT "])]
                strip = [re.sub("^(?:" + "|".join(map(re.escape, pref)) + ")", "", x, flags=re.I) for x in names] if pref else names
                m2 = validate.match(it["name"], strip)
                if m2.get("match"):
                    m = {"status": m2["status"], "match": next(x for x in names if x.lower().endswith(m2["match"].lower()))}
            hits = [r for r in live if r.name == m.get("match")] if m.get("match") else \
                [r for r in live if r.name in (m.get("options") or [])]
            if not hits:
                raise Halt(f"{_title(it['name'])} isn't on this bill. Say: add {n} {it['name']} at the rate.")
        else:
            cur = self._current_row()
            hits = [cur] if cur is not None else live
        if len(hits) > 1:
            raise Clarify("More of which item? " + self._which(hits)[len("Which one? "):],
                          {"kind": "row", "rows": [r.id for r in hits], "op": {"type": "ADD_MORE", "value": n}})
        return self._add_more_to(hits[0], n)

    def _add_more_to(self, row, n):
        new_q = _n(row.qty) + _n(n)
        self._apply_set(row, "qty", str(new_q))
        self.bill.last_row, self.bill.last_field = row.id, "qty"
        return f"{_title(row.name)} now {money(new_q)}."

    # ------------------------------------------------------------ party / item creation over the paused bill
    def _may_create_item(self, spoken, x):
        """Phase 2.5: an item may be OFFERED for creation only when a sale is active, the item was explicitly added
        (an add verb / a sale sentence / both quantity and rate) and its name contains no command or function word
        ('Build two.', 'Till Date Number', 'Please', a dictated password ... are never offered)."""
        words = set(re.findall(r"[a-z]+", (spoken or "").lower()))
        if not words or words & JUNK_NAME_WORDS:
            return False, "the name contains a command or function word"
        if not (self.bill.status != "EMPTY" or self.bill.customer or self.bill.live()
                or getattr(self, "_utt_sale_context", False)):
            return False, "no sale is active"
        if not (x and (x.get("explicit") or (x.get("qty") and x.get("rate")))):
            return False, "it was not said as an item to add"
        return True, ""

    @staticmethod
    def _junk_name(spoken) -> bool:
        words = set(re.findall(r"[a-z]+", (spoken or "").lower()))
        return not words or bool(words & JUNK_NAME_WORDS) or bool(re.search(r"\d", spoken or ""))

    def _start_create(self, p):
        what = p["what"]
        name = _title(p["spoken"])
        if what == "item":
            ok, why = self._may_create_item(p["spoken"], p.get("x"))
            if not ok:
                raise Halt(f"I won't create {name}: {why}. Nothing was added.")
        elif self._junk_name(p["spoken"]):
            raise Halt(f"I won't create a customer called {name}. Say: customer, then the name.")
        if what == "item":                                   # never create an item from a broken name
            from . import items as IT
            if IT.name_problem(p["spoken"]) or _unclear_item_name(p["spoken"]):
                say = "I didn't catch the item name, so I won't create it. Say the item again."
                raise Clarify(say, dict(p, say=say))
            if self.auto_create_items:
                return self._auto_create_item(p)             # same defaults + the same yes/no confirmation
        names = self.cat.parties if what == "customer" else self.cat.item_names
        if validate.match(name, names)["status"] in ("EXACT", "NORMALIZED"):
            raise Clarify(f"{name} already exists. Use it?", dict(p, options=[validate.match(name, names)["match"]],
                                                                  similar=True, say=f"{name} already exists. Use it?"))
        from . import master_session as ms
        if what == "customer":
            flow = ms.PartyFlow(self.cat, name)
            c = {"kind": "create", "what": "customer", "flow": flow, "stage": "collect", "back": p, "name": name}
            raise Clarify("GSTIN, or no GST?", c)
        x = p["x"]
        flow = ms.ItemFlow(self.cat, name, defaults=self.item_defaults)
        tax = (x.get("tax") or self.default_tax)
        flow.spec["tax"] = "None" if tax == "NONE" else tax
        flow.spec["price_includes_tax"] = False
        c = {"kind": "create", "what": "item", "flow": flow, "stage": "collect", "back": p, "name": name}
        if x.get("rate"):
            flow.spec["price"] = float(x["rate"])
            return self._prepare_master(c)
        raise Clarify("Selling price?", dict(c, need="price"))

    def _auto_create_item(self, p):
        """A dictated item that is not in the item master: create it through Vyapar's Add Item form with the
        defaults (IGST 5%, Pieces, HSN 5407, the dictated name, selling price = the dictated rate), then use it.
        Called inside the item loop, so the remaining items of the same sentence continue afterwards."""
        from . import items as IT
        from . import master_session as ms
        name = _title(p["spoken"])
        x = p["x"]
        bad = IT.name_problem(p["spoken"]) or IT.number_problem(x.get("qty"), "quantity") or \
            IT.number_problem(x.get("rate"), "rate")
        if bad or _unclear_item_name(p["spoken"]):       # never create an item from a broken name / number
            say = f"I didn't catch the item name. Say it again."
            raise Clarify(say, dict(p, kind="entity", options=[], found=False, say=say))
        d = self.item_defaults
        flow = ms.ItemFlow(self.cat, name, defaults=d)
        flow.spec.update(name=name, unit=d.get("unit", "PIECES (Pcs)"), hsn=d.get("hsn", "5407"),
                         tax=d.get("tax", "IGST@5%"), price_includes_tax=False)
        c = {"kind": "create", "what": "item", "flow": flow, "stage": "collect", "back": p, "name": name, "auto": True}
        if not x.get("rate"):
            say = f"{name} is a new item. What is the rate per piece?"
            raise Clarify(say, dict(c, need="price", say=say))
        flow.spec["price"] = float(x["rate"])
        raise Clarify(self._confirm_new_item_say(flow.spec), dict(c, stage="confirm_auto",
                                                                  say=self._confirm_new_item_say(flow.spec)))

    @staticmethod
    def _confirm_new_item_say(sp):
        return (f"{sp['name']} is not in Vyapar. Create it as a new item: rate {money(sp['price'])}, "
                f"{sp['tax'].replace('@', ' ')}, Pieces, HSN {sp.get('hsn') or 'none'}? Yes or no.")

    def _prepare_master(self, c):
        flow = c["flow"]
        kind = "party" if c["what"] == "customer" else "item"
        spec = flow.engine_spec()
        row = None
        self._ensure_form()
        if kind == "item":
            after = max([r.vrow for r in self.bill.rows if r.vrow is not None] or [-1])
            row = self._op("free_row", after)
        self._set_state("EXECUTING")
        t = time.perf_counter()
        res = self.op.master_prepare(kind, spec, row)
        self.timing.setdefault("ops", []).append(["master_prepare", round((time.perf_counter() - t) * 1000), 0])
        self._dbg("MASTER prepare", kind, spec, "->", res.get("state"), res.get("error") or res.get("preview"))
        if res.get("state") != "READY_FOR_APPROVAL":
            self._master_discard_quiet()
            self._restore_customer()
            self.pending = c["back"]
            raise Halt("Couldn't fill the form. Check Vyapar.", "WAITING_FOR_HUMAN")
        c.update(stage="preview", res=res, spec=spec, row=row)
        pv = res.get("preview") or {}
        if c.get("auto"):
            bad = []
            if (pv.get("name") or "").strip().lower() != spec["name"].strip().lower():
                bad.append(f"name {pv.get('name')!r}")
            if (pv.get("hsn") or "") != (spec.get("hsn") or ""):
                bad.append(f"HSN {pv.get('hsn')!r}")
            if pv.get("tax") != spec["tax"]:
                bad.append(f"tax {pv.get('tax')!r}")
            if UNITS_SHORT(spec["unit"]).lower() not in str(pv.get("unit") or "").lower():
                bad.append(f"unit {pv.get('unit')!r}")
            if bad:                                  # the form does not show exactly the defaults: never save it
                self._dbg("AUTO-CREATE form mismatch", bad)
                self._master_discard_quiet()
                self._restore_customer()
                self.pending = c["back"]
                raise Halt(f"Couldn't create {spec['name']}: the form showed {', '.join(bad)}. Check Vyapar.",
                           "WAITING_FOR_HUMAN")
        # Phase 2.5: speech PREPARED the form; only the manual APPROVE click in the command window saves it
        if kind == "party":
            g = pv.get("gstin") or spec.get("gstin")
            summary = f"New party {pv.get('name') or spec['name']}, " + (f"GSTIN {g}" if g else "no GST") + "."
        else:
            summary = (f"New item {pv.get('name') or spec['name']}: {money(spec['price'])}, "
                       f"{spec['tax'].replace('GST@', 'GST ')}, HSN {spec.get('hsn') or 'none'}, {UNITS_SHORT(spec['unit'])}.")
        from . import integrity as IG
        binding = {"operation": "CREATE_" + ("CUSTOMER" if kind == "party" else "ITEM") + "_IN_SALE", "kind": kind,
                   "spec": spec, "preview": res.get("preview_fp"), "company": IG.company_identity(
                       self.cfg.get("company_file"))["id"], "op_id": IG.new_op_id()}
        c["binding"] = binding
        c["request"] = self.approver.request(binding, summary)
        say = f"{summary} Check the form in Vyapar, then click APPROVE in the command window, or say cancel."
        raise Clarify(say, dict(c, stage="manual", say=say))

    def _master_discard_quiet(self):
        try:
            r = self.op.master_discard()
            self._dbg("MASTER discard", r.get("state"), r.get("error"))
        except Exception as e:
            self._dbg("MASTER discard failed", e)

    def _restore_customer(self):
        """Opening Add Party from the bill's customer field empties it: put the bill's customer back."""
        if not self.bill.customer:
            return
        s = self._screen()
        if s.get("sale_open") and (s.get("customer") or "") != self.bill.customer:
            self._op("set_customer", self.bill.customer)

    def _commit_master(self, c, resume=True):
        kind = "party" if c["what"] == "customer" else "item"
        res = c["res"]
        if not c.get("_manual_ok"):              # defence in depth: never without a verified manual approval
            raise Halt("Not created: it needs the APPROVE click in the command window.")
        blocked = self.ops._write_blocker()                  # same write gates as every other persistent write
        if blocked:
            self._master_discard_quiet()
            self.pending = c["back"]
            raise Halt(blocked[1], "WAITING_FOR_HUMAN")
        if not self.ops.write_lock.acquire():
            self._master_discard_quiet()
            self.pending = c["back"]
            raise Halt("Another change is running. Nothing was saved.", "WAITING_FOR_HUMAN")
        from . import engine_bridge
        from . import integrity as IG
        op_id = (c.get("binding") or {}).get("op_id")
        why = None
        if not op_id or self.ops.journal.seen_op_id(op_id):
            why = "this approval's operation id was already used"
        elif (c.get("binding") or {}).get("company") != IG.company_identity(self.cfg.get("company_file"))["id"]:
            why = "the company or its firms changed since it was approved"
        if why:
            self.ops.write_lock.release()
            self._master_discard_quiet()
            self.pending = c["back"]
            self.ops.audit.record("operation", operation=(c.get("binding") or {}).get("operation"), result="REFUSED",
                                  execution="not_run", detail=why)
            raise Halt(f"Not created: {why}.", "WAITING_FOR_HUMAN")
        try:
            self.ops.journal.begin(op_id, c["binding"]["operation"], c["spec"], {"name": c["spec"]["name"]},
                                   c["binding"].get("preview"))
            path = engine_bridge.write_approval(kind, res.get("request_fp"), res.get("preview_fp"),
                                                f"manual APPROVE click in the command window (op {op_id})")
            self._set_state("EXECUTING")
            t = time.perf_counter()
            try:
                r = self.op.master_commit(path)
            except Exception as e:
                r = {"state": "FAILED", "error": {"code": getattr(e, "code", type(e).__name__), "detail": str(e)}}
            self.timing.setdefault("ops", []).append(["master_commit", round((time.perf_counter() - t) * 1000), 0])
            self._dbg("MASTER commit", kind, "->", r.get("state"), r.get("error") or r.get("proof") or "",
                      r.get("sale_after"))
            if r.get("state") != "CREATED":
                if self.ops._name_in_company(kind, c["spec"]["name"]):
                    self.ops.journal.end(op_id, "UNKNOWN_OUTCOME", "engine failed but the name is in the company file")
                    raise Halt("I can't confirm the save. Check Vyapar and reconcile it in the window.",
                               "WAITING_FOR_HUMAN")
                self.ops.journal.end(op_id, "FAILED", str(r.get("error")))
                self.pending = c["back"]
                raise Halt("Not created. Check Vyapar.", "WAITING_FOR_HUMAN")
            self.ops.journal.end(op_id, "SUCCEEDED", str(r.get("proof") or ""))
        finally:
            self.ops.write_lock.release()
        name = c["spec"]["name"]
        if self.reload_catalog:
            try:
                self.cat = self.reload_catalog()
                self.out("catalog", self.cat)
            except Exception as e:
                self._dbg("catalog reload failed", e)
        names = self.cat.parties if kind == "party" else self.cat.item_names
        if name not in names:                     # created and proven in the company file -> known now
            if kind == "party":
                self.cat.parties.append(name)
            else:
                self.cat.items.append({"name": name, "price": c["spec"]["price"], "tax_id": None})
        sp = c["spec"]
        if c.get("auto"):
            info = {"name": name, "tax": sp["tax"], "unit": sp["unit"], "hsn": sp.get("hsn"), "price": sp["price"]}
            tr = getattr(self, "trace", None)
            if tr is not None:
                tr.setdefault("created_items", []).append(info)
            self._dbg("AUTO-CREATED item", info)
            self._say(f"Created new item {name}: {sp['tax'].replace('@', ' ')}, {UNITS_SHORT(sp['unit'])}, "
                      f"HSN {sp.get('hsn') or 'none'}.")
        else:
            self._say("Created.")
        back = c["back"]
        if kind == "item":
            s = self._screen()                    # Vyapar may have put the new item into the row: clear it first
            row = c.get("row")
            line = next((x for x in s.get("rows", []) if x["row"] == row), None)
            if line and line.get("item"):
                self._op("clear_row", row, line["item"])
        r2 = back["apply"](name)
        if not resume:                            # inside the item loop: the loop continues with the next items
            return r2
        self._resume(back, r2)

    def _answer_create(self, c, nlu):
        d = decide(nlu["text"])
        tags, text = d["tags"], nlu["text"]
        typ = nlu["intents"][0]["type"] if nlu["intents"] else None
        flow = c["flow"]
        stop = re.match(r"^(?:cancel|stop|don'?t create|do not create|never ?mind|forget it|no,? don'?t)\b", text) \
            or (c["stage"] in ("preview", "manual") and typ in ("NO", "CANCEL"))
        if "CANCEL_BILL" in tags or stop:
            if c["stage"] in ("preview", "manual"):
                self.approver.cancel_all("cancelled")
                self._master_discard_quiet()
                self._restore_customer()
            back = c["back"]
            if "CANCEL_BILL" in tags:
                self.pending = back
                self._i_discard_previous({})          # asks for the confirmation naming the bill
            self.pending = back
            say = "Not created. " + self._short_q(back)
            self._set_state("CLARIFYING")
            self._say(say)
            return True
        if "WAIT" in tags:
            self.bill.paused = True
            self._set_state("WAITING_FOR_HUMAN")
            self._say("Okay. Waiting.")
            return True
        if c["stage"] == "confirm_auto":
            t = text.strip().lower()
            m = re.match(r"^(?:no,?\s+)?(?:call\s+it|name\s+it|the\s+name\s+is|name\s+is|spell(?:ed)?\s+(?:it\s+)?as)\s+"
                         r"(?P<n>.+?)[.!]?$", t)
            if m:                                            # 'call it silk shawl'
                from . import items as IT
                if IT.name_problem(m.group("n")) or _unclear_item_name(m.group("n")):
                    self._say("I didn't catch the name. " + c["say"])
                    return True
                c["flow"].spec["name"] = _title(m.group("n"))
                c["back"]["spoken"] = c["flow"].spec["name"]
                c["say"] = self._confirm_new_item_say(c["flow"].spec)
                self._say(c["say"])
                return True
            if R_CONFIRM_YES.match(t) or "APPROVE" in tags:
                for k in ("resume_items", "resume"):     # the rest of the sentence waited on this question
                    if c.get(k):
                        c["back"][k] = list(c["back"].get(k) or []) + [v for v in c[k] if v not in (c["back"].get(k) or [])]
                self.pending = None
                self._prepare_master(dict(c, inline=False))
                return True
            if R_CONFIRM_NO.match(t) or typ == "NO":
                back = c["back"]
                self.pending = back
                say = f"Not created. {_title(back['spoken'])}: choose another item, or skip."
                back["say"] = say
                self._set_state("CLARIFYING")
                self._say(say)
                return True
            if len(t.split()) <= 3:
                self._say("Yes or no?")
                return True
            return False                                       # a new command: the question stays open
        if c["stage"] == "manual":
            # Phase 2.5: no spoken word saves a record - only the APPROVE click in the command window. A spoken
            # CORRECTION ('HSN 6006', 'call it X') re-prepares the form; the old approval request becomes void.
            hint = "Saying it doesn't save it. Click APPROVE in the command window, or say cancel."
            if typ in ("YES", "AFFIRM") or "APPROVE" in tags:
                self._say(hint)
                return True
            before = dict(flow.spec)
            flow.notes = []
            m = re.match(r"^(?:no,?\s+)?(?:call\s+it|name\s+it|named|the\s+name\s+is|name\s+is|rename\s+(?:it\s+)?(?:to|as)?|"
                         r"spell(?:ed)?\s+(?:it\s+)?as)\s+(?P<n>.+?)[.!]?$", text)
            if m:
                flow.spec["name"] = _title(m.group("n"))
                c["back"]["spoken"] = flow.spec["name"]
            else:
                flow.absorb(text)
            if flow.spec != before and not flow.notes:
                self.approver.cancel_all("corrected before approval")
                self._master_discard_quiet()
                self._restore_customer()
                self.pending = None
                self._prepare_master(dict(c, stage="collect"))
                return True
            if typ in ("ANSWER",) or len(text.split()) <= 4:
                self._say(hint)
                return True
            return False                                       # a new command: the prepared form is discarded
        if c["stage"] == "preview":
            if "APPROVE" in tags:
                self.pending = None
                self._commit_master(c)
                return True
            before = dict(flow.spec)
            flow.notes = []
            m = re.match(r"^(?:no,?\s+)?(?:call\s+it|name\s+it|named|the\s+name\s+is|name\s+is|rename\s+(?:it\s+)?(?:to|as)?|"
                         r"spell(?:ed)?\s+(?:it\s+)?as)\s+(?P<n>.+?)[.!]?$", text)
            if m:                                   # a misheard new name is corrected BEFORE approval
                flow.spec["name"] = _title(m.group("n"))
                c["back"]["spoken"] = flow.spec["name"]
            else:
                flow.absorb(text)
            if flow.spec != before and not flow.notes:
                self._master_discard_quiet()
                self._restore_customer()
                self.pending = None
                self._prepare_master(dict(c, stage="collect"))
                return True
            self._say("Say approve, or cancel.")
            return True
        # collecting
        if c.get("need") == "price":
            # ONLY an answer-shaped reply ('450', 'rate 450', '450 rupees each'): a whole new sentence that happens
            # to contain a number is NOT a price (real log 2026-11-27: '50 sample pieces...' created 'Sam' at 50)
            m = re.fullmatch(r"\s*(?:(?:the\s+)?(?:rate|price|selling\s+price)\s+(?:is\s+)?)?(?:rs\s+)?(\d+(?:\.\d+)?)"
                             r"\s*(?:rupees|rs)?\s*(?:each|per\s+piece|a\s+piece|only)?[.!]?\s*", text.replace(",", ""))
            if not m:
                if len(text.split()) <= 3:
                    self._say(c.get("say") or "What is the rate per piece?")
                    return True
                return False                                   # a new command: the question stays open
            m = re.match(r"\d+(?:\.\d+)?", m.group(1))
            flow.spec["price"] = float(m.group())
            c["back"]["x"]["rate"] = c["back"]["x"].get("rate") or m.group()
            for k in ("resume_items", "resume"):      # the rest of the sentence waits on this question: keep it
                if c.get(k):
                    c["back"][k] = list(c["back"].get(k) or []) + [v for v in c[k] if v not in (c["back"].get(k) or [])]
            if c.get("auto"):                              # new item from dictation: confirm before creating
                say = self._confirm_new_item_say(flow.spec)
                self.pending = dict(c, need=None, stage="confirm_auto", say=say)
                self._set_state("CLARIFYING")
                self._say(say)
                return True
            self.pending = None
            self._prepare_master(dict(c, need=None, inline=False))
            return True
        if c["what"] == "customer":
            if re.search(r"\b(?:registered|has\s+gst|with\s+gst|gst\s+registered|regular|yes)\b", text) \
                    and not re.search(r"\bnot\s+registered|unregistered\b", text) and not re.search(r"\d", text) \
                    and not flow.pending_no_gst:
                self._say("Say the GSTIN.")
                return True
            r = flow.handle(text)
            if flow.stage == "CONFIRM_PREPARE":
                self.pending = None
                self._prepare_master(c)
                return True
            if flow.pending_no_gst:
                self._say("No GST? Yes or no.")
            elif any("GSTIN problem" in n for n in flow.notes):
                self._say("GSTIN not valid. Say it again.")
            else:
                self._dbg("PARTY FLOW", r)
                self._say("GSTIN, or no GST?")
            return True
        return False

    # ------------------------------------------------------------ answers to the open question
    def _short_q(self, p):
        if p.get("kind") == "entity" and not p.get("similar"):
            return "Create or choose?" if p["what"] == "customer" else "Create, choose or skip?"
        return p.get("say", "")

    def _answer(self, nlu) -> bool:
        p = self.pending
        ints = nlu["intents"]
        typ = ints[0]["type"] if ints else None
        text = nlu["text"]
        k = p["kind"]
        if R_RESUME.match(text) and k != "resume_interrupted":
            self.bill.paused = False
            self._set_state("CLARIFYING")
            self._say(self._short_q(p) if k == "entity" else p["say"])
            return True
        try:
            if k == "op":
                return self._answer_op(nlu)
            if k == "entity":
                return self._answer_entity(p, nlu)
            if k == "create":
                return self._answer_create(p, nlu)
            if k == "confirm_discard":
                # Only a standalone yes discards. A standalone no keeps the bill. A real command keeps the bill and
                # is carried out. Anything else (mixed or unclear, e.g. "ha ha, no wait", "yes, add one more towel")
                # is asked again once, then treated as no.
                t = text.strip().lower()
                if R_CONFIRM_YES.match(t):
                    self.pending = None
                    self._say(self._discard_confirmed(p))
                    return True
                if R_CONFIRM_NO.match(t) or typ in ("NO", "CANCEL"):
                    self.pending = p.get("back")
                    self._say("Okay. Kept." + (" " + self._short_q(self.pending) if self.pending else ""))
                    return True
                command = [i for i in ints if i["type"] not in ("YES", "NO", "ANSWER", "UNKNOWN", "CANCEL")]
                yesish = bool(re.match(r"^(?:yes|yeah|yep|yup|haan|ha|sure|ok(?:ay)?|right|correct|confirm)\b", t))
                if command and not yesish:
                    self.pending = p.get("back")
                    self._say("Okay. Kept.")
                    return False                     # the command runs as a normal instruction
                if p.get("asked_again"):
                    self.pending = p.get("back")
                    self._say("Not cancelled. Kept." + (" " + self._short_q(self.pending) if self.pending else ""))
                    return True
                p["asked_again"] = True
                p["say"] = f"Cancel the {p.get('label') or 'this'} bill? Say just yes or no."
                self._set_state("CLARIFYING")
                self._say(p["say"])
                return True
            if k == "resume_interrupted":
                it = self.interrupted
                self.interrupted = None
                if typ == "YES" or re.match(r"^(?:continue|go on|go ahead|resume)\b", text):
                    self.pending = None
                    s = self._screen()
                    if not it or self._screen_sig(s) != it["sig"]:
                        raise Halt("The bill changed. Check it.")
                    self._run_intents(it["intents"])
                    return True
                if typ in ("NO", "CANCEL"):
                    self.pending = None
                    self._say("Okay.")
                    return True
                self.pending = None
                return False
            if typ in ("NO", "CANCEL") and k not in ("dup", "unresolved", "need", "firm"):
                self.pending = None
                self._say("Okay.")
                return True
            if k == "need" or k == "need_value":
                dd = decide(text)
                if k == "need" and ("SKIP" in dd["tags"] or typ in ("NO", "CANCEL")):
                    self.pending = None
                    x = p["item"]
                    self.bill.skipped.append(x)
                    self._say(f"Skipped {_title(x.get('resolved') or x['name'])}.")
                    self._resume(p, None)
                    return True
                if self._bill_level(p, dd):
                    return True
                t2 = text.replace(",", "")
                v = re.search(r"\d+(?:\.\d+)?", t2)
                if not v:
                    if typ == "ANSWER":
                        self._say(p["say"])
                        return True
                    return False
                if k == "need_value":
                    self.pending = None
                    row = self.bill.row(p["row"])
                    r = self._apply_set(row, p["field"], v.group())
                    self._resume(p, r)
                    return True
                dec = re.fullmatch(r"\s*(?:rs\.?\s*)?([1-9])\.([1-9]0)\s*(?:rupees|each|rs)?[.!]?\s*", getattr(self, "_raw", "").lower())
                if dec and p["field"] == "rate":
                    t2 = dec.group(1) + dec.group(2)      # Whisper '1.50' for 'one fifty' answered to 'rate?' = 150
                elif dec:
                    self._say(p["say"])                   # '3.50' as a quantity: 3.5 or 350? - ask again
                    return True
                got = _qty_rate_answer(t2, p["field"])
                if not got:                     # unclear numbers ('3 50'): ask the same question again, never guess
                    self._say(p["say"])
                    return True
                self.pending = None
                p["item"].update(got)
                r = self._add_resolved(p["item"])
                self._resume(p, r)
                return True
            if k == "need_item":
                if typ in ("NO", "CANCEL"):
                    self.pending = None
                    self._say("Okay.")
                    return True
                if typ == "ADD":
                    self.pending = None
                    r = self._i_add(ints[0])
                    self._resume(p, r)
                    return True
                if typ == "ANSWER" and not FILLER.fullmatch(text.strip(" .!?,")):
                    m = re.match(r"^(?:(an?|one|1)\s+)?(.+?)[.!]?$", text.strip())
                    self.pending = None
                    r = self._i_add({"items": [{"name": m.group(2), "qty": "1" if m.group(1) else None, "rate": None}]})
                    self._resume(p, r)
                    return True
                if typ == "ANSWER":
                    self._say("Which item? Say the item name.")
                    return True
                return False
            if k == "dup":
                dd = decide(text)
                x = p["item"]
                if "KEEP_BOTH" in dd["tags"] or typ == "YES" or re.search(r"\badd\b", text):
                    self.pending = None
                    x["dup_ok"] = True
                    r = self._add_resolved(x)
                    self._resume(p, r)
                    return True
                if "UPDATE" in dd["tags"]:
                    self.pending = None
                    row = self.bill.row(p["row"])
                    r = None
                    if _n(row.rate) != _n(x["rate"]):
                        r = self._apply_set(row, "rate", x["rate"])
                    if _n(row.qty) != _n(x["qty"]):
                        r = self._apply_set(row, "qty", x["qty"])
                    x["_done"] = True
                    self._resume(p, r or "Done.")
                    return True
                if typ in ("NO", "CANCEL") or "SKIP" in dd["tags"]:
                    self.pending = None
                    x["_done"] = True
                    self._say("Okay. Not added.")
                    self._resume(p, None)
                    return True
                if typ == "ANSWER":
                    self._say("Add again or update?")
                    return True
                return False
            if k == "unresolved":
                dd = decide(text)
                x = p["item"]
                if "SKIP" in dd["tags"] or typ in ("NO", "CANCEL") or "LATER" in dd["tags"] and False:
                    self.pending = None
                    self.bill.unresolved.remove(x)
                    self.bill.skipped.append(x)
                    self._say(f"Skipped {_title(x.get('resolved') or x['name'])}.")
                    return True
                if "ADD_NEW" in dd["tags"] or typ == "YES" or re.search(r"\badd\b", text):
                    self.pending = None
                    self._add_one(x)
                    self._say("Done.")
                    return True
                if self._bill_level(p, dd):
                    return True
                if typ == "ANSWER":
                    self._say("Add or skip?")
                    return True
                return False
            if k == "row":
                dd = decide(text)
                if "KEEP_BOTH" in dd["tags"]:
                    self.pending = None
                    self._say("Okay. Kept both.")
                    return True
                n = _ordinal(text)
                live = self.bill.live()
                row = None
                if n and 1 <= n <= len(live) and live[n - 1].id in p["rows"]:
                    row = live[n - 1]
                else:
                    cand = [self.bill.row(i) for i in p["rows"]]
                    m = validate.match(re.sub(r"^(?:the)\s+", "", text).strip(" ."), [c.name for c in cand])
                    hit = [c for c in cand if c.name == m.get("match")]
                    row = hit[0] if len(hit) == 1 else None
                if row is None:
                    if typ == "ANSWER":
                        self._say(p["say"])
                        return True
                    return False
                self.pending = None
                r = self._apply_after_row(p, row)
                self._resume(p, r)
                return True
            if k == "which_bill":
                m = validate.match(text, [b.label() for b in p["bills"]])
                n = _ordinal(text)
                hit = [b for b in p["bills"] if b.label() == m.get("match")] or \
                    ([p["bills"][n - 1]] if n and 1 <= n <= len(p["bills"]) else [])
                if len(hit) != 1:
                    if typ == "ANSWER":
                        self._say(p["say"])
                        return True
                    return False
                self.pending = None
                self._say(self._switch_to(hit[0]))
                return True
            if k == "firm":
                n = _ordinal(text)
                m = validate.match(text, p["options"])
                pick = p["options"][n - 1] if n and 1 <= n <= len(p["options"]) else m.get("match")
                if typ == "YES" and len(p["options"]) == 1:
                    pick = p["options"][0]
                if typ in ("NO", "CANCEL"):
                    self.pending = None
                    self._say("Okay.")
                    return True
                if not pick:
                    if typ == "ANSWER":
                        self._say("Which firm?")
                        return True
                    return False
                self.pending = None
                r = self._i_firm({"name": pick})
                self._resume(p, r or "Got it.")
                return True
            if k == "need_customer":
                if typ != "ANSWER":
                    return False
                self.pending = None
                r = self._i_customer({"name": text.strip(" .")})
                self._resume(p, r)
                return True
            if k == "repeat":
                return False
        except Clarify as c:
            self._ask(c)
            return True
        except Halt as h:
            self._set_state(h.state)
            self._say(h.say)
            return True
        return False

    def _bill_level(self, p, dd) -> bool:
        """Answers that act on the whole bill, valid under any question: cancel bill / next bill / wait."""
        tags = dd["tags"]
        if "CANCEL_BILL" in tags:
            self._i_discard_previous({})          # raises Clarify (confirmation); keeps p as 'back'
        if "SKIP_BILL" in tags:
            self.bill.paused = True
            self._next_sale_tab()                 # the open question moves with its bill
            self._say("Bill paused. Ready.")
            return True
        if "WAIT" in tags:
            self.bill.paused = True
            self._set_state("WAITING_FOR_HUMAN")
            self._say("Bill paused.")
            return True
        return False

    def _answer_entity(self, p, nlu) -> bool:
        """'X not found. Create or choose?' / 'Which one? ...' - understood in context."""
        text = nlu["text"]
        ints = nlu["intents"]
        typ = ints[0]["type"] if ints else None
        d = decide(text)
        tags = set(d["tags"])
        if "APPROVE" in tags:
            tags.discard("APPROVE")
            tags.add("ADD_NEW")
        what = p["what"]
        if self._bill_level(p, d):
            return True
        names = self.cat.parties if what == "customer" else self.cat.item_names
        opts = p.get("options") or []
        pick, alt = None, None
        if d["n"] and opts and 1 <= d["n"] <= len(opts):
            pick = opts[d["n"] - 1]
        cand = d["use"] if d["use"] and not d["n"] else None
        if cand is None and typ == "ANSWER" and not tags and not d["n"] and not FILLER.fullmatch(text.strip(" .!?,")) \
                and not re.fullmatch(r"(?:yes|yeah|yep|ok(?:ay)?|sure|right|correct|haan|ha)[.!]?", text):
            cand = text.strip(" .")
        if cand and not pick:
            cand = re.sub(r"\s+(?:customer|party|item|one)$", "", cand)
            m = validate.match(cand, opts) if opts else {"status": "NOT_FOUND"}
            if m["status"] in ("EXACT", "NORMALIZED"):
                pick = m["match"]
            else:
                alt = cand
        if typ == "YES" and len(opts) == 1 and not tags and not pick and not alt:
            pick = opts[0]
        acts = tags & {"ADD_NEW", "SKIP", "LATER", "ANOTHER"}
        if pick:
            acts.add("PICK")
        if alt:
            acts.add("NAME")
        self._dbg("DECIDE", sorted(acts), {"pick": pick, "name": alt, "n": d["n"]})
        if len(acts) > 1:
            self._say("Create or skip?" if what == "item" else "Create or choose?")
            return True
        if not acts:
            if typ == "YES" or typ in ("NO", "CANCEL"):
                self._say(self._short_q(p) if not p.get("similar") else "Which one?" if len(opts) > 1 else "Yes or no?")
                if typ in ("NO", "CANCEL") and p.get("similar") and len(opts) == 1:
                    # 'Did you mean X?' -> 'no': it is not X -> the not-found choices
                    p.update(similar=False, options=[], say=self._missing_say(what, p["spoken"], []))
                    self._say(self._short_q(p))
                return True
            if typ in COMMANDS or (typ and typ not in ("ANSWER", "UNKNOWN")):
                return False                      # a new command: the caller keeps the item as unresolved
            self._say(self._short_q(p))
            return True
        a = acts.pop()
        if a == "PICK":
            self.pending = None
            r = p["apply"](pick)
            self._resume(p, r)
            return True
        if a == "NAME":                           # 'use Kumar Sarees' / a spoken name: check it like a new name
            self.pending = None
            p2 = dict(p)
            try:
                r = self._pick(what, alt, names, p["apply"], p["label"], x=p.get("x"))
            except Clarify as c:
                for key in ("resume", "resume_items", "current"):
                    if p.get(key):
                        c.pending[key] = p[key]
                raise
            self._resume(p2, r)
            return True
        if a == "ADD_NEW":
            self.pending = None
            try:
                self._start_create(p)
            except Clarify as c:
                self._ask(c)
            return True
        if a in ("SKIP", "LATER"):
            self.pending = None
            if what == "customer":
                self._say("Okay. Customer later.")
                self._resume(p, None)
                return True
            x = p["x"]
            if a == "LATER":
                if x not in self.bill.unresolved:
                    self.bill.unresolved.append(x)
                self._say(f"Okay. {_title(x['name'])} later.")
            else:
                self.bill.skipped.append(x)
                self._say(f"Skipped {_title(x['name'])}.")
            self._resume(p, None)
            return True
        if a == "ANOTHER":
            p["similar"] = False
            p["options"] = []
            p["say"] = "Which one?" if what == "item" else "Which customer?"
            self._say(p["say"])
            return True
        return False

    def _apply_after_row(self, p, row):
        """The question was 'Which item?' for a pending SET/REMOVE (stored in p['op'])."""
        op = p.get("op") or {"type": "SET", "field": p.get("field"), "value": p.get("value")}
        if op["type"] == "REMOVE":
            return self._remove_row(row)
        if op["type"] == "ADD_MORE":
            return self._add_more_to(row, op["value"])
        if op.get("value") is None:
            say = "New rate?" if op.get("field") == "rate" else "New quantity?"
            raise Clarify(say, {"kind": "need_value", "row": row.id, "field": op.get("field") or "qty"})
        return self._apply_set(row, op.get("field") or "qty", op["value"])

    def _resume(self, p, r):
        """Continue exactly where the question interrupted: the rest of the items, then the rest of the utterance."""
        rest_items = [x for x in (p.get("resume_items") or []) if not x.get("_done")]
        if rest_items:
            try:
                r = self._i_add({"items": rest_items})
            except Clarify as c:
                c.pending["resume"] = list(c.pending.get("resume") or []) + list(p.get("resume") or [])
                raise
        rest = p.get("resume") or []
        if rest:
            self._run_intents(rest)
        elif r:
            self._say(r)


_NOT_A_NAME = {"again", "try", "please", "wait", "sorry", "um", "uh", "hmm", "okay", "ok", "yes", "no", "it", "that",
               "this", "thing", "something", "item", "items", "bill", "sale", "customer", "rate", "quantity", "price",
               "total", "cancel", "help", "more", "another", "same", "one", "the", "a", "an", "and", "of", "what",
               "repeat", "stop", "done", "next", "new"}


def _unclear_item_name(spoken: str) -> bool:
    """Too unclear to create an item from: ask to repeat instead ('try again', 'um', 'the thing', digits ...)."""
    s = re.sub(r"[^a-z0-9 ]", " ", (spoken or "").lower()).split()
    words = [w for w in s if w not in _NOT_A_NAME]
    if not words or len(" ".join(s)) < 3 or len(s) > 5:
        return True
    if any(w.isdigit() for w in s):
        return True
    return sum(len(w) for w in words) < 3


def _qty_rate_answer(text: str, asked: str) -> dict:
    """Answer to 'How many pieces?' / 'What is the rate per piece?'. A value named by its field ('rate 500',
    'quantity 2', '2 pieces', 'at 500', '500 each') goes to that field; an unnamed number goes to the field asked."""
    NUM_ = r"(\d+(?:\.\d+)?)"
    if asked == "rate" and re.fullmatch(r"\s*(?:rs\s+)?([1-9])(?:\s+|\.)([1-9]0)\s*(?:rupees|each|rs)?[.!]?\s*", text):
        text = re.sub(r"([1-9])(?:\s+|\.)([1-9]0)", r"\1\2", text)   # 'one fifty' / Whisper '1.50' answered to 'rate?' = 150
    if re.search(r"(?<![\d.])\d\s+[1-9]0(?![\d.])", text) and not re.search(r"\b(?:pieces?|pcs|nos)\b", text):
        return {}                                                 # '3 50': 3 at 50, or 350? - ask again
    if asked == "qty" and re.fullmatch(r"\s*[1-9]\.[1-9]0[.!]?\s*", text):
        return {}                                                 # Whisper '3.50' for 'three fifty' as a quantity: ask
    out, used = {}, []
    for rx, f in ((rf"\b(?:rate|price|at|rs|@)\s*(?:is|of|should be|=)?\s*{NUM_}|{NUM_}\s*(?:each|per piece|per pc|rupees each)\b", "rate"),
                  (rf"\b(?:quantity|qty)\s*(?:is|of|should be|=)?\s*{NUM_}|{NUM_}\s*(?:pieces?|pcs|nos|numbers)\b", "qty")):
        m = re.search(rx, text)
        if m:
            out[f] = next(g for g in m.groups() if g)
            used.append(m.span())
    if asked not in out:
        for m in re.finditer(NUM_, text):
            if not any(a <= m.start() < b for a, b in used):
                out[asked] = m.group(1)
                break
    return out


def _ordinal(text):
    t = text.lower().strip(" .!")
    m = re.search(r"\b(\d+)\b", t)
    if m and len(t.split()) <= 4:
        return int(m.group(1))
    for w, n in ORDW.items():
        if re.search(rf"\b{w}\b", t):
            return n
    return None
