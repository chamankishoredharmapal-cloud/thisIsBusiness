"""Vyapar Commands - the command window in front of the existing agent / safety / Vyapar engine.

Wispr Flow is the ONLY speech application. This window has NO microphone, NO speech recognition and NO hotkey:
it is a text command box. You dictate with Wispr's own shortcut; Wispr types the finished sentence into the
focused command box. A Wispr insertion (a paste, or >=10 characters within 0.3 s) is submitted once the box has
not changed for "wispr_settle_ms"; anything typed by hand is submitted with Enter (never a partial command).
The text goes to Agent.submit() -> existing NLU / safety / LiveBill engine. After each Vyapar action the command
box takes the keyboard back, so the next dictation lands here and never in Vyapar.
Never saves: you check the bill in Vyapar and save/print it yourself."""
from __future__ import annotations

import datetime
import json
import os
import queue
import threading
import time
import tkinter as tk

from . import catalog as catalog_mod
from . import commands as cmd_ref
from . import config
from . import speech as speech_mod
from . import voice_status as VS
from .tts_fast import Speaker

WH_KEYBOARD_LL = 13
WM_PASTE = 0x0302
GWL_WNDPROC = -4
LLKHF_LOWER_IL_INJECTED = 0x02
LLKHF_INJECTED = 0x10
VK_PACKET = 0xE7


def is_injected_key(vk_code: int, flags: int) -> bool:
    """True when a low-level Windows keyboard event was software-injected (Wispr / SendInput / keybd_event)."""
    return bool((int(flags) & (LLKHF_INJECTED | LLKHF_LOWER_IL_INJECTED)) or int(vk_code) == VK_PACKET)

BG, CARD, INK, MUTED = "#f6f7f9", "#ffffff", "#1d2430", "#6b7280"
COL = {"LISTENING": "#9ca3af", "UNDERSTANDING": "#d97706", "INSPECTING_SCREEN": "#7c3aed", "CLARIFYING": "#c2410c",
       "EXECUTING": "#2563eb", "VERIFYING": "#2563eb", "READY_FOR_APPROVAL": "#16a34a", "WAITING_FOR_HUMAN": "#dc2626",
       "RECOVERING": "#dc2626", "LOADING": "#9ca3af"}
STATE_TEXT = {"LISTENING": "READY"}
OP_COL = {"SUCCESS": "#16a34a", "EXECUTING": "#2563eb", "VERIFYING": "#2563eb", "NEEDS_INPUT": "#c2410c",
          "CONFIRMATION_REQUIRED": "#c2410c", "AUTH_REQUIRED": "#b45309", "NOT_ACTIVATED": "#6b7280"}
for _s in ("AMBIGUOUS", "INVALID_COMMAND", "NOT_FOUND", "DUPLICATE", "NOT_READY", "AUTH_FAILED",
           "CONFIRMATION_CANCELLED", "EXECUTION_FAILED", "VERIFICATION_FAILED"):
    OP_COL[_s] = "#dc2626"


