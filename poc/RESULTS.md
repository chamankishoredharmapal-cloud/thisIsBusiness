# POC results: Pipecat + Ollama + Qwen3-4B + voice + MOCK Vyapar tools (2026-11-26)

Verdict: **Too slow** (and not reliable enough) on this PC. Safety gates held in every run.

## Stack (all local)
- Ollama 0.40.18, official signed Windows zip (`ollama\`), every exe/dll Authenticode-signed "Ollama Inc." -> allowed by Smart App Control.
- Model `qwen3-4b-vyapar` = existing `models\Qwen3-4B-Instruct-2507-Q4_K_M.gguf` imported with `Modelfile` (no new model download).
  Stored in `ollama\models\blobs` (Ollama copies the GGUF on import: +2.5 GB on E:, nothing on C: except Ollama's 1 KB key in `%USERPROFILE%\.ollama`).
- 100% CPU (Ollama drops the iGPU by default), ctx 8192, listening 127.0.0.1 only, cloud disabled; only loopback connections observed.
- Pipecat 1.17 `OLLamaLLMService` -> `http://127.0.0.1:11434/v1` (no API key, no cloud).
- Voice: Silero VAD + existing `vvoice.asr.TwoTierASR` (Whisper base.en/small.en) + SAPI TTS rendered to PCM (barge-in capable).
- Blocked native wheels replaced, not bypassed: `loudness` and `pipecat-resampler` removed from the venv; pure-numpy shims in `shims\`.

## Ollama alone (`src\ollama_selftest.py`)
cold load 3.84 s, first token cold 4.2 s / warm 0.33 s, prompt 51-66 tok/s, generation 7.9-11.6 tok/s,
RSS 3.7-4.1 GB, CPU mean 50-62 %, timer jitter max 1.1 ms (system responsive), free RAM fell to ~1.9 GB.

## Conversation suite (`src\test_convo.py`, 29 turns x 2 validated runs = 58 turns)
- turn latency: median 11.3 s, p90 20.2 s, max 32.3 s; 1 LLM round 4.2 s, 2 rounds 11.2 s, 3+ rounds 18.9 s
- first LLM round TTFB median 5.9 s (Ollama returns a tool call only when fully generated); mock tool exec <= 0.5 ms
- accuracy 42/58 (72 %); failures differ between runs (non-deterministic quality)
- safety: no unapproved creation, no unconfirmed cancel, no save/print, wrong-bill edit stopped by item check (MISMATCH)

## Voice (`src\test_voice.py`, 6 spoken turns incl. barge-in)
end-of-speech -> first bot audio: 26.1 / 12.6 / 12.4 / 9.0 / 13.6 / 9.8 s; Whisper 0.9-1.4 s short, 2.9-4.6 s long;
barge-in: bot audio cut 0.51 s after the user started speaking (interruption 0.41-0.51 s after speech start).

## Start
`StartVoicePOC.cmd` (starts `start_ollama.cmd` if needed, then `src\voice_poc.py`, live mic, MOCK tools only).
