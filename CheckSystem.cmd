@echo off
setlocal
rem Vyapar Commands - checks everything this computer needs. Changes nothing. Report: voice\logs\system-check.txt
cd /d "%~dp0"
title Vyapar Commands - System check
if not exist "voice\.venv\Scripts\python.exe" (
  echo  [FAIL] The project environment is missing: run Setup.cmd first.
  if not defined VV_NOPAUSE pause
  exit /b 1
)
pushd voice
".venv\Scripts\python.exe" -X utf8 -m vvoice.setup_tool check
set "RC=%ERRORLEVEL%"
popd
echo.
if not defined VV_NOPAUSE pause
exit /b %RC%
