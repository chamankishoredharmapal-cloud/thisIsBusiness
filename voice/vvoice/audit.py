"""Persistent, append-only audit trail for sensitive operations (voice\\logs\\audit.jsonl, local, never shipped).

One JSON line per event. Each record carries the SHA-256 of the previous record ("prev") and its own ("hash"),
so a removed or edited line is detectable with verify_chain(). Never recorded: passwords, credentials or any field
whose name looks like one (password / passcode / secret / token / pin / credential) - such keys are dropped before
writing, at any depth.

C01 (2026-12-01): the chain alone cannot see the LAST records being removed. Every append now also moves a protected
anchor (protected_state.Anchor: record count + rolling hash, MAC'd with a DPAPI-protected per-user key, stored
outside the project folder). verify_chain() fails when the log was truncated, deleted, edited or replaced, and the
executor refuses persistent writes while it fails. Existing history is never rewritten; a log from before this
change is accepted only after a person runs `python -m vvoice.integrity adopt`.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import threading
import uuid

from . import config
from . import protected_state as PS

AUDIT_FILE = os.path.join(config.LOG_DIR, "audit.jsonl")
SENSITIVE_KEY = re.compile(r"(?i)pass(word|code)?|secret|token|\bpin\b|credential")
GENESIS = "0" * 64
_lock = threading.Lock()


def sanitize(obj):
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items() if not SENSITIVE_KEY.search(str(k))}
    if isinstance(obj, (list, tuple)):
        return [sanitize(v) for v in obj]
    return obj


def _digest(rec: dict) -> str:
    body = {k: v for k, v in rec.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _last_hash(path: str) -> str:
    if not os.path.exists(path):
        return GENESIS
    last = None
    with open(path, "rb") as f:
        for line in f:
            if line.strip():
                last = line
    if not last:
        return GENESIS
    try:
        return json.loads(last).get("hash") or GENESIS
    except ValueError:
        return GENESIS


class AuditLog:
    def __init__(self, path: str | None = None, session: str | None = None, user: str | None = None):
        self.path = path or AUDIT_FILE
        self.session = session or uuid.uuid4().hex[:12]
        self.user = user or os.environ.get("USERNAME") or "local"

    def record(self, event: str, **fields) -> dict:
        rec = {"time": datetime.datetime.now().isoformat(timespec="milliseconds"), "event": event,
               "session": self.session, "user": self.user}
        rec.update(sanitize(fields))
        with _lock:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            rec["prev"] = _last_hash(self.path)
            rec["hash"] = _digest(rec)
            _append_anchored(self.path, json.dumps(rec, default=str, ensure_ascii=False), "audit log")
        return rec

    def read(self) -> list[dict]:
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]


def _append_anchored(path: str, line: str, purpose: str):
    """Append one line and move the protected anchor. The line is ALWAYS written (evidence first), even when the
    anchor cannot be updated; the resulting mismatch then blocks writes until a person checks it."""
    written = []

    def write():
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())
        written.append(True)
    try:
        PS.Anchor(path, purpose).append(line, write)
    except Exception:
        if not written:
            write()


def verify_chain(path: str | None = None) -> tuple[bool, str]:
    """Chain intact AND the log matches its protected anchor (no truncation, deletion or replacement)."""
    path = path or AUDIT_FILE
    ok, why = PS.Anchor(path, "audit log").check()
    if not ok:
        return False, why
    prev = GENESIS
    if not os.path.exists(path):
        return True, "no audit records"
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                return False, f"line {n} is not JSON"
            if rec.get("prev") != prev:
                return False, f"line {n}: chain broken (a record before it was removed or changed)"
            if rec.get("hash") != _digest(rec):
                return False, f"line {n}: record was changed"
            prev = rec["hash"]
    return True, "chain intact"
