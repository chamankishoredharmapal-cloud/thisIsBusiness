"""Spoken replies with the built-in Windows voice (offline). Non-blocking; a new reply cancels the old one."""
import os
import subprocess
import threading

_proc = None
_lock = threading.Lock()


def say(text: str):
    global _proc
    if not text:
        return
    with _lock:
        stop()
        _proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
             "Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
             "$s.Rate=1; $s.Speak($env:VV_SAY)"],
            env={**os.environ, "VV_SAY": text[:400]}, creationflags=0x08000000)  # CREATE_NO_WINDOW


def stop():
    global _proc
    if _proc and _proc.poll() is None:
        _proc.kill()
    _proc = None
