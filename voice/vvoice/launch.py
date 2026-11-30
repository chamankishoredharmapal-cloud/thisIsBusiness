"""StartVoice.cmd -> here: make sure Wispr Flow (the only speech application) is running, then open the command
window. No admin rights, no Windows settings, no downloads."""
from __future__ import annotations

import ctypes
import glob
import os
import subprocess
import time

from . import config, speech


def find_wispr() -> str | None:
    """The Wispr Flow program or Start-menu shortcut, if it is installed."""
    pats = [os.path.expandvars(r"%LOCALAPPDATA%\WisprFlow\Wispr Flow.exe"),
            os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\**\*Wispr*.lnk"),
            os.path.expandvars(r"%PROGRAMDATA%\Microsoft\Windows\Start Menu\Programs\**\*Wispr*.lnk")]
    for p in pats:
        for hit in sorted(glob.glob(p, recursive=True)):
            return hit
    return None


def main():
    cf = config.load().get("company_file")
    if not cf or not os.path.isfile(cf):
        ctypes.windll.user32.MessageBoxW(None, "Vyapar Commands is not set up for a company on this computer.\n\n"
                                         "Run Setup.cmd (in the vyaparDOC folder) first.", "Vyapar Commands", 0x30)
        return
    if not speech.wispr_running():
        w = find_wispr()
        if not w:
            ctypes.windll.user32.MessageBoxW(None, "Wispr Flow is not installed or could not be found.\n\n"
                                             "Install / start Wispr Flow, then start this again.", "Vyapar Commands", 0x40)
            return
        os.startfile(w)
        for _ in range(40):
            if speech.wispr_running():
                break
            time.sleep(0.5)
    exe = os.path.join(config.VOICE_DIR, ".venv", "Scripts", "pythonw.exe")
    subprocess.Popen([exe, "-X", "utf8", "-m", "vvoice.agent_ui"], cwd=config.VOICE_DIR)


if __name__ == "__main__":
    main()
