"""First-time setup and system check for THIS computer (used by Setup.cmd and CheckSystem.cmd).

  python -m vvoice.setup_tool setup     detect Vyapar + company file (asks if several), write local config, check all
  python -m vvoice.setup_tool check     check everything, change nothing

Read-only towards Vyapar: company files are opened with SQLite mode=ro (never modified, never copied).
Wispr Flow's settings file is read ONLY for its push-to-talk shortcut (nothing else is read out or shown).
Nothing is downloaded or installed here."""
from __future__ import annotations

import ctypes
import glob
import json
import os
import platform
import sqlite3
import subprocess
import sys
import time

from . import config
from . import file_security as FS

TESTED_VYAPAR = ("37.1.0",)        # versions the UI automation was tested on
OK, WARN, FAIL = "OK  ", "WARN", "FAIL"
LINES: list = []
STATUS = {"fail": 0, "warn": 0}


def line(state, what, detail=""):
    LINES.append(f"[{state}] {what}" + (f": {detail}" if detail else ""))
    print(LINES[-1], flush=True)
    if state == FAIL:
        STATUS["fail"] += 1
    elif state == WARN:
        STATUS["warn"] += 1


# ------------------------------------------------------------------ Windows / Python
def check_windows():
    v = sys.getwindowsversion()
    name = f"Windows {platform.release()} (build {v.build})"
    line(OK if v.major >= 10 else FAIL, "Windows", name if v.major >= 10 else name + " - Windows 10 or 11 needed")


def check_python():
    ok = sys.version_info >= (3, 10)
    line(OK if ok else FAIL, "Python", f"{platform.python_version()} at {sys.prefix}" + ("" if ok else " - 3.10+ needed"))
    try:
        import tkinter
        r = tkinter.Tk()
        r.withdraw()
        r.destroy()
        line(OK, "Tk (window toolkit)", f"Tk {tkinter.TkVersion}")
    except Exception as e:
        line(FAIL, "Tk (window toolkit)", f"{e} - reinstall Python with 'tcl/tk and IDLE' ticked")


def check_ui_automation():
    sys.path.insert(0, config.AUTOMATION_DIR)
    try:
        from vyapar_operator import uia  # noqa: F401  (loads the bundled comtypes + Windows UI Automation)
        line(OK, "Windows UI Automation", "UIAutomationCore via bundled comtypes")
        return True
    except Exception as e:
        line(FAIL, "Windows UI Automation", f"{type(e).__name__}: {e}")
        return False


# ------------------------------------------------------------------ Vyapar
def _file_version(path):
    try:
        ver = ctypes.windll.version
        n = ver.GetFileVersionInfoSizeW(path, None)
        if not n:
            return None
        buf = ctypes.create_string_buffer(n)
        ver.GetFileVersionInfoW(path, 0, n, buf)
        p, ln = ctypes.c_void_p(), ctypes.c_uint()
        ver.VerQueryValueW(buf, "\\", ctypes.byref(p), ctypes.byref(ln))
        ffi = ctypes.cast(p, ctypes.POINTER(ctypes.c_uint32 * 13)).contents
        ms, ls = ffi[2], ffi[3]
        return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}"
    except Exception:
        return None


def find_vyapar():
    cands = [os.path.expandvars(r"%LOCALAPPDATA%\Programs\VyaparApp\VyaparApp.exe"),
             os.path.expandvars(r"%PROGRAMFILES%\VyaparApp\VyaparApp.exe"),
             os.path.expandvars(r"%PROGRAMFILES(X86)%\VyaparApp\VyaparApp.exe")]
    cands += glob.glob(os.path.expandvars(r"%LOCALAPPDATA%\Programs\*\VyaparApp.exe"))
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


def company_dir():
    return os.path.expandvars(r"%APPDATA%\Vyaparapp\BusinessNames")


def company_files():
    """[{path, firms, items, mtime}] - each opened READ-ONLY."""
    out = []
    for p in sorted(glob.glob(os.path.join(company_dir(), "*.vyp"))):
        info = {"path": p, "firms": [], "items": None, "mtime": os.path.getmtime(p), "error": None}
        try:
            con = sqlite3.connect("file:" + p.replace("\\", "/") + "?mode=ro", uri=True, timeout=2)
            try:
                info["firms"] = [r[0] for r in con.execute("select firm_name from kb_firms order by firm_id") if r[0]]
                info["items"] = con.execute("select count(*) from kb_items").fetchone()[0]
            finally:
                con.close()
        except Exception as e:
            info["error"] = f"{type(e).__name__}: {e}"
        out.append(info)
    return out


