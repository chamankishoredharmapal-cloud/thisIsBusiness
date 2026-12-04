"""Vyapar controller: finds the Vyapar process/window, brings it forward, and reads the live form
(the 'locator') into an Observation. Read-only except for bringing the window to the foreground."""
from __future__ import annotations

import ctypes
import re
import time
from ctypes import wintypes
from dataclasses import dataclass, field

from . import uia
from .safety_guard import ADD_ROW_TEXT, SUGGESTION_ROW, AutomationStop, norm

VYAPAR_EXE = "vyaparapp.exe"

# ---------------------------------------------------------------- process detection
TH32CS_SNAPPROCESS = 0x2


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]


_k32 = uia.kernel32
_k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
_k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
_k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]


def vyapar_pids() -> set[int]:
    snap = _k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    pids = set()
    e = PROCESSENTRY32W()
    e.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    ok = _k32.Process32FirstW(snap, ctypes.byref(e))
    while ok:
        if e.szExeFile.lower() == VYAPAR_EXE:
            pids.add(int(e.th32ProcessID))
        ok = _k32.Process32NextW(snap, ctypes.byref(e))
    _k32.CloseHandle(snap)
    return pids


# ---------------------------------------------------------------- observation model
@dataclass
class Suggestion:
    aid: str
    name: str
    first_text: str
    texts: list
    highlighted: bool
    is_add_row: bool


@dataclass
class Line:
    row: int
    item: str | None
    qty: str | None
    rate: str | None
    tax_text: str | None
    tax_amount: str | None
    discount_pct: str | None
    discount_amt: str | None
    amount: str | None


@dataclass
class Observation:
    t: float
    nodes: list
    by_aid: dict
    focus_aid: str
    in_front: bool
    sale_open: bool
    rows: list            # row indices present (sorted)
    suggestions: list     # visible autosuggest rows
    tab_title: str
    bal_shown: bool
    billing_shown: bool
    total: str | None
    round_off_on: bool | None
    round_off_amount: str | None
    dialogs: list = field(default_factory=list)
    native_dialogs: list = field(default_factory=list)

    def value(self, aid: str) -> str | None:
        n = self.one(aid)
        return n.value if n else None

    def one(self, aid: str):
        lst = [n for n in self.by_aid.get(aid, []) if n.rect[2] > 0 and n.rect[3] > 0]   # incl. scrolled out of view
        if len(lst) > 1:
            raise AutomationStop("AMBIGUOUS_MATCH", f"{len(lst)} visible elements have AutomationId '{aid}'")
        return lst[0] if lst else None

    def line(self, r: int) -> Line:
        return Line(r, self.value(f"salePurchaseItemDropdown{r}"), self.value(f"qty{r}"), self.value(f"priceUnit{r}"),
                    self.value(f"search-box-taxPercent{r}"), self.value(f"taxAmount{r}"),
                    self.value(f"discountPercent{r}"), self.value(f"discountAmount{r}"), self.value(f"amount{r}"))


_ROW_ID = re.compile(r"^salePurchaseItemDropdown(\d+)$")
_DIALOG_CLS = re.compile(r"(?i)(modal|dialog|MuiDialog|popup___|confirm)")


