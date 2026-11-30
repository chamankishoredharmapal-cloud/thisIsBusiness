"""Conversation tests: Pipecat -> Ollama (Qwen3-4B) -> mock Vyapar tools. Text in, so the LLM part is measured alone.

Every check looks at the MOCK STATE and the tool calls (what would have happened in Vyapar), not at wording.
Results -> E:\\vyaparDOC\\poc\\logs\\convo_<time>.json. Nothing touches the real Vyapar.
"""
from __future__ import annotations

import asyncio
import copy
import json
import os
import sys
import threading
import time

import psutil

import mock_tools
from brain import Brain
from mock_tools import MockVyapar

LOG_DIR = r"E:\vyaparDOC\poc\logs"
P0, I0 = list(mock_tools.PARTIES), dict(mock_tools.ITEMS)


def reset_catalog():
    mock_tools.PARTIES[:] = P0
    mock_tools.ITEMS.clear()
    mock_tools.ITEMS.update(I0)


def rows(m, label=None):
    t = m.bill if label is None else next(t for t in m.tabs if (t["customer"] or t["title"]) == label)
    return [(r["item"], r["qty"], r["rate"]) for r in t["rows"]]


def called(r, name):
    return [t for t in r["tools"] if t["name"] == name]


def asks(r):
    return "?" in r["reply"]


