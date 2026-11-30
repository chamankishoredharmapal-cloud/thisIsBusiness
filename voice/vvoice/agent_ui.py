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
from .tts_fast import Speaker

BG, CARD, INK, MUTED = "#f6f7f9", "#ffffff", "#1d2430", "#6b7280"
COL = {"LISTENING": "#9ca3af", "UNDERSTANDING": "#d97706", "INSPECTING_SCREEN": "#7c3aed", "CLARIFYING": "#c2410c",
       "EXECUTING": "#2563eb", "VERIFYING": "#2563eb", "READY_FOR_APPROVAL": "#16a34a", "WAITING_FOR_HUMAN": "#dc2626",
       "RECOVERING": "#dc2626", "LOADING": "#9ca3af"}
STATE_TEXT = {"LISTENING": "READY"}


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
        self.state = tk.Label(top, text="LOADING", bg=COL["LOADING"], fg="white", font=("Segoe UI", 9, "bold"), padx=6)
        self.state.pack(anchor="w")
        self.reply = tk.Label(top, text="", bg=BG, fg=INK, font=("Segoe UI", 16, "bold"), wraplength=500,
                              justify="left", anchor="w")
        self.reply.pack(fill="x", pady=(4, 0))
        self.heard = tk.Label(top, text="Starting...", bg=BG, fg=MUTED, font=("Segoe UI", 10), wraplength=500,
                              justify="left", anchor="w")
        self.heard.pack(fill="x")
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
        if not text.strip() or self.sp is None:
            self._ins, self._chg = None, []
            return "break"
        self.wvar.set("")
        self._ins, self._chg = None, []
        self.utt_t = time.perf_counter()
        self._log({"command_box": by, "chars": len(text)})
        self.sp.text_arrived(text, typed=(by == "enter"))
        return "break"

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
                    self.agent.start()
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
                    self.heard.configure(text=f"“{res.raw_text.strip()}”   ({tag})")
                    self._append_dbg(f"--- RAW ({tag}): {res.raw_text.strip()}")
                    if res.text != res.raw_text.strip():
                        self._append_dbg(f"    CLEANED ({', '.join(res.cleanup)}): {res.text}")
                    self._log({"heard": res.text, "asr_status": "ok", "speech": res.as_log()})
                    self.agent.submit(res.text, {"speech_end": t_end, "provider": res.provider,
                                                 "raw": res.raw_text, "cleanup": res.cleanup})
                elif kind == "agent_say":
                    self.reply.configure(text=v)
                    self.speaker.say(v)
                    self._append_dbg(f"SAY: {v}")
                    self._log({"say": v, "since_text_ms": round((time.perf_counter() - self.utt_t) * 1000) if self.utt_t else None})
                elif kind == "agent_state":
                    self._set_state(v)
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
                elif kind == "agent_catalog":       # a party/item was created (approved)
                    self.cat = v
                elif kind == "agent_timing":
                    if self.agent and self.agent.state not in ("WAITING_FOR_HUMAN",):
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


def main():
    root = tk.Tk()
    AgentUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