def build_observation(nodes: list, in_front: bool, native_dialogs=None) -> Observation:
    by_aid: dict = {}
    for n in nodes:
        if n.aid:
            by_aid.setdefault(n.aid, []).append(n)
    focus = next((n.aid for n in reversed(nodes) if n.focus), "")
    # the form counts as present when its customer field exists with a real position - even when the form is
    # SCROLLED and the field is off-screen (seen live: focusing Received amount scrolls the form)
    party = [n for n in by_aid.get("salePurchasePartyDropdown", []) if n.rect[2] > 0 and n.rect[3] > 0]
    rows = sorted({int(m.group(1)) for n in nodes if n.rect[2] > 0 and (m := _ROW_ID.match(n.aid))})

    sugg = []
    for i, n in enumerate(nodes):
        if n.ctype == "ListItem" and SUGGESTION_ROW.match(n.aid) and n.visible:
            texts = []
            for m in nodes[i + 1:i + 40]:
                if not n.contains(m) and m.rect[2] > 0:
                    break
                if m.ctype == "Text" and m.name.strip():
                    texts.append(m.name.strip())
            first = texts[0] if texts else ""
            add = bool(ADD_ROW_TEXT.match(first) or ADD_ROW_TEXT.match(n.name))
            # highlight = aria-selected (UIA IsSelected); Vyapar uses a generated jss class, not "--highlighted"
            sugg.append(Suggestion(n.aid, n.name, first, texts, n.selected or "suggestion--highlighted" in n.cls, add))

    tab_title = ""
    for n in nodes:
        if n.name.startswith("Close transaction tab to "):
            tab_title = n.name[len("Close transaction tab to "):]
            if n.visible:
                break
    bal = any(n.ctype == "Text" and n.visible and n.name.strip().startswith("BAL:") for n in nodes)
    billing = any(n.ctype == "Text" and n.visible and n.name.strip() == "Billing Address" for n in nodes)
    total = None
    ro_on = None
    ro_amt = None
    for n in nodes:
        if n.ctype == "Edit" and n.name == "Total transaction amount" and n.rect[2] > 0:   # also when scrolled
            total = n.value
        elif n.ctype == "CheckBox" and n.name.startswith("Enable or disable round off"):
            ro_on = (n.toggle == 1)
        elif n.ctype == "Edit" and n.name == "Round off amount":
            ro_amt = n.value
    # Unexpected dialogs: any Window / MuiDialog-like container that does NOT host the Sale form itself
    # (the Sale form is rendered inside a MuiDialog, seen live 2026-11-25).
    dialogs = []
    # the Sale form lives in a MuiDialog. It is identified by ANY of its own anchors (customer field, Total field,
    # Save button) lying inside it - whichever part is in view when the form is scrolled.
    anchors = [x for x in party] + [n for n in nodes if n.rect[2] > 0 and (
        (n.ctype == "Edit" and n.name == "Total transaction amount") or n.aid in ("submit", "btn-sale-form-add-row"))]
    for n in nodes:
        if not n.visible:
            continue
        if n.ctype == "Window" or (n.ctype in ("Group", "Pane", "Custom") and _DIALOG_CLS.search(n.cls)):
            if party and any(n.contains(a) for a in anchors):
                continue
            dialogs.append(f"{n.ctype}:{n.cls[:40]}:{n.name[:40]}")
    return Observation(time.time(), nodes, by_aid, focus, in_front, bool(party), rows, sugg, tab_title, bal, billing, total,
                       ro_on, ro_amt, dialogs, list(native_dialogs or []))


# ---------------------------------------------------------------- controller
_u32 = uia.user32
_ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_u32.EnumWindows.argtypes = [_ENUMPROC, wintypes.LPARAM]
_u32.IsWindowVisible.argtypes = [wintypes.HWND]
_u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
SW_RESTORE = 9


