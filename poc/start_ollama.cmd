@echo off
rem Local Ollama for the POC: official signed build in E:\vyaparDOC\poc\ollama, models on E:, loopback only.
set OLLAMA_MODELS=E:\vyaparDOC\poc\ollama\models
set OLLAMA_HOST=127.0.0.1:11434
set OLLAMA_NO_CLOUD=1
set OLLAMA_KEEP_ALIVE=60m
set OLLAMA_CONTEXT_LENGTH=8192
set OLLAMA_NUM_PARALLEL=1
set OLLAMA_MAX_LOADED_MODELS=1
"%~dp0ollama\ollama.exe" serve >> "%~dp0logs\ollama_server.log" 2>&1
