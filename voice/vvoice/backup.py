"""Consistent, read-only backup of the Vyapar company file (Phase 2.5, 2026-12-01).

    BackupCompany.cmd   (= python -m vvoice.backup make)        python -m vvoice.backup verify <file>

* The copy is made with SQLite's online backup API through the dashboard's read-only connector (mode=ro +
  query_only, Vyapar's normal shared lock, unchanged-during-read check). The source .vyp is never written.
* Written to voice\\backups\\<company>-<time>.vyp.bak with a .sha256 file (local only: ignored by git, never shipped).
* Verification opens the COPY read-only: PRAGMA integrity_check, the same row count in every table as the source
  snapshot, and the verified business extract (sales / customers / items) equal to the source.
* This tool never restores. Restoring is done ONLY with Vyapar's own "Restore backup" into a NEW / test company,
  by a person (see SECURITY_POLICY.md). Nothing here can overwrite a company file.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import sqlite3
import sys

from . import config

BACKUP_DIR = os.path.join(config.VOICE_DIR, "backups")
_DASH = os.path.join(config.PROJECT_DIR, "dashboard")
if _DASH not in sys.path:
    sys.path.insert(0, _DASH)
from connector import normalize as _norm  # noqa: E402
from connector import source as _src  # noqa: E402


def _counts(con) -> dict:
    tabs = [r[0] for r in con.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
    out = {}
    for t in tabs:
        try:
            out[t] = con.execute(f'select count(*) from "{t}"').fetchone()[0]
        except sqlite3.Error:
            out[t] = None
    return out


def _sha(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def make(company_file: str | None = None, out_dir: str | None = None) -> dict:
    cf = company_file or config.load().get("company_file")
    mem, meta = _src.snapshot_copy(cf)                  # read-only, consistent
    try:
        src_counts = _counts(mem)
        src_extract = _norm.extract(mem)["source_counts"]
        out_dir = out_dir or BACKUP_DIR
        os.makedirs(out_dir, exist_ok=True)
        stem = os.path.splitext(os.path.basename(cf))[0]
        dest = os.path.join(out_dir, f"{stem}-{datetime.datetime.now():%Y%m%d-%H%M%S}.vyp.bak")
        if os.path.exists(dest):
            raise FileExistsError(dest)
        disk = sqlite3.connect(dest)
        try:
            mem.backup(disk)
        finally:
            disk.close()
    finally:
        mem.close()
    sha = _sha(dest)
    with open(dest + ".sha256", "w", encoding="utf-8") as f:
        f.write(f"{sha}  {os.path.basename(dest)}\n")
    info = {"backup": dest, "sha256": sha, "source": cf, "source_fingerprint": meta.get("fingerprint"),
            "made_at": datetime.datetime.now().isoformat(timespec="seconds"), "table_counts": src_counts,
            "business_counts": src_extract}
    with open(dest + ".json", "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1, default=str)
    v = verify(dest)
    info["verified"] = v
    return info


def verify(backup_path: str) -> dict:
    """Opens the COPY read-only and compares it with what was recorded when it was made."""
    with open(backup_path + ".json", encoding="utf-8") as f:
        info = json.load(f)
    problems = []
    if _sha(backup_path) != info["sha256"]:
        problems.append("SHA-256 differs from the one recorded at backup time")
    con = None
    try:
        con = _src.open_readonly(backup_path)
        con.execute("select count(*) from sqlite_master").fetchone()
    except (sqlite3.Error, _src.SourceError) as e:
        if con is not None:
            con.close()
        problems.append(f"not a readable database: {e}")
        return {"ok": False, "problems": problems, "integrity_check": None, "tables": 0}
    ic, counts = None, {}
    try:
        ic = con.execute("PRAGMA integrity_check").fetchone()[0]
        if ic != "ok":
            problems.append(f"integrity_check: {ic}")
        counts = _counts(con)
        diff = {t: (info["table_counts"].get(t), counts.get(t)) for t in set(counts) | set(info["table_counts"])
                if info["table_counts"].get(t) != counts.get(t)}
        if diff:
            problems.append(f"table row counts differ: {diff}")
        biz = _norm.extract(con)["source_counts"]
        if biz != info["business_counts"]:
            problems.append(f"business extract differs: {biz} vs {info['business_counts']}")
    except sqlite3.Error as e:
        problems.append(f"database error: {e}")
    finally:
        con.close()
    return {"ok": not problems, "problems": problems, "integrity_check": ic, "tables": len(counts)}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "make"
    if cmd == "make":
        info = make()
        print("Backup:", info["backup"])
        print("SHA-256:", info["sha256"])
        print("Business records:", info["business_counts"])
        print("Verified:", "OK" if info["verified"]["ok"] else f"FAILED {info['verified']['problems']}")
        return 0 if info["verified"]["ok"] else 1
    if cmd == "verify" and len(argv) > 1:
        v = verify(argv[1])
        print("OK" if v["ok"] else f"FAILED {v['problems']}")
        return 0 if v["ok"] else 1
    print("usage: python -m vvoice.backup make | verify <file.vyp.bak>")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
