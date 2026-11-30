"""Thin, fast wrapper over native Windows UI Automation (UIA3 COM) via the bundled comtypes.

One snapshot = ONE cross-process FindAllBuildCache call with every property we need cached,
so a full read of the Vyapar window costs tens of milliseconds instead of seconds.
"""
from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes
from dataclasses import dataclass, field

_HERE = os.path.dirname(os.path.abspath(__file__))
_VENDOR = os.path.join(os.path.dirname(_HERE), "vendor")
if os.path.isdir(_VENDOR) and _VENDOR not in sys.path:
    sys.path.insert(0, _VENDOR)

import comtypes  # noqa: E402
import comtypes.client  # noqa: E402

comtypes.CoInitialize()
comtypes.client.GetModule("UIAutomationCore.dll")
from comtypes.gen import UIAutomationClient as UIAC  # noqa: E402

# property ids
P_RECT = 30001
P_PID = 30002
P_CTYPE = 30003
P_NAME = 30005
P_FOCUS = 30008
P_ENABLED = 30010
P_AID = 30011
P_CLASS = 30012
P_HWND = 30020
P_OFFSCREEN = 30022
P_VALUE = 30045
P_VALUE_RO = 30046
P_TOGGLE = 30086
P_SELECTED = 30079  # SelectionItem.IsSelected (aria-selected: the autosuggest keyboard highlight)

CTYPE_NAMES = {
    50000: "Button", 50002: "CheckBox", 50003: "ComboBox", 50004: "Edit", 50005: "Hyperlink",
    50006: "Image", 50007: "ListItem", 50008: "List", 50009: "Menu", 50011: "MenuItem",
    50013: "RadioButton", 50018: "Tab", 50019: "TabItem", 50020: "Text", 50025: "Custom",
    50026: "Group", 50030: "Document", 50032: "Window", 50033: "Pane", 50017: "StatusBar",
}

TreeScope_Element = 1
TreeScope_Children = 2
TreeScope_Descendants = 4
TreeScope_Subtree = 7

_uia = comtypes.client.CreateObject(UIAC.CUIAutomation, interface=UIAC.IUIAutomation)

_PROPS = [P_RECT, P_PID, P_CTYPE, P_NAME, P_FOCUS, P_ENABLED, P_AID, P_CLASS, P_VALUE, P_VALUE_RO, P_TOGGLE, P_OFFSCREEN, P_SELECTED]
_cache = _uia.CreateCacheRequest()
for _p in _PROPS:
    _cache.AddProperty(_p)
_cache.TreeFilter = _uia.RawViewCondition  # Chromium text nodes only appear in the raw view
_true = _uia.CreateTrueCondition()


def automation():
    return _uia


@dataclass
class Node:
    idx: int
    aid: str
    name: str
    ctype: str
    cls: str
    rect: tuple  # (x, y, w, h)
    focus: bool
    enabled: bool
    value: str | None
    readonly: bool | None
    toggle: int | None
    offscreen: bool
    pid: int
    selected: bool = False
    el: object = field(repr=False, default=None)

    @property
    def visible(self) -> bool:
        return self.rect[2] > 0 and self.rect[3] > 0 and not self.offscreen

    def contains(self, other: "Node") -> bool:
        x, y, w, h = self.rect
        ox, oy, ow, oh = other.rect
        return ow > 0 and ox >= x - 1 and oy >= y - 1 and ox + ow <= x + w + 1 and oy + oh <= y + h + 1


def _cached(el, pid):
    try:
        v = el.GetCachedPropertyValue(pid)
    except Exception:
        return None
    return v


def _to_node(i, el) -> Node:
    r = _cached(el, P_RECT)
    try:
        rect = (int(r[0]), int(r[1]), int(r[2]), int(r[3])) if r is not None else (0, 0, 0, 0)
    except Exception:
        rect = (0, 0, 0, 0)
    ct = _cached(el, P_CTYPE)
    val = _cached(el, P_VALUE)
    tog = _cached(el, P_TOGGLE)
    ro = _cached(el, P_VALUE_RO)
    return Node(
        idx=i,
        aid=str(_cached(el, P_AID) or ""),
        name=str(_cached(el, P_NAME) or ""),
        ctype=CTYPE_NAMES.get(ct, str(ct)),
        cls=str(_cached(el, P_CLASS) or ""),
        rect=rect,
        focus=bool(_cached(el, P_FOCUS)),
        enabled=bool(_cached(el, P_ENABLED)),
        value=(str(val) if isinstance(val, str) else None),
        readonly=(bool(ro) if isinstance(ro, (bool, int)) else None),
        toggle=(int(tog) if isinstance(tog, int) else None),
        offscreen=bool(_cached(el, P_OFFSCREEN)),
        pid=int(_cached(el, P_PID) or 0),
        selected=(_cached(el, P_SELECTED) is True),
        el=el,
    )


