"""Pipecat adapters around the EXISTING voice components (imported, not modified):
  * ExistingWhisperSTT - vvoice.asr.TwoTierASR (faster-whisper base.en/small.en from E:\\vyaparDOC\\voice\\models, offline)
  * SapiTTS            - Windows SAPI SpVoice rendered to 16 kHz PCM, streamed as Pipecat audio frames, so Pipecat's
                         interruption (barge-in) cuts it off like any other TTS
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import os
import sys
import time
from typing import AsyncGenerator

import numpy as np
from pipecat.frames.frames import ErrorFrame, Frame, TranscriptionFrame, TTSAudioRawFrame
from pipecat.services.stt_service import SegmentedSTTService
from pipecat.services.tts_service import TTSService
from pipecat.utils.time import time_now_iso8601

VOICE_DIR = r"E:\vyaparDOC\voice"
VENDOR = r"E:\vyaparDOC\automation\vendor"
for p in (VOICE_DIR, VENDOR):
    if p not in sys.path:
        sys.path.insert(0, p)

from vvoice import config as _vcfg  # noqa: E402,F401  (sets HF_HUB_OFFLINE=1, model dir on E:)
from vvoice.asr import TwoTierASR  # noqa: E402

from mock_tools import ITEMS, PARTIES  # noqa: E402

STT_LOG: list[dict] = []
TTS_LOG: list[dict] = []


def vocab_prompt() -> str:
    return ("Sale bill. Customer " + ", ".join(PARTIES) + ". Items " + ", ".join(ITEMS) +
            ". Quantity, rate, GST. Example: 2 VT Dhoti at 350, and 1 VT Silk Saree.")


class ExistingWhisperSTT(SegmentedSTTService):
    """Pipecat segments speech with Silero VAD; each segment goes to the existing TwoTierASR."""

    def __init__(self, asr: TwoTierASR | None = None, **kwargs):
        from pipecat.services.settings import STTSettings
        super().__init__(settings=STTSettings(model="TwoTierASR base.en/small.en", language="en"), **kwargs)
        self.asr = asr or TwoTierASR()

    def can_generate_metrics(self) -> bool:
        return True

    async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame, None]:
        a = np.frombuffer(audio, dtype=np.int16).astype(np.float32) / 32768.0
        t = time.perf_counter()
        try:
            text, secs, model = await asyncio.to_thread(self.asr.transcribe, a, vocab_prompt())
        except Exception as e:  # noqa: BLE001
            yield ErrorFrame(f"whisper failed: {e}")
            return
        STT_LOG.append({"t_end": time.perf_counter(), "audio_s": round(len(a) / 16000, 2),
                        "asr_s": round(time.perf_counter() - t, 2), "model": model, "text": text})
        if text:
            yield TranscriptionFrame(text, self._user_id, time_now_iso8601())


class SapiTTS(TTSService):
    RATE = 16000

    def __init__(self, rate: int = 2, **kwargs):
        super().__init__(sample_rate=self.RATE, **kwargs)
        self._pool = concurrent.futures.ThreadPoolExecutor(1, initializer=self._init_com)
        self._rate = rate

    def _init_com(self):
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        self._voice = comtypes.client.CreateObject("SAPI.SpVoice")
        self._voice.Rate = self._rate
        self._client = comtypes.client

    def _render(self, text: str) -> bytes:
        s = self._client.CreateObject("SAPI.SpMemoryStream")
        f = self._client.CreateObject("SAPI.SpAudioFormat")
        f.Type = 18                       # SAFT16kHz16BitMono
        s.Format = f
        self._voice.AudioOutputStream = s
        self._voice.Speak(text, 0)
        return bytes(s.GetData())

    def can_generate_metrics(self) -> bool:
        return True

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame | None, None]:
        t = time.perf_counter()
        try:
            pcm = await asyncio.get_running_loop().run_in_executor(self._pool, self._render, text)
        except Exception as e:  # noqa: BLE001
            yield ErrorFrame(f"SAPI failed: {e}")
            return
        TTS_LOG.append({"t_ready": time.perf_counter(), "render_s": round(time.perf_counter() - t, 3),
                        "audio_s": round(len(pcm) / 2 / self.RATE, 2), "text": text})
        await self.stop_ttfb_metrics()
        step = self.RATE // 50 * 2            # 20 ms chunks so an interruption cuts in within ~20 ms
        for i in range(0, len(pcm), step):
            yield TTSAudioRawFrame(pcm[i:i + step], self.RATE, 1, context_id=context_id)
