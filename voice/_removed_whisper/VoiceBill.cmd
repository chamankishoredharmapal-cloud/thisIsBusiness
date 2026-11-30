@echo off
rem Voice Bill (live operator): same as StartVoice.cmd. Classic dialogue window: VoiceBill-classic.cmd
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Voice environment missing: E:\vyaparDOC\voice\.venv
  pause
  exit /b 9
)
start "" ".venv\Scripts\pythonw.exe" -X utf8 -m vvoice.launch %1
