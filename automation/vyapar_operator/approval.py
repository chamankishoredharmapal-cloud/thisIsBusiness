"""Explicit human approval for MASTER-DATA creation (party / item). Separate from sales: sales still have NO
approval path (ApprovalToken in safety_guard cannot be constructed) and stop at READY_FOR_APPROVAL.

An approval file is written by the voice UI only when the human says "approve" or clicks Approve while the exact
preview is on screen. It binds: kind + request fingerprint + preview fingerprint (what Vyapar's form showed),
is valid for a short time, and can be used once (renamed to *.used).
"""
from __future__ import annotations

import hashlib
import json
import os
import time

from .safety_guard import AutomationStop

MAX_AGE_S = 180
_KEY = object()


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
    rec = {"kind": kind, "request_fp": fingerprint(request), "preview_fp": preview_fp, "approved_at": time.time(),
           "source": source, "nonce": os.urandom(8).hex()}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=2)
    return path


def verify(path: str, kind: str, request: dict) -> MasterApproval:
    if not path or not os.path.exists(path):
        raise AutomationStop("APPROVAL_MISSING", "no approval file - nothing will be created")
    if os.path.exists(path + ".used"):
        raise AutomationStop("APPROVAL_USED", "this approval was already used")
    with open(path, encoding="utf-8") as f:
        rec = json.load(f)
    if rec.get("kind") != kind:
        raise AutomationStop("APPROVAL_INVALID", f"approval is for '{rec.get('kind')}', not '{kind}'")
    if rec.get("request_fp") != fingerprint(request):
        raise AutomationStop("APPROVAL_INVALID", "approval was given for different details")
    age = time.time() - float(rec.get("approved_at", 0))
    if not 0 <= age <= MAX_AGE_S:
        raise AutomationStop("APPROVAL_EXPIRED", f"approval is {int(age)} s old (limit {MAX_AGE_S} s) - approve again")
    return MasterApproval(kind, rec["request_fp"], rec["preview_fp"], rec.get("source", "?"), _key=_KEY)


def consume(path: str):
    os.replace(path, path + ".used")
