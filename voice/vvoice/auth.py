"""Password authentication for AUTH_CONFIRM operations (e.g. DELETE_BILL).

* Only a salted PBKDF2-HMAC-SHA256 hash is stored (voice\\auth.json, LOCAL to this computer, never shipped, ignored by
  git). The plaintext password is never written, logged, returned or kept after verify() returns.
* The password is typed by hand into the command window's password box - never taken from a voice transcript.
* Lockout: after MAX_FAILURES wrong passwords in a row, verification is refused for LOCK_SECONDS.

Set or change the password:   SetPassword.cmd   (= voice\\.venv\\Scripts\\python.exe -m vvoice.auth set)

C01 (2026-12-01): the hash record and the lockout state are MAC'd with the DPAPI-protected per-user key
(protected_state.py). A copied, replaced or hand-edited auth.json is TAMPERED (refused); an edited or deleted
auth_state.json locks the password for LOCK_SECONDS instead of clearing the lockout; an existing password can only be
replaced by someone who types the current one. Forgotten password: delete auth.json by hand, then SetPassword.cmd
(audited). A same-Windows-user process can still do that - see SECURITY_POLICY.md section 5.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time

from . import config
from . import file_security as FS
from . import protected_state as PS

AUTH_FILE = os.path.join(config.VOICE_DIR, "auth.json")
ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 600_000
MIN_LENGTH = 6
MAX_FAILURES = 5
LOCK_SECONDS = 300


def _derive(password: str, salt: bytes, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)


_BODY = ("version", "algorithm", "iterations", "salt", "hash", "set_at")


def _state_path_for(path: str) -> str:
    return path[:-len(".json")] + "_state.json" if path.endswith(".json") else path + ".state"


def _raw(path: str | None = None) -> dict | None:
    p = path or AUTH_FILE
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            rec = json.load(f)
        if not isinstance(rec, dict) or rec.get("algorithm") != ALGORITHM or not rec.get("salt") or not rec.get("hash"):
            return {"_malformed": True}
        return rec
    except Exception:
        return {"_malformed": True}


def status(path: str | None = None) -> str:
    """NOT_CONFIGURED | OK | LEGACY (pre-C01 file without a MAC) | TAMPERED (edited, replaced, copied, malformed)."""
    rec = _raw(path)
    if rec is None:
        return "NOT_CONFIGURED"
    if rec.get("_malformed"):
        return "TAMPERED"
    if "mac" not in rec:
        return "LEGACY"
    body = {k: rec.get(k) for k in _BODY}
    return "OK" if PS.mac_ok("auth-record", [os.path.normcase(os.path.abspath(path or AUTH_FILE)), body],
                             rec.get("mac")) else "TAMPERED"


def _hash_ok(rec: dict, password) -> bool:
    if not isinstance(password, str) or not password:
        return False
    got = _derive(password, bytes.fromhex(rec["salt"]), int(rec["iterations"]))
    return hmac.compare_digest(got, bytes.fromhex(rec["hash"]))


def set_password(password: str, path: str | None = None, iterations: int = ITERATIONS, current: str | None = None) -> None:
    """Set the password. Replacing an existing one needs the CURRENT password (a legacy file is migrated the same
    way). A tampered file is never overwritten here: a person must delete it by hand first."""
    if not isinstance(password, str) or len(password) < MIN_LENGTH:
        raise ValueError(f"The password must have at least {MIN_LENGTH} characters.")
    if password.strip() != password:
        raise ValueError("The password must not start or end with a space.")
    path = os.path.abspath(path or AUTH_FILE)
    st = status(path)
    if st == "TAMPERED":
        raise PermissionError("The existing password file was changed or copied from elsewhere. Delete it by hand "
                              "first if you really want to set a new password.")
    if st in ("OK", "LEGACY") and not _hash_ok(_raw(path), current):
        raise PermissionError("A password is already set. Type the current password to change it.")
    salt = secrets.token_bytes(16)
    body = {"version": 2, "algorithm": ALGORITHM, "iterations": int(iterations), "salt": salt.hex(),
            "hash": _derive(password, salt, iterations).hex(), "set_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    rec = dict(body, mac=PS.mac("auth-record", [os.path.normcase(path), body]))
    FS.atomic_write_json(path, rec, indent=1)
    _write_state(path, 0, 0.0)


def _load(path: str | None = None) -> dict | None:
    """The hash record, only when it is intact and bound to this account/PC."""
    return _raw(path) if status(path) == "OK" else None


def is_configured(path: str | None = None) -> bool:
    return _load(path) is not None


def check(password: str, path: str | None = None) -> bool:
    """Constant-time comparison against the stored hash. False when no (intact) password is set."""
    rec = _load(path)
    if rec is None:
        return False
    return _hash_ok(rec, password)


def _state_body(path: str, failures: int, locked_until: float) -> dict:
    rec = _raw(path) or {}
    return {"auth": os.path.normcase(os.path.abspath(path)), "salt": rec.get("salt"), "failures": int(failures),
            "locked_until": float(locked_until)}


def _write_state(path: str, failures: int, locked_until: float):
    body = _state_body(path, failures, locked_until)
    FS.atomic_write_json(_state_path_for(path), {"failures": body["failures"], "locked_until": body["locked_until"],
                                                 "mac": PS.mac("auth-state", body)})


def _read_state(path: str):
    """(failures, locked_until) or None when the state file is missing, edited or belongs to another password."""
    try:
        with open(_state_path_for(path), encoding="utf-8") as f:
            st = json.load(f)
        body = _state_body(path, st.get("failures", 0), st.get("locked_until", 0.0))
        if PS.mac_ok("auth-state", body, st.get("mac")):
            return body["failures"], body["locked_until"]
    except Exception:
        pass
    return None


class Authenticator:
    """Stateful wrapper with lockout. verify() -> (ok, code): code in OK | WRONG | NOT_CONFIGURED | LOCKED | EMPTY.
    Phase 2.5: the failure count and lock survive a restart (auth_state.json next to the hash file), so closing and
    reopening the window does not reset the rate limit. (A local administrator can still delete that file - see
    SECURITY_POLICY.md.)"""

    def __init__(self, path: str | None = None, clock=time.time):
        self.path = path
        self.clock = clock
        self.failures = 0
        self.locked_until = 0.0
        self.tamper = None
        self._load_state()

    def _p(self):
        return os.path.abspath(self.path or AUTH_FILE)

    def _load_state(self):
        """A missing, edited or foreign state file never clears a lockout: it LOCKS (fail closed)."""
        if not is_configured(self.path):
            return
        st = _read_state(self._p())
        if st is None:
            self.tamper = "the lockout state was missing or changed"
            self.failures, self.locked_until = 0, self.clock() + LOCK_SECONDS
            self._save_state()
        else:
            self.failures, self.locked_until = st

    def _save_state(self):
        try:
            _write_state(self._p(), self.failures, self.locked_until)
        except Exception:
            pass

    def configured(self) -> bool:
        return is_configured(self.path)

    def state(self) -> str:
        return status(self.path)

    def locked(self) -> bool:
        if is_configured(self.path):
            st = _read_state(self._p())
            if st is None:                       # changed under us since start-up
                self._load_state()
            elif st[1] > self.locked_until:
                self.failures, self.locked_until = st
        return self.clock() < self.locked_until

    def verify(self, password: str) -> tuple[bool, str]:
        st = status(self.path)
        if st == "TAMPERED":
            return False, "TAMPERED"
        if st == "LEGACY":
            return False, "LEGACY"
        if not self.configured():
            return False, "NOT_CONFIGURED"
        if self.locked():
            return False, "LOCKED"
        if not password:
            return False, "EMPTY"
        if check(password, self.path):
            self.failures = 0
            self._save_state()
            return True, "OK"
        self.failures += 1
        if self.failures >= MAX_FAILURES:
            self.failures = 0
            self.locked_until = self.clock() + LOCK_SECONDS
            self._save_state()
            return False, "LOCKED"
        self._save_state()
        return False, "WRONG"


def main(argv=None):
    import getpass
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "status"
    if cmd == "status":
        st = status()
        print("Password for sensitive operations:", {"OK": "SET", "NOT_CONFIGURED": "NOT SET (run SetPassword.cmd)",
              "LEGACY": "SET (old format: run SetPassword.cmd once to protect it)",
              "TAMPERED": "REFUSED - the password file was changed or copied (see SECURITY_POLICY.md)"}[st])
        return 0
    if cmd == "set":
        print("Set the password for sensitive voice operations (for example deleting a bill).")
        print(f"At least {MIN_LENGTH} characters. It is stored only as a salted hash on this computer.")
        st = status()
        if st == "TAMPERED":
            print("The existing password file was changed or copied from elsewhere. Nothing changed.")
            print("If you are sure, delete voice\\auth.json and voice\\auth_state.json by hand, then run this again.")
            return 2
        cur = getpass.getpass("Current password: ") if st in ("OK", "LEGACY") else None
        a = getpass.getpass("New password: ")
        b = getpass.getpass("Type it again: ")
        if a != b:
            print("The two passwords are different. Nothing changed.")
            return 2
        try:
            set_password(a, current=cur)
        except (ValueError, PermissionError) as e:
            print(e, "Nothing changed.")
            return 2
        try:
            from .audit import AuditLog
            AuditLog().record("password_set", result="OK", replaced=st in ("OK", "LEGACY"))
        except Exception:
            pass
        print("Password set.")
        return 0
    print("usage: python -m vvoice.auth [status|set]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
