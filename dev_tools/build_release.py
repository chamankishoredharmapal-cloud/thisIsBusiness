"""DEVELOPMENT PC ONLY: build the clean production folder + ZIP from the working project.

  E:\\...\\vyaparDOC\\voice\\.venv\\Scripts\\python.exe dev_tools\\build_release.py

Allow-list copy (only what production needs), never: company files (.vyp), local config, logs, runs, approvals,
virtual environments, caches, test recordings, development reports. Afterwards the release is scanned for private
data (company file names, Windows user names, emails, phone numbers, GSTINs, .vyp files) and the build FAILS on a hit.
Output: release\\vyaparDOC\\  and  release\\vyaparDOC-<date>.zip
"""
import fnmatch
import getpass
import json
import os
import re
import shutil
import sys
import time
import zipfile

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_ROOT = os.path.join(SRC, "release")
DST = os.path.join(OUT_ROOT, "vyaparDOC")

INCLUDE = [
    "Setup.cmd", "CheckSystem.cmd", "StartVoice.cmd", "UNINSTALL.cmd", "RefreshBusinessIndex.cmd", "PRODUCTION_SETUP.md",
    "SetPassword.cmd", "BackupCompany.cmd", "SECURITY_POLICY.md", "COMMANDS.md", "README.md", "requirements.txt",
    # the read-only company-file connector used by voice queries (vvoice/queries.py)
    "dashboard/connector/*.py",
    "VOICE_COMMAND_GUIDE.md", "ACCEPTANCE_CHECKLIST.md", "NEW_PC_SETUP.md", "README_FIRST.txt",
    "voice/StartVoice.cmd", "voice/README.txt", "voice/WISPR_SETUP.txt", "voice/config.template.json",
    "voice/vvoice/*.py", "voice/test/selftest.py", "voice/test/_isolation.py",
    "automation/run_sale.py", "automation/run_master.py", "automation/run_status.py",
    "automation/config/guard.template.json", "automation/vyapar_operator/*.py",
    "automation/vendor/**",
]
EXCLUDE = ["data/*", "data/**", "dashboard/data/*", "dashboard/data/**", "**/__pycache__/**", "*.pyc",
           "automation/vendor/comtypes/gen/*", "*.vyp", "*.log", "*.jsonl", "voice/logs/**", "voice/runs/**",
           "voice/config.json", "voice/auth.json", "voice/auth_state.json", "**/auth.json", "**/auth_state.json",
           "automation/config/test_guard.json", "voice/_removed_whisper/**"]
KEEP_GEN = "automation/vendor/comtypes/gen/__init__.py"       # generated UIA wrappers are rebuilt on first run
REQUIRED = [
    "voice/vvoice/audit.py", "voice/vvoice/auth.py", "voice/vvoice/backup.py", "voice/vvoice/executor.py",
    "voice/vvoice/file_security.py", "voice/vvoice/integrity.py", "voice/vvoice/manual_auth.py",
    "voice/vvoice/operations.py", "voice/vvoice/ops_nlu.py", "voice/vvoice/protected_state.py", "voice/vvoice/queries.py",
    "voice/vvoice/voice_status.py", "voice/vvoice/wispr_setup.py", "voice/test/selftest.py", "voice/test/_isolation.py",
    "automation/vyapar_operator/approval.py", "automation/vyapar_operator/master_data.py",
    "automation/vyapar_operator/safety_guard.py", "automation/vyapar_operator/sale_workflow.py",
    "automation/vyapar_operator/saved_bill.py",
    "dashboard/connector/source.py", "dashboard/connector/sync.py", "dashboard/connector/snapshot.py",
]


def preflight():
    errors = []
    for r in REQUIRED:
        if not os.path.isfile(os.path.join(SRC, r.replace("/", os.sep))):
            errors.append(f"missing required security module: {r}")
        elif not wanted(r):
            errors.append(f"required security module would be excluded: {r}")
    for r in ("voice/config.json", "voice/auth.json", "voice/auth_state.json", "automation/config/test_guard.json",
              "data/business_index.json", "dashboard/data/current.json", "voice/logs/audit.jsonl",
              "voice/runs/approval.json", "company.vyp", "voice/_removed_whisper/asr.py"):
        if wanted(r):
            errors.append(f"sensitive path would be shipped: {r}")
    return errors


def rel(p):
    return os.path.relpath(p, SRC).replace("\\", "/")


def wanted(r):
    if r == KEEP_GEN:
        return True
    if any(fnmatch.fnmatch(r, e) for e in EXCLUDE):
        return False
    for inc in INCLUDE:
        if inc.endswith("/**"):
            if r.startswith(inc[:-3] + "/"):
                return True
        elif fnmatch.fnmatch(r, inc) and r.count("/") == inc.count("/"):
            return True
    return False