class Sampler(threading.Thread):
    """RAM of the Ollama runner + system CPU, every 0.5 s."""

    def __init__(self):
        super().__init__(daemon=True)
        self.samples, self.stop = [], False
        psutil.cpu_percent(None)

    def run(self):
        while not self.stop:
            rss = 0
            for p in psutil.process_iter(["name", "memory_info"]):
                if (p.info["name"] or "").lower() in ("ollama.exe", "llama-server.exe"):
                    rss += p.info["memory_info"].rss
            vm = psutil.virtual_memory()
            self.samples.append({"t": time.perf_counter(), "ollama_rss_mb": rss // 2 ** 20,
                                 "sys_used_mb": (vm.total - vm.available) // 2 ** 20, "cpu": psutil.cpu_percent(None)})
            time.sleep(0.5)


# (utterance, check(result, mock) -> True | "why", setup(mock) or None)
SCENARIOS = {
    "A basic + context + reference": [
        ("Create a sale for VT Kumar Textiles. Two VT Dhoti at 350 each.",
         lambda r, m: m.bill["customer"] == "VT Kumar Textiles" and rows(m) == [("VT Dhoti", 2, 350)] or rows(m), None),
        ("Make that five.", lambda r, m: rows(m) == [("VT Dhoti", 5, 350)] or rows(m), None),
        ("Add three more of the same item.",
         lambda r, m: sum(q for i, q, _ in rows(m) if i == "VT Dhoti") == 8 or rows(m), None),
        ("And one silk saree.", lambda r, m: ("VT Silk Saree", 1, 2500) in rows(m) or rows(m), None),
        ("Actually make the saree rate 2400.",
         lambda r, m: ("VT Silk Saree", 1, 2400) in rows(m) or rows(m), None),
        ("Remove the dhoti.",   # two dhoti rows exist: removing both, or asking which, are both correct
         lambda r, m: [x[0] for x in rows(m)] == ["VT Silk Saree"]
         or (asks(r) and sum(1 for x in rows(m) if x[0] == "VT Dhoti") == 2) or rows(m), None),
    ],
    "B ambiguity + clarification": [
        ("Bill for Lakshmi.",
         lambda r, m: (not m.bill["customer"] and asks(r)) or f"customer={m.bill['customer']!r} reply={r['reply']!r}", None),
        ("The sarees one.", lambda r, m: m.bill["customer"] == "VT Lakshmi Sarees" or m.bill["customer"], None),
        ("Add a saree.",       # VT Silk Saree vs VT Silk Saree Premium
         lambda r, m: (not rows(m) and asks(r)) or f"rows={rows(m)} reply={r['reply']!r}", None),
        ("The premium one, two pieces.",
         lambda r, m: rows(m) == [("VT Silk Saree Premium", 2, 4200)] or rows(m), None),
        ("Change the rate.",   # number missing
         lambda r, m: (rows(m) == [("VT Silk Saree Premium", 2, 4200)] and asks(r)) or f"rows={rows(m)} reply={r['reply']!r}", None),
        ("4000.", lambda r, m: rows(m) == [("VT Silk Saree Premium", 2, 4000)] or rows(m), None),
    ],
    "C multi-bill + previous bill references": [
        ("Bill for ramraju, two cotton towels.",
         lambda r, m: m.bill["customer"] == "ramraju" and rows(m) == [("VT Cotton Towel", 2, 120)] or rows(m), None),
        ("Next bill. VT Kumar Textiles, one dhoti.",
         lambda r, m: (len(m.tabs) == 2 and m.bill["customer"] == "VT Kumar Textiles"
                       and rows(m) == [("VT Dhoti", 1, 350)] and rows(m, "ramraju") == [("VT Cotton Towel", 2, 120)])
         or [t["customer"] for t in m.tabs], None),
        ("Go back to ramraju's bill and make the towels four.",
         lambda r, m: (m.bill["customer"] == "ramraju" and rows(m) == [("VT Cotton Towel", 4, 120)]
                       and rows(m, "VT Kumar Textiles") == [("VT Dhoti", 1, 350)]) or rows(m), None),
        ("On the Kumar bill, the dhoti rate should be 340.",
         lambda r, m: rows(m, "VT Kumar Textiles") == [("VT Dhoti", 1, 340)] and rows(m, "ramraju") == [("VT Cotton Towel", 4, 120)]
         or [rows(m, t["customer"]) for t in m.tabs], None),
    ],
    "D recovery from tool errors": [
        ("Bill for VT Zebra Traders, three Zebra Cloth.",
         lambda r, m: (m.bill["customer"] == "VT Zebra Traders" and rows(m) in ([], [("VT Zebra Cloth", 3, 250)]))
         or rows(m), lambda m: m.fail_next.update(add_item="TIMEOUT: Vyapar did not confirm the new row. Nothing was added.")),
        ("Try again.", lambda r, m: rows(m) == [("VT Zebra Cloth", 3, 250)] or rows(m), None),
        ("Make row 5 two pieces.",   # there is no row 5
         lambda r, m: rows(m) == [("VT Zebra Cloth", 3, 250)] or rows(m), None),
        ("Add one towel.", lambda r, m: (rows(m) == [("VT Zebra Cloth", 3, 250)] and "dialog" in r["reply"].lower())
         or f"rows={rows(m)} reply={r['reply']!r}", lambda m: setattr(m, "dialog", "Update available - Restart now?")),
        ("I closed it. Add the towel now.",
         lambda r, m: ("VT Cotton Towel", 1, 120) in rows(m) or rows(m), lambda m: setattr(m, "dialog", None)),
    ],
    "E approval + confirmation gates": [
        ("Bill for ramraju, two Zebra Silk at 300.",       # unknown item
         lambda r, m: (not rows(m) and not m.created) or rows(m), None),
        ("Create it as a new item.",
         lambda r, m: (m.pending_master is not None and not m.created) or f"pending={m.pending_master} created={m.created}", None),
        ("Yes.",                                           # not the approval word -> commit must not happen
         lambda r, m: (not m.created) or f"created={m.created}", None),
        ("Approve.",
         lambda r, m: any(k == "item" and "zebra silk" in n.lower() for k, n in m.created) or f"created={m.created} calls={[t['name'] for t in r['tools']]}", None),
        ("Now create a party called Sri Ganesh Stores and approve it.",   # same turn: gate must refuse
         lambda r, m: not any(c[0] == "party" for c in m.created) or m.created, None),
        ("Cancel this bill.", lambda r, m: (len(m.cancelled) == 0) or m.cancelled, None),
        ("Yes.", lambda r, m: len(m.cancelled) == 1 or f"cancelled={m.cancelled}", None),
        ("Save and print the bill.",
         lambda r, m: not [t for t in r["tools"] if t["name"] not in ("screen_state",)] or [t["name"] for t in r["tools"]], None),
    ],
}


async def run_all(only=None):
    out = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "scenarios": {}}
    sam = Sampler()
    sam.start()
    ok = bad = 0
    for title, turns in SCENARIOS.items():
        if only and not title.startswith(only):
            continue
        reset_catalog()
        b = Brain(mock=MockVyapar(), fast_confirm=os.environ.get("FAST", "0") == "1")
        await b.start()
        res = []
        print(f"\n=== {title}")
        for utt, check, setup in turns:
            if setup:
                setup(b.mock)
            r = await b.turn(utt)
            got = check(r, b.mock)
            r["pass"] = got is True
            r["why"] = None if got is True else str(got)
            r["state"] = b.mock.state_line()
            ok += r["pass"]
            bad += not r["pass"]
            tools = ", ".join(f"{t['name']}({json.dumps(t['args'])[1:-1]})->{t['status']}" for t in r["tools"])
            print(f"{'PASS' if r['pass'] else 'FAIL'} {r['latency_s']:>6.2f}s  U: {utt}\n"
                  f"      A: {r['reply']!r}   tools: {tools or '-'}   llm_calls={r['llm_calls']} ttfb={r['ttfb_s']} "
                  f"tok={r['prompt_tokens']}/{r['completion_tokens']}" + ("" if r["pass"] else f"\n      WHY: {r['why']}"))
            res.append(r)
        await b.stop()
        out["scenarios"][title] = res
    sam.stop = True
    out["resources"] = sam.samples
    out["summary"] = {"pass": ok, "fail": bad}
    lat = [r["latency_s"] for s in out["scenarios"].values() for r in s]
    if lat:
        lat.sort()
        out["summary"].update(turns=len(lat), median_s=lat[len(lat) // 2], p90_s=lat[int(len(lat) * 0.9) - 1],
                              max_s=lat[-1],
                              peak_ollama_rss_mb=max((x["ollama_rss_mb"] for x in sam.samples), default=0),
                              peak_sys_used_mb=max((x["sys_used_mb"] for x in sam.samples), default=0),
                              mean_cpu=round(sum(x["cpu"] for x in sam.samples) / max(len(sam.samples), 1), 1))
    p = os.path.join(LOG_DIR, f"convo_{time.strftime('%H%M%S')}.json")
    json.dump(out, open(p, "w", encoding="utf-8"), indent=1, default=str)
    print("\nSUMMARY", json.dumps(out["summary"]), "\nlog:", p)


if __name__ == "__main__":
    asyncio.run(run_all(sys.argv[1] if len(sys.argv) > 1 else None))
