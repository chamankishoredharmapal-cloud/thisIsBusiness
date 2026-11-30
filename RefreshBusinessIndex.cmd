@echo off
setlocal
rem Re-reads customers, items and firms from the Vyapar company file (READ-ONLY) into data\*.json.
rem Run it after adding customers / items in Vyapar. StartVoice.cmd also refreshes it on every start.
cd /d "%~dp0"
if not exist "voice\.venv\Scripts\python.exe" (
  echo  [FAIL] Run Setup.cmd first.
  if not defined VV_NOPAUSE pause
  exit /b 1
)
pushd voice
".venv\Scripts\python.exe" -X utf8 -m vvoice.business_index refresh
set "RC=%ERRORLEVEL%"
popd
if not defined VV_NOPAUSE pause
exit /b %RC%
