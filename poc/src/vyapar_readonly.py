"""READ-ONLY view of the real Vyapar window for the POC.

Imports the existing engine WITHOUT modifying it, then disables every input path in this process before any call:
keyboard SendInput, UIA SetFocus / Invoke / Expand / Collapse / Select / DefaultAction, bring-to-front.
Only LiveBill.screen() and LiveBill.tabs() (pure UIA reads + read-only SQLite counts) are exposed.
"""
from __future__ import annotations

import os
import sys

ENGINE = r"E:\vyaparDOC\automation"
if ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)

from vyapar_operator import _keyboard, uia, vyapar_controller  # noqa: E402
from vyapar_operator.live_bill import LiveBill  # noqa: E402


class InputBlocked(RuntimeError):
    pass


def _blocked(name):
    def f(*a, **k):
        raise InputBlocked(f"POC is read-only: {name} blocked")
    return f


for _n in ("_send", "key", "chord", "text"):
    setattr(_keyboard, _n, _blocked(f"keyboard.{_n}"))
for _n in ("set_focus", "invoke", "expand", "collapse", "select_item", "default_action"):
    setattr(uia, _n, _blocked(f"uia.{_n}"))
vyapar_controller.VyaparController.bring_to_front = _blocked("bring_to_front")
LiveBill._begin = _blocked("LiveBill._begin")          # every acting method goes through run() -> _begin()


class ReadOnlyVyapar:
    def __init__(self):
        self.lb = LiveBill()

    def screen_state(self) -> dict:
        st = self.lb.screen()
        try:
            tabs = self.lb.tabs()
            st["tabs"] = [{"title": t["title"], "active": t["active"]} for t in tabs]
        except Exception as e:  # noqa: BLE001
            st["tabs_error"] = str(e)
        return st