def running(image):
    try:
        out = subprocess.run(["tasklist", "/fi", f"imagename eq {image}", "/fo", "csv", "/nh"], capture_output=True,
                             text=True, timeout=10, creationflags=0x08000000).stdout
        return image.lower() in out.lower()
    except Exception:
        return False


def check_vyapar():
    exe = find_vyapar()
    if not exe:
        line(FAIL, "Vyapar desktop app", "not found - install Vyapar (vyaparapp.in) and open your company once")
        return None
    v = _file_version(exe) or "?"
    tested = any(v.startswith(t) for t in TESTED_VYAPAR)
    line(OK if tested else WARN, "Vyapar desktop app", f"version {v}" + ("" if tested else
         f" - automation was tested on {', '.join(TESTED_VYAPAR)}; run a practice bill and check it before real use"))
    line(OK if running("VyaparApp.exe") else WARN, "Vyapar running",
         "yes" if running("VyaparApp.exe") else "no - open Vyapar before starting voice commands")
    return v


# ------------------------------------------------------------------ Wispr Flow
VK_NAMES = {0x14: "Caps Lock", 0xA2: "Left Ctrl", 0xA3: "Right Ctrl", 0xA4: "Left Alt", 0xA5: "Right Alt",
            0xA0: "Left Shift", 0xA1: "Right Shift", 0x5B: "Win", 0x5C: "Right Win", 0x20: "Space", 0x11: "Ctrl",
            0x12: "Alt", 0x10: "Shift"}


def wispr_shortcut():
    """Wispr's push-to-talk shortcut, read from its settings file. Only that one value is extracted."""
    p = os.path.expandvars(r"%APPDATA%\Wispr Flow\config.json")
    try:
        with open(p, encoding="utf-8-sig") as f:
            sc = (((json.load(f) or {}).get("prefs") or {}).get("user") or {}).get("shortcuts") or {}
    except Exception:
        return None
    keys = [k for k, v in sc.items() if v == "ptt"]
    names = []
    for k in keys:
        parts = []
        for c in str(k).split("+"):
            n = int(c) if c.isdigit() else None
            parts.append(VK_NAMES.get(n) or (f"F{n - 0x6F}" if n and 0x70 <= n <= 0x87 else
                                              chr(n) if n and 0x30 <= n <= 0x5A else str(c)))
        names.append(" + ".join(parts))
    return names


def check_wispr():
    from .launch import find_wispr
    from .speech import wispr_running
    path = find_wispr()
    if not path:
        line(FAIL, "Wispr Flow", "not installed - see PRODUCTION_SETUP.md step 2 (wisprflow.ai, sign in)")
        return
    line(OK, "Wispr Flow installed", os.path.basename(path))
    line(OK if wispr_running() else WARN, "Wispr Flow running", "yes" if wispr_running() else
         "no - StartVoice.cmd starts it; sign in to Wispr if it asks")
    sc = wispr_shortcut()
    if sc:
        line(OK, "Wispr push-to-talk shortcut", " or ".join(sc) + "  (hold it, speak, release)")
    else:
        line(WARN, "Wispr push-to-talk shortcut", "could not read it - open Wispr Settings > Shortcuts to see it")


# ------------------------------------------------------------------ configuration
def write_config(company_file, firms):
    cfg = {}
    if os.path.exists(config.LOCAL_CONFIG):
        with open(config.LOCAL_CONFIG, encoding="utf-8-sig") as f:
            cfg = json.load(f)
    else:
        with open(config.CONFIG_TEMPLATE, encoding="utf-8-sig") as f:
            cfg = json.load(f)
        cfg["_comment"] = "LOCAL settings of this computer, written by Setup.cmd. Safe to edit; never copy to another PC."
    cfg["company_file"] = company_file
    config.save(cfg)
    guard = {"_comment": "FIRM GUARD written by Setup.cmd: the engine only types into Vyapar when Vyapar shows one of "
                         "allowed_firms (the firms of company_file). Re-run Setup.cmd after adding a firm.",
             "allowed_firms": firms, "company_file": company_file}
    FS.atomic_write_json(config.GUARD_FILE, guard, indent=2)


