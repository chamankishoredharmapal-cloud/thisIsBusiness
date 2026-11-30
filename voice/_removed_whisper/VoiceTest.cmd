@echo off
rem REAL-VOICE TEST MODE: guided prompts, per-stage timings, Misheard/Wrong-action marks, summary in voice\logs.
rem Never saves a bill. Hold SPACE and speak. Press "Finish test" at the end.
cd /d "%~dp0"
start "" ".venv\Scripts\pythonw.exe" -X utf8 -m vvoice.agent_ui --test