def snapshot(root) -> list[Node]:
    """All descendants of root (document order) with cached properties. One COM round trip."""
    arr = root.FindAllBuildCache(TreeScope_Descendants, _true, _cache)
    n = arr.Length
    return [_to_node(i, arr.GetElement(i)) for i in range(n)]


def element_from_handle(hwnd: int):
    return _uia.ElementFromHandle(hwnd)


def focused_element():
    try:
        el = _uia.GetFocusedElementBuildCache(_cache)
    except Exception:
        return None
    return _to_node(-1, el)


def root_windows():
    """Top-level windows (children of the desktop) with cached props."""
    root = _uia.GetRootElement()
    arr = root.FindAllBuildCache(TreeScope_Children, _true, _cache)
    out = []
    for i in range(arr.Length):
        el = arr.GetElement(i)
        nd = _to_node(i, el)
        try:
            nd_hwnd = int(el.CurrentNativeWindowHandle or 0)
        except Exception:
            nd_hwnd = 0
        out.append((nd, nd_hwnd))
    return out


def set_focus(node: Node):
    node.el.SetFocus()


def invoke(node: Node):
    unk = node.el.GetCurrentPatternAs(10000, UIAC.IUIAutomationInvokePattern._iid_)  # Invoke pattern
    if not unk:
        raise RuntimeError("element does not support the Invoke pattern")
    ip = ctypes.cast(unk, ctypes.POINTER(UIAC.IUIAutomationInvokePattern))
    ip.Invoke()


def live_value(node: Node) -> str | None:
    try:
        v = node.el.GetCurrentPropertyValue(P_VALUE)
        return v if isinstance(v, str) else None
    except Exception:
        return None


def children_texts(node: Node) -> list[str]:
    """Non-empty Text descendants of an element, document order (fresh read)."""
    cond = _uia.CreatePropertyCondition(P_CTYPE, 50020)
    arr = node.el.FindAllBuildCache(TreeScope_Descendants, cond, _cache)
    out = []
    for i in range(arr.Length):
        t = str(_cached(arr.GetElement(i), P_NAME) or "").strip()
        if t:
            out.append(t)
    return out


# ---------------- Win32 helpers ----------------
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.GetKeyState.argtypes = [ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short


def foreground_hwnd() -> int:
    return int(user32.GetForegroundWindow() or 0)


def hwnd_pid(hwnd: int) -> int:
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _pattern(node: Node, pid: int, iface):
    unk = node.el.GetCurrentPatternAs(pid, iface._iid_)
    if not unk:
        raise RuntimeError(f"element does not support pattern {pid}")
    return ctypes.cast(unk, ctypes.POINTER(iface))


def expand(node: Node):
    """Open a dropdown/select (ExpandCollapse pattern) - opens a list, selects nothing."""
    _pattern(node, 10005, UIAC.IUIAutomationExpandCollapsePattern).Expand()


def collapse(node: Node):
    _pattern(node, 10005, UIAC.IUIAutomationExpandCollapsePattern).Collapse()


def expand_state(node: Node) -> int | None:
    try:
        return int(node.el.GetCurrentPropertyValue(30070))  # 0 collapsed, 1 expanded
    except Exception:
        return None


def select_item(node: Node):
    """SelectionItem.Select on a list option."""
    _pattern(node, 10010, UIAC.IUIAutomationSelectionItemPattern).Select()


def default_action(node: Node):
    """LegacyIAccessible default action (Vyapar's tax options expose only this - 'Double Click')."""
    _pattern(node, 10018, UIAC.IUIAutomationLegacyIAccessiblePattern).DoDefaultAction()
