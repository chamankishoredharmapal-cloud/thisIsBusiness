"""Raw SendInput keyboard primitives. PRIVATE: only safety_guard may import this module
(enforced by test/test_offline.py). The ONE mouse primitive, click_point(), exists for exactly one control that has
no keyboard or UIA-pattern route (a sale-list row's menu button, verified live 2026-12-01); only
InputGate.open_row_menu() calls it, after proving the target with a fresh UIA rectangle and a Windows hit-test."""
from __future__ import annotations

import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_EXTENDEDKEY = 0x0001

VK = {
    "ALT": 0x12, "S": 0x53, "N": 0x4E, "ESC": 0x1B, "END": 0x23, "HOME": 0x24, "BACKSPACE": 0x08, "DOWN": 0x28, "UP": 0x26,
    "ENTER": 0x0D, "TAB": 0x09, "SHIFT": 0x10, "CTRL": 0x11, "A": 0x41, "DELETE": 0x2E,
}
_EXTENDED = {0x23, 0x24, 0x28, 0x26, 0x2E}

ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):  # only for the union size; never used
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT


def _ki(vk=0, scan=0, flags=0) -> INPUT:
    i = INPUT()
    i.type = INPUT_KEYBOARD
    i.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    return i


def _send(events: list[INPUT]):
    arr = (INPUT * len(events))(*events)
    n = user32.SendInput(len(events), arr, ctypes.sizeof(INPUT))
    if n != len(events):
        raise OSError(f"SendInput sent {n}/{len(events)} events (err {ctypes.get_last_error()})")


def key(name: str, repeat: int = 1):
    vk = VK[name]
    fl = KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED else 0
    ev = []
    for _ in range(repeat):
        ev += [_ki(vk, 0, fl), _ki(vk, 0, fl | KEYEVENTF_KEYUP)]
    _send(ev)


def chord(mod: str, name: str):
    m, k = VK[mod], VK[name]
    _send([_ki(m), _ki(k), _ki(k, 0, KEYEVENTF_KEYUP), _ki(m, 0, KEYEVENTF_KEYUP)])


def text(s: str):
    ev = []
    for ch in s:
        code = ord(ch)
        ev += [_ki(0, code, KEYEVENTF_UNICODE), _ki(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)]
    if ev:
        _send(ev)


MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
INPUT_MOUSE = 0
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]


def click_point(x: int, y: int):
    """One left click at a screen point (only for InputGate.open_row_menu)."""
    if not user32.SetCursorPos(int(x), int(y)):
        raise OSError("SetCursorPos failed")
    ev = []
    for fl in (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP):
        i = INPUT()
        i.type = INPUT_MOUSE
        i.mi = MOUSEINPUT(0, 0, 0, fl, 0, 0)
        ev.append(i)
    _send(ev)
