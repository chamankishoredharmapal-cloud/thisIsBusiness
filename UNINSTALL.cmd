@echo off
setlocal
rem Vyapar Commands - removes what Setup.cmd created on this computer:
rem   voice\.venv (project Python environment), local settings (voice\config.json, automation\config\test_guard.json),
rem   generated caches. Optionally the local logs.
rem NEVER touches Vyapar, its company files (%APPDATA%\Vyaparapp), Wispr Flow or the installed Python.
cd /d "%~dp0"
title Vyapar Commands - Uninstall
echo.
echo  This removes the project environment and the local settings of Vyapar Commands from THIS folder:
echo    %CD%
echo  Vyapar, your company data, Wispr Flow and Python are NOT touched.
echo.
choice /c YN /m "  Continue"
if errorlevel 2 exit /b 0
taskkill /f /fi "WINDOWTITLE eq Vyapar Commands*" >nul 2>&1
if exist "voice\.venv" rmdir /s /q "voice\.venv"
if exist "voice\config.json" del /q "voice\config.json"
if exist "voice\auth.json" del /q "voice\auth.json"
if exist "voice\auth_state.json" del /q "voice\auth_state.json"
if exist "automation\config\test_guard.json" del /q "automation\config\test_guard.json"
if exist "data" rmdir /s /q "data"
for /d /r %%d in (__pycache__) do if exist "%%d" rmdir /s /q "%%d"
for %%f in ("automation\vendor\comtypes\gen\*.py") do if /i not "%%~nxf"=="__init__.py" del /q "%%f"
echo  [OK  ] Environment and local settings removed.
echo.
choice /c YN /m "  Also delete the local logs (voice\logs, voice\runs, automation\runs)"
if errorlevel 2 goto :done
for %%d in ("voice\logs" "voice\runs" "automation\runs") do if exist %%d rmdir /s /q %%d
echo  [OK  ] Logs removed.
:done
echo.
echo  Done. To remove the program completely, delete this folder. Run Setup.cmd to set it up again.
pause
