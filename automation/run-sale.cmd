@echo off
rem Vyapar local bill automation. Usage:  run-sale.cmd invoice.json
rem Needs only Python 3.10+ on this PC (comtypes is bundled in .\vendor). No internet, no cloud, no AI.
setlocal
set "HERE=%~dp0"
set "PYEXE="
if exist "%HERE%python\python.exe" set "PYEXE=%HERE%python\python.exe"
if not defined PYEXE ( where py >nul 2>nul && set "PYEXE=py -3" )
if not defined PYEXE ( where python >nul 2>nul && set "PYEXE=python" )
if not defined PYEXE (
  echo Python 3 not found. Install Python 3.10+ or place an embeddable Python in "%HERE%python\".
  exit /b 9
)
%PYEXE% -I -X utf8 "%HERE%run_sale.py" %*
exit /b %ERRORLEVEL%
