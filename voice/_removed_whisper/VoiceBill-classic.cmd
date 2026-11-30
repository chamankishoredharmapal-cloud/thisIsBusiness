@echo off
rem Voice Bill: speak a sale -> verified, UNSAVED bill in Vyapar (local TEST company). Offline.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Voice environment missing: E:\vyaparDOC\voice\.venv
  pause
  exit /b 9
)
start "" ".venv\Scripts\pythonw.exe" -X utf8 -m vvoice.ui
