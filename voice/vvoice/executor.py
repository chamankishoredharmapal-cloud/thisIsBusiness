"""The ONE execution path for business operations (Phase 1 2026-11-30; hardened Phase 2.5 2026-12-01).

    command dict -> operations.validate -> prepare (identify the bill / item / firm, read-only)
                 -> activation (gated operations stop here: NOT_ACTIVATED; gated mutations also need the
                    registered ISOLATED test company)
                 -> security from the REGISTRY (never from the command):
                      SAFE          reads: run at once
                      CONFIRM       spoken yes = PREPARE only (fill Vyapar's form, read it back), then the
                                    MANUAL APPROVE click in the command window commits
                      AUTH_CONFIRM  password typed by hand, then the MANUAL CONFIRM click (no spoken yes at all)
                 -> write gates: no unreconciled UNKNOWN_OUTCOME, journal and audit log intact (protected
                    anchors), emergency stop not active, the cross-process write lock, the approval's binding
                    re-checked (same company, record, values, firm), the op id never used before and no
                    earlier SUCCEEDED write of exactly the same change (duplicate payment / record)
                 -> journal EXECUTING -> handler (LiveBill / MasterRun via InputGate) -> verification read back
                 -> SUCCEEDED | FAILED | UNKNOWN_OUTCOME (never retried; blocks further writes until reconciled)
                 -> audit record for every sensitive attempt (never the password)

A handler can only be reached through _execute(), which demands a ticket issued by THIS executor for exactly this
command (fingerprint), at the registry's security level, with a valid single-use manual approval bound to exactly
this operation, unexpired and unused. A transcript, a typed sentence, an AI response or a forged command field
cannot produce a manual approval (manual_auth.py). A malformed or malicious command is INVALID_COMMAND.
"""
from __future__ import annotations

import datetime
import re
import time
import traceback
from dataclasses import dataclass, field

from . import operations as O
from . import queries as Q
from . import validate as V
from .agent_nlu import R_CONFIRM_NO, R_CONFIRM_YES

TICKET_SECONDS = 180
MAX_AUTH_TRIES = 3
AUDIT_INTEGRITY_OP = "?audit-integrity"
PAYMENT_OPS = ("RECORD_PAYMENT", "UPDATE_PAYMENT", "MARK_PAID", "MARK_PARTIAL", "MARK_UNPAID")
REPEAT_PAYMENT_SECONDS = 15 * 60
AUTH_SAY = {"TAMPERED": "The password file was changed or copied from elsewhere, so it is refused. See "
                        "SECURITY_POLICY.md.",
            "LEGACY": "The password file is in the old format. Run SetPassword.cmd once (it asks for the current "
                      "password) to protect it.",
            "NOT_CONFIGURED": "No password is set for this computer, so this can't be done. Run SetPassword.cmd first."}


@dataclass
class Result:
    status: str
    say: str
    operation: str | None = None
    command: dict | None = None
    security: str | None = None
    verification: str | None = None
    data: dict = field(default_factory=dict)
    needs_password: bool = False

    @property
    def waiting(self):
        return self.status in O.WAITING

    def event(self):
        return {"operation": self.operation, "command": self.command, "security": self.security,
                "status": self.status, "say": self.say, "verification": self.verification,
                "needs_password": self.needs_password, "target": self.data.get("target")}


class OpFail(Exception):
    def __init__(self, status, say, detail=""):
        super().__init__(f"{status}: {say}")
        self.status, self.say, self.detail = status, say, detail


@dataclass
class _Prep:
    target: dict = field(default_factory=dict)
    confirm_say: str = ""
    intro: str = ""
    expect: dict = field(default_factory=dict)


class _Ticket:
    __slots__ = ("op", "fp", "level", "confirmed", "authenticated", "approved", "issued", "used", "op_id", "binding")

    def __init__(self, op, fp, level, issued, op_id=None):
        self.op, self.fp, self.level, self.issued, self.op_id = op, fp, level, issued, op_id
        self.confirmed = self.authenticated = self.approved = self.used = False
        self.binding = None


def _estop_active() -> str | None:
    """The engine's emergency stop state, read without sending anything: STOP file or Scroll Lock ON."""
    try:
        import os
        from vyapar_operator import safety_guard as SG
        if os.path.exists(SG.STOP_FILE):
            return "STOP file present"
        if SG.uia.user32.GetKeyState(SG.VK_SCROLL) & 1:
            return "Scroll Lock is ON"
    except Exception:
        return None
    return None


def _ok_name(a, b):
    return V.key_norm(a or "") == V.key_norm(b or "")