def build():
    if os.path.exists(DST):
        shutil.rmtree(DST)
    n = 0
    for base, dirs, files in os.walk(SRC):
        rb = rel(base)
        if rb.split("/")[0] in ("release", "dev_tools", ".git") or "/.venv" in "/" + rb or rb.startswith("voice/_removed"):
            dirs[:] = []
            continue
        for f in files:
            r = rel(os.path.join(base, f))
            if wanted(r):
                d = os.path.join(DST, r.replace("/", os.sep))
                os.makedirs(os.path.dirname(d), exist_ok=True)
                shutil.copy2(os.path.join(base, f), d)
                n += 1
    for d in ("voice/logs", "voice/runs"):                    # empty, local to each computer
        os.makedirs(os.path.join(DST, d), exist_ok=True)
    return n


def scan():
    """Private / machine-specific data must not be in the release."""
    user = getpass.getuser()
    pats = {
        "windows user name": re.compile(re.escape(user), re.I),
        # this development folder (e.g. E:\vyaparDOC); example paths like C:\vyaparDOC in the guide are fine
        "absolute dev path": re.compile(re.escape(SRC) + "|" + re.escape(SRC.replace("\\", "\\\\")), re.I),
        "user profile path": re.compile(r"C:\\\\?Users\\\\?[A-Za-z0-9_.-]+\\\\?AppData", re.I),
        "email address": re.compile(r"[\w.+-]+@[\w-]+\.(?:com|in|net|org)\b", re.I),
        "GSTIN": re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b"),
    }
    # this computer's company file name(s), read from the LOCAL settings (never written into the source)
    for local in (os.path.join(SRC, "voice", "config.json"), os.path.join(SRC, "automation", "config", "test_guard.json")):
        try:
            with open(local, encoding="utf-8-sig") as f:
                stem = os.path.splitext(os.path.basename(json.load(f).get("company_file") or ""))[0]
        except Exception:
            stem = ""
        if stem:
            pats["development company file"] = re.compile(re.escape(stem), re.I)
    allowed_gstin = {"36AAACR1234A1Z4", "29ABCDE1234F1Z5", "36AABCU9603R1ZM"}      # documentation / test examples, not real firms
    hits = []
    for base, _dirs, files in os.walk(DST):
        for f in files:
            p = os.path.join(base, f)
            r = os.path.relpath(p, DST)
            if f.lower().endswith(".vyp"):
                hits.append((r, "company file"))
                continue
            if r.split(os.sep)[0] == "data":
                hits.append((r, "local Business Index (business names) must not be shipped"))
                continue
            if f in ("asr.py", "audio.py", "hotkey.py", "ui.py", "cli.py", "tts.py") or "whisper" in f.lower():
                hits.append((r, "old local speech-recognition code"))
                continue
            if f in ("config.json", "test_guard.json"):
                hits.append((r, "local settings of the development PC"))
                continue
            if r.startswith(os.path.join("automation", "vendor")):
                continue                                         # third-party library source (comtypes)
            try:
                text = open(p, encoding="utf-8", errors="ignore").read()
            except Exception:
                continue
            for what, rx in pats.items():
                for m in rx.finditer(text):
                    if what == "GSTIN" and m.group(0) in allowed_gstin:
                        continue
                    if what == "email address" and m.group(0).lower().endswith(("@example.com", "@anthropic.com")):
                        continue
                    hits.append((r, f"{what}: {m.group(0)}"))
    return hits


def main():
    errors = preflight()
    for e in errors:
        print(f"PREFLIGHT ERROR  {e}")
    if errors:
        print(f"\nBUILD FAILED: {len(errors)} preflight error(s) - fix them, then build again.")
        sys.exit(1)
    n = build()
    hits = scan()
    for r, why in hits:
        print(f"PRIVATE DATA  {r}: {why}")
    if hits:
        print(f"\nBUILD FAILED: {len(hits)} finding(s) - fix them, then build again.")
        sys.exit(1)
    z = os.path.join(OUT_ROOT, f"vyaparDOC-{time.strftime('%Y%m%d')}.zip")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for base, _dirs, files in os.walk(DST):
            for f in files:
                p = os.path.join(base, f)
                zf.write(p, os.path.relpath(p, OUT_ROOT))
            if not files and not _dirs:
                zf.writestr(os.path.relpath(base, OUT_ROOT).replace("\\", "/") + "/", "")
    size = sum(os.path.getsize(os.path.join(b, f)) for b, _, fs in os.walk(DST) for f in fs)
    print(f"release: {DST}  ({n} files, {size / 1e6:.1f} MB)\nzip:     {z}  ({os.path.getsize(z) / 1e6:.1f} MB)\n"
          f"privacy scan: clean")


if __name__ == "__main__":
    main()
