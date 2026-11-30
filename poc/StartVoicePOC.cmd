@echo off
rem Voice POC: mic -> existing Whisper -> Pipecat -> local Ollama (Qwen3-4B) -> MOCK Vyapar tools -> SAPI voice.
rem Mock tools only: nothing is sent to Vyapar. Use headphones (no echo cancellation). Ctrl+C to quit.
cd /d "%~dp0src"
powershell -NoProfile -Command "try { Invoke-WebRequest http://127.0.0.1:11434/api/version -UseBasicParsing -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 (
  echo Starting local Ollama...
  start "" /min cmd /c "%~dp0start_ollama.cmd"
  timeout /t 8 /nobreak >nul
)
"%~dp0.venv\Scripts\python.exe" voice_poc.py
pause
