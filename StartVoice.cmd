@echo off
rem Vyapar Commands: Wispr Flow is the only speech application. This starts Wispr Flow if needed and opens the
rem small command window that turns Wispr's text into a prepared - NEVER saved - bill in Vyapar.
cd /d "%~dp0"
if not exist "voice\.venv\Scripts\pythonw.exe" goto :nosetup
if not exist "voice\config.json" goto :nosetup
cd voice
start "" ".venv\Scripts\pythonw.exe" -X utf8 -m vvoice.launch
exit /b 0
:nosetup
echo  Vyapar Commands is not set up on this computer yet: run Setup.cmd first.
pause
exit /b 9
