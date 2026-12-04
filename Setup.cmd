@echo off
setlocal EnableExtensions
rem ===================================================================================================
rem  Vyapar Commands - first-time setup on THIS computer. Safe to run again at any time.
rem  - finds Python 3.10+ (offers to install Python 3.13 for this user only if it is missing)
rem  - creates the project's own Python environment in voice\.venv (nothing is downloaded for it:
rem    the only extra library, comtypes 1.5.0, ships inside automation\vendor)
rem  - finds Vyapar and this computer's company file (asks if there are several), writes local settings
rem  - checks Wispr Flow, Windows UI Automation, and runs an offline self-test
rem  Never changes Vyapar or its company files. Needs no administrator rights.
rem ===================================================================================================
cd /d "%~dp0"
set "ROOT=%CD%"
title Vyapar Commands - Setup
echo.
echo  VYAPAR COMMANDS - SETUP
echo  Project folder: %ROOT%
echo.

rem ---- Windows version
ver | findstr /r /c:"Version 10\." >nul
if errorlevel 1 (
  echo  [FAIL] Windows 10 or 11 is required.
  goto :fail
)
echo  [OK  ] Windows 10/11

rem ---- Python 3.10+ with Tk
set "PY="
call :trypy py -3.13
if not defined PY call :trypy py -3.12
if not defined PY call :trypy py -3.11
if not defined PY call :trypy py -3.10
if not defined PY call :trypy python
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" call :trypy "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if defined PY goto :havepy
echo  [....] Python 3.10 or newer was not found.
echo         Setup can install Python 3.13 from python.org for THIS Windows user only
echo         (winget, no administrator rights; Python's licence is shown by winget).
choice /c YN /m "         Install Python 3.13 now"
if errorlevel 2 goto :nopython
winget install --id Python.Python.3.13 -e --scope user --source winget
if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" call :trypy "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PY call :trypy py -3.13
if defined PY goto :havepy
echo  [FAIL] Python is still not available. Close this window, open a new one and run Setup.cmd again.
goto :fail
:nopython
echo         Install Python 3.13 from https://www.python.org/downloads/windows/
echo         (keep "tcl/tk and IDLE" ticked), then run Setup.cmd again.
goto :fail

:havepy
echo  [OK  ] Python found: %PY%

rem ---- project Python environment voice\.venv. A venv copied from another PC never works: rebuild it.
set "VPY=%ROOT%\voice\.venv\Scripts\python.exe"
if exist "%VPY%" (
  "%VPY%" -c "import sys, tkinter" >nul 2>&1
  if errorlevel 1 (
    echo  [....] The existing environment is broken or came from another computer - rebuilding it.
    rmdir /s /q "%ROOT%\voice\.venv"
  )
)
if not exist "%VPY%" (
  echo  [....] Creating the project environment voice\.venv ...
  %PY% -m venv "%ROOT%\voice\.venv"
)
if not exist "%VPY%" (
  echo  [FAIL] Could not create voice\.venv
  goto :fail
)
"%VPY%" -c "import tkinter, sqlite3, ctypes" >nul 2>&1
if errorlevel 1 (
  echo  [FAIL] Python is missing Tk. Reinstall Python with "tcl/tk and IDLE" ticked, then run Setup.cmd again.
  goto :fail
)
echo  [OK  ] Project environment voice\.venv (no extra packages needed - see requirements.txt)

rem ---- find Vyapar + company, write local settings, check everything
echo.
pushd "%ROOT%\voice"
"%VPY%" -X utf8 -m vvoice.setup_tool setup
set "RC=%ERRORLEVEL%"
popd
echo.
if "%RC%"=="0" (
  echo  SETUP COMPLETE. Next: double-click StartVoice.cmd  - then ACCEPTANCE_CHECKLIST.md on the first day.
) else (
  echo  SETUP FINISHED WITH PROBLEMS - fix the [FAIL] lines above - NEW_PC_SETUP.md explains each one -
  echo  then run Setup.cmd or CheckSystem.cmd again. Report: voice\logs\system-check.txt
)
echo.
if not defined VV_NOPAUSE pause
exit /b %RC%

:fail
echo.
if not defined VV_NOPAUSE pause
exit /b 1

:trypy
%* -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 set PY=%*
exit /b 0