class AgentUI:
    def __init__(self, root):
        self.root = root
        self.cfg = config.load()
        self.q: queue.Queue = queue.Queue()
        self.sp = None                          # speech.WisprText, set when loaded
        self.agent = None
        self.utt_t = None
        self.speaker = Speaker(on_event=lambda e: None)
        if not self.cfg.get("speak_replies", False):     # replies are shown in the window; spoken only if enabled
            self.speaker.say = lambda *a, **k: None
        os.makedirs(config.LOG_DIR, exist_ok=True)
        root.title("Vyapar Commands (Wispr) - never saves")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = 540, min(700, sh - 60)
        root.geometry(f"{w}x{h}+{sw - w - 10}+0")
        root.configure(bg=BG)
        top = tk.Frame(root, bg=BG)
        top.pack(fill="x", padx=12, pady=(10, 4))
        bar = tk.Frame(top, bg=BG)
        bar.pack(fill="x")
        self.state = tk.Label(bar, text="LOADING", bg=COL["LOADING"], fg="white", font=("Segoe UI", 9, "bold"), padx=6)
        self.state.pack(side="left", anchor="w")
        # C05: the emergency stop is always one click away (also: Pause key, Scroll Lock, automation\STOP file)
        tk.Button(bar, text="■ STOP", command=self._estop_clicked, bg="#b91c1c", fg="white", relief="flat",
                  font=("Segoe UI", 9, "bold"), takefocus=0, padx=8).pack(side="right")
        self._status = {"state": "LOADING", "heard": None, "reply": None, "firm": None, "op": None}
        self.reply = tk.Label(top, text="", bg=BG, fg=INK, font=("Segoe UI", 16, "bold"), wraplength=500,
                              justify="left", anchor="w")
        self.reply.pack(fill="x", pady=(4, 0))
        self.heard = tk.Label(top, text="Starting...", bg=BG, fg=MUTED, font=("Segoe UI", 10), wraplength=500,
                              justify="left", anchor="w")
        self.heard.pack(fill="x")
        # ---- operation panel: interpreted command / current firm / status / verification (executor.py events)
        opf = tk.Frame(top, bg=CARD, highlightthickness=1, highlightbackground="#e5e7eb")
        opf.pack(fill="x", pady=(6, 0))
        self.op_vars = {}
        for r, (key, label) in enumerate((("company", "Company"), ("command", "Command"), ("firm", "Firm"),
                                          ("status", "Status"), ("verification", "Verified"), ("disabled", "Off"))):
            tk.Label(opf, text=label, bg=CARD, fg=MUTED, font=("Segoe UI", 8, "bold"), anchor="w", width=9).grid(
                row=r, column=0, sticky="nw", padx=(6, 2), pady=1)
            v = tk.StringVar(value="-")
            lbl = tk.Label(opf, textvariable=v, bg=CARD, fg=INK, font=("Segoe UI", 9), anchor="w", justify="left",
                           wraplength=420)
            lbl.grid(row=r, column=1, sticky="w", pady=1)
            self.op_vars[key] = (v, lbl)
        opf.grid_columnconfigure(1, weight=1)
        # ---- password box: shown only when an operation needs authentication; typed BY HAND (paste / dictation refused)
        self.pwf = tk.Frame(top, bg="#fef3c7")
        tk.Label(self.pwf, text="Password (type it by hand):", bg="#fef3c7", fg="#92400e",
                 font=("Segoe UI", 9, "bold")).pack(side="left", padx=6, pady=4)
        self.pvar = tk.StringVar()
        self.pbox = tk.Entry(self.pwf, textvariable=self.pvar, show="•", font=("Segoe UI", 11), width=16)
        self.pbox.pack(side="left", pady=4)
        self.pbox.bind("<Return>", lambda e: self._send_password())
        for seq in ("<<Paste>>", "<Control-v>", "<Control-V>", "<Shift-Insert>", "<Button-2>"):
            self.pbox.bind(seq, lambda e: self._refuse_pw("Paste isn't allowed. Type the password by hand."))
        self.pbox.bind("<Destroy>", lambda e: self._uninstall_pw_guards())
        self.pvar.trace_add("write", lambda *a: self._pw_changed())
        self._pw_chg = []
        self._pw_kb_hook = None
        self._pw_kb_proc = None
        self._pw_wnd_orig = None
        self._pw_wnd_proc = None
        self._pw_hwnd = None
        self._pw_injected = False
        self._pw_refuse_pending = False
        tk.Button(self.pwf, text="OK", command=self._send_password, relief="flat", bg="#fde68a").pack(side="left", padx=4)
        tk.Button(self.pwf, text="Cancel", command=self._cancel_password, relief="flat", bg="#e5e7eb").pack(side="left")
        self.pw_note = tk.Label(self.pwf, text="", bg="#fef3c7", fg="#b91c1c", font=("Segoe UI", 8))
        self.pw_note.pack(side="left", padx=6)
        # ---- manual approval (Phase 2.5): the ONLY way a persistent write is committed. Shown with the exact preview.
        self.apf = tk.Frame(top, bg="#dcfce7", highlightthickness=1, highlightbackground="#16a34a")
        self.ap_text = tk.Label(self.apf, text="", bg="#dcfce7", fg="#14532d", font=("Segoe UI", 9, "bold"),
                                wraplength=480, justify="left", anchor="w")
        self.ap_text.pack(fill="x", padx=6, pady=(4, 2))
        apb = tk.Frame(self.apf, bg="#dcfce7")
        apb.pack(fill="x", padx=6, pady=(0, 4))
        self.ap_btn = tk.Button(apb, text="APPROVE", command=self._approve_clicked, bg="#16a34a", fg="white",
                                relief="flat", font=("Segoe UI", 9, "bold"), takefocus=0)
        self.ap_btn.pack(side="left")
        tk.Button(apb, text="Reject", command=self._reject_clicked, relief="flat", bg="#e5e7eb",
                  takefocus=0).pack(side="left", padx=6)
        self._ap_req = None
        # ---- emergency-stop latch and unknown outcomes: cleared only by a person
        self.warnf = tk.Frame(top, bg="#fee2e2")
        self.warn_text = tk.Label(self.warnf, text="", bg="#fee2e2", fg="#991b1b", font=("Segoe UI", 9, "bold"),
                                  wraplength=360, justify="left", anchor="w")
        self.warn_text.pack(side="left", fill="x", expand=True, padx=6, pady=4)
        self.warn_btn = tk.Button(self.warnf, text="", command=self._warn_clicked, relief="flat", bg="#fecaca",
                                  takefocus=0)
        self.warn_btn.pack(side="right", padx=6, pady=4)
        self._warn_kind = None
        # ---- the command box (Wispr types here)
        wf = tk.Frame(root, bg=BG)
        wf.pack(fill="x", padx=12, pady=(4, 4))
        self.focus_lbl = tk.Label(wf, text="", bg=BG, fg=MUTED, font=("Segoe UI", 9, "bold"), anchor="w")
        self.focus_lbl.pack(fill="x")
        self.wvar = tk.StringVar()
        self.wbox = tk.Entry(wf, textvariable=self.wvar, font=("Segoe UI", 13), relief="solid", bd=1)
        self.wbox.pack(fill="x", ipady=6)
        self.wbox.bind("<Return>", lambda e: self._commit(by="enter"))
        self.wbox.bind("<<Paste>>", lambda e: self._mark_insert("paste"))
        self.wvar.trace_add("write", lambda *a: self._changed())
        self._deb = None
        self._ins = None                        # 'paste' | 'burst' -> auto-submit; None -> wait for Enter
        self._chg = []                          # (time, length) of recent changes: machine-typed burst detection
        strip = tk.Frame(root, bg="#eef2ff")
        strip.pack(fill="x", padx=12, pady=(0, 4))
        tk.Label(strip, text=cmd_ref.STRIP, bg="#eef2ff", fg="#3730a3", font=("Segoe UI", 9), wraplength=400,
                 justify="left", anchor="w").pack(side="left", fill="x", expand=True, padx=6, pady=3)
        tk.Button(strip, text="Commands", command=lambda: self._show_reference(), relief="flat", bg="#c7d2fe",
                  takefocus=0).pack(side="right", padx=4, pady=3)
        self.ref_win = None
        tk.Label(root, text="BILL (live from Vyapar)", bg=BG, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=12)
        self.billbox = tk.Text(root, height=10, bg=CARD, fg=INK, relief="flat", font=("Consolas", 10), padx=8, pady=6)
        self.billbox.pack(fill="x", padx=12)
        tk.Label(root, text="DEBUG (text / intent / action / read-back / timing)", bg=BG, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=12, pady=(6, 0))
        self.dbg = tk.Text(root, height=14, bg="#111827", fg="#d1d5db", relief="flat", font=("Consolas", 8), padx=6, pady=4)
        self.dbg.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        for t in (self.billbox, self.dbg):
            t.configure(state="disabled")
        root.after(40, self._pump)
        root.after(300, self._focus_watch)
        threading.Thread(target=self._load, daemon=True).start()

    # ------------------------------------------------------------ startup
    def _load(self):
        try:
            t = time.perf_counter()
            cat = catalog_mod.load_for_app(self.cfg["company_file"])   # Business Index, refreshed read-only
            sp = speech_mod.WisprText(self._on_transcript)
            import sys
            if config.AUTOMATION_DIR not in sys.path:
                sys.path.insert(0, config.AUTOMATION_DIR)
            from vyapar_operator.live_bill import LiveBill
            from .agent import Agent
            cf = self.cfg["company_file"]
            ag = Agent(cat, LiveBill(), self._from_agent, reload_catalog=lambda: catalog_mod.load_for_app(cf))
            self.q.put(("loaded", (cat, sp, ag, time.perf_counter() - t)))
        except Exception as e:
            self.q.put(("fatal", f"{type(e).__name__}: {e}"))

    def _on_transcript(self, result, t_end):
        self.q.put(("transcript", (result, t_end)))

    def _from_agent(self, kind, payload):
        self.q.put(("agent_" + kind, payload))

    # ------------------------------------------------------------ command box
    def box_ready(self) -> bool:
        """Will a Wispr insertion land in the command box right now?"""
        try:
            return self._is_front() and self.root.focus_get() is self.wbox
        except Exception:
            return False

    def _focus_watch(self):
        self._estop_watch()
        ok = self.box_ready()
        if ok != getattr(self, "_last_ready", None):
            self._last_ready = ok
            self.focus_lbl.configure(
                text="● Ready - Wispr will type into this box" if ok else
                "● Click in this box before you dictate (the keyboard is in another window)",
                fg="#16a34a" if ok else "#c2410c")
        self.root.after(300, self._focus_watch)

    def _take_keyboard(self):
        """After Vyapar was driven: give the keyboard back to the command box (next dictation lands here)."""
        self._refocus()
        self.wbox.focus_force()

    def _mark_insert(self, how):
        self._ins = how
        return None                              # let Tk perform the paste

    def _changed(self):
        now = time.perf_counter()
        n = len(self.wvar.get())
        self._chg = [(t, k) for t, k in self._chg if now - t < 0.3] + [(now, n)]
        if self._ins is None and len(self._chg) > 1 and self._chg[-1][1] - self._chg[0][1] >= 10:
            self._ins = "burst"                 # >=10 characters in 0.3 s: machine-typed (Wispr), not a person
        if self._ins and n:
            if self._deb:
                self.root.after_cancel(self._deb)
            self._deb = self.root.after(int(self.cfg.get("wispr_settle_ms", 400)), lambda: self._commit(by=self._ins))

    def _commit(self, by):
        """by: 'paste' / 'burst' (Wispr inserted it and the text has stopped changing) or 'enter'."""
        self._deb = None
        text = self.wvar.get()
        if not text.strip():
            self._ins, self._chg = None, []
            return "break"
        if self.agent and self.agent.wants_password():
            self.wvar.set("")
            self._ins, self._chg = None, []
            self._log({"command_box": by, "chars": len(text), "refused": "password_pending"})
            self._append_dbg("COMMAND BOX ignored while the password box is required")
            return "break"
        if self.sp is None:
            self._ins, self._chg = None, []
            return "break"
        self.wvar.set("")
        self._ins, self._chg = None, []
        self.utt_t = time.perf_counter()
        self._log({"command_box": by, "chars": len(text)})
        self.sp.text_arrived(text, typed=(by == "enter"))
        return "break"

    # ------------------------------------------------------------ manual approval / emergency stop / reconcile
    def _approval_request(self, req):
        """From ManualApprover.request (any thread) -> shown on the Tk thread."""
        self.q.put(("approval_request", req))

    def _show_approval(self, req):
        self._ap_req = req
        if req is None:
            if self.apf.winfo_manager():
                self.apf.pack_forget()
            return
        op = (req.get("binding") or {}).get("operation", "")
        word = "CONFIRM" if op in ("DELETE_BILL", "CANCEL_INVOICE", "UPDATE_PAYMENT", "MARK_PAID", "MARK_PARTIAL",
                                   "MARK_UNPAID") else "APPROVE"
        self.ap_text.configure(text=f"{req.get('summary')}\nCheck it in Vyapar. Nothing is saved until you click {word}.")
        self.ap_btn.configure(text=word, state="normal")
        if not self.apf.winfo_manager():
            self.apf.pack(fill="x", pady=(6, 0))

    def _approve_clicked(self):
        """Tk button handler = the person. Creates the single-use approval and hands it to the agent."""
        req, self._ap_req = self._ap_req, None
        self.ap_btn.configure(state="disabled")             # double-click cannot approve twice
        if not req or not self.agent:
            return
        try:
            token = self.agent.approver.approve(req["request_id"])
        except PermissionError as e:
            self.ap_text.configure(text=f"Not approved: {e}.")
            return
        self._log({"manual_approval": (req.get("binding") or {}).get("operation"), "op_id":
                   (req.get("binding") or {}).get("op_id")})
        self.agent.submit_manual(token)
        self.apf.pack_forget()

    def _reject_clicked(self):
        self._ap_req = None
        if self.agent:
            self.agent.approver.cancel_all("rejected in the window")
            self.agent.submit("cancel")
        self.apf.pack_forget()

    def _estop_clicked(self):
        """The window's STOP button: engine STOP file + every authorization void + input latched until RESUME."""
        try:
            VS.request_stop("command window STOP button")
        except Exception as e:
            self._append_dbg(f"STOP file could not be written: {e}")
        if self.agent:
            self.agent.ops.invalidate_all("emergency stop (window STOP button)")
        self._ap_req = None
        self.apf.pack_forget()
        self._hide_password()
        self._refresh_warnings()

    def _estop_watch(self):
        """Pause key / Scroll Lock / a STOP file from the dashboard: void pending authorizations at once, not only at
        the next write."""
        ag = self.agent
        if ag and not ag.ops.halted:
            why = ag.ops.estop_active()
            if why:
                ag.ops.invalidate_all(f"emergency stop: {why}")
                self._ap_req = None
                self.apf.pack_forget()
                self._hide_password()
                self._refresh_warnings()

    def _publish(self):
        try:
            VS.write(VS.build(self.agent, self._status, self.cfg))
        except Exception as e:
            self._append_dbg(f"status publish failed: {type(e).__name__}")

    def _refresh_warnings(self):
        ag = self.agent
        if not ag:
            return
        try:
            self._op_set("disabled", ", ".join(d["operation"] for d in VS.disabled_operations(ag.ops.cfg, ag.ops.op))
                         or "-")
        except Exception:
            pass
        un = ag.ops.unresolved()
        if ag.ops.halted:
            self._warn_kind = ("resume", None)
            self.warn_text.configure(text=f"Emergency stop: {ag.ops.halted}. No automated input until you resume.")
            self.warn_btn.configure(text="RESUME")
        elif un:
            u = un[0]
            self._warn_kind = ("reconcile", u)
            if str(u.get("op_id", "")).startswith("?"):
                self.warn_text.configure(text=f"INTEGRITY: {u.get('operation')} - {u.get('detail')}. Check Vyapar. "
                                              f"No change is allowed until you accept it.")
            else:
                self.warn_text.configure(text=f"UNKNOWN RESULT: {u.get('operation')} ({u['op_id']}). Check Vyapar. "
                                              f"No other change is allowed until you reconcile it.")
            self.warn_btn.configure(text="I checked - reconcile")
        else:
            self._warn_kind = None
        if self._warn_kind and not self.warnf.winfo_manager():
            self.warnf.pack(fill="x", pady=(6, 0))
        elif not self._warn_kind and self.warnf.winfo_manager():
            self.warnf.pack_forget()
        self._publish()

    def _warn_clicked(self):
        from tkinter import messagebox
        kind = self._warn_kind
        if not kind or not self.agent:
            return
        if kind[0] == "resume":
            if messagebox.askyesno("Resume", "Is Vyapar safe to type into again (nothing half-done on screen)?"):
                try:
                    VS.clear_stop()
                except OSError as e:
                    messagebox.showwarning("Resume", f"The STOP file could not be removed ({e}). Still stopped.")
                    return
                self.agent.ops.resume_after_stop()
        else:
            u = kind[1]
            if str(u.get("op_id", "")).startswith("?"):
                if messagebox.askyesno("Integrity", f"{u.get('operation')}: {u.get('detail')}.\n\nRecords may be "
                                       f"missing. You checked every recent change in Vyapar by hand and accept the "
                                       f"file as it is now? (This is recorded.)", icon="warning"):
                    self.agent.ops.reconcile(u["op_id"], "accepted by the person after checking Vyapar (window button)")
                self._refresh_warnings()
                return
            if messagebox.askyesno("Reconcile", f"{u.get('operation')} {u['op_id']}: you checked in Vyapar what "
                                                f"really happened and will fix it there by hand if needed?"):
                self.agent.ops.reconcile(u["op_id"], "checked by the person in Vyapar (window button)")
        self._refresh_warnings()

    # ------------------------------------------------------------ operation panel / password box
    def _op_event(self, v):
        cmd = v.get("command") or {}
        args = ", ".join(f"{k}={cmd[k]}" for k in cmd if k != "operation")
        self._op_set("command", f"{v.get('operation') or '-'}" + (f"  ({args})" if args else "")
                     + (f"   [{v.get('security')}]" if v.get("security") else ""))
        st = v.get("status") or "-"
        self._op_set("status", st, OP_COL.get(st, INK))
        self._op_set("verification", v.get("verification") or ("not verified" if st == "VERIFICATION_FAILED" else "-"))
        if v.get("firm"):
            self._op_set("firm", v["firm"])
        if v.get("needs_password"):
            self._show_password()
        else:
            self._hide_password()

    def _op_set(self, key, text, color=INK):
        var, lbl = self.op_vars[key]
        var.set(text)
        lbl.configure(fg=color)

    def _show_password(self):
        if not self.pwf.winfo_manager():
            self.pwf.pack(fill="x", pady=(6, 0))
        self.pw_note.configure(text="")
        self._pw_chg = []
        self._pw_injected = False
        self.pvar.set("")
        self._install_pw_guards()
        self.pbox.focus_force()

    def _hide_password(self):
        self._uninstall_pw_guards()
        self._pw_chg = []
        self._pw_injected = False
        self.pvar.set("")
        if self.pwf.winfo_manager():
            self.pwf.pack_forget()
            self._take_keyboard()

    def _refuse_pw(self, why):
        self._pw_chg = []
        self._pw_injected = False
        self.pvar.set("")
        self.pw_note.configure(text=why)
        return "break"

    def _on_injected_key(self):
        self._pw_injected = True
        if not self._pw_refuse_pending:
            self._pw_refuse_pending = True
            self.root.after(1, self._refuse_injected_pw)

    def _refuse_injected_pw(self):
        self._pw_refuse_pending = False
        self._refuse_pw("Injected / dictated text isn't accepted. Type it by hand.")

    def _handle_ll_key(self, vk_code: int, flags: int) -> bool:
        """Return True to block an injected keystroke while the password box is active in the foreground window."""
        if self.pwf.winfo_manager() and self._is_front() and is_injected_key(vk_code, flags):
            self._on_injected_key()
            return True
        return False

    def _install_pw_guards(self):
        """Install OS-level WM_PASTE subclassing on pbox and WH_KEYBOARD_LL injected-key guard while visible."""
        try:
            import ctypes
            from ctypes import wintypes as wt
            u = ctypes.windll.user32
        except Exception:
            return
        try:
            self.pbox.update_idletasks()
            hwnd = self.pbox.winfo_id()
            if hwnd and self._pw_wnd_orig is None:
                wndproc_t = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
                set_wl = getattr(u, "SetWindowLongPtrW", u.SetWindowLongW)
                set_wl.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_void_p]
                set_wl.restype = ctypes.c_void_p
                u.CallWindowProcW.argtypes = [ctypes.c_void_p, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
                u.CallWindowProcW.restype = ctypes.c_ssize_t

                def _pbox_wndproc(h, msg, wp, lp):
                    try:
                        if msg == WM_PASTE:
                            self.root.after(1, lambda: self._refuse_pw("Paste isn't allowed. Type the password by hand."))
                            return 0
                    except Exception:
                        pass
                    return u.CallWindowProcW(self._pw_wnd_orig, h, msg, wp, lp)

                proc = wndproc_t(_pbox_wndproc)
                orig = set_wl(hwnd, GWL_WNDPROC, ctypes.cast(proc, ctypes.c_void_p))
                if orig:
                    self._pw_hwnd = hwnd
                    self._pw_wnd_orig = orig
                    self._pw_wnd_proc = proc
        except Exception as e:
            self._append_dbg(f"password paste guard unavailable: {type(e).__name__}")
        try:
            if self._pw_kb_hook is None:
                class _KBDLLHOOKSTRUCT(ctypes.Structure):
                    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

                ll_t = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)
                u.SetWindowsHookExW.argtypes = [ctypes.c_int, ll_t, wt.HINSTANCE, wt.DWORD]
                u.SetWindowsHookExW.restype = ctypes.c_void_p
                u.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wt.WPARAM, wt.LPARAM]
                u.CallNextHookEx.restype = ctypes.c_ssize_t
                u.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
                u.UnhookWindowsHookEx.restype = wt.BOOL

                def _ll_kb(n_code, w_param, l_param):
                    try:
                        if n_code >= 0 and l_param:
                            kb = ctypes.cast(l_param, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents
                            if self._handle_ll_key(kb.vkCode, kb.flags):
                                return 1
                    except Exception:
                        pass
                    return u.CallNextHookEx(self._pw_kb_hook, n_code, w_param, l_param)

                proc = ll_t(_ll_kb)
                hook = u.SetWindowsHookExW(WH_KEYBOARD_LL, proc, None, 0)
                if hook:
                    self._pw_kb_hook = hook
                    self._pw_kb_proc = proc
        except Exception as e:
            self._append_dbg(f"password keyboard hook unavailable: {type(e).__name__}")

    def _uninstall_pw_guards(self):
        try:
            import ctypes
            from ctypes import wintypes as wt
            u = ctypes.windll.user32
        except Exception:
            return
        if self._pw_kb_hook is not None:
            try:
                u.UnhookWindowsHookEx(self._pw_kb_hook)
            except Exception:
                pass
            self._pw_kb_hook = None
            self._pw_kb_proc = None
        if self._pw_wnd_orig is not None and self._pw_hwnd:
            try:
                set_wl = getattr(u, "SetWindowLongPtrW", u.SetWindowLongW)
                set_wl.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_void_p]
                set_wl.restype = ctypes.c_void_p
                set_wl(self._pw_hwnd, GWL_WNDPROC, self._pw_wnd_orig)
            except Exception:
                pass
            self._pw_wnd_orig = None
            self._pw_wnd_proc = None
            self._pw_hwnd = None

    def _pw_changed(self):
        """Reject multi-character single-write insertions while allowing single-key human typing at any speed."""
        now = time.perf_counter()
        n = len(self.pvar.get())
        if n == 0:
            self._pw_chg = []
            return
        prev = self._pw_chg[-1][1] if self._pw_chg else 0
        self._pw_chg = [(t, k) for t, k in self._pw_chg if now - t < 0.25] + [(now, n)]
        if len(self._pw_chg) > 1 and (n - prev) >= 4:
            self._pw_chg = []
            self.root.after(1, lambda: self._refuse_pw("Dictated / pasted text isn't accepted. Type it by hand."))

    def _send_password(self):
        if self._pw_injected:
            return self._refuse_pw("Injected / dictated text isn't accepted. Type it by hand.")
        pw = self.pvar.get()
        self._pw_chg = []
        self.pvar.set("")                        # never kept in the window
        if pw and self.agent:
            self.agent.submit_password(pw)
        return "break"

    def _cancel_password(self):
        self._hide_password()
        if self.agent:
            self.agent.submit("cancel", {"control": "cancel"})

    # ------------------------------------------------------------ command reference window (HELP / lists)
    def _show_reference(self, listing=None):
        if self.ref_win is None or not self.ref_win.winfo_exists():
            w = tk.Toplevel(self.root)
            w.title("Vyapar Commands - what you can say")
            w.configure(bg=BG)
            sw = self.root.winfo_screenwidth()
            w.geometry(f"520x640+{max(0, sw - 540 - 530)}+0")
            self.ref_txt = tk.Text(w, bg=CARD, fg=INK, relief="flat", font=("Segoe UI", 10), padx=10, pady=8, wrap="word")
            self.ref_txt.pack(fill="both", expand=True, padx=8, pady=8)
            self.ref_win = w
        body = cmd_ref.reference_text()
        if listing:
            body = (f"{listing['title'].upper()} ({len(listing['names'])})\n" +
                    "\n".join(f"  {n}" for n in listing["names"]) + "\n\n" + body)
        self.ref_txt.configure(state="normal")
        self.ref_txt.delete("1.0", "end")
        self.ref_txt.insert("end", body)
        self.ref_txt.configure(state="disabled")
        self.ref_win.deiconify()

    # ------------------------------------------------------------ focus (Windows)
    def _hwnd(self):
        try:
            return int(self.root.wm_frame(), 16)
        except Exception:
            return 0

    def _is_front(self):
        import ctypes
        return bool(self._hwnd()) and ctypes.windll.user32.GetForegroundWindow() == self._hwnd()

    def _fg_title(self):
        import ctypes
        u = ctypes.windll.user32
        u.GetForegroundWindow.restype = ctypes.c_void_p
        buf = ctypes.create_unicode_buffer(200)
        u.GetWindowTextW(ctypes.c_void_p(u.GetForegroundWindow()), buf, 200)
        return buf.value

    def _refocus(self):
        """Bring this window to the front after the engine brought Vyapar there."""
        import ctypes
        from ctypes import wintypes as wt
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        u.GetForegroundWindow.restype = wt.HWND
        u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.c_void_p]
        u.SetForegroundWindow.argtypes = [wt.HWND]
        me = self._hwnd()
        fg = u.GetForegroundWindow()
        if not me or fg == me:
            return
        other, cur = u.GetWindowThreadProcessId(fg, None), k.GetCurrentThreadId()
        attached = bool(other) and u.AttachThreadInput(other, cur, True)
        try:
            u.SetForegroundWindow(me)
        finally:
            if attached:
                u.AttachThreadInput(other, cur, False)
        self.root.focus_force()

    # ------------------------------------------------------------ display
    def _set_state(self, state):
        self.state.configure(text=STATE_TEXT.get(state, state), bg=COL.get(state, "#9ca3af"))

    def _append_dbg(self, s):
        self.dbg.configure(state="normal")
        self.dbg.insert("end", s + "\n")
        self.dbg.see("end")
        self.dbg.configure(state="disabled")

    def _bill(self, b):
        lines = [f"Firm: {b.get('firm') or '-'}    Customer: {b.get('customer') or '-'}    [{b.get('status')}]"]
        for r in b["rows"]:
            lines.append(f" {r['n']}. {r['name'][:22]:<22} {r['qty']:>5} x {r['rate']:>8}  = {r['amount'] or '':>9}  (row {r['vrow'] + 1 if r['vrow'] is not None else '?'})")
        if not b["rows"]:
            lines.append(" (no items)")
        if b.get("removed"):
            lines.append(f" removed: {', '.join(b['removed'])}  (say 'put it back')")
        lines.append(f" Received: {b.get('received') if b.get('received') not in (None, '') else 'not said'}"
                     + (f"    TOTAL (verified): {b['total']}" if b.get("total") else ""))
        if b.get("unresolved"):
            lines.append(f" not added yet: {', '.join(b['unresolved'])}")
        if b.get("pending"):
            lines.append(f" ? {b['pending']}")
        tabs = b.get("tabs") or []
        if len(tabs) > 1:
            lines.append(" OPEN BILLS: " + " | ".join(("> " if t["active"] else "") + f"{t['tab']}: {t['state']}"
                                                     for t in tabs))
        self.billbox.configure(state="normal")
        self.billbox.delete("1.0", "end")
        self.billbox.insert("end", "\n".join(lines))
        self.billbox.configure(state="disabled")

    def _log(self, rec):
        rec["time"] = datetime.datetime.now().isoformat(timespec="milliseconds")
        with open(os.path.join(config.LOG_DIR, time.strftime("agent-%Y%m%d.jsonl")), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")

    def _log_pipeline(self, tr):
        """One line per command in logs\\pipeline-YYYYMMDD.jsonl, and a compact stage view in the debug pane:
        where did it go wrong - Wispr's text, normalisation, intent, validation, or Vyapar?"""
        tr = dict(tr, time=datetime.datetime.now().isoformat(timespec="milliseconds"))
        with open(os.path.join(config.LOG_DIR, time.strftime("pipeline-%Y%m%d.jsonl")), "a", encoding="utf-8") as f:
            f.write(json.dumps(tr, default=str) + "\n")
        va, ex = tr.get("validated") or {}, tr.get("execution") or {}
        self._append_dbg(f"  1 RAW        [{tr.get('provider') or '?'}] {str(tr.get('raw_transcript')).strip()}")
        self._append_dbg(f"  2 NORMALIZED {tr.get('normalized')}")
        self._append_dbg(f"  3 INTENT     {', '.join(tr.get('intents') or []) or '-'}  ({tr.get('nlu_status')})")
        self._append_dbg(f"  4 ENTITIES   {json.dumps(tr.get('entities'), default=str)[:160]}")
        self._append_dbg(f"  5 VALIDATED  {va.get('outcome')}" + (f" -> asks: {va['question']}" if va.get("question") else "")
                         + (f"  changes: {json.dumps(va.get('changes'), default=str)[:160]}" if va.get("changes") else ""))
        self._append_dbg(f"  6 EXECUTION  state={ex.get('state')} ops={ex.get('ops')} {ex.get('after_asr_ms')} ms"
                         + (f" ERROR {ex['error']}" if ex.get("error") else ""))

    def _pump(self):
        try:
            while True:
                kind, v = self.q.get_nowait()
                if kind == "loaded":
                    cat, self.sp, self.agent, secs = v
                    self.agent.approver.on_request = self._approval_request
                    self.agent.start()
                    self._op_set("company", os.path.splitext(os.path.basename(self.cfg.get("company_file") or ""))[0]
                                 or "-")
                    self._refresh_warnings()
                    self._set_state("LISTENING")
                    self.heard.configure(text=f"{self.sp.describe()} · dictate with Wispr's own shortcut into the "
                                              f"box below · ready in {secs:.1f}s")
                    self._log({"startup": True, "input": "wispr command box", "wispr": self.sp.describe(),
                               "microphone": None, "hotkey": None})
                    self._take_keyboard()
                elif kind == "transcript":
                    res, t_end = v
                    if not res.text.strip():
                        continue
                    tag = res.provider
                    if self.agent and self.agent.wants_password():   # it may BE the password: never shown / logged
                        self.heard.configure(text="(dictation hidden - type the password in the password box)")
                        self._append_dbg("--- RAW: [hidden while a password is asked for]")
                        self._log({"heard": "[hidden while a password is asked for]", "asr_status": "ok"})
                        continue
                    self.heard.configure(text=f"“{res.raw_text.strip()}”   ({tag})")
                    self._status["heard"] = res.raw_text.strip()
                    self._append_dbg(f"--- RAW ({tag}): {res.raw_text.strip()}")
                    if res.text != res.raw_text.strip():
                        self._append_dbg(f"    CLEANED ({', '.join(res.cleanup)}): {res.text}")
                    self._log({"heard": res.text, "asr_status": "ok", "speech": res.as_log()})
                    self.agent.submit(res.text, {"speech_end": t_end, "provider": res.provider,
                                                 "raw": res.raw_text, "cleanup": res.cleanup})
                elif kind == "agent_say":
                    self.reply.configure(text=v)
                    self._status["reply"] = v
                    self._publish()
                    self.speaker.say(v)
                    self._append_dbg(f"SAY: {v}")
                    self._log({"say": v, "since_text_ms": round((time.perf_counter() - self.utt_t) * 1000) if self.utt_t else None})
                elif kind == "agent_state":
                    self._set_state(v)
                    self._status["state"] = v
                elif kind == "agent_nlu":
                    self._log({"intent": v})
                    if v.get("status") != "ok":
                        self._append_dbg(f"INTENT {v.get('status').upper()}: {v.get('heard')!r}")
                elif kind == "agent_help":
                    self._show_reference()
                elif kind == "agent_list":
                    self._show_reference(v)
                elif kind == "agent_pipeline":
                    self._log_pipeline(v)
                elif kind == "agent_debug":
                    self._append_dbg(v)
                    self._log({"debug": v})
                elif kind == "agent_bill":
                    self._bill(v)
                    if v.get("firm"):
                        self._op_set("firm", v["firm"])
                        self._status["firm"] = v["firm"]
                elif kind == "approval_request":
                    self._show_approval(v)
                elif kind == "agent_op":
                    self._status["op"] = dict(v)
                    self._op_event(v)
                    self._refresh_warnings()
                    self._log({"operation": {k: v.get(k) for k in ("operation", "status", "security", "verification")}})
                elif kind == "agent_op_state":
                    self._op_set("status", v.get("status"), OP_COL.get(v.get("status"), INK))
                elif kind == "agent_catalog":       # a party/item was created (approved)
                    self.cat = v
                elif kind == "agent_timing":
                    self._refresh_warnings()
                    if self.agent and self.agent.state not in ("WAITING_FOR_HUMAN",) and not self.pwf.winfo_manager():
                        self._take_keyboard()        # the next Wispr dictation lands in the box, not in Vyapar
                    if self.utt_t:
                        v["text_to_done_ms"] = round((time.perf_counter() - self.utt_t) * 1000)
                    self._append_dbg("TIMING " + json.dumps(v))
                    self._log({"timing": v})
                elif kind == "fatal":
                    self._log({"error_shown": v})
                    self._append_dbg(f"ERROR {v}")
                    self.reply.configure(text=v)
                    self._set_state("WAITING_FOR_HUMAN")
        except queue.Empty:
            pass
        self.root.after(40, self._pump)


MUTEX_NAME = "Local\\VyaparCommandsWindow"


def single_instance():
    """Phase 2.5: exactly one command window per Windows session (two windows = two agents typing into Vyapar).
    -> the mutex handle (keep it alive) or None when another window already runs."""
    import ctypes
    k = ctypes.windll.kernel32
    k.CreateMutexW.restype = ctypes.c_void_p
    h = k.CreateMutexW(None, False, MUTEX_NAME)
    if not h or k.GetLastError() == 183:          # ERROR_ALREADY_EXISTS
        if h:
            k.CloseHandle(ctypes.c_void_p(h))
        return None
    return h


def main():
    handle = single_instance()
    if handle is None:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, "Vyapar Commands is already open. Use that window.",
                                         "Vyapar Commands", 0x40)
        return
    root = tk.Tk()
    AgentUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
