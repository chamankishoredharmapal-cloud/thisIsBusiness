@echo off
rem Convenience launcher: runs Run-FieldLocator.ps1 with a process-only execution-policy bypass
rem (nothing is changed on the system). Extra arguments are passed through.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Run-FieldLocator.ps1" %*
echo.
pause