def choose_company(interactive):
    files = company_files()
    if not files:
        line(FAIL, "Vyapar company file", f"none in {company_dir()} - open/create your company in Vyapar first")
        return None
    usable = [f for f in files if not f["error"] and f["firms"]]
    for f in files:
        if f["error"]:
            line(WARN, "company file unreadable", f"{os.path.basename(f['path'])}: {f['error']}")
    if not usable:
        line(FAIL, "Vyapar company file", "no readable company file")
        return None
    from .wispr_setup import ask, auto_mode
    if len(usable) == 1:
        f = usable[0]
        if interactive and not auto_mode():
            print(f"\n  Vyapar company found on this computer: firms {', '.join(f['firms'])} ({f['items']} items, "
                  f"last changed {time.strftime('%Y-%m-%d %H:%M', time.localtime(f['mtime']))})")
            if ask("  Use this company for the voice commands? [Y/N]: ", "Y").lower() not in ("y", "yes"):
                line(FAIL, "Vyapar company", "not confirmed - open the right company in Vyapar, then run Setup again")
                return None
        return f
    if not interactive or auto_mode():
        line(FAIL, "Vyapar company", f"{len(usable)} companies found - run Setup.cmd normally to choose one")
        return None
    print("\nSeveral Vyapar companies were found on this computer:")
    for i, f in enumerate(usable, 1):
        print(f"  {i}. firms: {', '.join(f['firms'])}   ({f['items']} items, last changed "
              f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(f['mtime']))})")
    while True:
        a = input(f"Which company should the voice commands work on? Type 1-{len(usable)}: ").strip()
        if a.isdigit() and 1 <= int(a) <= len(usable):
            return usable[int(a) - 1]


def check_config():
    cfg = config.load()
    cf = cfg.get("company_file")
    if not cf:
        line(FAIL, "local configuration", "no company file configured - run Setup.cmd")
        return None
    if not os.path.isfile(cf):
        line(FAIL, "configured company file", f"{cf} does not exist on this computer - run Setup.cmd again")
        return None
    guard = {}
    try:
        with open(config.GUARD_FILE, encoding="utf-8-sig") as f:
            guard = json.load(f)
    except Exception:
        line(FAIL, "firm guard", "automation\\config\\test_guard.json missing - run Setup.cmd")
    firms = guard.get("allowed_firms") or []
    line(OK, "configured company", f"{os.path.basename(cf)} - firms: {', '.join(firms) or '?'}")
    sys.path.insert(0, config.AUTOMATION_DIR)
    try:
        from vyapar_operator import db_audit
        c = db_audit.snapshot(cf)
        line(OK, "company file readable (read-only)", f"counts {c}")
    except Exception as e:
        line(WARN, "company file readable (read-only)", f"{type(e).__name__}: {e}")
    return cf


def check_index(cf, rebuild=False):
    """Business Index (data\\*.json): built read-only from the company file by Setup; checked by CheckSystem."""
    from . import business_index as bi
    if not cf:
        return
    if rebuild:
        try:
            ix, problems = bi.refresh(cf)
        except Exception as e:
            line(FAIL, "Business Index", f"could not read the company file: {type(e).__name__}: {e}")
            return
        c = ix["counts"]
        line(OK, "Business Index built (read-only)", f"{c['firms']} firms, {c['customers']} customers, {c['items']} items"
                                                    f" -> data\\")
        for p in problems:
            line(WARN, "Business Index", p)
        return
    ix = bi.load()
    if not ix:
        line(FAIL, "Business Index", "missing - run Setup.cmd or RefreshBusinessIndex.cmd")
        return
    if ix.get("company_file_name") != os.path.basename(cf):
        line(FAIL, "Business Index", f"built for {ix.get('company_file_name')}, not {os.path.basename(cf)} - "
                                     "run RefreshBusinessIndex.cmd")
        return
    probs = bi.validate_index(json.loads(json.dumps(ix)))
    c = ix["counts"]
    line(OK if not probs else WARN, "Business Index", f"{c['firms']} firms, {c['customers']} customers, {c['items']} "
                                                       f"items (built {ix['generated_at']}; refreshed on every start)"
                                                       + (f" - {'; '.join(probs)}" if probs else ""))


