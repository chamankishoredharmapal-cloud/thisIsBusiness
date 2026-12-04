"""Explicit human approval for MASTER-DATA creation (party / item). Separate from sales: sales still have NO
approval path (ApprovalToken in safety_guard cannot be constructed) and stop at READY_FOR_APPROVAL.

An approval file is written by the voice UI only when the human says "approve" or clicks Approve while the exact
preview is on screen. It binds: kind + request fingerprint + preview fingerprint (what Vyapar's form showed),
is valid for a short time, and can be used once.

Single use (C01, 2026-12-01): every approval carries a random nonce. verify() RESERVES the nonce atomically
(exclusive file creation in the protected state directory) before it returns an approval, so a byte-for-byte copy
of the file, a second concurrent verify, another process or a restarted window cannot use the same approval again.
The original path is additionally renamed to *.used by consume().
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time

from .safety_guard import AutomationStop

MAX_AGE_S = 180
_KEY = object()
# Phase 2.5 (2026-12-01): approval files are HMAC-signed with a key that exists ONLY in the memory of the running
# command window (set_session_key at start-up, never written to disk). A file written by any other process - a
# forged file, the run_master.py CLI, an old session - has no valid signature and creates nothing.
_SESSION_KEY: bytes | None = None


_NONCE_RE = re.compile(r"^[0-9a-f]{16,64}$")
NONCE_KEEP_S = 7 * 24 * 3600


def nonce_dir() -> str:
    """Used approval nonces live in the protected state directory (outside the project folder), shared by every
    process of this Windows user. VV_STATE_DIR overrides it (tests)."""
    d = os.environ.get("VV_STATE_DIR") or os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "VyaparDOC", "state")
    return os.path.join(os.path.abspath(d), "approval-nonces")


def _reserve_nonce(nonce) -> None:
    """Atomic, cross-thread and cross-process: exactly one caller can create the marker for a nonce."""
    if not isinstance(nonce, str) or not _NONCE_RE.match(nonce):
        raise AutomationStop("APPROVAL_INVALID", "approval has no valid single-use nonce")
    d = nonce_dir()
    try:
        os.makedirs(d, exist_ok=True)
        fd = os.open(os.path.join(d, nonce), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise AutomationStop("APPROVAL_USED", "this approval was already used")
    except OSError as e:
        raise AutomationStop("APPROVAL_INVALID", f"the approval can't be reserved ({e}) - nothing will be created")
    os.write(fd, str(time.time()).encode())
    os.close(fd)
    _prune(d)


def _prune(d):
    """Markers older than NONCE_KEEP_S belong to approvals that expired long ago (verify() refuses them by age)."""
    try:
        now = time.time()
        for name in os.listdir(d):
            p = os.path.join(d, name)
            if now - os.path.getmtime(p) > NONCE_KEEP_S:
                os.remove(p)
    except OSError:
        pass


def set_session_key(key: bytes | None):
    global _SESSION_KEY
    _SESSION_KEY = key


def _sign(rec: dict) -> str:
    import hmac
    body = {k: v for k, v in rec.items() if k != "sig"}
    return hmac.new(_SESSION_KEY, json.dumps(body, sort_keys=True, default=str).encode(), hashlib.sha256).hexdigest()


def sign(rec: dict) -> dict:
    if not _SESSION_KEY:
        raise AutomationStop("APPROVAL_UNSIGNED", "no session key: approvals can only be made in the command window")
    return dict(rec, sig=_sign(rec))


def fingerprint(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


class MasterApproval:
    """Proof that a human approved creating exactly this record. Only verify() can build one."""

    def __init__(self, kind: str, request_fp: str, preview_fp: str, source: str, _key=None):
        if _key is not _KEY:
            raise AutomationStop("APPROVAL_INVALID", "approvals can only come from a verified approval file")
        self.kind, self.request_fp, self.preview_fp, self.source = kind, request_fp, preview_fp, source


def write(path: str, kind: str, request: dict, preview_fp: str, source: str) -> str:
    """Called by the UI at the moment the human approves."""
    rec = sign({"kind": kind, "request_fp": fingerprint(request), "preview_fp": preview_fp, "approved_at": time.time(),
                "source": source, "nonce": os.urandom(16).hex()})
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=2)
    return path


def verify(path: str, kind: str, request: dict) -> MasterApproval:
    if path and os.path.exists(path + ".used"):
        raise AutomationStop("APPROVAL_USED", "this approval was already used")
    if not path or not os.path.exists(path):
        raise AutomationStop("APPROVAL_MISSING", "no approval file - nothing will be created")
    with open(path, encoding="utf-8") as f:
        rec = json.load(f)
    import hmac
    if not _SESSION_KEY or not rec.get("sig") or not hmac.compare_digest(_sign(rec), str(rec["sig"])):
        raise AutomationStop("APPROVAL_UNSIGNED", "approval file is not signed by this command window - nothing "
                                                  "will be created")
    if rec.get("kind") != kind:
        raise AutomationStop("APPROVAL_INVALID", f"approval is for '{rec.get('kind')}', not '{kind}'")
    if rec.get("request_fp") != fingerprint(request):
        raise AutomationStop("APPROVAL_INVALID", "approval was given for different details")
    age = time.time() - float(rec.get("approved_at", 0))
    if not 0 <= age <= MAX_AGE_S:
        raise AutomationStop("APPROVAL_EXPIRED", f"approval is {int(age)} s old (limit {MAX_AGE_S} s) - approve again")
    _reserve_nonce(rec.get("nonce"))           # last check: only a fully valid approval consumes its nonce
    return MasterApproval(kind, rec["request_fp"], rec["preview_fp"], rec.get("source", "?"), _key=_KEY)


def consume(path: str):
    os.replace(path, path + ".used")


# ---- saved-bill approvals (C06): the exact bill + money values a person approved with password + CONFIRM -------
def payment_request(target: dict, amount, payment_type: str) -> dict:
    """What a PAYMENT approval binds: one Payment-In of `amount` against exactly this saved bill."""
    return {"sale_id": int(target["sale_id"]), "invoice_no": str(target["invoice_no"]), "firm": target["firm"],
            "customer": target.get("customer"), "total": round(float(target["total"]), 2),
            "balance_before": round(float(target["balance"]), 2), "amount": round(float(amount), 2),
            "payment_type": payment_type}


def delete_request(target: dict) -> dict:
    """What a DELETE approval binds: exactly this saved bill with no payment received."""
    return {"sale_id": int(target["sale_id"]), "invoice_no": str(target["invoice_no"]), "firm": target["firm"],
            "customer": target.get("customer"), "total": round(float(target["total"]), 2),
            "date": target.get("date"), "paid": round(float(target["paid"]), 2)}
