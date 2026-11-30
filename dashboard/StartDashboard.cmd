@echo off
title yes pani-leedu
rem Read-only Vyapar dashboard: local API + built React app on http://127.0.0.1:8765 (this PC only).
rem Press "Sync now" in the dashboard (or run SyncNow.cmd) to re-read Vyapar. Nothing is ever written to Vyapar.
cd /d "%~dp0"
if not exist "web\dist\index.html" (
  echo Building the yes pani-leedu UI...
  pushd web & call npm install --no-audit --no-fund & call npx vite build & popd
)
start "" http://127.0.0.1:8765/
py -3 -m api.server
pause
