"""Protected integrity state (C01, 2026-12-01): a per-user key and integrity anchors kept OUTSIDE the project folder.

* State directory: %LOCALAPPDATA%\\VyaparDOC\\state (override with VV_STATE_DIR; tests always use a temp folder).
  Deleting or truncating files in the project folder therefore does not delete the anchors that describe them.
* Key: 32 random bytes protected with Windows DPAPI (CryptProtectData, current-user scope). A copied state folder,
  auth file or anchor is useless on another Windows account or PC. If the key cannot be read, every check that
  needs it FAILS CLOSED.
* Anchor of an append-only log (audit log, operation journal): {count, link} where link is a rolling SHA-256 over
  every raw line, MAC'd with the key. Any edit, removed line, truncation or deletion of the log no longer matches.
  Updates are two-phase (pending -> append -> commit), so a crash between the append and the anchor update is not
  mistaken for tampering.

Limitation (SECURITY_POLICY.md section 5): software running as the same Windows user can call DPAPI too and could
rewrite a log AND its anchor consistently. This detects edits, truncation, deletion, replacement and copying; it does
not stop a compromised or administrator process.
"""
from __future__ import annotations

import ctypes
import hashlib
import hmac
import json
import os
import secrets
import threading

from . import file_security as FS

GENESIS = "0" * 64
_lock = threading.RLock()
_key_cache: dict = {}


def state_dir() -> str:
    d = os.environ.get("VV_STATE_DIR") or os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "VyaparDOC", "state")
    return os.path.abspath(d)


class StateError(Exception):
    """Integrity state cannot be established: callers must fail closed."""


# ---------------------------------------------------------------- DPAPI
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    src = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = _Blob()
    entropy_raw = b"VyaparDOC-protected-state-v1"
    ebuf = ctypes.create_string_buffer(entropy_raw, len(entropy_raw))
    ent = _Blob(len(entropy_raw), ctypes.cast(ebuf, ctypes.POINTER(ctypes.c_char)))
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, ctypes.byref(ent), None, None, 0x1, ctypes.byref(out)):   # 0x1 = no UI
        raise StateError("Windows DPAPI refused the protected key")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def key() -> bytes:
    """The per-user integrity key. Created once (first run); afterwards a missing/unreadable key is an error."""
    d = state_dir()
    with _lock:
        if d in _key_cache:
            return _key_cache[d]
        path = os.path.join(d, "key.dpapi")
        marker = os.path.join(d, "key.created")
        if os.path.exists(path):
            try:
                with open(path, "rb") as f:
                    k = _dpapi(f.read(), protect=False)
            except (OSError, StateError) as e:
                raise StateError(f"the integrity key can't be read ({e})") from e
            if len(k) != 32:
                raise StateError("the integrity key is malformed")
        elif os.path.exists(marker):
            raise StateError("the integrity key was deleted")
        else:
            os.makedirs(d, exist_ok=True)
            FS.secure_dir(d)                    # files created inside inherit owner/SYSTEM/Administrators only
            k = secrets.token_bytes(32)
            FS.atomic_write_bytes(path, _dpapi(k, protect=True))
            FS.atomic_write_bytes(marker, b"1")
        _key_cache[d] = k
        return k


def mac(purpose: str, obj) -> str:
    body = json.dumps([purpose, obj], sort_keys=True, default=str, ensure_ascii=False).encode("utf-8")
    return hmac.new(key(), body, hashlib.sha256).hexdigest()


def mac_ok(purpose: str, obj, tag) -> bool:
    try:
        return isinstance(tag, str) and hmac.compare_digest(mac(purpose, obj), tag)
    except StateError:
        return False


# ---------------------------------------------------------------- anchors for append-only logs
def _link(prev: str, line: bytes) -> str:
    return hashlib.sha256(prev.encode("ascii") + line.rstrip(b"\r\n")).hexdigest()


def scan(path: str) -> tuple[int, str]:
    """(number of non-empty lines, rolling link) of a log file. A missing file is (0, GENESIS)."""
    n, link = 0, GENESIS
    if os.path.exists(path):
        with open(path, "rb") as f:
            for line in f:
                if line.strip():
                    n += 1
                    link = _link(link, line)
    return n, link


def next_link(prev: str, line_text: str) -> str:
    return _link(prev, line_text.encode("utf-8"))


class Anchor:
    """The protected anchor of one append-only log file, stored in the state directory under a name derived from
    the log's absolute path (so a copied log elsewhere has no anchor)."""

    def __init__(self, log_path: str, purpose: str):
        self.log_path = os.path.abspath(log_path)
        self.purpose = purpose
        h = hashlib.sha256(os.path.normcase(self.log_path).encode("utf-8")).hexdigest()[:24]
        self.path = os.path.join(state_dir(), "anchors", f"{purpose}-{h}.json")

    def _load(self):
        if not os.path.exists(self.path):
            return None
        try:
            with open(self.path, encoding="utf-8") as f:
                rec = json.load(f)
        except (OSError, ValueError):
            raise StateError("the integrity anchor is unreadable")
        body = {k: rec.get(k) for k in ("log", "count", "link", "pending")}
        if not mac_ok(self.purpose, body, rec.get("mac")):
            raise StateError("the integrity anchor was changed or comes from another account/PC")
        if os.path.normcase(str(rec.get("log"))) != os.path.normcase(self.log_path):
            raise StateError("the integrity anchor belongs to another file")
        return rec

    def _save(self, count: int, link: str, pending=None):
        body = {"log": self.log_path, "count": count, "link": link, "pending": pending}
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        FS.atomic_write_json(self.path, dict(body, mac=mac(self.purpose, body)), harden=False)

    def exists(self) -> bool:
        return os.path.exists(self.path)

    def check(self) -> tuple[bool, str]:
        """(True, '') when the log matches its anchor. Fresh state (no log, no anchor) is consistent; a log without
        an anchor is NOT (fail closed until a person adopts it)."""
        try:
            rec = self._load()
        except StateError as e:
            return False, str(e)
        n, link = scan(self.log_path)
        if rec is None:
            if n == 0 and not os.path.exists(self.log_path):
                try:
                    key()
                except StateError as e:
                    return False, str(e)
                return True, ""
            return False, f"the {self.purpose} has no integrity anchor (run: python -m vvoice.integrity adopt)"
        if n == rec["count"] and link == rec["link"]:
            return True, ""
        p = rec.get("pending") or {}
        if p and n == p.get("count") and link == p.get("link"):
            return True, ""
        if not os.path.exists(self.log_path):
            return False, f"the {self.purpose} file was deleted ({rec['count']} records expected)"
        if n < rec["count"]:
            return False, f"the {self.purpose} was truncated ({n} of {rec['count']} records)"
        return False, f"the {self.purpose} was changed (records do not match the integrity anchor)"

    def append(self, line_text: str, write_line) -> None:
        """Two-phase append. write_line() appends line_text to the log. If the log does not match the anchor,
        the line is STILL written (evidence is never dropped) but the anchor is not moved: the mismatch stays."""
        with _lock:
            ok, _ = self.check()
            if not ok:
                write_line()
                return
            n, link = scan(self.log_path)
            new = {"count": n + 1, "link": next_link(link, line_text)}
            self._save(n, link, pending=new)
            write_line()
            self._save(new["count"], new["link"])

    def adopt(self) -> tuple[int, str]:
        """A person accepts the log as it is now (first run after an upgrade, or after checking a reported
        problem). Never automatic."""
        with _lock:
            n, link = scan(self.log_path)
            self._save(n, link)
            return n, link