def check_screen(cf):
    if not running("VyaparApp.exe"):
        return
    try:
        from vyapar_operator import bill_state
        st = bill_state.status(cf)
        line(OK, "Vyapar screen readable", f"sale form open: {st.get('sale_open')}, dialogs: {len(st.get('dialogs') or [])}")
    except Exception as e:
        line(WARN, "Vyapar screen readable", f"{type(e).__name__}: {e}")


def self_test():
    exe = sys.executable.replace("pythonw.exe", "python.exe")
    r = subprocess.run([exe, "-X", "utf8", os.path.join(config.VOICE_DIR, "test", "selftest.py")],
                       capture_output=True, text=True, timeout=300, cwd=config.VOICE_DIR)
    last = (r.stdout.strip().splitlines() or ["no output"])[-1]
    line(OK if r.returncode == 0 else FAIL, "offline self-test (commands, multi-item, new items, safety)", last)


# ------------------------------------------------------------------ main
def speech_running():
    from .speech import wispr_running
    return wispr_running()


def step(title):
    print(f"\n--- {title} ---")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    if mode == "wispr-download-test":            # development check of the official download path (never runs it)
        from . import wispr_setup as ws
        p, msg = ws.download(print)
        print(("[OK  ] " if p else "[FAIL] ") + msg + (f"  ({p})" if p else ""))
        if p:
            os.remove(p)
            print("[OK  ] test download removed (installer NOT started)")
        sys.exit(0 if p else 1)
    print(f"=== Vyapar Commands - {'SETUP' if mode == 'setup' else 'SYSTEM CHECK'} ===  project: {config.PROJECT_DIR}")
    step("A/B  Windows and Python")
    check_windows()
    check_python()
    check_ui_automation()
    step("C  Vyapar")
    check_vyapar()
    if mode == "setup":
        step("D/E  Vyapar company on THIS computer")
        f = choose_company(interactive=True)
        if f:
            write_config(f["path"], f["firms"])
            line(OK, "local configuration written", f"voice\\config.json + automation\\config\\test_guard.json -> "
                                                    f"{os.path.basename(f['path'])} ({', '.join(f['firms'])})")
    cf = check_config()
    step("F  Business Index (read-only)")
    check_index(cf, rebuild=(mode == "setup"))
    check_screen(cf)
    if mode == "setup":
        from . import wispr_setup as ws
        step("G  Wispr Flow installation")
        if ws.install_if_missing(line, OK, WARN, FAIL):
            step("H  Wispr Flow sign-in and shortcut")
            sc = ws.onboarding(line, OK, WARN, FAIL, wispr_shortcut)
            if sc is not None or speech_running():
                step("I  Wispr dictation test")
                ws.dictation_test(line, OK, WARN, FAIL, sc)
    else:
        step("G/H  Wispr Flow")
        check_wispr()
    step("J  Security")
    from . import auth as _auth
    from . import operations as _ops
    line(OK if _auth.is_configured() else WARN, "password for sensitive operations",
         "set (salted hash only)" if _auth.is_configured() else "not set - run SetPassword.cmd (needed for deleting bills)")
    on = sorted(k for k, v in (config.load().get("live_operations") or {}).items() if v is True)
    gated = sorted(o.name for o in _ops.REGISTRY.values() if o.activation == "gated")
    line(OK if not on else WARN, "voice operations not yet activated", ", ".join(g for g in gated if g not in on)
         + (f"  | switched ON in config.json: {', '.join(on)}" if on else ""))
    step("K  Offline self-test")
    self_test()
    verdict = "READY" if not STATUS["fail"] else "NOT READY"
    LINES.append(f"\n{verdict}: {STATUS['fail']} problem(s), {STATUS['warn']} warning(s)." +
                 (" Read the [WARN] lines above." if STATUS["warn"] and not STATUS["fail"] else ""))
    print(LINES[-1])
    os.makedirs(config.LOG_DIR, exist_ok=True)
    with open(os.path.join(config.LOG_DIR, "system-check.txt"), "w", encoding="utf-8") as fh:
        fh.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n" + "\n".join(LINES) + "\n")
    sys.exit(1 if STATUS["fail"] else 0)


if __name__ == "__main__":
    main()
