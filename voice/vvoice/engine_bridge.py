"""Hands a validated invoice to the EXISTING tested automation engine (automation\\run_sale.py) and streams its
progress. The engine does all Vyapar input, all exact-match checks, the firm guard, the independent total check,
and stops at READY_FOR_APPROVAL. It never saves."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

from . import config


def run(invoice: dict, on_line=None) -> dict:
    os.makedirs(config.RUNS_DIR, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    inv_path = os.path.join(config.RUNS_DIR, f"invoice-{stamp}.json")
    res_path = os.path.join(config.RUNS_DIR, f"result-{stamp}.json")
    with open(inv_path, "w", encoding="utf-8") as f:
        json.dump(invoice, f, indent=2)
    cmd = [sys.executable.replace("pythonw.exe", "python.exe"), "-X", "utf8",
           os.path.join(config.AUTOMATION_DIR, "run_sale.py"), inv_path, "--debug", "--result", res_path]
    p = subprocess.Popen(cmd, cwd=config.AUTOMATION_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace", creationflags=0x08000000)
    for line in p.stdout:
        if on_line:
            on_line(line.rstrip())
    p.wait()
    if os.path.exists(res_path):
        with open(res_path, encoding="utf-8") as f:
            res = json.load(f)
    else:
        res = {"final_state": "FAILED", "error": {"code": "ENGINE_DID_NOT_RUN", "detail": f"exit code {p.returncode}"}}
    res["invoice_file"] = inv_path
    res["exit_code"] = p.returncode
    return res


def run_master(op: str, kind: str, spec_path: str | None = None, approval: str | None = None, on_line=None) -> dict:
    """Party/item creation through automation\run_master.py (prepare = fill, NOT saved; commit needs approval)."""
    os.makedirs(config.RUNS_DIR, exist_ok=True)
    res_path = os.path.join(config.RUNS_DIR, f"master-{op}-{kind}-{time.strftime('%Y%m%d-%H%M%S')}.json")
    cmd = [sys.executable.replace("pythonw.exe", "python.exe"), "-X", "utf8",
           os.path.join(config.AUTOMATION_DIR, "run_master.py"), op, kind]
    if spec_path:
        cmd.append(spec_path)
    if approval:
        cmd += ["--approval", approval]
    cmd += ["--result", res_path]
    p = subprocess.Popen(cmd, cwd=config.AUTOMATION_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace", creationflags=0x08000000)
    for line in p.stdout:
        if on_line:
            on_line(line.rstrip())
    p.wait()
    if os.path.exists(res_path):
        with open(res_path, encoding="utf-8") as f:
            return json.load(f)
    return {"state": "FAILED", "error": {"code": "ENGINE_DID_NOT_RUN", "detail": f"exit code {p.returncode}"}}


def write_spec(kind: str, spec: dict) -> str:
    os.makedirs(config.RUNS_DIR, exist_ok=True)
    path = os.path.join(config.RUNS_DIR, f"{kind}-spec-{time.strftime('%Y%m%d-%H%M%S')}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(spec, f, indent=2)
    return path


def write_approval(kind: str, request_fp: str, preview_fp: str, source: str) -> str:
    """Written ONLY at the moment the human says 'approve' / clicks Approve with the Vyapar preview on screen."""
    import sys
    if config.AUTOMATION_DIR not in sys.path:
        sys.path.insert(0, config.AUTOMATION_DIR)
    from vyapar_operator import approval as appr
    os.makedirs(config.RUNS_DIR, exist_ok=True)
    path = os.path.join(config.RUNS_DIR, f"approval-{kind}-{time.strftime('%Y%m%d-%H%M%S')}-{os.urandom(3).hex()}.json")
    rec = appr.sign({"kind": kind, "request_fp": request_fp, "preview_fp": preview_fp, "approved_at": time.time(),
                     "source": source, "nonce": os.urandom(16).hex()})       # unsigned -> refused by approval.verify
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=2)
    return path


def run_status(args: list) -> dict:
    """automation\run_status.py: 'status' / 'check --expected f' (read-only) or 'discard ...' (explicit only)."""
    os.makedirs(config.RUNS_DIR, exist_ok=True)
    res_path = os.path.join(config.RUNS_DIR, f"status-{args[0]}-{time.strftime('%Y%m%d-%H%M%S')}.json")
    cmd = [sys.executable.replace("pythonw.exe", "python.exe"), "-X", "utf8",
           os.path.join(config.AUTOMATION_DIR, "run_status.py")] + args + ["--result", res_path]
    p = subprocess.run(cmd, cwd=config.AUTOMATION_DIR, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", creationflags=0x08000000)
    if os.path.exists(res_path):
        with open(res_path, encoding="utf-8") as f:
            return json.load(f)
    return {"error": f"status failed: {p.stdout[-300:]} {p.stderr[-300:]}"}


def write_json(prefix: str, obj) -> str:
    os.makedirs(config.RUNS_DIR, exist_ok=True)
    path = os.path.join(config.RUNS_DIR, f"{prefix}-{time.strftime('%Y%m%d-%H%M%S')}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, default=str)
    return path
