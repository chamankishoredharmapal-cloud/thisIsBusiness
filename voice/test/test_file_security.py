"""Offline tests for local file hardening/atomic writes (temporary files only)."""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _isolation  # noqa: F401,E402  (temporary protected state)
from vvoice import auth as AU  # noqa: E402
from vvoice import config  # noqa: E402
from vvoice import file_security as FS  # noqa: E402

ok = bad = 0
TMP = tempfile.mkdtemp(prefix="vv_file_security_")


def check(name, cond, info=""):
    global ok, bad
    ok += bool(cond)
    bad += not cond
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"   -> {info}"))


try:
    p = os.path.join(TMP, "state.json")
    FS.atomic_write_json(p, {"secret": "value"})
    with open(p, encoding="utf-8") as f:
        check("atomic JSON write keeps the value", json.load(f) == {"secret": "value"})
    check("new sensitive file has restrictive permissions", FS.permissions_report(p)["ok"])
    check("atomic write left no temporary file", not [f for f in os.listdir(TMP) if ".tmp-" in f])

    old = os.path.join(TMP, "auth.json")
    AU.set_password("long-enough", old, iterations=1000)
    check("auth file has restrictive permissions", FS.permissions_report(old)["ok"])
    a = AU.Authenticator(old)
    check("auth still verifies after hardened write", a.verify("long-enough") == (True, "OK"))
    check("auth state file has restrictive permissions",
          FS.permissions_report(os.path.join(TMP, "auth_state.json"))["ok"])

    cfg_path = os.path.join(TMP, "config.json")
    config.save({"company_file": "", "auto_create_items": False}, cfg_path)
    with open(cfg_path, encoding="utf-8") as f:
        check("config save keeps settings", json.load(f)["auto_create_items"] is False)
    check("config file has restrictive permissions", FS.permissions_report(cfg_path)["ok"])

    bad_path = os.path.join(TMP, "missing", "x")
    check("missing parent is created", FS.atomic_write_text(bad_path, "x") == os.path.abspath(bad_path))
    with open(bad_path, encoding="utf-8") as f:
        check("written file is readable", f.read() == "x")
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print(f"{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
