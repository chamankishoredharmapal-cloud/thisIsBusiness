"""Manual authorization (Phase 2.5, 2026-12-01): voice may PREPARE a persistent write, only a person can APPROVE it.

An approval is created ONLY by approve(), which the command window calls from its APPROVE / CONFIRM button handler.
approve() refuses to run on any thread except the Tk main thread, so the voice/agent worker thread (where every
transcript, interpretation and command is processed) can never produce one. A transcript, a typed command, an AI
response or a forged command field therefore cannot simulate it.

Each approval is an HMAC-SHA256 over the exact BINDING (operation, op id, target record, exact values, company
identity, firm, expiry) with a random key that exists only in this process's memory (never written to disk). It is
single-use, expires (default 120 s), and verify() fails if ANY bound value differs - so an approval cannot be reused
for another operation, record, amount, firm or company, and a stale one cannot authorize anything.

Limitation (documented in SECURITY_POLICY.md): this is a code-structure boundary inside one Windows user session.
Software running as the same Windows user (or an administrator) can drive the GUI or read process memory.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time

APPROVAL_SECONDS = 120


def _canon(binding: dict) -> bytes:
    return json.dumps(binding, sort_keys=True, default=str, ensure_ascii=False).encode("utf-8")


class ManualApprover:
    def __init__(self, clock=time.time, main_thread=None, seconds=APPROVAL_SECONDS):
        self._key = secrets.token_bytes(32)
        # the engine's approval files (vyapar_operator.approval) are signed with a key that, like this one, lives only
        # in this process's memory: an approval file from any other process is refused by the engine
        import sys
        from . import config
        if config.AUTOMATION_DIR not in sys.path:
            sys.path.insert(0, config.AUTOMATION_DIR)
        from vyapar_operator import approval as _appr
        _appr.set_session_key(secrets.token_bytes(32))
        self._clock = clock
        self._main = main_thread or threading.main_thread()
        self._seconds = seconds
        self._used: set = set()
        self._requests: dict = {}
        self._lock = threading.Lock()
        self.on_request = None            # UI hook: called with the request dict (any thread)

    # ---- requested by the voice side (any thread): describes exactly what the person is asked to approve
    def request(self, binding: dict, summary: str) -> dict:
        rid = secrets.token_hex(8)
        req = {"request_id": rid, "binding": dict(binding), "summary": summary,
               "expires": self._clock() + self._seconds}
        with self._lock:
            self._requests = {rid: req}          # only ONE open request: a newer one replaces (invalidates) older
        if callable(self.on_request):
            self.on_request(req)
        return req

    def cancel_all(self, why=""):
        with self._lock:
            self._requests.clear()
        if callable(self.on_request):
            self.on_request(None)

    def open_request(self):
        with self._lock:
            return next(iter(self._requests.values()), None)

    # ---- the ONLY way to create an approval: the window's button handler, on the Tk main thread
    def approve(self, request_id: str) -> dict:
        if threading.current_thread() is not self._main:
            raise PermissionError("manual approval can only come from the command window's button")
        with self._lock:
            req = self._requests.pop(request_id, None)
        if req is None:
            raise PermissionError("this approval request is no longer open")
        if self._clock() > req["expires"]:
            raise PermissionError("this approval request expired")
        nonce = secrets.token_hex(12)
        body = {"binding": req["binding"], "nonce": nonce, "approved_at": self._clock(),
                "expires": self._clock() + self._seconds}
        sig = hmac.new(self._key, _canon(body), hashlib.sha256).hexdigest()
        return dict(body, sig=sig)

    # ---- checked by the executor right before the write
    def verify(self, token, binding: dict) -> tuple[bool, str]:
        if not isinstance(token, dict) or not token.get("sig") or not token.get("nonce"):
            return False, "no manual approval"
        body = {k: token.get(k) for k in ("binding", "nonce", "approved_at", "expires")}
        good = hmac.new(self._key, _canon(body), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(good, str(token["sig"])):
            return False, "approval signature invalid"
        with self._lock:                           # check-and-mark is atomic: two concurrent verifies, one wins
            if token["nonce"] in self._used:
                return False, "approval already used"
            if self._clock() > float(token.get("expires") or 0):
                return False, "approval expired"
            if _canon(token["binding"]) != _canon(binding):
                return False, "approval was given for a different operation, record, amount, firm or company"
            self._used.add(token["nonce"])
        return True, "ok"
