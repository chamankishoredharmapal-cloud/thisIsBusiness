"""LIVE microphone POC: mic -> Silero VAD -> existing Whisper -> Pipecat -> Ollama/Qwen3-4B -> MOCK Vyapar tools
-> SAPI voice -> speakers. Talk over the bot to interrupt it. Ctrl+C to quit.

MOCK tools only: nothing is sent to Vyapar. The mock bill state is printed after every reply.
Use headphones, or the bot may hear itself (no echo cancellation in this POC).
"""
from __future__ import annotations

import asyncio
import time

from voice_parts import ExistingWhisperSTT, SapiTTS  # noqa: F401  (path setup first)

from pipecat.audio.vad.silero import SileroVADAnalyzer  # noqa: E402
from pipecat.audio.vad.vad_analyzer import VADParams  # noqa: E402
from pipecat.frames.frames import LLMFullResponseEndFrame, TranscriptionFrame  # noqa: E402
from pipecat.pipeline.task import PipelineParams  # noqa: E402
from pipecat.processors.audio.vad_processor import VADProcessor  # noqa: E402
from pipecat.processors.frame_processor import FrameProcessor  # noqa: E402
from pipecat.transports.local.audio import LocalAudioTransport, LocalAudioTransportParams  # noqa: E402

from brain import Brain, ScreenInjector  # noqa: E402
from mock_tools import MockVyapar  # noqa: E402

SR = 16000


class Console(FrameProcessor):
    def __init__(self, brain_ref):
        super().__init__()
        self.ref = brain_ref

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame):
            print(f"\nYOU : {frame.text.splitlines()[-1]}")
        elif isinstance(frame, LLMFullResponseEndFrame):
            b = self.ref["b"]
            if b.watch.calls_in_resp == 0 and b.watch.text:
                print(f"BOT : {''.join(b.watch.text).strip()}")
                b.watch.text = []
                print(f"      tools: {[t['name'] + '->' + str(t['status']) for t in b.tool_log[-4:]]}")
                print(f"      {b.mock.state_line()}")
        await self.push_frame(frame, direction)


async def main():
    print("Loading Whisper (existing models)...")
    stt = ExistingWhisperSTT()
    tr = LocalAudioTransport(LocalAudioTransportParams(audio_in_enabled=True, audio_in_sample_rate=SR,
                                                       audio_out_enabled=True, audio_out_sample_rate=SR))
    ref = {}
    inj = ScreenInjector(None)
    b = Brain(mock=MockVyapar(),
              front=[tr.input(), VADProcessor(vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=0.4))),
                     stt, Console(ref), inj],
              back=[Console(ref), SapiTTS(), tr.output()],
              params=PipelineParams(enable_metrics=True, audio_in_sample_rate=SR, audio_out_sample_rate=SR))
    inj.brain = b
    ref["b"] = b
    await b.start()
    print("Ready. Speak (e.g. 'Create a sale for VT Kumar Textiles, two VT Dhoti at 350'). Ctrl+C quits.")
    try:
        while True:
            await asyncio.sleep(1)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await b.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        time.sleep(0.1)
