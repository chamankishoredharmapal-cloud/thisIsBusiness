"""Paths and settings. All paths are relative to the project folder (it can live on any drive, any user).

Settings come from voice\\config.json - a LOCAL file written by Setup.cmd from voice\\config.template.json on each
computer (it is never shipped). The Vyapar company file is found by Setup.cmd on that computer
(%APPDATA%\\Vyaparapp\\BusinessNames\\*.vyp), never copied from another computer.
Voice input is Wispr Flow only (it types into the command window); this program has no microphone or recognizer."""
import json
import os

from . import file_security as FS

VOICE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_DIR = os.path.dirname(VOICE_DIR)
AUTOMATION_DIR = os.path.join(PROJECT_DIR, "automation")
LOG_DIR = os.path.join(VOICE_DIR, "logs")
RUNS_DIR = os.path.join(VOICE_DIR, "runs")
LOCAL_CONFIG = os.path.join(VOICE_DIR, "config.json")
CONFIG_TEMPLATE = os.path.join(VOICE_DIR, "config.template.json")
GUARD_FILE = os.path.join(AUTOMATION_DIR, "config", "test_guard.json")   # firm guard read by the engine

DEFAULTS = {
    "company_file": "",               # set by Setup.cmd (the .vyp file of THIS computer's company)
    "wispr_settle_ms": 400,           # Wispr's inserted text is submitted once the command box has not changed this long
    "speak_replies": False,           # replies are shown in the window; true = also read aloud (Windows voice)
    # NEW items created from dictation (user decision 2026-11-27): IGST 5%, Pieces, HSN 5407, the dictated name,
    # selling price = the dictated rate. auto_create_items=false -> asks "Create, choose or skip?" instead.
    "item_defaults": {"unit": "PIECES (Pcs)", "hsn": "5407", "tax": "IGST@5%"},
    "auto_create_items": True,
    "default_sale_tax": "IGST@5%",    # NEW sale rows (user correction 2026-11-27: IGST, not GST); 'GST 12%' overrides
    "ignore_name_prefixes": [],       # e.g. ["VT "]: a name prefix that may be left out when speaking
    # Phase 2 operations (CHANGE_FIRM, OPEN_BILL, DELETE_BILL, UPDATE_PAYMENT, MARK_*) are designed and validated but
    # refused until switched on here (true) AND the Vyapar engine has the step. Default: all off. See COMMANDS.md.
    "live_operations": {},
}


def load() -> dict:
    cfg = dict(DEFAULTS)
    if os.path.exists(LOCAL_CONFIG):
        with open(LOCAL_CONFIG, encoding="utf-8-sig") as f:
            cfg.update({k: v for k, v in json.load(f).items() if not k.startswith("_")})
    if not cfg.get("company_file") and os.path.exists(GUARD_FILE):     # older installs: the engine guard has it
        try:
            with open(GUARD_FILE, encoding="utf-8-sig") as f:
                cfg["company_file"] = json.load(f).get("company_file") or ""
        except Exception:
            pass
    return cfg


def save(cfg: dict, path: str | None = None) -> str:
    return FS.atomic_write_json(path or LOCAL_CONFIG, cfg, indent=2)
