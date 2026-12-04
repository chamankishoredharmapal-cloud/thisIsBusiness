"""Sync now:  read Vyapar safely -> validate -> normalize -> new snapshot -> record the attempt.

    python -m connector.sync                 # the company file Vyapar has open (currentDB.txt)
    python -m connector.sync --source X.vyp  # explicit file
    python -m connector.sync --fixture F     # TEST FIXTURE file, written to a separate data dir, marked as fixture

Never writes to Vyapar (see connector/source.py). On any failure nothing is replaced and the error is recorded.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from . import normalize, snapshot, source

DASH_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_DATA_DIR = os.path.join(DASH_DIR, "data")
FIXTURE_DATA_DIR = os.path.join(DASH_DIR, "test", "fixture_data")


def run_sync(source_path: str | None = None, data_dir: str = REAL_DATA_DIR, source_kind: str = "vyapar") -> dict:
    t0 = time.perf_counter()
    entry = {"attempted_at": snapshot.now_iso(), "source_kind": source_kind, "source": source_path}
    # misuse guards: refused before anything is read or logged, so the real dashboard's history stays clean
    if source_kind == "vyapar" and os.path.abspath(data_dir) != os.path.abspath(REAL_DATA_DIR):
        return {**entry, "ok": False, "error_code": "REFUSED", "error": "real Vyapar data only goes to the real data dir"}
    if source_kind == "fixture" and os.path.abspath(data_dir) == os.path.abspath(REAL_DATA_DIR):
        return {**entry, "ok": False, "error_code": "REFUSED", "error": "fixtures may never be written to the real data dir"}
    try:
        path = source.locate_company_file(source_path)
        entry["source"] = path
        mem, smeta = source.snapshot_copy(path)
        try:
            data = normalize.extract(mem)
        finally:
            mem.close()
        meta = {"synced_at": snapshot.now_iso(), "source_kind": source_kind, "source_path": path,
                "source_fingerprint": smeta["fingerprint"], "vyapar_schema_user_version": smeta["user_version"],
                "journal_mode": smeta["journal_mode"], "source_counts": data["source_counts"],
                "other_transactions_by_type": data["other_transactions_by_type"], "warnings": data["warnings"],
                "copy_ms": smeta["copy_ms"]}
        final = snapshot.write_snapshot(data_dir, data, meta)
        entry.update(ok=True, snapshot=os.path.basename(final), counts=data["source_counts"],
                     warnings=data["warnings"], duration_ms=snapshot.monotonic_ms(t0))
    except (source.SourceError, normalize.ValidationError) as e:
        entry.update(ok=False, error_code=e.code, error=e.detail, duration_ms=snapshot.monotonic_ms(t0))
    except Exception as e:  # noqa: BLE001  any other failure is reported, never hidden
        entry.update(ok=False, error_code="SYNC_FAILED", error=f"{type(e).__name__}: {e}", duration_ms=snapshot.monotonic_ms(t0))
    snapshot.log_attempt(data_dir, entry)
    return entry


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--source")
    ap.add_argument("--fixture")
    a = ap.parse_args(argv)
    if a.fixture:
        r = run_sync(a.fixture, FIXTURE_DATA_DIR, "fixture")
    else:
        r = run_sync(a.source)
    print(json.dumps(r, indent=1))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
