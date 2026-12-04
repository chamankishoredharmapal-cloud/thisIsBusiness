"""READ-ONLY access to the Vyapar company file.

How it stays read-only and lock-respecting:
  * opened with the SQLite URI  file:...?mode=ro  (the OS handle is read-only; SQLite cannot write)
  * PRAGMA query_only = 1      (SQLite refuses any write statement on this connection)
  * the data is copied with SQLite's online backup API into memory. The backup takes SQLite's normal SHARED lock;
    if Vyapar is in the middle of writing (RESERVED/EXCLUSIVE lock) SQLite answers BUSY and we report
    SOURCE_LOCKED after a short wait. The lock is never bypassed: no immutable or no-lock URI flags, no raw file copy.
  * the source connection is closed immediately after the copy; extraction runs on the in-memory copy.
  * before/after fingerprints (size, mtime, SQLite data_version on the same connection) prove the source did not
    change during the copy.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time

VYAPAR_DIR = os.path.join(os.environ.get("APPDATA", ""), "Vyaparapp", "BusinessNames")


class SourceError(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


def locate_company_file(explicit: str | None = None) -> str:
    """The company file Vyapar has open: explicit path > currentDB.txt > the only entry in company_list.json."""
    if explicit:
        path = explicit
    else:
        cur = os.path.join(VYAPAR_DIR, "currentDB.txt")
        lst = os.path.join(VYAPAR_DIR, "company_list.json")
        path = None
        if os.path.exists(cur):
            with open(cur, encoding="utf-8") as f:
                path = f.read().strip()
        elif os.path.exists(lst):
            with open(lst, encoding="utf-8") as f:
                items = json.load(f)
            if len(items) == 1:
                path = items[0]["path"]
            else:
                raise SourceError("SOURCE_AMBIGUOUS", f"{len(items)} companies listed; pass --source")
    if not path or not os.path.exists(path):
        raise SourceError("SOURCE_NOT_FOUND", f"company file not found: {path!r}")
    if not path.lower().endswith(".vyp") and "fixture" not in path.lower():
        raise SourceError("SOURCE_NOT_VYP", f"not a .vyp company file: {path!r}")
    return path


def _fingerprint(path: str) -> dict:
    st = os.stat(path)
    return {"size": st.st_size, "mtime_ns": st.st_mtime_ns}


def open_readonly(path: str, busy_timeout_s: float = 3.0) -> sqlite3.Connection:
    """The ONLY way this project opens a Vyapar file: read-only URI + query_only. Writes raise sqlite3 errors."""
    uri = "file:" + path.replace("\\", "/") + "?mode=ro"
    try:
        src = sqlite3.connect(uri, uri=True, timeout=busy_timeout_s)
    except sqlite3.Error as e:
        raise SourceError("SOURCE_OPEN_FAILED", str(e)) from e
    src.execute("PRAGMA query_only = 1")
    if src.execute("PRAGMA query_only").fetchone()[0] != 1:
        src.close()
        raise SourceError("SOURCE_OPEN_FAILED", "could not make the connection query-only")
    return src


def snapshot_copy(path: str, busy_timeout_s: float = 3.0) -> tuple[sqlite3.Connection, dict]:
    """Consistent in-memory copy of the company database + provenance. Raises SourceError, never guesses."""
    before = _fingerprint(path)
    t0 = time.perf_counter()
    src = open_readonly(path, busy_timeout_s)
    try:
        try:
            dv0 = src.execute("PRAGMA data_version").fetchone()[0]
            jm = src.execute("PRAGMA journal_mode").fetchone()[0]
            uv = src.execute("PRAGMA user_version").fetchone()[0]
            mem = sqlite3.connect(":memory:")
            src.backup(mem)                      # SHARED lock only, released when done
            dv1 = src.execute("PRAGMA data_version").fetchone()[0]
        except sqlite3.OperationalError as e:
            msg = str(e).lower()
            if "locked" in msg or "busy" in msg:
                raise SourceError("SOURCE_LOCKED", f"Vyapar is writing to the company file ({e}); try again") from e
            raise SourceError("SOURCE_READ_FAILED", str(e)) from e
        except sqlite3.DatabaseError as e:
            raise SourceError("SOURCE_NOT_SQLITE", str(e)) from e
    finally:
        src.close()
    after = _fingerprint(path)
    if before != after or dv0 != dv1:
        raise SourceError("SOURCE_CHANGED_DURING_READ", "the company file changed while it was being read; try again")
    meta = {"path": path, "fingerprint": before, "journal_mode": jm, "user_version": uv,
            "copy_ms": round((time.perf_counter() - t0) * 1000, 1)}
    return mem, meta
