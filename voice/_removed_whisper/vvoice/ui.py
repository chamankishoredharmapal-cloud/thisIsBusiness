"""Voice Bill - speak a sale, see what was understood, let the existing engine prepare it in Vyapar (never saves).

  Hold SPACE (or click the mic) and speak. Release to finish.
  Say "confirm" / "go ahead" (or click Prepare) to prepare it in Vyapar. Say "cancel" to start over.
"""
from __future__ import annotations

import datetime
import json
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import font as tkfont

from . import catalog as catalog_mod
from . import bills, config, engine_bridge, ewaybill, tts
from .audio import Recorder, save_wav
from .session import Session

BG, CARD, INK, MUTED = "#f6f7f9", "#ffffff", "#1d2430", "#6b7280"
GREEN, RED, AMBER, BLUE, ORANGE = "#16a34a", "#dc2626", "#d97706", "#2563eb", "#c2410c"


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.cfg = config.load()
        self.q: queue.Queue = queue.Queue()
        self.asr = None
        self.busy = False          # transcribing or running the engine
        self.running = False
        self.rec = None
        self._release_job = None
        self.pending_bill = None     # the bill handed to Vyapar whose final state is not verified yet
        self.bills_prepared = 0
        self.master = None           # {'kind','spec_path','request_fp','preview_fp'} while a form awaits approval
        os.makedirs(config.LOG_DIR, exist_ok=True)

        root.title("Voice Bill (TEST company - never saves)")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = 540, min(680, sh - 60)
        root.geometry(f"{w}x{h}+{sw - w - 10}+0")  # docked right: Vyapar's fields stay visible
        root.configure(bg=BG)
        f_big = tkfont.Font(family="Segoe UI", size=15, weight="bold")
        f_mid = tkfont.Font(family="Segoe UI", size=11)
        f_q = tkfont.Font(family="Segoe UI", size=13, weight="bold")
        self.fonts = (f_big, f_mid, f_q)

        top = tk.Frame(root, bg=BG)
        top.pack(fill="x", pady=(8, 2))
        self.mic = tk.Canvas(top, width=110, height=110, bg=BG, highlightthickness=0, cursor="hand2")
        self.mic.pack()
        self.mic_circle = self.mic.create_oval(5, 5, 105, 105, fill="#9ca3af", outline="")
        self.mic_text = self.mic.create_text(55, 55, text="MIC", fill="white", font=("Segoe UI", 18, "bold"))
        self.mic.bind("<Button-1>", lambda e: self.toggle())
        self.hint = tk.Label(top, text="Loading speech model...", bg=BG, fg=MUTED, font=f_mid)
        self.hint.pack(pady=(4, 0))
        self.meter = tk.Canvas(top, width=300, height=8, bg="#e5e7eb", highlightthickness=0)
        self.meter.pack(pady=6)
        self.meter_bar = self.meter.create_rectangle(0, 0, 0, 8, fill=GREEN, outline="")
        self.status = tk.Label(root, text="", bg=BG, fg=INK, font=f_big)
        self.status.pack(pady=(2, 6))

        self.heard = self._card("You said", height=2)
        self.understood = self._card("Understood", height=7)

        qf = tk.Frame(root, bg=BG)
        qf.pack(fill="x", padx=16)
        self.question = tk.Label(qf, text="", bg=BG, fg=ORANGE, font=f_q, wraplength=500, justify="left", anchor="w")
        self.question.pack(fill="x")
        self.opts = tk.Frame(qf, bg=BG)
        self.opts.pack(fill="x", pady=4)

        bf = tk.Frame(root, bg=BG)
        bf.pack(fill="x", padx=16, pady=6)
        self.btn_run = tk.Button(bf, text="Prepare in Vyapar", font=f_q, bg=GREEN, fg="white", relief="flat",
                                 state="disabled", padx=14, pady=6, command=self.run_engine)
        self.btn_run.pack(side="left")
        tk.Button(bf, text="Start over", font=f_mid, relief="flat", bg="#e5e7eb", padx=10, pady=6,
                  command=lambda: self.process_text("cancel")).pack(side="right")

        self.progress = self._card("Vyapar progress", height=5)

        root.bind("<KeyPress-space>", self._space_down)
        root.bind("<KeyRelease-space>", self._space_up)
        root.after(50, self._pump)
        root.after(60, self._meter)
        threading.Thread(target=self._load, daemon=True).start()

    # ------------------------------------------------------------ layout helpers
    def _card(self, title, height):
        fr = tk.Frame(self.root, bg=BG)
        fr.pack(fill="x", padx=16, pady=4)
        tk.Label(fr, text=title.upper(), bg=BG, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w")
        t = tk.Text(fr, height=height, wrap="word", bg=CARD, fg=INK, relief="flat", font=("Segoe UI", 11),
                    padx=8, pady=6, takefocus=0)
        t.pack(fill="x")
        t.configure(state="disabled")
        return t

    @staticmethod
    def _set(t: tk.Text, s: str):
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("end", s)
        t.configure(state="disabled")

    @staticmethod
    def _append(t: tk.Text, s: str):
        t.configure(state="normal")
        t.insert("end", s + "\n")
        t.see("end")
        t.configure(state="disabled")

    def _mic_state(self, color, label, hint=None):
        self.mic.itemconfigure(self.mic_circle, fill=color)
        self.mic.itemconfigure(self.mic_text, text=label)
        if hint is not None:
            self.hint.configure(text=hint)

    # ------------------------------------------------------------ startup
    def _load(self):
        try:
            cat = catalog_mod.load(self.cfg["company_file"])
            self.q.put(("catalog", cat))
            from .asr import ASR
            asr = ASR(self.cfg["whisper_model"], self.cfg.get("cpu_threads", 8))
            rec = Recorder(self.cfg.get("input_device", "default"))
            self.q.put(("ready", (asr, rec)))
        except Exception as e:
            self.q.put(("fatal", f"{type(e).__name__}: {e}"))

    # ------------------------------------------------------------ push to talk
    def _space_down(self, _):
        if self._release_job:
            self.root.after_cancel(self._release_job)
            self._release_job = None
            return
        if self.rec and not self.rec.recording:
            self.start_listen()

    def _space_up(self, _):
        # Windows key auto-repeat sends release/press pairs: stop only if no press follows quickly
        self._release_job = self.root.after(80, self._really_release)

    def _really_release(self):
        self._release_job = None
        if self.rec and self.rec.recording:
            self.stop_listen()

    def toggle(self):
        if self.rec is None:
            return
        if self.rec.recording:
            self.stop_listen()
        else:
            self.start_listen()

    def start_listen(self):
        if self.busy or self.asr is None:
            return
        tts.stop()
        self.rec.start()
        self._mic_state(RED, "REC", "Listening... release SPACE (or click) when done")
        self.status.configure(text="Listening", fg=RED)

    def stop_listen(self):
        audio = self.rec.stop()
        self.busy = True
        self._mic_state(AMBER, "...", "Transcribing...")
        self.status.configure(text="Transcribing", fg=AMBER)
        threading.Thread(target=self._transcribe, args=(audio,), daemon=True).start()

    def _transcribe(self, audio):
        try:
            if self.cfg.get("save_audio"):
                d = os.path.join(config.LOG_DIR, "audio")
                os.makedirs(d, exist_ok=True)
                save_wav(os.path.join(d, time.strftime("utt-%Y%m%d-%H%M%S.wav")), audio)
            hint = self.session.asr_hint() if getattr(self, "session", None) else ""
            text, secs = self.asr.transcribe(audio, (hint + " " + self.prompt).strip() if hint else self.prompt)
            self.q.put(("text", (text, secs, len(audio) / 16000)))
        except Exception as e:
            self.q.put(("error", f"Speech recognition failed: {e}"))

    # ------------------------------------------------------------ understanding
    def process_text(self, text, meta=""):
        out = self.session.handle(text)
        self._log({"heard": text, "normalized": out["normalized"], "question": out["question"] and out["question"]["text"],
                   "ready": out["ready"], "action": out["action"], "notes": out["notes"], "meta": meta})
        self._show(out)
        act = out["action"]
        if act == "RUN":
            self.request_run()
        elif act == "NEXT_BILL":
            self.previous_check(then_run=False)
        elif act == "DISCARD_PREVIOUS":
            self.discard_previous()
        elif act == "PREPARE_MASTER":
            self.master_prepare(out["flow"])
        elif act == "COMMIT_MASTER":
            self.master_commit(source=f"voice: '{text}'")
        elif act == "DISCARD_MASTER":
            self.master_discard()
        elif act == "EWB_CHECK":
            self.ewb_check()
        elif act == "EWB_RECORD":
            self.ewb_record(out.get("invoice"))
        elif act == "RESET":
            self._set(self.progress, "")
            self._say("Cleared. Say the new sale.")

    def _show(self, out):
        d = out["draft"]

        def nm(f):
            if f["value"]:
                extra = f"   (heard '{f['spoken']}')" if f["spoken"] and f["spoken"].lower() != f["value"].lower() else ""
                return f"{f['value']}  ✓{extra}"
            return f"? ({f['spoken']})" if f["spoken"] else "?"

        lines = [f"Company:   {nm(d['company'])}", f"Customer:  {nm(d['customer'])}", "Items:"]
        for i, it in enumerate(d["items"], 1):
            amt = ""
            try:
                amt = f" = {float(it['qty']) * float(it['rate']):g}"
            except Exception:
                pass
            lines.append(f"  {i}. {nm(it)}   qty {it['qty'] or '?'}  x  rate {it['rate'] or '?'}{amt}")
        if not d["items"]:
            lines.append("  (none yet)")
        p = d["payment"]
        if p is None:
            lines.append("Payment:   (not mentioned - left as Vyapar shows it)")
        else:
            rec = {0: "no payment received", "full": "paid in full"}.get(p["received"], f"received {p['received']}")
            lines.append(f"Payment:   {rec}" + (f" by {p['type']}" if p.get("type") else ""))
        if out.get("subtotal"):
            lines.append(f"Expected total (before any item tax): {out['subtotal']}")
        if out.get("tax_note"):
            lines.append(out["tax_note"])
        if out.get("flow"):
            fl = out["flow"]
            lines = [fl["summary"]]
            f = self.session.flow
            if f is not None and getattr(f, "preview", None):
                lines.append("\nVYAPAR FORM SHOWS (not saved):")
                lines += [f"  {k}: {v}" for k, v in f.preview.items()]
        self._set(self.understood, "\n".join(lines))
        stage = (out.get("flow") or {}).get("stage")
        if stage == "PREVIEW":
            self.btn_run.configure(text="Approve & create", bg=ORANGE, state="normal",
                                   command=lambda: self.master_commit(source="button: Approve & create"))
        else:
            self.btn_run.configure(text="Prepare in Vyapar", bg=GREEN, command=self.run_engine)
        for w in self.opts.winfo_children():
            w.destroy()
        msg = " ".join(out["notes"])
        q = out["question"]
        if q:
            self.question.configure(text=(msg + "\n" if msg else "") + q["text"], fg=ORANGE)
            for i, o in enumerate(q.get("options") or []):
                tk.Button(self.opts, text=f"{i + 1}. {o}", font=self.fonts[1], relief="flat", bg="#fde68a",
                          command=lambda o=o: self.process_text(o)).pack(side="left", padx=3)
            if q["kind"] == "CONFIRM":
                tk.Button(self.opts, text="No", font=self.fonts[1], relief="flat", bg="#e5e7eb",
                          command=lambda: self.process_text("no")).pack(side="left", padx=3)
            self._say((msg + " " if msg else "") + q["text"])
            self.btn_run.configure(state="disabled")
            self.status.configure(text="Need one more detail", fg=ORANGE)
        elif out.get("flow") and out["flow"]["stage"] == "PREVIEW":
            pass
        elif out["ready"]:
            self.question.configure(text=(msg + "\n" if msg else "") +
                                    "Everything checked. Say \"confirm\" (or click Prepare) to prepare it in Vyapar.",
                                    fg=GREEN)
            self.btn_run.configure(state="normal")
            self.status.configure(text="Ready to prepare", fg=GREEN)
            if out["action"] != "RUN":
                self._say("Got it. Say confirm to prepare it in Vyapar.")
        else:
            self.question.configure(text=msg, fg=ORANGE)
            self.btn_run.configure(state="disabled")
            if msg:
                self._say(msg)

    # ------------------------------------------------------------ master data (party / item)
    def _busy_ui(self, label):
        self.running = self.busy = True
        self.btn_run.configure(state="disabled")
        self._mic_state(BLUE, "RUN", label)
        self.status.configure(text=label, fg=BLUE)
        self._set(self.progress, "")
        tts.stop()

    def _master_thread(self, op, kind, spec_path=None, approval=None, tag="master_done"):
        def line(l):
            if l.split(" ", 1)[0] in ("input", "STOP", "done", "wait"):
                self.q.put(("progress", l))
        try:
            res = engine_bridge.run_master(op, kind, spec_path, approval, line)
        except Exception as e:
            res = {"state": "FAILED", "error": {"code": "BRIDGE_ERROR", "detail": str(e)}}
        self.q.put((tag, res))

    def master_prepare(self, flow):
        kind = flow["kind"]
        spec_path = engine_bridge.write_spec(kind, flow["spec"])
        self.master = {"kind": kind, "spec_path": spec_path}
        self._busy_ui(f"Filling the Add {kind} form in Vyapar (will NOT save)...")
        threading.Thread(target=self._master_thread, args=("prepare", kind, spec_path, None, "master_prepared"),
                         daemon=True).start()

    def master_commit(self, source):
        m = self.master
        f = self.session.flow
        if not m or f is None or f.stage != "PREVIEW" or not m.get("preview_fp"):
            return
        ap = engine_bridge.write_approval(m["kind"], m["request_fp"], m["preview_fp"], source)
        self._log({"approval": source, "kind": m["kind"], "approval_file": ap})
        self._busy_ui(f"Creating the {m['kind']} in Vyapar (approved)...")
        threading.Thread(target=self._master_thread, args=("commit", m["kind"], m["spec_path"], ap),
                         daemon=True).start()

    def master_discard(self):
        m = self.master or {"kind": self.session.flow.kind if self.session.flow else "party"}
        self._busy_ui("Closing the unsaved form...")
        threading.Thread(target=self._master_thread, args=("discard", m["kind"]), daemon=True).start()

    def _master_back(self, tag, res):
        self.running = self.busy = False
        self._mic_state("#9ca3af", "MIC", "Hold SPACE (or click) and speak")
        self._log({tag: res.get("state"), "error": res.get("error"), "proof": res.get("proof")})
        if tag == "master_prepared":
            if res.get("state") == "READY_FOR_APPROVAL":
                self.master.update(request_fp=res["request_fp"], preview_fp=res["preview_fp"])
            out = self.session.master_prepared(res)
        else:
            cat = None
            if res.get("state") == "CREATED":
                cat = catalog_mod.load(self.cfg["company_file"])
                self.catalog = cat
                self.prompt = __import__("vvoice.asr", fromlist=["ASR"]).ASR.prompt_for(cat)
                pr = res.get("proof", {}).get("new_row")
                self._append(self.progress, f"PROVEN in company file: {pr}")
            self.master = None
            out = self.session.master_finished(res, cat)
        self._show(out)

    # ------------------------------------------------------------ e-way bill (prepare/validate/record only)
    def ewb_check(self):
        f = self.session.flow
        r = ewaybill.readiness(self.cfg["company_file"], f.invoice, f.vehicle, f.distance)
        self._set(self.progress, "\n".join(f"[{st}] {t}" for st, t in r["checks"]))
        self.session.flow = None
        if r["ok"]:
            msg = (f"Invoice {f.invoice} is ready for an e-way bill by road, vehicle {f.vehicle}. Generating it is not "
                   "automated: in Vyapar, open the invoice and choose Generate e-Way Bill yourself. Afterwards say "
                   f"'record e-way bill for invoice {f.invoice}'.")
            col = GREEN
        else:
            msg = "Not ready for an e-way bill: " + "; ".join(r["blockers"]) + "."
            col = RED
        self._log({"ewb_check": r})
        self.question.configure(text=msg, fg=col)
        self._say(msg)

    def ewb_record(self, invoice):
        if not invoice:
            self.question.configure(text="Say which invoice: 'record e-way bill for invoice 2'.", fg=ORANGE)
            return
        r = ewaybill.record(self.cfg["company_file"], invoice)
        with open(os.path.join(config.LOG_DIR, "ewaybills.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"time": datetime.datetime.now().isoformat(timespec="seconds"), **r}) + "\n")
        if r.get("found"):
            msg = (f"E-way bill {r['ewb_number']} for invoice {invoice}, generated {r['generated']}. Recorded.")
            self.question.configure(text=msg, fg=GREEN)
        else:
            msg = r["detail"]
            self.question.configure(text=msg, fg=ORANGE)
        self._say(msg)

    # ------------------------------------------------------------ consecutive bills
    def request_run(self):
        """A new bill may start only after the previous bill's ACTUAL final state is verified."""
        if self.pending_bill is not None:
            self.previous_check(then_run=True)
        else:
            self.run_engine()

    def previous_check(self, then_run: bool):
        if self.pending_bill is None:
            msg = "No previous bill is waiting. Say the next sale."
            self.question.configure(text=msg, fg=GREEN)
            self._say(msg)
            return
        self._busy_ui("Checking the previous bill in Vyapar...")
        exp = engine_bridge.write_json("expected-bill", self.pending_bill)

        def work():
            chk = engine_bridge.run_status(["check", "--expected", exp])
            self.q.put(("prev_checked", (chk, then_run)))
        threading.Thread(target=work, daemon=True).start()

    def _prev_back(self, chk, then_run):
        self.running = self.busy = False
        self._mic_state("#9ca3af", "MIC", "Hold SPACE (or click) and speak")
        if chk.get("error"):
            d = {"state": "CHECK_FAILED", "resolved": False, "say": "Could not read Vyapar's state: " + chk["error"]}
        else:
            d = bills.decide(chk, self.pending_bill)
        self._log({"previous_bill_check": d["state"], "say": d["say"], "saved_check": chk.get("saved_check")})
        self._append(self.progress, f"previous bill: {d['state']}")
        if d["resolved"]:
            self.pending_bill = None
            if then_run and not d.get("needs_ack") and self.session.ready():
                self._say(d["say"])
                self.run_engine()
                return
            col, extra = (ORANGE if d.get("needs_ack") else GREEN), "" if then_run else " Say the next sale."
        else:
            col, extra = ORANGE, ""
        self.status.configure(text="Previous bill: " + d["state"].replace("_", " ").lower(), fg=col)
        self.question.configure(text=d["say"] + extra, fg=col)
        self.btn_run.configure(state="normal" if self.session.ready() else "disabled")
        self._say(d["say"] + extra)

    def discard_previous(self):
        """Explicit spoken instruction only. Re-checks the live form first; discards only our unsaved bill."""
        if self.pending_bill is None:
            self.question.configure(text="There is no previous bill waiting.", fg=ORANGE)
            return
        self._busy_ui("Checking the previous bill before discarding...")
        exp = engine_bridge.write_json("expected-bill", self.pending_bill)

        def work():
            chk = engine_bridge.run_status(["check", "--expected", exp])
            d = bills.decide(chk, self.pending_bill) if not chk.get("error") else {"discard": None, "say": chk["error"]}
            if not d.get("discard"):
                self.q.put(("prev_discarded", {"state": "NOT_DISCARDED", "say": d["say"]}))
                return
            cust, tot = d["discard"]
            res = engine_bridge.run_status(["discard", "--customer", cust, "--total", str(tot)])
            self.q.put(("prev_discarded", res))
        threading.Thread(target=work, daemon=True).start()

    def _prev_discarded(self, res):
        self.running = self.busy = False
        self._mic_state("#9ca3af", "MIC", "Hold SPACE (or click) and speak")
        self._log({"discard_previous": res.get("state"), "detail": res})
        if res.get("state") == "DISCARDED":
            self.pending_bill = None
            msg = (f"Discarded the unsaved previous bill ({res.get('customer')}, total {res.get('total')}). "
                   "Nothing was saved. Say the next sale.")
            col = GREEN
        elif res.get("state") == "NOT_DISCARDED":
            msg, col = "Nothing discarded. " + res.get("say", ""), ORANGE
        else:
            e = res.get("error") or {}
            msg, col = f"Not discarded: {e.get('code')} - {e.get('detail')}", RED
        self.question.configure(text=msg, fg=col)
        self.status.configure(text="Previous bill", fg=col)
        self._say(msg)

    # ------------------------------------------------------------ engine
    def run_engine(self):
        if self.running or not self.session.ready():
            return
        inv = self.session.invoice_json()
        self.running = self.busy = True
        self.btn_run.configure(state="disabled")
        self._mic_state(BLUE, "RUN", "Preparing in Vyapar - don't touch the keyboard/mouse. Pause key = stop.")
        self.status.configure(text="Preparing in Vyapar...", fg=BLUE)
        self._set(self.progress, "")
        tts.stop()
        threading.Thread(target=self._engine_thread, args=(inv,), daemon=True).start()

    def _engine_thread(self, inv):
        def line(s):
            for key, show in (("state", None), ("line", None), ("total", None), ("firm", None), ("payment", None),
                              ("STOP", None), ("done", None), ("resolve", None)):
                if f"] {key}" in s:
                    self.q.put(("progress", s.split("] ", 1)[-1]))
                    return

        try:
            res = engine_bridge.run(inv, line)
        except Exception as e:
            res = {"final_state": "FAILED", "error": {"code": "BRIDGE_ERROR", "detail": str(e)}}
        self.q.put(("result", (inv, res)))

    def _result(self, inv, res):
        self.running = self.busy = False
        self._log({"engine_result": res.get("final_state"), "error": res.get("error"), "invoice": inv})
        self._mic_state("#9ca3af", "MIC", "Hold SPACE (or click) and speak")
        if res.get("final_state") == "READY_FOR_APPROVAL":
            t = (res.get("result") or {}).get("total") or {}
            msg = (f"READY FOR YOUR APPROVAL - total {t.get('vyapar_total')} verified (expected "
                   f"{t.get('expected_total')}). Check the bill in Vyapar, then Save/Print it yourself.")
            self.status.configure(text="Ready for your approval in Vyapar", fg=GREEN)
            self.question.configure(text=msg, fg=GREEN)
            self.bills_prepared += 1
            r = res.get("result") or {}
            self.pending_bill = {"bill": r.get("bill"), "counts": r.get("db_counts_after")}
            msg += "\nAfter you save it in Vyapar, say 'next bill' (I will verify it was saved)."
            self.question.configure(text=msg, fg=GREEN)
            self.status.configure(text=f"Bill {self.bills_prepared} ready for your approval in Vyapar", fg=GREEN)
            self._say(f"The bill is ready in Vyapar. Total {t.get('vyapar_total')}. Please check it and save it "
                      "yourself, then say next bill.")
            self.session.bill_started()
        else:
            e = res.get("error") or {}
            msg = f"STOPPED: {e.get('code')} - {e.get('detail')}\nNothing was saved. Check the Vyapar screen."
            self.status.configure(text="Stopped safely", fg=RED)
            self.question.configure(text=msg, fg=RED)
            self._say("Stopped. " + str(e.get("code", "")).replace("_", " ").lower() + ". Nothing was saved.")
            # a stopped run may leave a partly filled form: the next bill must check Vyapar first
            self.pending_bill = {"failed": True, "bill": None, "counts": None}
            self.btn_run.configure(state="normal" if self.session.ready() else "disabled")
        self._append(self.progress, f"run log: {res.get('run_log', '')}")

    # ------------------------------------------------------------ TEST ONLY
    def _inject(self):
        """Development test hook (env VV_INJECT_WAVS='a.wav;b.wav'): feeds recorded turns instead of the mic, one
        after another, through exactly the same path as push-to-talk. Never active in normal use."""
        from .audio import load_wav
        time.sleep(1.0)
        for w in os.environ["VV_INJECT_WAVS"].split(";"):
            while self.busy or self.running:
                time.sleep(0.2)
            self.q.put(("inject", load_wav(w)))
            time.sleep(0.5)
            while self.busy or self.running:
                time.sleep(0.2)
            time.sleep(1.5)

    # ------------------------------------------------------------ plumbing
    def _say(self, s):
        if self.cfg.get("speak_replies"):
            tts.say(s)

    def _log(self, rec):
        rec["time"] = datetime.datetime.now().isoformat(timespec="seconds")
        with open(os.path.join(config.LOG_DIR, time.strftime("session-%Y%m%d.jsonl")), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")

    def _meter(self):
        lvl = self.rec.level if (self.rec and self.rec.recording) else 0
        self.meter.coords(self.meter_bar, 0, 0, min(300, int(lvl * 3000)), 8)
        self.root.after(60, self._meter)

    def _pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "catalog":
                    self.catalog = val
                    self.session = Session(val, self.cfg.get("item_defaults"))
                    from .asr import ASR
                    self.prompt = ASR.prompt_for(val)
                    self._set(self.understood, f"Test company file: {len(val.firms)} firms, {len(val.parties)} "
                                               f"customers, {len(val.items)} items (read-only).")
                elif kind == "inject":
                    self.busy = True
                    self._mic_state(AMBER, "...", "TEST INPUT (injected WAV, not the microphone)")
                    threading.Thread(target=self._transcribe, args=(val,), daemon=True).start()
                elif kind == "ready":
                    self.asr, self.rec = val
                    if os.environ.get("VV_INJECT_WAVS"):
                        threading.Thread(target=self._inject, daemon=True).start()
                    self._mic_state("#9ca3af", "MIC", f"Hold SPACE (or click) and speak   ·   mic: {self.rec.name}")
                    self.status.configure(text=f"Ready ({self.asr.name}, loaded in {self.asr.load_s:.1f}s)", fg=INK)
                elif kind == "text":
                    text, secs, dur = val
                    self.busy = False
                    self._mic_state("#9ca3af", "MIC", "Hold SPACE (or click) and speak")
                    if not text:
                        self._set(self.heard, "(nothing heard - try again, a little closer to the mic)")
                        self.status.configure(text="Didn't catch that", fg=ORANGE)
                        self._say("Sorry, I didn't catch that.")
                    else:
                        self._set(self.heard, f"{text}\n[{dur:.1f}s audio, recognised in {secs:.1f}s]")
                        self.process_text(text, meta=f"asr {secs:.2f}s audio {dur:.1f}s")
                elif kind == "progress":
                    self._append(self.progress, val)
                elif kind == "result":
                    self._result(*val)
                elif kind == "prev_checked":
                    self._prev_back(*val)
                elif kind == "prev_discarded":
                    self._prev_discarded(val)
                elif kind in ("master_prepared", "master_done"):
                    self._master_back(kind, val)
                elif kind in ("error", "fatal"):
                    self.busy = False
                    self.status.configure(text="Error", fg=RED)
                    self.question.configure(text=val, fg=RED)
        except queue.Empty:
            pass
        self.root.after(50, self._pump)


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
