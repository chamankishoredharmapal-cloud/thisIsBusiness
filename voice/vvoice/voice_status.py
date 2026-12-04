"""What the command window is doing, published for the dashboard (C05, 2026-12-01). READ-ONLY for every consumer.

The command window writes voice\\runs\\voice-status.json (atomic replace) after every transcript, reply, operation
event and warning refresh. The dashboard shows it; it can never approve, authenticate or execute anything - the
APPROVE / CONFIRM click and the password box exist only in the command window (manual_auth.py: Tk main thread).

Never published: passwords, approval tokens / signatures / nonces, the company-file path, or any field whose name
looks like a credential (audit.sanitize). While a password is being asked for, the transcript is hidden.

request_stop() is the one action other processes may take, and it can only STOP: it creates the engine's STOP file
(vyapar_operator.safety_guard.STOP_FILE). The command window notices it, voids every pending authorization, latches
automated input off and waits for a person to click RESUME.
"""
from __future__ import annotations

import datetime
import os

from . import config
from . import file_security as FS

STATUS_FILE = os.path.join(config.RUNS_DIR, "voice-status.json")
STOP_FILE = os.path.join(config.AUTOMATION_DIR, "STOP")
STOP_MARK = "requested by: "
_MAX = 400


def _txt(v, n=_MAX):
    if v is None:
        return None
    s = str(v).replace("\r", " ").replace("\n", " ")
    return s[:n]


def disabled_operations(cfg, operator) -> list:
    """Registered operations that cannot run right now, with the reason (a config switch, a missing engine step,
    the isolated test company)."""
    from . import operations as O
    out = []
    for o in O.REGISTRY.values():
        if o.activation != "gated":
            continue
        ok, why = O.activation(o, cfg, operator)
        if not ok:
            out.append({"operation": o.name, "reason": _txt(why, 200)})
    return out


def build(agent=None, ui: dict | None = None, cfg: dict | None = None) -> dict:
    from . import audit as A
    ui = dict(ui or {})
    ops = getattr(agent, "ops", None)
    pending = getattr(ops, "pending", None) or {}
    pw = bool(agent and agent.wants_password())
    st = {"updated_at": datetime.datetime.now().isoformat(timespec="seconds"),
          "state": _txt(ui.get("state") or getattr(agent, "state", None), 60),
          "heard": None if pw else _txt(ui.get("heard")),
          "reply": _txt(ui.get("reply")),
          "company": _txt(os.path.splitext(os.path.basename((cfg or {}).get("company_file") or ""))[0] or None, 80),
          "firm": _txt(ui.get("firm"), 80),
          "operation": None, "pending": None, "emergency_stop": None, "unresolved": [], "disabled": []}
    op = ui.get("op") or {}
    if op:
        st["operation"] = {"name": _txt(op.get("operation"), 60), "security": _txt(op.get("security"), 20),
                           "status": _txt(op.get("status"), 40), "say": _txt(op.get("say")),
                           "verification": _txt(op.get("verification")),
                           "command": A.sanitize(op.get("command")) if isinstance(op.get("command"), dict) else None,
                           "target": A.sanitize(op.get("target")) if isinstance(op.get("target"), dict) else None}
    if pending:
        req = (pending.get("request") or {}) if isinstance(pending.get("request"), dict) else {}
        st["pending"] = {"stage": _txt(pending.get("stage"), 40),
                         "operation": _txt(getattr(pending.get("op"), "name", None), 60),
                         "question": _txt(pending.get("say")),
                         "approval_summary": _txt(req.get("summary")),
                         "auth_required": pending.get("stage") == "AUTH_REQUIRED",
                         "approve_where": "command window only"}
    stop = os.path.exists(STOP_FILE)
    halted = getattr(ops, "halted", None)
    if stop or halted:
        st["emergency_stop"] = {"latched": bool(halted), "reason": _txt(halted, 200), "stop_file": stop}
    if ops is not None:
        try:
            st["unresolved"] = [{"op_id": _txt(u.get("op_id"), 60), "operation": _txt(u.get("operation"), 60),
                                 "detail": _txt(u.get("detail"), 200)} for u in ops.unresolved()]
        except Exception as e:                              # integrity state unknown: say so, never hide it
            st["unresolved"] = [{"op_id": "?", "operation": "integrity check", "detail": type(e).__name__}]
        try:
            st["disabled"] = disabled_operations(ops.cfg, ops.op)
        except Exception:
            st["disabled"] = []
    return A.sanitize(st)


def write(status: dict, path: str | None = None) -> str:
    return FS.atomic_write_json(path or STATUS_FILE, status, indent=1, harden=False)


def request_stop(source: str, path: str | None = None) -> str:
    """Create the engine STOP file (only stops; idempotent)."""
    p = path or STOP_FILE
    if not os.path.exists(p):
        FS.atomic_write_text(p, STOP_MARK + _txt(source, 80) + " at " +
                             datetime.datetime.now().isoformat(timespec="seconds") + "\n", harden=False)
    return p


def clear_stop(path: str | None = None) -> bool:
    """Only the command window's RESUME (a person) removes it."""
    p = path or STOP_FILE
    if os.path.exists(p):
        os.remove(p)
        return True
    return False
