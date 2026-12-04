@echo off
rem Vyapar Commands - set or change the password for sensitive voice operations (for example deleting a bill).
rem Only a salted PBKDF2 hash is stored, in voice\auth.json on THIS computer. The password itself is never saved.
cd /d "%~dp0"
if not exist "voice\.venv\Scripts\python.exe" (
  echo  Run Setup.cmd first.
  pause
  exit /b 9
)
cd voice
".venv\Scripts\python.exe" -X utf8 -m vvoice.auth set
pause
