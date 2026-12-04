"""Offline checks on the release allow-list. Does not build or touch release artifacts."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "dev_tools"))
import build_release as B  # noqa: E402

ok = bad = 0


def check(name, cond, info=""):
    global ok, bad
    ok += bool(cond)
    bad += not cond
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"   -> {info}"))


errors = B.preflight()
check("release preflight passes", not errors, errors)
for rel in B.REQUIRED:
    check(f"required module is shippable: {rel}", B.wanted(rel))
for rel in ("NEW_PC_SETUP.md", "README_FIRST.txt", "PRODUCTION_SETUP.md", "SECURITY_POLICY.md", "COMMANDS.md", "BackupCompany.cmd"):
    check(f"required doc/script is shippable: {rel}", B.wanted(rel))
for rel in ("voice/config.json", "voice/auth.json", "voice/auth_state.json", "automation/config/test_guard.json",
            "data/business_index.json", "dashboard/data/current.json", "voice/logs/audit.jsonl",
            "voice/runs/approval.json", "company.vyp", "voice/_removed_whisper/asr.py"):
    check(f"local/sensitive path is excluded: {rel}", not B.wanted(rel))

print(f"{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
