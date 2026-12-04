@echo off
rem Vyapar Commands - consistent READ-ONLY backup copy of this computer's Vyapar company file, then verified.
rem The company file itself is never written. Copies go to voice\backups (local only). This never restores anything:
rem restore only with Vyapar's own "Restore backup" into a new / test company (see SECURITY_POLICY.md).
cd /d "%~dp0"
if not exist "voice\.venv\Scripts\python.exe" (
  echo  Run Setup.cmd first.
  pause
  exit /b 9
)
cd voice
".venv\Scripts\python.exe" -X utf8 -m vvoice.backup make
pause