class VyaparController:
    def __init__(self, log):
        self.log = log
        self.pids: set[int] = set()
        self.hwnd = 0
        self.root = None
        self._refs: dict = {}      # aid -> held UIA element (re-resolved when stale)

    def detect(self):
        self.pids = vyapar_pids()
        if not self.pids:
            raise AutomationStop("VYAPAR_NOT_RUNNING", "start Vyapar and open the company first")
        cands = []
        for nd, hwnd in uia.root_windows():
            if nd.pid in self.pids and nd.cls == "Chrome_WidgetWin_1" and hwnd:
                cands.append((nd, hwnd))
        named = [c for c in cands if c[0].name == "VyaparApp"]
        pick = named if named else cands
        if len(pick) != 1:
            raise AutomationStop("VYAPAR_WINDOW_AMBIGUOUS" if pick else "VYAPAR_WINDOW_NOT_FOUND",
                                 f"{len(pick)} candidate Vyapar windows")
        self.root, self.hwnd = pick[0][0].el, pick[0][1]
        self.log("detect", f"Vyapar pids={sorted(self.pids)} hwnd={self.hwnd}")
        return self

    def native_dialogs(self) -> list[str]:
        """Visible top-level windows of any Vyapar process other than the main window (Save/Print/Open dialogs,
        message boxes, extra Electron windows). Win32 EnumWindows: microseconds, no UIA call."""
        out = []
        pids = self.pids

        def cb(hwnd, _):
            if hwnd != self.hwnd and _u32.IsWindowVisible(hwnd) and uia.hwnd_pid(hwnd) in pids:
                r = wintypes.RECT()
                _u32.GetWindowRect(hwnd, ctypes.byref(r))
                ex = _u32.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
                # ignore click-through / never-activating overlays (Vyapar keeps a 45x25 one top-right);
                # a dialog that can take input is neither transparent nor no-activate
                if ex & 0x20 or ex & 0x08000000:
                    return True
                if r.right - r.left > 20 and r.bottom - r.top > 20:
                    buf = ctypes.create_unicode_buffer(64)
                    _u32.GetClassNameW(hwnd, buf, 64)
                    out.append(f"{buf.value}:hwnd={hwnd}")
            return True

        _u32.EnumWindows(_ENUMPROC(cb), 0)
        return out

    def is_foreground(self) -> bool:
        return uia.foreground_hwnd() == self.hwnd

    def bring_to_front(self, timeout=3.0):
        u = uia.user32
        if u.IsIconic(self.hwnd):
            u.ShowWindow(self.hwnd, SW_RESTORE)
        deadline = time.time() + timeout
        attempt = 0
        while time.time() < deadline:
            if self.is_foreground():
                self.log("foreground", f"Vyapar in front (attempt {attempt})")
                return True
            attempt += 1
            if attempt == 1:
                u.SetForegroundWindow(self.hwnd)
            elif attempt == 2:
                try:  # UIA SetFocus on the window element is allowed to take the foreground
                    self.root.SetFocus()
                except Exception:
                    pass
            else:
                fg = uia.foreground_hwnd()
                cur = _k32.GetCurrentThreadId()
                other = u.GetWindowThreadProcessId(fg, None) if fg else 0
                if other and other != cur:
                    u.AttachThreadInput(cur, other, True)
                    u.BringWindowToTop(self.hwnd)
                    u.SetForegroundWindow(self.hwnd)
                    u.AttachThreadInput(cur, other, False)
            time.sleep(0.05)
        raise AutomationStop("FOREGROUND_FAILED", "Vyapar could not be brought to the foreground")

    def observe(self) -> Observation:
        nodes = uia.snapshot(self.root)
        if len(nodes) < 30:
            # Electron re-renders when a form opens; one sparse snapshot is transient.
            time.sleep(0.05)
            nodes = uia.snapshot(self.root)
        return build_observation(nodes, self.is_foreground(), self.native_dialogs())

    def wait(self, pred, what: str, timeout=6.0, poll=0.04, estop=None) -> Observation:
        """Condition-based wait: re-observe every `poll` s until pred(obs) is true."""
        t0 = time.perf_counter()
        last = None
        while True:
            if estop:
                estop.check()
            last = self.observe()
            if pred(last):
                self.log("wait", f"{what} ok in {int((time.perf_counter() - t0) * 1000)} ms")
                return last
            if time.perf_counter() - t0 > timeout:
                raise AutomationStop("TIMEOUT", f"waiting for: {what}")
            time.sleep(poll)

    # ================================================================ FAST, TARGETED READS
    # Full observe() walks ~230 raw nodes (~150 ms). The methods below touch only what a step needs:
    #   held element reference read ~0.2 ms | FindFirst by AutomationId ~11 ms | ListItem / Window query ~15 ms
    def _find(self, cond):
        try:
            return self.root.FindFirstBuildCache(uia.TreeScope_Descendants, cond, uia._cache)
        except Exception:
            return None

    def find_aid(self, aid: str):
        el = self._find(uia.automation().CreatePropertyCondition(uia.P_AID, aid))
        if el:
            self._refs[aid] = el
            return el
        self._refs.pop(aid, None)
        return None

    def ref(self, aid: str):
        """Held reference for `aid`; verified live (AutomationId + non-empty rect re-read) else re-resolved."""
        el = self._refs.get(aid)
        if el is not None:
            try:
                if el.GetCurrentPropertyValue(uia.P_AID) == aid:
                    r = el.GetCurrentPropertyValue(uia.P_RECT)
                    if r is not None and r[2] > 0:
                        return el
            except Exception:
                pass
        return self.find_aid(aid)

    def val(self, aid: str):
        el = self.ref(aid)
        if el is None:
            return None
        try:
            v = el.GetCurrentPropertyValue(uia.P_VALUE)
        except Exception:
            el = self.find_aid(aid)
            if el is None:
                return None
            v = el.GetCurrentPropertyValue(uia.P_VALUE)
        return v if isinstance(v, str) else None

    def node(self, aid: str):
        """Fresh Node (all cached props) for one element, via its held reference."""
        el = self.ref(aid)
        if el is None:
            return None
        try:
            return uia._to_node(-1, el.BuildUpdatedCache(uia._cache))
        except Exception:
            el = self.find_aid(aid)
            return uia._to_node(-1, el.BuildUpdatedCache(uia._cache)) if el else None

    def focus_aid(self) -> str:
        f = uia.focused_element()
        return f.aid if f else ""

    def by_name(self, ctype: int, name: str):
        A = uia.automation()
        cond = A.CreateAndCondition(A.CreatePropertyCondition(uia.P_CTYPE, ctype),
                                    A.CreatePropertyCondition(uia.P_NAME, name))
        el = self._find(cond)
        return uia._to_node(-1, el) if el else None

    def total_value(self):
        key = "#total"
        el = self._refs.get(key)
        try:
            if el is not None and el.GetCurrentPropertyValue(uia.P_NAME) == "Total transaction amount":
                v = el.GetCurrentPropertyValue(uia.P_VALUE)
                return v if isinstance(v, str) else None
        except Exception:
            pass
        n = self.by_name(50004, "Total transaction amount")
        if n is None:
            return None
        self._refs[key] = n.el
        return n.value

    def suggestions(self, with_texts=False) -> list:
        """Visible autosuggest rows only (one ListItem query, not a full tree walk)."""
        A = uia.automation()
        try:
            arr = self.root.FindAllBuildCache(uia.TreeScope_Descendants,
                                              A.CreatePropertyCondition(uia.P_CTYPE, 50007), uia._cache)
        except Exception:
            return []
        out = []
        for i in range(arr.Length):
            n = uia._to_node(i, arr.GetElement(i))
            if not (SUGGESTION_ROW.match(n.aid) and n.visible):
                continue
            texts = uia.children_texts(n) if with_texts else []
            first = texts[0] if texts else ""
            add = bool(ADD_ROW_TEXT.match(first) or ADD_ROW_TEXT.match(n.name))
            out.append(Suggestion(n.aid, n.name, first, texts, n.selected or "suggestion--highlighted" in n.cls, add))
        return out

    def dom_dialogs(self) -> list:
        """In-page dialogs: every visible UIA Window except the one hosting the Sale form (one Window query).
        Proven live: Vyapar's 'changes will be discarded' prompt is reported here."""
        A = uia.automation()
        try:
            arr = self.root.FindAllBuildCache(uia.TreeScope_Descendants,
                                              A.CreatePropertyCondition(uia.P_CTYPE, 50032), uia._cache)
        except Exception:
            return []
        party = self.node("salePurchasePartyDropdown")
        anchors = []
        if party is not None and party.rect[2] > 0:
            anchors = [party] + [x for x in (self.node("submit"), self.node("btn-sale-form-add-row")) if x is not None]
            tot = self.by_name(50004, "Total transaction amount")
            if tot is not None:
                anchors.append(tot)
        out = []
        for i in range(arr.Length):
            n = uia._to_node(i, arr.GetElement(i))
            if not n.visible:
                continue
            if anchors and any(a.rect[2] > 0 and n.contains(a) for a in anchors):   # the Sale form, maybe scrolled
                continue
            out.append(f"Window:{n.cls[:40]}:{n.name[:40]}")
        return out

    def check_fast(self, estop=None, expect_form=True):
        """Same safety conditions as verifier.check_safe, implemented with targeted reads (~15 ms)."""
        if estop:
            estop.check()
        if not self.is_foreground():
            raise AutomationStop("FOREGROUND_CHANGED", "Vyapar is no longer the foreground window")
        nd = self.native_dialogs()
        if nd:
            raise AutomationStop("UNEXPECTED_DIALOG", f"native window: {nd[0]}")
        dd = self.dom_dialogs()
        if dd:
            raise AutomationStop("UNEXPECTED_DIALOG", dd[0])
        if expect_form and self.ref("salePurchasePartyDropdown") is None:
            raise AutomationStop("UNEXPECTED_NAVIGATION", "the Sale form is no longer shown")

    def wait_fast(self, pred, what: str, timeout=4.0, poll=0.02, estop=None, safe=True):
        """Condition wait with targeted reads. pred() reads only what it needs. Safety checked every poll."""
        t0 = time.perf_counter()
        while True:
            if safe:
                self.check_fast(estop)
            elif estop:
                estop.check()
            r = pred()
            if r:
                self.log("wait", f"{what} ok in {int((time.perf_counter() - t0) * 1000)} ms")
                return r
            if time.perf_counter() - t0 > timeout:
                raise AutomationStop("TIMEOUT", f"waiting for: {what}")
            time.sleep(poll)
