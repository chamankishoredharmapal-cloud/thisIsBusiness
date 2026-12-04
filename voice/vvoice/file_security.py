"""Local Windows file hardening and atomic writes for small sensitive state files."""
from __future__ import annotations

import json
import os
import re
import secrets
import stat
import subprocess

_SID_RE = re.compile(r"^S-\d+(?:-\d+)+$")
_SID = None
_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class FileSecurityError(RuntimeError):
    pass


def _run(args, timeout=15):
    kwargs = {"capture_output": True, "text": True, "timeout": timeout, "check": False}
    if os.name == "nt":
        kwargs["creationflags"] = _CREATE_NO_WINDOW
    return subprocess.run(args, **kwargs)


def _current_sid():
    global _SID
    if _SID:
        return _SID
    if os.name != "nt":
        return None
    r = _run(["whoami", "/user", "/fo", "csv", "/nh"])
    if r.returncode != 0:
        raise FileSecurityError("could not determine the current Windows user")
    fields = [x.strip().strip('"') for x in r.stdout.strip().split(",")]
    sid = fields[-1] if fields else ""
    if not _SID_RE.match(sid):
        raise FileSecurityError("could not determine the current Windows user")
    _SID = sid
    return sid


def secure_file(path):
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise FileSecurityError(f"not a file: {os.path.basename(path)}")
    if os.name != "nt":
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        return {"file": os.path.basename(path), "ok": True, "mode": "owner-only"}
    sid = _current_sid()
    r = _run(["icacls", path, "/inheritance:r", "/grant:r", f"*{sid}:(F)", "*S-1-5-18:(F)",
              "*S-1-5-32-544:(F)"])
    if r.returncode != 0:
        raise FileSecurityError(f"could not restrict permissions on {os.path.basename(path)}")
    return {"file": os.path.basename(path), "ok": True, "mode": "owner-system-admin"}


def secure_dir(path):
    """Restrict a directory (and everything later created inside it, by inheritance) to the current user,
    SYSTEM and Administrators."""
    path = os.path.abspath(path)
    os.makedirs(path, exist_ok=True)
    if os.name != "nt":
        os.chmod(path, stat.S_IRWXU)
        return {"dir": os.path.basename(path), "ok": True, "mode": "owner-only"}
    sid = _current_sid()
    r = _run(["icacls", path, "/inheritance:r", "/grant:r", f"*{sid}:(OI)(CI)F", "*S-1-5-18:(OI)(CI)F",
              "*S-1-5-32-544:(OI)(CI)F"])
    if r.returncode != 0:
        raise FileSecurityError(f"could not restrict permissions on {os.path.basename(path)}")
    return {"dir": os.path.basename(path), "ok": True, "mode": "owner-system-admin"}


def permissions_report(path):
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        return {"file": os.path.basename(path), "ok": False, "error": "missing"}
    if os.name != "nt":
        mode = stat.S_IMODE(os.stat(path).st_mode)
        return {"file": os.path.basename(path), "ok": (mode & 0o077) == 0, "mode": oct(mode)}
    r = _run(["icacls", path])
    if r.returncode != 0:
        return {"file": os.path.basename(path), "ok": False, "error": "icacls failed"}
    text = r.stdout.lower()
    broad = [name for name in ("everyone", "authenticated users", "interactive") if name in text]
    return {"file": os.path.basename(path), "ok": not broad, "broad": broad}


def atomic_write_text(path, text, encoding="utf-8", harden=True):
    path = os.path.abspath(path)
    parent = os.path.dirname(path)
    os.makedirs(parent, exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}-{secrets.token_hex(6)}"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = None
    try:
        fd = os.open(tmp, flags, 0o600)
        with os.fdopen(fd, "w", encoding=encoding, newline="") as f:
            fd = None
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if harden:
            secure_file(tmp)
        os.replace(tmp, path)
        if harden:
            secure_file(path)
    except Exception:
        if fd is not None:
            os.close(fd)
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def atomic_write_bytes(path, data: bytes, harden=False):
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}-{secrets.token_hex(6)}"
    try:
        with open(tmp, "xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        if harden:
            secure_file(path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def atomic_write_json(path, value, indent=1, harden=True):
    return atomic_write_text(path, json.dumps(value, indent=indent), harden=harden)


def main(argv=None):
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "status"
    paths = argv[1:]
    if cmd not in ("status", "harden") or (cmd == "harden" and not paths):
        print("usage: python -m vvoice.file_security [status|harden] [FILE ...]")
        return 2
    if cmd == "harden":
        for p in paths:
            secure_file(p)
            print(json.dumps({"file": os.path.basename(p), "ok": True}))
        return 0
    for p in paths:
        print(json.dumps(permissions_report(p)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
