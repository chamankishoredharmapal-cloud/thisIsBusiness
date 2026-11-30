"""Hold-to-talk on a function key that works whichever window is in front (Vyapar included).

Windows RegisterHotKey: the key-press is delivered ONLY to this program (the foreground app, e.g. Vyapar, never
receives it), so holding the key cannot type into Vyapar the way SPACE did (audit 2026-11-27). Key-down comes as
WM_HOTKEY (auto-repeat suppressed); release is detected by polling the key state.
Only F1-F24 are accepted: never a typing key, and never Pause / Scroll Lock (those are the emergency stop).
"""
from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes as wt

WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
MOD_NOREPEAT = 0x4000
HOTKEY_ID = 0x5642          # 'VB'


def vk_of(name: str) -> int:
    n = (name or "").strip().upper()
    if n.startswith("F") and n[1:].isdigit() and 1 <= int(n[1:]) <= 24:
        return 0x70 + int(n[1:]) - 1
    raise ValueError(f"push-to-talk key must be F1-F24, got {name!r}")


class PushToTalkKey:
    def __init__(self, key: str, on_event):
        self.key = key
        self.vk = vk_of(key)
        self.on_event = on_event          # on_event("down") / on_event("up"), called from the hotkey thread
        self._tid = None
        self._ready = threading.Event()
        self.error = None

    def start(self, timeout=2.0) -> tuple[bool, str | None]:
        threading.Thread(target=self._run, daemon=True, name="ptt-hotkey").start()
        self._ready.wait(timeout)
        return self.error is None, self.error

    def _run(self):
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        self._tid = k.GetCurrentThreadId()
        if not u.RegisterHotKey(None, HOTKEY_ID, MOD_NOREPEAT, self.vk):
            self.error = f"{self.key} is used by another program (error {k.GetLastError()})"
            self._ready.set()
            return
        self._ready.set()
        msg = wt.MSG()
        try:
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                    self.on_event("down")
                    while u.GetAsyncKeyState(self.vk) & 0x8000:     # held
                        time.sleep(0.02)
                    self.on_event("up")
        finally:
            u.UnregisterHotKey(None, HOTKEY_ID)

    def stop(self):
        if self._tid:
            ctypes.windll.user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
