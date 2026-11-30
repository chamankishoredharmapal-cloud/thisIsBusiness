@echo off
rem Raw inference speed: prompt processing (pp) and generation (tg) on CPU, then Vulkan (iGPU offload).
set M=%~dp0models\Qwen3-4B-Instruct-2507-Q4_K_M.gguf
"%~dp0bin\cpu\llama-bench.exe" -m "%M%" -p 512,1024 -n 64 -t 4,8,16 -r 2 -o md > "%~dp0logs\bench_cpu.md" 2>"%~dp0logs\bench_cpu.err"
"%~dp0bin\vulkan\llama-bench.exe" -m "%M%" -p 512,1024 -n 64 -t 8 -ngl 99 -r 2 -o md > "%~dp0logs\bench_vulkan.md" 2>"%~dp0logs\bench_vulkan.err"
