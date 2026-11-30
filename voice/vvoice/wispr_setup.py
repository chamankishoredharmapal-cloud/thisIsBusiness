"""Wispr Flow steps of Setup.cmd (G, H, I): install-if-missing (official installer, user-driven), onboarding, and a
real dictation test into a text box like the command window's.

Rules: the installer comes ONLY from the official URL below; it is verified (complete download, Windows executable,
valid Authenticode signature by Wispr) and then started NORMALLY - every Windows / installer prompt is the user's.
Nothing is copied from another PC (no account, session, token or settings). No microphone is opened here: the only
speech recognition is Wispr Flow itself."""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from . import speech

OFFICIAL_URL = "https://dl.wisprflow.ai/windows/latest"
MIN_SIZE = 5 * 1024 * 1024


def auto_mode() -> bool:
    return os.environ.get("VV_SETUP_AUTO") == "1"


def ask(prompt: str, default: str = "") -> str:
    if auto_mode():
        return default
    try:
        return input(prompt).strip()
    except EOFError:
        return default


def find_installed():
    from .launch import find_wispr
    return find_wispr()


def download(log) -> tuple[str | None, str]:
    """Official installer -> %TEMP%\\vyaparDOC-wispr\\. Returns (path, message). Never runs it."""
    d = os.path.join(tempfile.gettempdir(), "vyaparDOC-wispr")
    os.makedirs(d, exist_ok=True)
    req = urllib.request.Request(OFFICIAL_URL, headers={"User-Agent": "vyaparDOC-setup"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            final = r.geturl()
            cd = r.headers.get("Content-Disposition") or ""
            m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)', cd)
            name = (m.group(1) if m else os.path.basename(final.split("?")[0])) or "WisprFlowSetup.exe"
            if not name.lower().endswith(".exe"):
                name = "WisprFlowSetup.exe"
            expected = int(r.headers.get("Content-Length") or 0)
            path = os.path.join(d, re.sub(r"[^\w.\- ]", "_", name))
            got = 0
            with open(path, "wb") as f:
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
    except urllib.error.HTTPError as e:
        return None, f"the official download server answered HTTP {e.code} ({OFFICIAL_URL})"
    except Exception as e:
        return None, f"download failed: {type(e).__name__}: {e} - check the internet connection"
    log(f"downloaded {got / 1e6:.1f} MB from {OFFICIAL_URL} (served by {urllib.parse.urlparse(final).netloc})")
    if expected and got != expected:
        return None, f"incomplete download ({got} of {expected} bytes)"
    if got < MIN_SIZE:
        return None, f"the file is too small to be the installer ({got} bytes)"
    with open(path, "rb") as f:
        if f.read(2) != b"MZ":
            return None, "the downloaded file is not a Windows program"
    ok, who = signature(path)
    if not ok:
        return None, f"the installer's digital signature is not valid ({who}) - not started"
    return path, f"verified: signed by {who}"


def signature(path) -> tuple[bool, str]:
    """Windows Authenticode check (the same check Windows itself uses)."""
    ps = ("$s = Get-AuthenticodeSignature -LiteralPath $env:VV_FILE; "
          "[pscustomobject]@{status=[string]$s.Status; subject=[string]$s.SignerCertificate.Subject} | ConvertTo-Json")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60,
                             env={**os.environ, "VV_FILE": path}, creationflags=0x08000000).stdout
        d = json.loads(out)
    except Exception as e:
        return False, f"signature could not be read: {e}"
    subj = d.get("subject") or ""
    cn = re.search(r"CN=([^,]+)", subj)
    who = cn.group(1).strip('" ') if cn else (subj or "unknown")
    return d.get("status") == "Valid" and "wispr" in subj.lower(), f"{who} [{d.get('status')}]"


def install_if_missing(line, OK, WARN, FAIL) -> bool:
    """Step G. True when Wispr Flow is installed afterwards."""
    path = find_installed()
    if path:
        line(OK, "Wispr Flow installed", "found - not reinstalled")
        return True
    line(WARN, "Wispr Flow", "NOT installed. It is REQUIRED: it is the only speech recognizer of this system.")
    if auto_mode():
        line(FAIL, "Wispr Flow", "install it from wisprflow.ai (Setup can download the official installer when run "
                                 "normally), then run Setup.cmd again")
        return False
    print(f"\n  Setup can download the official Wispr Flow installer from:\n    {OFFICIAL_URL}\n"
          "  The installer then opens normally: answer its questions yourself (Windows may ask for permission).")
    if ask("  Download and start the Wispr Flow installer now? [Y/N]: ", "N").lower() not in ("y", "yes"):
        line(FAIL, "Wispr Flow", "not installed - install it from https://wisprflow.ai and run Setup.cmd again")
        return False
    p, msg = download(lambda m: print("  " + m))
    if not p:
        line(FAIL, "Wispr Flow download", msg + ". You can download it yourself from https://wisprflow.ai")
        return False
    line(OK, "Wispr Flow installer", msg)
    print("\n  >>> The Wispr Flow installer is starting now. Follow its screens until it is finished.\n"
          "      If Windows asks 'Do you want to allow this app to make changes?', that is Windows asking YOU -\n"
          "      Setup does not answer it. Come back to this window when the installer has finished.")
    os.startfile(p)
    for _ in range(3):
        ask("  Press Enter when the Wispr Flow installer has finished... ")
        if find_installed():
            line(OK, "Wispr Flow installed", "detected after installation")
            return True
        print("  Wispr Flow is not detected yet.")
    line(FAIL, "Wispr Flow", "still not detected after the installer - finish the installation, then run Setup again")
    return False


