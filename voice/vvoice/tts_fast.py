"""Instant, interruptible speech: Windows SAPI SpVoice in-process (no PowerShell start-up per reply).
say() is asynchronous and replaces anything still being spoken; stop() silences immediately (barge-in).
on_event(dict) reports per reply: request->audio-start latency, spoken duration, and whether it was interrupted."""
from __future__ import annotations

import os
import queue
import sys
import threading
import time

from . import config

_VENDOR = os.path.join(config.AUTOMATION_DIR, "vendor")
if _VENDOR not in sys.path:
    sys.path.insert(0, _VENDOR)

SVSF_ASYNC, SVSF_PURGE = 1, 2
SRSE_DONE, SRSE_SPEAKING = 1, 2


class Speaker:
    def __init__(self, rate: int = 2, on_event=None):
        self.q: queue.Queue = queue.Queue()
        self.rate = rate
        self.on_event = on_event or (lambda e: None)
        self.ready = threading.Event()
        self.voice = None
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        try:
            self.voice = comtypes.client.CreateObject("SAPI.SpVoice")
            self.voice.Rate = self.rate
        except Exception:
            self.voice = None
        self.ready.set()
        item = None
        while True:
            if item is None:
                item = self.q.get()
            text, t_req = item
            item = None
            if self.voice is None:
                continue
            try:
                self.voice.Speak(text or "", SVSF_ASYNC | SVSF_PURGE)
            except Exception:
                continue
            if text is None:
                continue
            # measure: request -> audio start, duration; a new request (or stop) interrupts
            t_start = None
            t0 = time.perf_counter()
            while time.perf_counter() - t0 < 20:
                if not self.q.empty():
                    item = self.q.get()
                    self.on_event({"text": text, "start_ms": round((t_start - t_req) * 1000) if t_start else None,
                                   "dur_ms": round((time.perf_counter() - t_start) * 1000) if t_start else 0,
                                   "interrupted": True})
                    break
                st = self.voice.Status.RunningState
                if st == SRSE_SPEAKING and t_start is None:
                    t_start = time.perf_counter()
                if st == SRSE_DONE and t_start is not None:
                    self.on_event({"text": text, "start_ms": round((t_start - t_req) * 1000),
                                   "dur_ms": round((time.perf_counter() - t_start) * 1000), "interrupted": False})
                    break
                time.sleep(0.005)

    def say(self, text: str):
        if text:
            self.q.put((text, time.perf_counter()))

    def stop(self):
        self.q.put((None, time.perf_counter()))
