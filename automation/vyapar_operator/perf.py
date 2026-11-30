"""Per-operation timing: START / END / DURATION / METHOD for every workflow operation."""
from __future__ import annotations

import time
from contextlib import contextmanager

T0 = time.perf_counter()
OPS: list[dict] = []
DEBUG = False


def reset():
    global T0
    T0 = time.perf_counter()
    OPS.clear()


def now_ms() -> float:
    return (time.perf_counter() - T0) * 1000


@contextmanager
def op(name: str, method: str):
    s = now_ms()
    rec = {"op": name, "method": method, "start_ms": round(s, 1), "end_ms": None, "duration_ms": None, "ok": False}
    OPS.append(rec)
    try:
        yield rec
        rec["ok"] = True
    finally:
        e = now_ms()
        rec["end_ms"] = round(e, 1)
        rec["duration_ms"] = round(e - s, 1)


def table() -> str:
    lines = [f"{'OPERATION':<34}{'START':>9}{'END':>9}{'DUR ms':>9}  METHOD"]
    for r in OPS:
        flag = "" if r["ok"] else "  (FAILED)"
        lines.append(f"{r['op']:<34}{r['start_ms']:>9.0f}{r['end_ms']:>9.0f}{r['duration_ms']:>9.0f}  {r['method']}{flag}")
    return "\n".join(lines)


def top(n=3):
    return sorted(OPS, key=lambda r: -r["duration_ms"])[:n]


_open: dict | None = None


def mark(name: str, method: str):
    """Close the currently open operation (if any) and start a new one. For sequential steps."""
    global _open
    end()
    _open = {"op": name, "method": method, "start_ms": round(now_ms(), 1), "end_ms": None, "duration_ms": None,
             "ok": False}
    OPS.append(_open)


def end(ok: bool = True):
    global _open
    if _open is not None:
        e = now_ms()
        _open["end_ms"] = round(e, 1)
        _open["duration_ms"] = round(e - _open["start_ms"], 1)
        _open["ok"] = ok
        _open = None