def onboarding(line, OK, WARN, FAIL, shortcut_fn):
    """Step H: the user's own account, microphone, language and shortcut. Returns the shortcut text (or None)."""
    if not speech.wispr_running():
        p = find_installed()
        if p:
            os.startfile(p)
            for _ in range(40):
                if speech.wispr_running():
                    break
                time.sleep(0.5)
    if not speech.wispr_running():
        line(FAIL, "Wispr Flow running", "start Wispr Flow (Start menu) and run Setup again")
        return None
    line(OK, "Wispr Flow running", "yes")
    if not auto_mode():
        print("\n  WISPR FLOW - do this in the Wispr Flow window (only once on this computer):\n"
              "    1. Sign in with YOUR Wispr account (nothing is copied from another computer).\n"
              "    2. Allow microphone access when Windows or Wispr asks, and pick your microphone.\n"
              "    3. Language: English.\n"
              "    4. Settings > Shortcuts > Push to talk: note the key (e.g. Caps Lock, or Ctrl + Win).\n"
              "    5. Try it once in Notepad: hold the key, say a sentence, release - the text must appear.")
        ask("  Press Enter when you have signed in and dictation works in Notepad... ")
    sc = shortcut_fn()
    if sc:
        line(OK, "Wispr push-to-talk shortcut", " or ".join(sc) + "  (use this key in the command window)")
        return " or ".join(sc)
    line(WARN, "Wispr push-to-talk shortcut", "not readable yet - check Wispr Settings > Shortcuts > Push to talk")
    return None


def dictation_test(line, OK, WARN, FAIL, shortcut: str | None):
    """Step I: a box like the command window's; the user dictates into it with Wispr. Detects Wispr's insertion
    (a paste, or a fast machine-typed burst) exactly like the command window does. Nothing is sent anywhere."""
    if auto_mode():
        line(WARN, "Wispr dictation test", "NOT done (automatic mode) - run Setup.cmd normally to test real dictation")
        return False
    import tkinter as tk
    key = shortcut or "Wispr's push-to-talk key"
    res = {"text": None, "how": None}
    root = tk.Tk()
    root.title("Vyapar Commands - Wispr dictation test")
    root.geometry("560x220+200+150")
    root.attributes("-topmost", True)
    tk.Label(root, text=f"Hold {key}, say:  \"testing one two three\",  then release.", font=("Segoe UI", 12, "bold"),
             wraplength=520).pack(pady=(14, 6))
    status = tk.Label(root, text="Waiting for Wispr to type here... (the box below has the keyboard)",
                      font=("Segoe UI", 10), fg="#c2410c")
    status.pack()
    var = tk.StringVar()
    box = tk.Entry(root, textvariable=var, font=("Segoe UI", 13), relief="solid", bd=1)
    box.pack(fill="x", padx=16, pady=10, ipady=6)
    st = {"paste": False, "chg": []}
    box.bind("<<Paste>>", lambda e: st.update(paste=True))

    def changed(*_):
        now = time.perf_counter()
        n = len(var.get())
        st["chg"] = [(t, k) for t, k in st["chg"] if now - t < 0.3] + [(now, n)]
        burst = len(st["chg"]) > 1 and st["chg"][-1][1] - st["chg"][0][1] >= 10
        if (st["paste"] or burst) and n:
            root.after(600, lambda: done("paste" if st["paste"] else "typed burst"))
    var.trace_add("write", changed)

    def done(how):
        if res["text"] is None and var.get().strip():
            res.update(text=var.get().strip(), how=how)
            root.after(1500, root.destroy)
            status.configure(text=f"Received from Wispr: \"{res['text']}\"", fg="#16a34a")

    bf = tk.Frame(root)
    bf.pack()
    tk.Button(bf, text="Skip this test", command=root.destroy).pack(side="left", padx=6)
    root.after(200, lambda: (root.lift(), root.focus_force(), box.focus_force()))
    root.after(120000, root.destroy)
    root.mainloop()
    if res["text"]:
        line(OK, "Wispr dictation test", f"Wispr typed into the box ({res['how']}): \"{res['text'][:60]}\"")
        return True
    line(WARN, "Wispr dictation test", "no text arrived (skipped or timed out) - Wispr dictation is NOT verified; "
                                       "see NEW_PC_SETUP.md 'Wispr types nothing'")
    return False
