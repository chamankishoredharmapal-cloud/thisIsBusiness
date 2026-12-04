@echo off
title yes pani-leedu - Sync now
rem Read Vyapar's company file READ-ONLY and rebuild the dashboard snapshot (same as the "Sync now" button).
cd /d "%~dp0"
py -3 -m connector.sync
pause