class OpExecutor:
    def __init__(self, *, operator, get_catalog, reload_catalog=None, company_file=None, cfg=None, out=None,
                 authenticator=None, audit=None, approval_writer=None, today=None, clock=time.monotonic,
                 on_firm=None, approver=None, journal=None, write_lock=None, estop_active=None):
        from . import audit as A
        from . import auth as AU
        from . import integrity as IG
        from .manual_auth import ManualApprover
        self.approver = approver or ManualApprover()
        self.journal = journal or IG.Journal()
        self.write_lock = write_lock or IG.WriteLock()
        self.estop_active = estop_active or _estop_active
        self.halted: str | None = None          # emergency-stop latch: no write until a person resumes
        self.op = operator
        self.get_catalog = get_catalog
        self.reload_catalog = reload_catalog
        self.company_file = company_file
        self.cfg = cfg or {}
        self.out = out or (lambda kind, payload: None)
        self.auth = authenticator or AU.Authenticator()
        self.audit = audit or A.AuditLog()
        self.approval_writer = approval_writer
        self.today = today
        self.clock = clock
        self.on_firm = on_firm or (lambda firm: None)
        self.pending: dict | None = None
        self._issued: set = set()
        self.last_executed: dict | None = None      # the exact command a handler last ran (tests / trace)

    # ---------------------------------------------------------------- public API
    def start(self, cmd) -> Result:
        cmd = O.complete(cmd, self.cfg) if isinstance(cmd, dict) else cmd
        v = O.validate(cmd)
        op = v.op
        if self.pending and not (op is not None and op.kind == "read" and op.security == O.SAFE):
            if (op is not None and op.name == "CHANGE_FIRM"
                    and self.pending.get("stage") in ("AUTH_REQUIRED", "CONFIRMATION_REQUIRED", "APPROVAL_REQUIRED")):
                r = self._result("INVALID_COMMAND", "A firm change waits for no other operation. Finish or cancel "
                                                    "the pending operation first.", op, cmd)
                return self._finish(r, auth="not_reached", confirmation="not_reached", execution="not_run")
            self.abandon("replaced by a new command")       # a plain read may be asked while a question waits
        if not v.ok:
            ask = self._missing_question(op, v)
            if ask:
                self.pending = {"stage": "NEEDS_INPUT", "cmd": v.command, "op": op, "field": ask[0], "say": ask[1]}
                return self._result("NEEDS_INPUT", ask[1], op, v.command)
            r = self._result("INVALID_COMMAND", v.errors[0] if v.errors else "That command isn't valid.", op,
                             v.command or (cmd if isinstance(cmd, dict) else None))
            return self._finish(r, auth="not_reached", confirmation="not_reached", execution="not_run")
        cmd = v.command
        try:
            prep = self._prepare(op, cmd)
        except OpFail as e:
            return self._finish(self._result(e.status, e.say, op, cmd), execution="not_run", detail=e.detail)
        except Q.QueryError as e:
            st = {"NOT_FOUND": "NOT_FOUND", "AMBIGUOUS": "AMBIGUOUS"}.get(e.code, "EXECUTION_FAILED")
            return self._finish(self._result(st, e.say, op, cmd), execution="not_run", detail=e.detail)
        rep_say = self._repeat_payment(op, prep)
        if rep_say:
            r = self._result("DUPLICATE", rep_say, op, cmd, data={"target": prep.target})
            return self._finish(r, prep=prep, auth="not_reached", confirmation="not_reached", execution="not_run")
        avail, why = O.activation(op, self.cfg, self.op)
        if avail and op.kind in ("write", "destructive"):
            from . import integrity as IG
            prot = IG.protected_target(self.cfg, prep.target)
            if prot:
                r = self._result("NOT_ACTIVATED", f"Not allowed: {prot}.", op, cmd, data={"target": prep.target})
                return self._finish(r, prep=prep, auth="not_reached", confirmation="not_reached", execution="not_run",
                                    detail=prot)
        if not avail:
            lead = (prep.intro + " ") if prep.intro else ""
            say = f"{lead}{self._gate_say(op)}"
            r = self._result("NOT_ACTIVATED", say, op, cmd, data={"target": prep.target, "reason": why})
            return self._finish(r, prep=prep, auth="not_reached", confirmation="not_reached", execution="not_run",
                                detail=why)
        if op.security != O.SAFE:
            blocked = self._write_blocker()
            if blocked:
                r = self._result(blocked[0], blocked[1], op, cmd, data={"target": prep.target})
                return self._finish(r, prep=prep, auth="not_reached", confirmation="not_reached", execution="not_run")
        from . import integrity as IG
        t = _Ticket(op.name, O.fingerprint(cmd), op.security, self.clock(), IG.new_op_id())
        self._issued.add(t)
        if op.security == O.SAFE:
            return self._execute(cmd, prep, t)
        if op.security == O.AUTH_CONFIRM:
            if not self.auth.configured():
                self._issued.discard(t)
                st = getattr(self.auth, "state", lambda: "NOT_CONFIGURED")()
                r = self._result("AUTH_FAILED", AUTH_SAY.get(st, AUTH_SAY["NOT_CONFIGURED"]), op, cmd,
                                 data={"target": prep.target})
                return self._finish(r, prep=prep, auth=st.lower(), confirmation="not_reached", execution="not_run")
            if self.auth.locked():
                self._issued.discard(t)
                r = self._result("AUTH_FAILED", "Too many wrong passwords. Try again in a few minutes.", op, cmd,
                                 data={"target": prep.target})
                return self._finish(r, prep=prep, auth="locked", confirmation="not_reached", execution="not_run")
            say = f"{prep.intro} Password required: type it in the password box.".strip()
            self.pending = {"stage": "AUTH_REQUIRED", "cmd": cmd, "op": op, "prep": prep, "ticket": t, "tries": 0,
                            "say": say}
            return self._result("AUTH_REQUIRED", say, op, cmd, data={"target": prep.target}, needs_password=True)
        self.pending = {"stage": "CONFIRMATION_REQUIRED", "cmd": cmd, "op": op, "prep": prep, "ticket": t,
                        "say": prep.confirm_say}
        return self._result("CONFIRMATION_REQUIRED", prep.confirm_say, op, cmd, data={"target": prep.target})

    def answer(self, text: str, is_command: bool = False) -> Result | None:
        """A spoken/typed reply while an operation waits. None = not an answer (a new command): the caller runs it
        after abandon()."""
        p = self.pending
        if not p:
            return None
        t = (text or "").strip().lower().strip(" .!?")
        op, cmd = p["op"], p["cmd"]
        if re.fullmatch(r"(?:cancel|stop|no|nope|don'?t|do not|never ?mind|forget it|leave it)(?: it| that)?", t):
            self.pending = None
            self._discard_staged(p)
            self.approver.cancel_all("cancelled")
            r = self._result("CONFIRMATION_CANCELLED", self._cancel_say(op), op, cmd,
                             data={"target": (p.get("prep") or _Prep()).target})
            return self._finish(r, prep=p.get("prep"), auth=self._auth_state(p), confirmation="cancelled",
                                execution="not_run")
        if p["stage"] == "AUTH_REQUIRED":
            if is_command:
                return None
            return self._result("AUTH_REQUIRED", "Type the password in the password box. A spoken password is never "
                                "used.", op, cmd, data={"target": p["prep"].target}, needs_password=True)
        if p["stage"] == "APPROVAL_REQUIRED":
            if is_command:
                return None
            # Phase 2.5: speech never commits a persistent write - only the manual click in the window
            return self._result("APPROVAL_REQUIRED", "Saying yes doesn't save. Check the details, then click "
                                f"{self._button(op)} in the command window, or say cancel.", op, cmd,
                                data={"target": p["prep"].target})
        if p["stage"] == "CONFIRMATION_REQUIRED":
            if R_CONFIRM_YES.match(t):
                p["ticket"].confirmed = True              # spoken yes = PREPARE only (no persistent write)
                return self._to_approval(p)
            if R_CONFIRM_NO.match(t):
                self.pending = None
                r = self._result("CONFIRMATION_CANCELLED", self._cancel_say(op), op, cmd, data={"target": p["prep"].target})
                return self._finish(r, prep=p["prep"], auth=self._auth_state(p), confirmation="cancelled",
                                    execution="not_run")
            if is_command:
                return None
            if p.get("asked_again"):
                self.pending = None
                r = self._result("CONFIRMATION_CANCELLED", "No clear yes, so nothing was done.", op, cmd,
                                 data={"target": p["prep"].target})
                return self._finish(r, prep=p["prep"], auth=self._auth_state(p), confirmation="unclear -> cancelled",
                                    execution="not_run")
            p["asked_again"] = True
            return self._result("CONFIRMATION_REQUIRED", "Please say yes or no. " + p["say"], op, cmd,
                                data={"target": p["prep"].target})
        if p["stage"] == "NEEDS_INPUT" and p["field"] == "use":
            if R_CONFIRM_YES.match(t):
                self.pending = None
                return self.start(p["alt"])
            if is_command:
                return None
            if p.get("asked_again"):
                self.pending = None
                return self._result("CONFIRMATION_CANCELLED", "Okay. Say the name again.", op, cmd)
            p["asked_again"] = True
            return self._result("NEEDS_INPUT", p["say"], op, cmd)
        if p["stage"] == "NEEDS_INPUT":
            val = self._parse_field(p["field"], t)
            if val is None:
                if is_command:
                    return None
                return self._result("NEEDS_INPUT", p["say"], op, cmd)
            self.pending = None
            new = dict(cmd)
            new.update(val)
            return self.start(new)
        return None

    def password(self, pw: str) -> Result:
        """The password typed in the command window. Never logged, never stored, dropped when this returns."""
        p = self.pending
        if not p or p["stage"] != "AUTH_REQUIRED":
            return self._result("INVALID_COMMAND", "No password is being asked for right now.")
        op, cmd, prep = p["op"], p["cmd"], p["prep"]
        ok, code = self.auth.verify(pw)
        pw = None                                                    # noqa: F841  (drop the reference)
        p["tries"] += 1
        self.audit.record("auth_attempt", operation=op.name, target=prep.target, result="OK" if ok else code,
                          attempt=p["tries"])
        if ok:
            p["ticket"].authenticated = True
            p["auth"] = "ok"
            r = self._to_approval(p)                       # separate MANUAL confirmation (never a spoken yes)
            if r.status == "APPROVAL_REQUIRED":
                r.say = "Password accepted. " + r.say
            return r
        if code in ("LOCKED", "NOT_CONFIGURED", "TAMPERED", "LEGACY") or p["tries"] >= MAX_AUTH_TRIES:
            self.pending = None
            self.approver.cancel_all("authentication failed")
            say = "Too many wrong passwords. Nothing was done." if code == "LOCKED" or p["tries"] >= MAX_AUTH_TRIES \
                else AUTH_SAY.get(code, "No password is set.") + " Nothing was done."
            r = self._result("AUTH_FAILED", "Authentication failed. " + say, op, cmd, data={"target": prep.target})
            return self._finish(r, prep=prep, auth=f"failed:{code}", confirmation="not_reached", execution="not_run")
        left = MAX_AUTH_TRIES - p["tries"]
        return self._result("AUTH_REQUIRED", f"Authentication failed. {left} tr{'y' if left == 1 else 'ies'} left.",
                            op, cmd, data={"target": prep.target}, needs_password=True)

    def abandon(self, why="cancelled"):
        p = self.pending
        if not p:
            return
        self.pending = None
        self._discard_staged(p)
        self.approver.cancel_all(why)
        r = self._result("CONFIRMATION_CANCELLED", f"{p['op'].name} not done ({why}).", p["op"], p["cmd"],
                         data={"target": (p.get("prep") or _Prep()).target})
        self._finish(r, prep=p.get("prep"), auth=self._auth_state(p), confirmation=f"abandoned: {why}",
                     execution="not_run")

    def invalidate_all(self, why: str):
        """Emergency stop / state change: every pending authorization and issued ticket is void; writes latch off."""
        self.abandon(why)
        self._issued.clear()
        self.approver.cancel_all(why)
        if "emergency" in why.lower():
            self.halted = why
        self.audit.record("authorizations_invalidated", reason=why)

    def reconcile(self, op_id: str, note: str):
        """A person checked Vyapar and records what really happened. Only from the window's button (Tk thread).
        For an integrity problem (journal or audit log incomplete/changed) the person accepts the file as it is now;
        the accepted problem is recorded. Nothing does this automatically."""
        import threading
        from . import integrity as IG
        from . import protected_state as PS
        if threading.current_thread() is not self.approver._main:
            raise PermissionError("reconciling can only be done with the command window's button")
        if op_id == IG.INTEGRITY_OP:
            ok, why = self.journal.integrity()
            self.journal.adopt(note)
            self.audit.record("integrity_adopted", log="operation journal", problem=why or "none", note=note)
            return
        if op_id == AUDIT_INTEGRITY_OP:
            from . import audit as A
            ok, why = A.verify_chain(self.audit.path)
            PS.Anchor(self.audit.path, "audit log").adopt()
            self.audit.record("integrity_adopted", log="audit log", problem=why or "none", note=note)
            return
        self.journal.reconcile(op_id, note)
        self.audit.record("reconciled", op_id=op_id, note=note)

    def unresolved(self) -> list:
        """Everything that blocks persistent writes until a person acts: unknown outcomes, journal integrity and
        audit-log integrity (shown in the window with its reconcile button)."""
        from . import audit as A
        out = list(self.journal.unresolved())
        ok, why = A.verify_chain(self.audit.path)
        if not ok:
            out.append({"op_id": AUDIT_INTEGRITY_OP, "operation": "audit log integrity", "state": "UNKNOWN_OUTCOME",
                        "detail": why})
        return out

    def resume_after_stop(self):
        """Only the command window's RESUME button (a person) clears the emergency-stop latch."""
        self.halted = None
        self.audit.record("emergency_stop_cleared")

    # ---- manual approval (the window's APPROVE / CONFIRM click) --------------------------------------------
    def manual(self, token) -> Result:
        p = self.pending
        if not p or p["stage"] != "APPROVAL_REQUIRED":
            return self._result("INVALID_COMMAND", "Nothing is waiting for approval.")
        ok, why = self.approver.verify(token, p["binding"])
        op, cmd = p["op"], p["cmd"]
        if not ok:
            r = self._result("INVALID_COMMAND", f"Not done: {why}.", op, cmd, data={"target": p["prep"].target})
            return self._finish(r, prep=p["prep"], auth=self._auth_state(p), confirmation=f"manual refused: {why}",
                                execution="not_run")
        self.pending = None
        p["ticket"].approved = True
        return self._execute(cmd, p["prep"], p["ticket"], auth=self._auth_state(p), staged=p.get("staged"))

    def _to_approval(self, p) -> Result:
        """Prepare (no persistent write), then ask for the manual click. CREATE_*: Vyapar's form is filled and read
        back first, so the person approves exactly what will be saved."""
        op, cmd, prep, t = p["op"], p["cmd"], p["prep"], p["ticket"]
        staged = None
        if op.name in ("CREATE_ITEM", "CREATE_CUSTOMER"):
            try:
                staged = self._stage_master(op, cmd)
            except OpFail as e:
                self.pending = None
                r = self._result(e.status, e.say, op, cmd, data={"target": prep.target})
                return self._finish(r, prep=prep, auth=self._auth_state(p), confirmation="confirmed (prepare)",
                                    execution="not_run", detail=e.detail)
        t.binding = self._binding(op, cmd, prep, t, staged)
        summary = self._approval_summary(op, cmd, prep, staged)
        req = self.approver.request(t.binding, summary)
        say = f"{summary} Click {self._button(op)} in the command window to {'save' if staged else 'do'} it, or say cancel."
        self.pending = dict(p, stage="APPROVAL_REQUIRED", binding=t.binding, staged=staged, request=req, say=say)
        return self._result("APPROVAL_REQUIRED", say, op, cmd, data={"target": prep.target, "request": req})

    def _binding(self, op, cmd, prep, t, staged) -> dict:
        from . import integrity as IG
        return {"op_id": t.op_id, "operation": op.name, "command": cmd, "target": O.fingerprint(prep.target or {}),
                "company": IG.company_identity(self.company_file)["id"],
                "preview": (staged or {}).get("preview_fp")}

    @staticmethod
    def _button(op):
        return "CONFIRM" if op.security == O.AUTH_CONFIRM else "APPROVE"

    @staticmethod
    def _approval_summary(op, cmd, prep, staged):
        if staged:
            pv = staged.get("preview") or {}
            if op.name == "CREATE_ITEM":
                return (f"Vyapar's Add Item form shows: {pv.get('name')}, price {pv.get('price')} "
                        f"({pv.get('price_tax_mode') or '-'}), {pv.get('tax')}, HSN {pv.get('hsn') or 'none'}, unit "
                        f"{pv.get('unit')}.")
            return (f"Vyapar's Add Party form shows: {pv.get('name')}, GSTIN {pv.get('gstin') or 'none'}, phone "
                    f"{pv.get('phone') or 'none'}, {pv.get('gst_type') or ''}"
                    + (f", address {pv.get('address')}" if pv.get("address") else "") + ".")
        return prep.confirm_say.replace(" Yes or no?", "").replace(" Yes or no.", "")

    def _discard_staged(self, p):
        if p and p.get("staged"):
            try:
                self.op.master_discard()
            except Exception as e:
                self.out("debug", f"discard of the prepared form failed: {e}")
            p["staged"] = None

    def _write_blocker(self):
        if self.halted:
            return "BLOCKED", f"Stopped by the emergency stop ({self.halted}). Click RESUME in the window first."
        e = self.estop_active()
        if e:
            return "BLOCKED", f"The emergency stop is on ({e}). Nothing will be changed."
        wrong = self._wrong_company()
        if wrong:
            return "BLOCKED", wrong
        try:
            un = self.unresolved()
        except Exception as e:                     # integrity state can't be established: fail closed
            return "BLOCKED", f"The integrity records can't be read ({type(e).__name__}). Nothing will be changed."
        if un:
            u = un[0]
            if str(u.get("op_id", "")).startswith("?"):
                return "BLOCKED", (f"The {u.get('operation')} check failed: {u.get('detail')}. Nothing will be "
                                   f"changed until a person checks Vyapar and accepts it in the window.")
            return "BLOCKED", (f"An earlier {u.get('operation') or 'operation'} ({u['op_id']}) has an UNKNOWN result. "
                               f"Check Vyapar and reconcile it in the window before any other change.")
        return None

    def _wrong_company(self) -> str | None:
        """Vyapar itself says which company is open (currentDB.txt). A write or firm change approved for the configured
        company must never reach another one."""
        if not self.company_file:
            return None
        import os
        from . import integrity as IG
        try:
            run = IG.running_company(self.cfg.get("_vyapar_dir"))
        except Exception:
            return "Vyapar's open company can't be read. Nothing will be changed."
        if run and os.path.normcase(os.path.abspath(run)) != os.path.normcase(os.path.abspath(self.company_file)):
            return "Vyapar has a different company open than the configured one. Nothing will be changed."
        return None

    def clarified(self, operation: str, say: str, reason: str) -> Result:
        """The NLU refused to build a command (hedged bill number, missing amount ...). Audited when sensitive."""
        op = O.lookup(operation)
        r = self._result("AMBIGUOUS", say, op, None, data={"reason": reason})
        if op is not None and op.activation != "flow" and op.audited:
            self._finish(r, auth="not_reached", confirmation="not_reached", execution="not_run", detail=reason)
        return r

    def waiting_for_password(self) -> bool:
        return bool(self.pending and self.pending["stage"] == "AUTH_REQUIRED")

    # ---------------------------------------------------------------- the only way to a handler
    def _execute(self, cmd, prep, ticket, auth="not_required", staged=None) -> Result:
        v = O.validate(cmd)
        op = v.op
        refuse = None
        if not v.ok:
            refuse = "command no longer valid"
        elif ticket not in self._issued:
            refuse = "ticket not issued by this executor"
        elif ticket.used:
            refuse = "ticket already used"
        elif ticket.op != op.name or ticket.fp != O.fingerprint(v.command):
            refuse = "ticket is for a different command"
        elif ticket.level != op.security:
            refuse = "security level mismatch"
        elif op.security == O.CONFIRM and not ticket.confirmed:
            refuse = "not confirmed"
        elif op.security == O.AUTH_CONFIRM and not ticket.authenticated:
            refuse = "not authenticated"
        elif op.security in (O.CONFIRM, O.AUTH_CONFIRM) and not ticket.approved:
            refuse = "no manual approval in the command window"
        elif self.clock() - ticket.issued > TICKET_SECONDS:
            refuse = "confirmation expired"
        if refuse:
            self._issued.discard(ticket)
            self._discard_staged({"staged": staged})
            r = self._result("INVALID_COMMAND" if refuse != "confirmation expired" else "CONFIRMATION_CANCELLED",
                             "That was not done: " + refuse + ".", op, cmd)
            return self._finish(r, prep=prep, auth=auth, confirmation="refused", execution=f"refused: {refuse}")
        ticket.used = True
        self._issued.discard(ticket)
        conf = "manual approval" if ticket.approved else ("confirmed" if ticket.confirmed else "not_required")
        avail, why = O.activation(op, self.cfg, self.op)
        if not avail:
            self._discard_staged({"staged": staged})
            r = self._result("NOT_ACTIVATED", self._gate_say(op), op, cmd)
            return self._finish(r, prep=prep, auth=auth, confirmation=conf, execution="not_run", detail=why)
        if op.security == O.SAFE:
            return self._run_handler(op, cmd, prep, auth, conf, staged)
        # ---------------- persistent write: every gate again, right before the engine is touched
        blocked = self._write_blocker()
        if blocked:
            self._discard_staged({"staged": staged})
            r = self._result(blocked[0], blocked[1], op, cmd, data={"target": prep.target})
            return self._finish(r, prep=prep, auth=auth, confirmation=conf, execution="not_run")
        from . import integrity as IG
        changed = self._binding_changed(op, cmd, prep, ticket) or (
            IG.protected_target(self.cfg, prep.target) if op.kind in ("write", "destructive") else None)
        if changed:
            self._discard_staged({"staged": staged})
            r = self._result("CONFIRMATION_CANCELLED", f"Not done: {changed} since it was approved. Ask again.", op, cmd,
                             data={"target": prep.target})
            return self._finish(r, prep=prep, auth=auth, confirmation=conf, execution="not_run", detail=changed)
        if not self.write_lock.acquire():
            self._discard_staged({"staged": staged})
            r = self._result("BUSY", "Another change is running. Nothing was done.", op, cmd)
            return self._finish(r, prep=prep, auth=auth, confirmation=conf, execution="not_run")
        try:
            fp = O.fingerprint([cmd, prep.target])
            dup = None
            if self.journal.seen_op_id(ticket.op_id):
                dup = "this operation id was already executed (replay)"
            elif op.name not in ("CREATE_ITEM", "CREATE_CUSTOMER") and self.journal.succeeded_with(fp):
                dup = "exactly this change was already made"
            elif self._repeat_payment(op, prep):
                dup = "the same payment on this bill was just recorded"
            if dup:
                self._discard_staged({"staged": staged})
                r = self._result("DUPLICATE", f"Not done: {dup}. Nothing was changed.", op, cmd,
                                 data={"target": prep.target})
                return self._finish(r, prep=prep, auth=auth, confirmation=conf, execution="not_run", detail=dup)
            self.journal.begin(ticket.op_id, op.name, cmd, prep.target, fp)
            r = self._run_handler(op, cmd, prep, auth, conf, staged, op_id=ticket.op_id)
            end = {"SUCCESS": "SUCCEEDED", "UNKNOWN_OUTCOME": "UNKNOWN_OUTCOME"}.get(r.status, "FAILED")
            if r.status == "VERIFICATION_FAILED":
                end = "UNKNOWN_OUTCOME"          # the engine acted but Vyapar does not show the result: never assume
                r.status = "UNKNOWN_OUTCOME"
                r.say = ("I can't confirm what Vyapar did. Check it in Vyapar, then reconcile it in the window. "
                         "No other change is allowed until then.")
            self.journal.end(ticket.op_id, end, r.verification or r.say)
            return r
        finally:
            self.write_lock.release()

    def _binding_changed(self, op, cmd, prep, ticket) -> str | None:
        """Authorization is bound to the company, the record and its money values: re-read them now."""
        from . import integrity as IG
        b = ticket.binding or {}
        if b.get("company") != IG.company_identity(self.company_file)["id"]:
            return "the company or its firms changed"
        if op.name in ("CREATE_ITEM", "CREATE_CUSTOMER"):
            return None                          # MasterRun.commit re-reads the form against the approved preview
        try:
            now = self._prepare(op, cmd)
        except (OpFail, Q.QueryError) as e:
            return f"the record changed and can no longer be used ({getattr(e, 'say', e)})"
        if O.fingerprint(now.target or {}) != b.get("target"):
            return "the bill (firm, customer or amounts) changed"
        return None

    def _run_handler(self, op, cmd, prep, auth, conf, staged, op_id=None) -> Result:
        self.out("op_state", {"operation": op.name, "status": "EXECUTING"})
        try:
            self.last_executed = dict(cmd)
            fn = getattr(self, "_run_" + op.name.lower())
            say, verified, verification, data = fn(cmd, prep, staged) if staged is not None else fn(cmd, prep)
        except OpFail as e:
            r = self._result(e.status, e.say, op, cmd, data={"target": prep.target})
            return self._finish(r, prep=prep, auth=auth, confirmation=conf, execution=f"failed: {e.status}",
                                detail=e.detail)
        except Q.QueryError as e:
            st = {"NOT_FOUND": "NOT_FOUND", "AMBIGUOUS": "AMBIGUOUS"}.get(e.code, "EXECUTION_FAILED")
            alt = self._did_you_mean(op, cmd, e)
            if alt is not None:          # a READ with one similar name: 'Did you mean X? Yes or no.' (never applied unasked)
                say = e.say.rstrip() + " Yes or no."
                self.pending = {"stage": "NEEDS_INPUT", "cmd": cmd, "op": op, "field": "use", "alt": alt, "say": say}
                return self._result("NEEDS_INPUT", say, op, cmd)
            r = self._result(st, e.say, op, cmd, data={"target": prep.target})
            return self._finish(r, prep=prep, auth=auth, confirmation=conf, execution=f"failed: {e.code}",
                                detail=e.detail)
        except Exception as e:                       # AutomationStop or anything unexpected: never claim success
            code = getattr(e, "code", type(e).__name__)
            self.out("debug", f"OP {op.name} failed: {code}: {e} {traceback.format_exc()[-800:]}")
            if code == "EMERGENCY_STOP":
                self.invalidate_all(f"emergency stop during {op.name}")
            if op.kind != "read":                    # a write that stopped half-way may or may not have happened
                r = self._result("UNKNOWN_OUTCOME", "Vyapar stopped in the middle of the change. I can't tell what "
                                 "was saved. Check Vyapar, then reconcile it in the window.", op, cmd,
                                 data={"target": prep.target})
                return self._finish(r, prep=prep, auth=auth, confirmation=conf, execution=f"interrupted: {code}",
                                    detail=str(getattr(e, "detail", e))[:300])
            r = self._result("EXECUTION_FAILED", "Vyapar did not confirm the requested change. Check Vyapar.", op, cmd,
                             data={"target": prep.target})
            return self._finish(r, prep=prep, auth=auth, confirmation=conf, execution=f"failed: {code}",
                                detail=str(getattr(e, "detail", e))[:300])
        data = dict(data or {}, target=prep.target)
        st = "SUCCESS" if verified else "VERIFICATION_FAILED"
        if not verified:
            say = "Vyapar did not confirm the requested change. " + (verification or "")
        r = self._result(st, say, op, cmd, verification=verification, data=data)
        return self._finish(r, prep=prep, auth=auth, confirmation=conf,
                            execution="read" if op.kind == "read" else "executed", verification=verification)

    # ---------------------------------------------------------------- helpers
    def _result(self, status, say, op=None, cmd=None, verification=None, data=None, needs_password=False):
        return Result(status, say, op.name if op else None, cmd, op.security if op else None, verification,
                      data or {}, needs_password)

    def _finish(self, r: Result, prep=None, auth="not_required", confirmation="not_required", execution="not_run",
                verification=None, detail=""):
        op = O.REGISTRY.get(r.operation or "")
        if op is not None and op.audited:
            self.audit.record("operation", operation=op.name, security=op.security, command=r.command,
                              target=(prep.target if prep else r.data.get("target")), auth=auth,
                              confirmation=confirmation, execution=execution,
                              verification=verification or r.verification, result=r.status, message=r.say,
                              detail=detail[:300] if detail else None)
        return r

    @staticmethod
    def _auth_state(p):
        if p["op"].security != O.AUTH_CONFIRM:
            return "not_required"
        return p.get("auth") or "required: not given"

    @staticmethod
    def _cancel_say(op):
        return {"DELETE_BILL": "Deletion was cancelled.", "CREATE_ITEM": "Not created.",
                "CREATE_CUSTOMER": "Not created."}.get(op.name, "Cancelled. Nothing was changed.")

    @staticmethod
    def _gate_say(op):
        if op.name == "MARK_UNPAID":
            return ("Making a bill unpaid by voice is not supported: it would need a payment reversal in Vyapar, which "
                    "is not verified. Do it in Vyapar yourself.")
        what = {"CHANGE_FIRM": "Changing the firm by voice", "OPEN_BILL": "Opening a saved bill in Vyapar by voice",
                "DELETE_BILL": "Deleting bills by voice", "CANCEL_INVOICE": "Cancelling bills by voice",
                "PAYMENT_HISTORY": "Listing individual payments"}.get(op.name, "Recording payments by voice")
        alt = {"OPEN_BILL": " Say 'show bill' and the number to hear it.",
               "PAYMENT_HISTORY": " Ask 'how much is paid on bill' and the number for the total."}.get(
            op.name, " Do it in Vyapar yourself.")
        return f"{what} isn't switched on yet.{alt}"

    @staticmethod
    def _did_you_mean(op, cmd, e):
        """Only for SAFE reads, only one suggestion, only when the spoken value is a field of this command."""
        if op is None or op.kind != "read" or op.security != O.SAFE or e.code != "AMBIGUOUS" or len(e.options) != 1 \
                or not e.spoken:
            return None
        for k, v in cmd.items():
            if k != "operation" and isinstance(v, str) and v.strip().lower() == e.spoken.strip().lower():
                alt = dict(cmd)
                alt[k] = e.options[0]
                return alt
        return None

    def _missing_question(self, op, v):
        if op is None:
            return None
        if op.name == "CREATE_ITEM" and v.missing == ["price"] and len(v.errors) == 1:
            return "price", f"What is the selling price of {v.command.get('name')}?"
        if op.name == "CREATE_CUSTOMER" and v.missing == ["gst"] and len(v.errors) == 1:
            return "gst", f"{v.command.get('name')}: say the GSTIN, or no GST."
        if op.name in PAYMENT_OPS and v.missing == ["payment_type"] and len(v.errors) == 1:
            return "payment_type", "How was it paid? Say cash. (Other payment types are not supported by voice yet.)"
        return None

    @staticmethod
    def _parse_field(fld, t):
        if fld == "price":
            m = re.fullmatch(r"(?:(?:the\s+)?(?:selling\s+)?(?:rate|price)\s+(?:is\s+)?)?(?:rs\s+|at\s+)?(\d+(?:\.\d+)?)"
                             r"\s*(?:rupees|rs)?\s*(?:each|per\s+piece|only)?", t.replace(",", ""))
            if m:
                f = float(m.group(1))
                return {"price": int(f) if f == int(f) else round(f, 2)} if f > 0 else None
            return None
        if fld == "payment_type":
            if re.fullmatch(r"(?:it\s+was\s+|paid\s+)?(?:in\s+|by\s+|with\s+)?cash(?:\s+payment)?", t):
                return {"payment_type": "Cash"}
            m = re.fullmatch(r"(?:it\s+was\s+|paid\s+)?(?:in\s+|by\s+|with\s+|via\s+|through\s+)?"
                             r"(upi|gpay|google pay|phonepe|paytm|bank(?: transfer)?|cheque|check|card|neft|rtgs|imps|online)",
                             t)
            return {"payment_type": m.group(1).title()} if m else None
        if fld == "gst":
            if re.fullmatch(r"(?:no|without)\s+gst(?:in| number)?|not\s+registered|unregistered|no", t):
                return {"no_gst": True}
            from . import gstin as G
            g = G.from_speech(re.sub(r"^(?:gst(?:in)?(?:\s+(?:number|no))?\s*(?:is\s+)?)", "", t))
            if G.validate(g)["valid"]:
                return {"gstin": g}
        return None

    def _data(self):
        return Q.read(self.company_file)

    def _cat(self):
        return self.get_catalog()

    def _aliases(self, kind):
        return (getattr(self._cat(), "aliases", {}) or {}).get(kind) or {}

    def _check_vyapar_idle(self):
        s = self.op.screen()
        if s.get("sale_open"):
            raise OpFail("NOT_READY", "A Sale bill is open in Vyapar. Finish or cancel it, then say this again.")
        if s.get("master_form") or s.get("dialogs") or s.get("native_windows"):
            raise OpFail("NOT_READY", "Another form or dialog is open in Vyapar. Close it, then say this again.")

    # ---------------------------------------------------------------- prepare (read-only identification)
    def _prepare(self, op, cmd) -> _Prep:
        fn = getattr(self, "_prep_" + op.name.lower(), None)
        return fn(cmd) if fn else _Prep()

    def _bill_target(self, cmd):
        d = self._data()
        s = Q.one_bill(d, cmd["bill_number"], cmd.get("firm"), self._aliases("firm"))
        tgt = {"bill_number": cmd["bill_number"], "invoice_no": s["invoice_no"], "sale_id": s["sale_id"],
               "firm": Q.firm_name(d, s["firm_id"]), "customer": s.get("customer_name"), "total": s["total"],
               "paid": s["received"], "balance": s["outstanding"], "status": Q.status_of(s), "date": s["invoice_date"]}
        return d, s, tgt

    def _prep_open_bill(self, cmd):
        d, s, tgt = self._bill_target(cmd)
        return _Prep(target=tgt, intro=Q.describe_bill(d, s))

    def _prep_delete_bill(self, cmd):
        """C04: exact bill (firm-exact), full verified description, and NO linked money: a bill that shows any amount
        received is refused, so deleting it can never silently remove or orphan a payment."""
        d, s, tgt = self._bill_target(cmd)
        if tgt["paid"] > Q.EPS:
            raise OpFail("INVALID_COMMAND", f"Bill {tgt['invoice_no']} of {tgt['firm']} shows {Q.inr(tgt['paid'])} "
                                            f"received. Deleting it would also affect that payment, so voice won't "
                                            f"delete it. Handle it in Vyapar yourself.")
        intro = (f"PERMANENT DELETE: bill {tgt['invoice_no']} of {tgt['firm']}: customer {tgt['customer'] or '-'}, "
                 f"dated {tgt['date']}, amount {Q.inr(tgt['total'])}, {Q.STATUS_SAY[tgt['status']]}, no payment "
                 f"received.")
        confirm = (f"Confirm permanent deletion of bill {tgt['invoice_no']} of {tgt['firm']} ({tgt['customer'] or '-'}, "
                   f"{Q.inr(tgt['total'])})? Yes or no.")
        return _Prep(target=tgt, intro=intro, confirm_say=confirm)

    @staticmethod
    def _others_unchanged(before, after, sale_id, gone=False) -> str | None:
        """Nothing but the target bill may change: same set of other bills with the same totals and balances."""
        b = {x["sale_id"]: x for x in before.sales if x["sale_id"] != sale_id}
        a = {x["sale_id"]: x for x in after.sales if x["sale_id"] != sale_id}
        if set(a) != set(b):
            return f"other bills changed ({len(b)} before, {len(a)} after)"
        for k, x in b.items():
            y = a[k]
            if abs(x["total"] - y["total"]) > Q.EPS or abs(x["outstanding"] - y["outstanding"]) > Q.EPS:
                return f"another bill ({x['invoice_no']}) changed"
        return None

    def _prep_cancel_invoice(self, cmd):
        d, s, tgt = self._bill_target(cmd)
        intro = (f"Cancel bill {tgt['invoice_no']} of {tgt['firm']}: customer {tgt['customer'] or '-'}, amount "
                 f"{Q.inr(tgt['total'])}, dated {tgt['date']}.")
        return _Prep(target=tgt, intro=intro, confirm_say=f"Confirm cancelling bill {tgt['invoice_no']}?")

    def _prep_payment(self, cmd):
        """C03: identify the bill (firm-exact), re-read its total / paid / balance from the company file, and turn the
        command into ONE new payment of an exact amount. Lowering what was paid would need a reversal: refused."""
        d, s, tgt = self._bill_target(cmd)
        total, paid = s["total"], s["received"]
        name = cmd["operation"]
        amt = cmd.get("amount_paid")
        if name == "RECORD_PAYMENT":
            pay = float(cmd["amount"])
            if pay > s["outstanding"] + Q.EPS:
                raise OpFail("INVALID_COMMAND", f"{Q.inr(pay)} is more than bill {tgt['invoice_no']}'s balance of "
                                                f"{Q.inr(s['outstanding'])}. Nothing was recorded.")
            new = paid + pay
        elif name == "MARK_PAID":
            if amt is not None and abs(amt - total) > Q.EPS:
                raise OpFail("INVALID_COMMAND", f"Bill {tgt['invoice_no']} totals {Q.inr(total)}. Fully paid means "
                                                f"{Q.inr(total)}, not {Q.inr(amt)}.")
            new = total
        elif name == "MARK_UNPAID":
            new = 0.0
        else:
            new = float(amt)
            if new > total + Q.EPS:
                raise OpFail("INVALID_COMMAND", f"{Q.inr(new)} is more than bill {tgt['invoice_no']}'s total of "
                                                f"{Q.inr(total)}. Say the amount again.")
            if name == "MARK_PARTIAL" and abs(new - total) <= Q.EPS:
                raise OpFail("INVALID_COMMAND", f"{Q.inr(new)} is the full total. Say: mark bill {tgt['invoice_no']} "
                                                f"as paid.")
            st = cmd.get("status")
            want = "PAID" if abs(new - total) <= Q.EPS else ("UNPAID" if new <= Q.EPS else "PARTIAL")
            if st and st != want:
                raise OpFail("INVALID_COMMAND", f"{Q.inr(new)} paid on a {Q.inr(total)} bill is "
                                                f"{Q.STATUS_SAY[want]}, not {Q.STATUS_SAY[st]}. Which is it?")
        new = round(new, 2)
        if abs(new - paid) <= Q.EPS:
            raise OpFail("INVALID_COMMAND", f"Bill {tgt['invoice_no']} already shows {Q.inr(paid)} paid. Nothing to change.")
        if new < paid - Q.EPS and name != "MARK_UNPAID":
            raise OpFail("NOT_ACTIVATED", f"Bill {tgt['invoice_no']} already shows {Q.inr(paid)} paid. Lowering it "
                                          f"would need a payment reversal in Vyapar, which voice doesn't do. Do it in "
                                          f"Vyapar yourself.")
        want = "PAID" if abs(new - total) <= Q.EPS else ("UNPAID" if new <= Q.EPS else "PARTIAL")
        pay = round(new - paid, 2)
        tgt.update(payment=pay, new_paid=new, new_balance=round(total - new, 2), new_status=want,
                   payment_type=cmd.get("payment_type"))
        intro = Q.describe_bill(d, s)
        confirm = (f"Bill {tgt['invoice_no']} of {tgt['firm']}, {tgt['customer'] or '-'}, total {Q.inr(total)}: record a "
                   f"new {cmd.get('payment_type') or ''} payment of {Q.inr(pay)}. Paid changes from {Q.inr(paid)} to "
                   f"{Q.inr(new)}, balance {Q.inr(total - new)} ({Q.STATUS_SAY[want]}). Yes or no?")
        return _Prep(target=tgt, intro=intro, confirm_say=confirm, expect={"received": new, "outstanding": total - new})

    def _repeat_payment(self, op, prep) -> str | None:
        t = prep.target or {}
        if op.name not in PAYMENT_OPS or not t.get("payment"):
            return None
        prior = self._recent_same_payment(t["sale_id"], t["payment"])
        if prior:
            return (f"A payment of {Q.inr(t['payment'])} on bill {t['invoice_no']} was already recorded at {prior}. "
                    f"Nothing was recorded. If this really is a second payment, record it in Vyapar yourself.")
        return None

    def _recent_same_payment(self, sale_id, amount) -> str | None:
        """Duplicate-payment guard: the same amount on the same bill recorded (or possibly recorded) within the last
        REPEAT_PAYMENT_SECONDS - a repeated transcript must not pay twice."""
        recs = self.journal.records()
        ended = {r.get("op_id"): r.get("state") for r in recs if r.get("state") in ("SUCCEEDED", "UNKNOWN_OUTCOME")}
        now = datetime.datetime.now()
        for r in recs:
            if r.get("state") != "EXECUTING" or r.get("operation") not in PAYMENT_OPS:
                continue
            t = r.get("target") or {}
            if t.get("sale_id") != sale_id or abs(float(t.get("payment") or 0) - amount) > Q.EPS:
                continue
            if r.get("op_id") not in ended:
                continue
            try:
                when = datetime.datetime.fromisoformat(r.get("time"))
            except (TypeError, ValueError):
                return "an unknown time"
            if (now - when).total_seconds() <= REPEAT_PAYMENT_SECONDS:
                return when.strftime("%H:%M")
        return None

    _prep_update_payment = _prep_mark_paid = _prep_mark_partial = _prep_mark_unpaid = _prep_record_payment = _prep_payment

    def _prep_payment_history(self, cmd):
        d, s, tgt = self._bill_target(cmd)
        return _Prep(target=tgt, intro=Q.describe_bill(d, s))

    def _prep_change_firm(self, cmd):
        firms = list(self._cat().firms)
        canon, st, opts = Q.resolve(cmd["firm"], firms, self._aliases("firm"))
        if canon is None:
            if st == "ambiguous" or len(opts) > 1:
                raise OpFail("AMBIGUOUS", "I found multiple possible firms. Which one do you mean? " + ", ".join(opts) + ".")
            if opts:
                raise OpFail("AMBIGUOUS", f"{cmd['firm'].title()} isn't an exact firm name. Did you mean {opts[0]}?")
            raise OpFail("NOT_FOUND", f"{cmd['firm'].title()} was not found. Firms: {', '.join(firms)}.")
        wrong = self._wrong_company()
        if wrong:
            raise OpFail("NOT_READY", wrong)
        s = self.op.screen()
        if s.get("sale_open") and (s.get("customer") or s.get("filled")):
            raise OpFail("NOT_READY", "A Sale bill is already being built. Finish or cancel it, then change the firm.")
        return _Prep(target={"firm": canon})

    def _prep_create_item(self, cmd):
        from . import items as IT
        if IT.name_problem(cmd["name"]):
            raise OpFail("INVALID_COMMAND", f"I didn't catch the item name ({IT.name_problem(cmd['name'])}). Say it again.")
        names = list(self._cat().item_names)
        canon, st, opts = Q.resolve(cmd["name"], names, self._aliases("item"))
        if canon:
            raise OpFail("DUPLICATE", f"{canon} already exists in Vyapar. Nothing was created.")
        self._check_vyapar_idle()
        sim = f" Similar item already in Vyapar: {', '.join(opts)}." if opts else ""
        confirm = (f"Create item {cmd['name']}: price {Q.inr(cmd['price'])}, {cmd['tax'].replace('@', ' ')}, "
                   f"{O.UNIT_RE.match(cmd['unit']).group('full').title()}, HSN {cmd.get('hsn') or 'none'}?{sim} Yes or no.")
        return _Prep(target={"item": cmd["name"], "similar": opts}, confirm_say=confirm)

    def _prep_create_customer(self, cmd):
        names = list(self._cat().parties)
        canon, st, opts = Q.resolve(cmd["name"], names, self._aliases("customer"))
        if canon:
            raise OpFail("DUPLICATE", f"{canon} already exists in Vyapar. Nothing was created.")
        if cmd.get("gstin"):
            from . import gstin as G
            if not G.validate(cmd["gstin"])["valid"]:
                raise OpFail("INVALID_COMMAND", "That GSTIN isn't valid. Say it again, or say no GST.")
        self._check_vyapar_idle()
        sim = f" Similar customer already in Vyapar: {', '.join(opts)}." if opts else ""
        gst = f"GSTIN {cmd['gstin']}" if cmd.get("gstin") else "no GST"
        ph = f", phone {cmd['phone']}" if cmd.get("phone") else ""
        addr = f", address {cmd['address']}" if cmd.get("address") else ""
        return _Prep(target={"customer": cmd["name"], "similar": opts},
                     confirm_say=f"Create customer {cmd['name']}, {gst}{ph}{addr}?{sim} Yes or no.")

    # ---------------------------------------------------------------- handlers: read-only
    def _verified_read(self, d):
        return f"Read from Vyapar's company file at {d.read_at} (read-only)."

    def _run_show_current_firm(self, cmd, prep):
        f = self.op.current_firm() if callable(getattr(self.op, "current_firm", None)) else None
        firms = list(self._cat().firms)
        if f:
            self.on_firm(f)
            return f"The current firm is {f}.", True, f"Vyapar's Sale form shows firm {f} (UI read).", {"firm": f}
        # no bill open (live 2026-12-01): Vyapar still shows its DEFAULT firm on the left-menu badge
        d = self.op.default_firm() if callable(getattr(self.op, "default_firm", None)) else None
        canon = Q.resolve(d, firms, self._aliases("firm"))[0] if d else None
        if canon:
            return (f"No bill is open. Vyapar's default firm is {canon}; new bills start in it.", True,
                    f"Vyapar's firm badge shows {d} (UI read).", {"firm": canon, "default": True})
        return (f"No bill is open and Vyapar shows no firm I can read. Firms: {', '.join(firms)}.", True,
                "Vyapar shows no Sale form and no readable firm badge (UI read).", {"firm": None})

    def _run_bill_payment_status(self, cmd, prep):
        d = self._data()
        s = Q.one_bill(d, cmd["bill_number"], cmd.get("firm"), self._aliases("firm"))
        st = Q.status_of(s)
        extra = {"PAID": "", "UNPAID": f" {Q.inr(s['outstanding'])} is pending.",
                 "PARTIAL": f" Paid {Q.inr(s['received'])}, pending {Q.inr(s['outstanding'])}."}[st]
        return (f"Bill {s['invoice_no']} ({s.get('customer_name') or '-'}) is {Q.STATUS_SAY[st]}.{extra}", True,
                self._verified_read(d), {"bill": s, "status": st})

    def _run_bill_paid_amount(self, cmd, prep):
        d = self._data()
        s = Q.one_bill(d, cmd["bill_number"], cmd.get("firm"), self._aliases("firm"))
        return (f"{Q.inr(s['received'])} has been paid on bill {s['invoice_no']} (total {Q.inr(s['total'])}).", True,
                self._verified_read(d), {"bill": s})

    def _run_bill_balance(self, cmd, prep):
        d = self._data()
        s = Q.one_bill(d, cmd["bill_number"], cmd.get("firm"), self._aliases("firm"))
        return (f"{Q.inr(s['outstanding'])} is pending on bill {s['invoice_no']} (total {Q.inr(s['total'])}, paid "
                f"{Q.inr(s['received'])}).", True, self._verified_read(d), {"bill": s})

    def _run_review_bill(self, cmd, prep):
        d = self._data()
        s = Q.one_bill(d, cmd["bill_number"], cmd.get("firm"), self._aliases("firm"))
        return Q.describe_bill(d, s, lines=True), True, self._verified_read(d), {"bill": s}

    def _run_search_bill(self, cmd, prep):
        d = self._data()
        cust = Q.resolve_customer(d, cmd["customer"], self._aliases("customer")) if cmd.get("customer") else None
        firm = Q.resolve_firm(d, cmd.get("firm"), self._aliases("firm"))
        rows = Q.search_bills(d, cust, cmd.get("status"), bool(cmd.get("latest")), firm)
        what = " ".join(x for x in (Q.STATUS_SAY.get(cmd.get("status"), ""), "bills") if x)
        who = f" for {cust['name']}" if cust else ""
        self.out("list", {"title": f"{what.title()}{who}", "names": [
            f"Bill {s['invoice_no']} · {Q.firm_name(d, s['firm_id'])} · {s['invoice_date']} · {s.get('customer_name')} · "
            f"total {Q.inr(s['total'])} · balance {Q.inr(s['outstanding'])}" for s in rows]})
        if not rows:
            return f"No {what}{who}.", True, self._verified_read(d), {"bills": []}
        if cmd.get("latest"):
            return "Latest bill" + who + ": " + Q.describe_bill(d, rows[0]), True, self._verified_read(d), {"bills": rows}
        head = "; ".join(f"bill {s['invoice_no']} {Q.inr(s['outstanding'] if cmd.get('status') != 'PAID' else s['total'])}"
                         for s in rows[:3])
        more = f", and {len(rows) - 3} more on the screen" if len(rows) > 3 else ""
        return f"{len(rows)} {what}{who}: {head}{more}.", True, self._verified_read(d), {"bills": rows}

    def _run_today_sales(self, cmd, prep):
        d = self._data()
        firm = Q.resolve_firm(d, cmd.get("firm"), self._aliases("firm"))
        r = Q.today_sales(d, firm, self.today)
        where = f" in {firm['name']}" if firm else ""
        if not r["count"]:
            return f"No sales saved today{where}.", True, self._verified_read(d), r
        per = ""
        if firm is None and len(r["by_firm"]) > 1:
            per = " (" + "; ".join(f"{Q.firm_name(d, k)} {Q.inr(v['total'])}" for k, v in r["by_firm"].items()) + ")"
        return (f"Today{where}: {r['count']} bill{'s' if r['count'] != 1 else ''}, total {Q.inr(r['total'])}{per}, "
                f"received {Q.inr(r['received'])}.", True, self._verified_read(d), r)

    def _run_outstanding(self, cmd, prep):
        d = self._data()
        firm = Q.resolve_firm(d, cmd.get("firm"), self._aliases("firm"))
        r = Q.outstanding(d, firm)
        where = f" in {firm['name']}" if firm else ""
        if not r["count"]:
            return f"Nothing is outstanding{where}.", True, self._verified_read(d), r
        per = ""
        if firm is None and len(r["by_firm"]) > 1:
            per = " (" + "; ".join(f"{Q.firm_name(d, k)} {Q.inr(v)}" for k, v in r["by_firm"].items()) + ")"
        return (f"Outstanding{where}: {Q.inr(r['amount'])} on {r['count']} bill{'s' if r['count'] != 1 else ''}{per}.",
                True, self._verified_read(d), r)

    def _run_customer_balance(self, cmd, prep):
        d = self._data()
        c = Q.resolve_customer(d, cmd["customer"], self._aliases("customer"))
        r = Q.customer_summary(d, c)
        if not r["bills"]:
            return f"{c['name']} has no sale bills.", True, self._verified_read(d), r
        return (f"{c['name']}: {r['bills']} bill{'s' if r['bills'] != 1 else ''}, total {Q.inr(r['total'])}, paid "
                f"{Q.inr(r['paid'])}, pending {Q.inr(r['outstanding'])}.", True, self._verified_read(d), r)

    def _run_search_item(self, cmd, prep):
        return self._search("item", cmd["query"], list(self._cat().item_names))

    def _run_search_customer(self, cmd, prep):
        return self._search("customer", cmd["query"], list(self._cat().parties))

    def _search(self, kind, q, names):
        qw = [w for w in V.key_norm(q).split() if w] or [V.key_norm(q)]
        hits = [n for n in names if all(w in V.key_norm(n) for w in qw)]
        for n in V.match(q, names).get("options") or []:
            if n not in hits:
                hits.append(n)
        canon, st, opts = Q.resolve(q, names, self._aliases(kind))
        if canon and canon not in hits:
            hits.insert(0, canon)
        label = "items" if kind == "item" else "customers"
        self.out("list", {"title": f"{label.title()} matching '{q}'", "names": hits})
        ver = "From the Business Index (a cache of Vyapar's names, refreshed at start and after changes)."
        if not hits:
            return f"No {label} match {q}.", True, ver, {"matches": []}
        head = ", ".join(hits[:5])
        return (f"{len(hits)} {label if len(hits) != 1 else label[:-1]} match {q}: {head}"
                + (f", and {len(hits) - 5} more on the screen." if len(hits) > 5 else "."), True, ver, {"matches": hits})

    def _run_show_item(self, cmd, prep):
        d = self._data()
        names = [i["name"] for i in d.items]
        canon, st, opts = Q.resolve(cmd["name"], names, self._aliases("item"))
        if canon is None:
            if opts:
                raise OpFail("AMBIGUOUS", f"{cmd['name'].title()} isn't an exact item name. Did you mean {' or '.join(opts)}?")
            raise OpFail("NOT_FOUND", f"Item {cmd['name'].title()} was not found.")
        i = next(x for x in d.items if x["name"] == canon)
        tax = f"{i['tax_rate']:g}% tax" if i.get("tax_rate") is not None else "no tax set"
        return (f"{i['name']}: price {Q.inr(i['default_price'])}, {tax}, HSN {i.get('hsn') or 'none'}, unit "
                f"{i.get('unit') or 'none'}.", True, self._verified_read(d), {"item": i})

    def _run_show_customer(self, cmd, prep):
        d = self._data()
        c = Q.resolve_customer(d, cmd["name"], self._aliases("customer"))
        r = Q.customer_summary(d, c)
        gst = "has a GSTIN" if c["has_gstin"] else "no GSTIN"
        bills = (f"{r['bills']} bill{'s' if r['bills'] != 1 else ''}, total {Q.inr(r['total'])}, paid {Q.inr(r['paid'])},"
                 f" pending {Q.inr(r['outstanding'])}") if r["bills"] else "no sale bills"
        return f"{c['name']}: {gst}; {bills}.", True, self._verified_read(d), {"customer": c, "summary": r}

    def _run_refresh_business_index(self, cmd, prep):
        if not self.reload_catalog:
            raise OpFail("NOT_READY", "The Business Index can't be refreshed here.")
        cat = self.reload_catalog()
        self.out("catalog", cat)
        return (f"Business Index refreshed: {len(cat.firms)} firms, {len(cat.parties)} customers, "
                f"{len(cat.item_names)} items.", True, "Re-read from Vyapar's company file (read-only).", {})

    # ---------------------------------------------------------------- handlers: master data (existing MasterRun)
    @staticmethod
    def _master_spec(op, cmd):
        if op.name == "CREATE_ITEM":
            return "item", {"name": cmd["name"], "unit": cmd["unit"], "hsn": cmd.get("hsn"), "tax": cmd["tax"],
                            "price": cmd["price"], "price_includes_tax": False}
        return "party", {"name": cmd["name"], "gstin": cmd.get("gstin"), "phone": cmd.get("phone"),
                         "no_gst": bool(cmd.get("no_gst")), "address": cmd.get("address")}

    def _stage_master(self, op, cmd):
        """PREPARE only: Vyapar's Add form filled and read back (nothing saved). The person approves THIS."""
        kind, spec = self._master_spec(op, cmd)
        self._check_vyapar_idle()
        res = self.op.master_prepare_standalone(kind, spec)
        if res.get("state") != "READY_FOR_APPROVAL":
            self._discard_master()
            err = (res.get("error") or {})
            raise OpFail("EXECUTION_FAILED", f"Vyapar's Add {'Item' if kind == 'item' else 'Party'} form couldn't be "
                         f"filled. Nothing was created.", f"{err.get('code')}: {err.get('detail')}")
        pv = res.get("preview") or {}
        bad = []
        if not _ok_name(pv.get("name"), spec["name"]):
            bad.append(f"name {pv.get('name')!r}")
        if kind == "item":
            if (pv.get("hsn") or "") != (spec.get("hsn") or ""):
                bad.append(f"HSN {pv.get('hsn')!r}")
            if pv.get("tax") != spec["tax"]:
                bad.append(f"tax {pv.get('tax')!r}")
            short = O.UNIT_RE.match(spec["unit"]).group("short").lower()
            if short not in str(pv.get("unit") or "").lower():
                bad.append(f"unit {pv.get('unit')!r}")
        elif (pv.get("gstin") or None) != (spec.get("gstin") or None):
            bad.append(f"GSTIN {pv.get('gstin')!r}")
        if (pv.get("address") or None) != (spec.get("address") or None):
            bad.append(f"address {pv.get('address')!r}")
        if bad:
            self._discard_master()
            raise OpFail("EXECUTION_FAILED", f"The form showed {', '.join(bad)}, not what was confirmed. Nothing was "
                                             f"created.")
        return {"kind": kind, "spec": spec, "res": res, "preview": pv, "preview_fp": res.get("preview_fp")}

    def _commit_staged(self, staged, op_id):
        """COMMIT after the manual approval. The engine re-reads the form and refuses unless it still equals the
        approved preview; the approval file is signed with the session key (approval.py)."""
        kind, spec, res = staged["kind"], staged["spec"], staged["res"]
        counts_before = self._counts()
        path = self.approval_writer(kind, res.get("request_fp"), res.get("preview_fp"),
                                    f"manual approval in the command window (op {op_id})")
        try:
            r = self.op.master_commit(path)
        except Exception as e:                       # stopped during the save: decide only from the company file
            r = {"state": "FAILED", "error": {"code": getattr(e, "code", type(e).__name__), "detail": str(e)}}
        if r.get("state") != "CREATED":
            err = r.get("error") or {}
            if self._name_in_company(kind, spec["name"]):
                return True, f"The engine reported {err.get('code')}, but the company file now contains it (read-only)."
            if counts_before and counts_before == self._counts():
                raise OpFail("EXECUTION_FAILED", "Vyapar did not save it. Nothing was created.",
                             f"{err.get('code')}: {err.get('detail')}")
            raise OpFail("UNKNOWN_OUTCOME", "I can't tell whether Vyapar saved it. Check Vyapar, then reconcile it "
                                            "in the window.", f"{err.get('code')}: {err.get('detail')}")
        cat = self.reload_catalog() if self.reload_catalog else self._cat()
        self.out("catalog", cat)
        pool = cat.item_names if kind == "item" else cat.parties
        found = any(_ok_name(n, spec["name"]) for n in pool)
        proof = r.get("proof")
        ver = (f"Vyapar saved it{' (' + str(proof) + ')' if proof else ''}; the refreshed Business Index "
               + ("contains it." if found else "does NOT contain it."))
        return found, ver

    def _counts(self):
        try:
            from vyapar_operator import db_audit
            return db_audit.snapshot(self.company_file)
        except Exception:
            return None

    def _name_in_company(self, kind, name) -> bool:
        try:
            d = self._data()
        except Exception:
            return False
        pool = [i["name"] for i in d.items] if kind == "item" else [c["name"] for c in d.customers]
        return any(_ok_name(n, name) for n in pool)

    def _discard_master(self):
        try:
            self.op.master_discard()
        except Exception as e:
            self.out("debug", f"master_discard failed: {e}")

    def _run_create_item(self, cmd, prep, staged=None):
        if not staged:
            raise OpFail("INVALID_COMMAND", "Not done: nothing was prepared and approved.")
        ok, ver = self._commit_staged(staged, "create-item")
        return f"Created item {cmd['name']}.", ok, ver, {}

    def _run_create_customer(self, cmd, prep, staged=None):
        if not staged:
            raise OpFail("INVALID_COMMAND", "Not done: nothing was prepared and approved.")
        ok, ver = self._commit_staged(staged, "create-customer")
        return f"Created customer {cmd['name']}.", ok, ver, {}

    # ---------------------------------------------------------------- handlers: gated (run only when activated)
    def _run_change_firm(self, cmd, prep):
        want = prep.target["firm"]
        self.op.run(self.op.select_firm, want)
        got = self.op.current_firm()
        if not _ok_name(got, want):
            return "", False, f"Vyapar shows firm {got!r}, not {want}.", {}
        self.invalidate_all("firm changed")
        self.on_firm(got)
        return f"Firm changed to {got}.", True, f"Vyapar's Sale form shows firm {got} (UI read).", {"firm": got}

    def _run_open_bill(self, cmd, prep):
        t = prep.target
        r = self.op.run(self.op.open_bill_preview, t["invoice_no"], t["firm"], t["customer"], t["total"])
        ok = bool(r and r.get("verified"))
        return (f"Bill {t['invoice_no']} is open in Vyapar (preview).", ok,
                (r or {}).get("verification") or "Vyapar did not show the bill preview.", {})

    def _run_delete_bill(self, cmd, prep):
        t = prep.target
        before = self._data()
        cur = next((x for x in before.sales if x["sale_id"] == t["sale_id"]), None)
        if cur is None or abs(cur["total"] - t["total"]) > Q.EPS or abs(cur["outstanding"] - t["balance"]) > Q.EPS \
                or cur["received"] > Q.EPS:
            raise OpFail("CONFIRMATION_CANCELLED", f"Not done: bill {t['invoice_no']} changed since it was approved. "
                                                   f"Nothing was deleted.")
        try:
            self.op.run(self.op.delete_bill, dict(t))
        except Exception as e:                       # decide only from the company file; never retry
            try:
                d = self._data()
            except Exception:
                raise OpFail("UNKNOWN_OUTCOME", "Vyapar stopped during the deletion and its data can't be read. Check "
                                                "Vyapar, then reconcile it in the window.", str(e))
            s = next((x for x in d.sales if x["sale_id"] == t["sale_id"]), None)
            if s is not None and abs(s["total"] - t["total"]) <= Q.EPS and abs(s["outstanding"] - t["balance"]) <= Q.EPS \
                    and not self._others_unchanged(before, d, t["sale_id"]):
                raise OpFail("EXECUTION_FAILED", f"Vyapar did not delete bill {t['invoice_no']}. Nothing changed.", str(e))
            raise OpFail("UNKNOWN_OUTCOME", "Vyapar stopped during the deletion. Check Vyapar, then reconcile it in "
                                            "the window.", str(e))
        d = self._data()
        gone = not any(s["sale_id"] == t["sale_id"] for s in d.sales)
        still = Q.find_bills(d, t["bill_number"], next((f for f in d.firms if f["name"] == t["firm"]), None))
        others = self._others_unchanged(before, d, t["sale_id"])
        ok = gone and not any(s["sale_id"] == t["sale_id"] for s in still) and not others
        if ok:
            ver = f"Bill {t['invoice_no']} is no longer in Vyapar's company file; no other bill changed (read at {d.read_at})."
        elif gone:
            ver = f"Bill {t['invoice_no']} is gone, but {others} (read at {d.read_at})."
        else:
            ver = f"Bill {t['invoice_no']} is STILL in Vyapar's company file (read at {d.read_at})."
        return f"Bill {t['invoice_no']} was deleted.", ok, ver, {}

    def _run_payment_history(self, cmd, prep):
        raise OpFail("NOT_ACTIVATED", self._gate_say(O.REGISTRY["PAYMENT_HISTORY"]))

    def _run_cancel_invoice(self, cmd, prep):
        """Designed only (Vyapar's Cancel Invoice was never observed live). Verification: the record must still exist
        and no longer count as an open sale; anything else is UNKNOWN_OUTCOME."""
        t = prep.target
        try:
            self.op.run(self.op.cancel_invoice, dict(t))
        except Exception as e:
            raise OpFail("UNKNOWN_OUTCOME", "Vyapar stopped during the cancellation. Check Vyapar, then reconcile it "
                                            "in the window.", str(e))
        raise OpFail("UNKNOWN_OUTCOME", "Cancellation can't be verified yet (its company-file meaning is not known). "
                                        "Check Vyapar, then reconcile it in the window.")

    def _payment_approver(self, t):
        """approve(preview) for the engine: called after the password + CONFIRM click, with Vyapar's Payment-In form
        read back. Writes the signed single-use PAYMENT approval only if the form shows exactly the approved bill,
        amount, type and invoice link."""
        from decimal import Decimal
        from vyapar_operator import approval as appr
        req = appr.payment_request(t, t["payment"], t["payment_type"])
        d = lambda v: Decimal(str(v)).quantize(Decimal("0.01"))  # noqa: E731

        def approve(preview: dict) -> str:
            bad = []
            if str(preview.get("invoice_no")) != str(t["invoice_no"]) or preview.get("firm") != t["firm"]:
                bad.append("bill")
            if not _ok_name(preview.get("party"), t.get("customer")):
                bad.append("party")
            if preview.get("payment_type") != t["payment_type"]:
                bad.append("payment type")
            try:
                if d(preview["balance_due"]) != d(t["balance"]) or d(preview["received"]) != d(t["payment"])                         or d(preview["remaining"]) != d(t["balance"]) - d(t["payment"]):
                    bad.append("amounts")
                if [[str(a), str(d(b))] for a, b in preview.get("linked") or []] != [[str(t["invoice_no"]), str(d(t["payment"]))]]:
                    bad.append("invoice link")
            except (KeyError, TypeError, ArithmeticError):
                bad.append("unreadable amounts")
            if bad:
                raise OpFail("EXECUTION_FAILED", "Vyapar's Payment-In form did not show exactly what was approved ("
                             + ", ".join(bad) + "). Nothing was saved.")
            if not self.approval_writer:
                raise OpFail("EXECUTION_FAILED", "No approval writer. Nothing was saved.")
            return self.approval_writer("payment", appr.fingerprint(req), appr.fingerprint(preview),
                                        "password + manual CONFIRM in the command window")
        return approve

    def _run_payment(self, cmd, prep):
        """C03: ONE Payment-In of exactly target['payment'] against exactly this bill (Vyapar's 'Receive Payment').
        Before: the bill is re-read and must still show the approved paid / balance. After: paid and balance must have
        moved by exactly the payment, nothing else may change. Anything else -> UNKNOWN_OUTCOME (never retried)."""
        t = prep.target
        if t.get("payment", 0) <= Q.EPS:
            raise OpFail("INVALID_COMMAND", "Not done: there is no payment to record.")
        before = self._data()
        cur = next((x for x in before.sales if x["sale_id"] == t["sale_id"]), None)
        if cur is None or abs(cur["received"] - t["paid"]) > Q.EPS or abs(cur["outstanding"] - t["balance"]) > Q.EPS \
                or abs(cur["total"] - t["total"]) > Q.EPS:
            raise OpFail("CONFIRMATION_CANCELLED", f"Not done: bill {t['invoice_no']} changed since it was approved. "
                                                   f"Nothing was recorded.")
        try:
            self.op.run(self.op.record_payment, dict(t), t["payment"], t["payment_type"], self._payment_approver(t))
        except Exception as e:                       # decide only from the company file; NEVER retry a payment
            try:
                d = self._data()
                s = next((x for x in d.sales if x["sale_id"] == t["sale_id"]), None)
            except Exception:
                d, s = None, None
            if s is not None and abs(s["received"] - t["paid"]) <= Q.EPS and abs(s["outstanding"] - t["balance"]) <= Q.EPS \
                    and not self._others_unchanged(before, d, t["sale_id"]):
                raise OpFail("EXECUTION_FAILED", f"Vyapar did not change bill {t['invoice_no']}. Nothing changed.", str(e))
            raise OpFail("UNKNOWN_OUTCOME", "Vyapar stopped during the payment. Check Vyapar, then reconcile it in the "
                                            "window. It will not be tried again.", str(e))
        d = self._data()
        s = next((x for x in d.sales if x["sale_id"] == t["sale_id"]), None)
        if s is None:
            return "", False, f"Bill {t['invoice_no']} is no longer in the company file.", {}
        bad = []
        if abs(s["received"] - t["new_paid"]) > Q.EPS:
            bad.append(f"paid {Q.inr(s['received'])} instead of {Q.inr(t['new_paid'])}")
        if abs(s["outstanding"] - t["new_balance"]) > Q.EPS:
            bad.append(f"balance {Q.inr(s['outstanding'])} instead of {Q.inr(t['new_balance'])}")
        if abs(s["total"] - t["total"]) > Q.EPS:
            bad.append("the bill total changed")
        if Q.firm_name(d, s["firm_id"]) != t["firm"] or (s.get("customer_name") or None) != (t["customer"] or None):
            bad.append("the bill's firm or customer changed")
        others = self._others_unchanged(before, d, t["sale_id"])
        if others:
            bad.append(others)
        ok = not bad
        ver = (f"Vyapar shows {Q.inr(s['received'])} paid, outstanding {Q.inr(s['outstanding'])} (read at {d.read_at})"
               + ("; no other bill changed." if ok else "; " + "; ".join(bad) + "."))
        return (f"Bill {t['invoice_no']}: payment of {Q.inr(t['payment'])} recorded. Paid {Q.inr(s['received'])}, "
                f"outstanding {Q.inr(s['outstanding'])}.", ok, ver, {"bill": s})

    _run_update_payment = _run_mark_paid = _run_mark_partial = _run_mark_unpaid = _run_record_payment = _run_payment


def today_iso():
    return datetime.date.today().isoformat()
