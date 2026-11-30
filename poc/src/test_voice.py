"""Voice test: scripted speech -> Pipecat (Silero VAD + Smart-Turn) -> existing Whisper -> Ollama/Qwen -> mock tools
-> SAPI TTS -> output, with real-time pacing. Measures end-to-end voice latency and barge-in.

The "shopkeeper" is a second SAPI voice rendered to 16 kHz PCM and fed in as microphone audio (no human needed).
Output: simulated real-time speaker (default) or the real speakers with --speaker.
Barge-in: utterances marked BARGE start while the bot is still talking; Pipecat must cut the bot's audio.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time

import numpy as np

from voice_parts import STT_LOG, TTS_LOG, ExistingWhisperSTT, SapiTTS, VENDOR  # noqa: F401  (path setup first)

import comtypes  # noqa: E402
import comtypes.client  # noqa: E402
from pipecat.audio.vad.silero import SileroVADAnalyzer  # noqa: E402
from pipecat.audio.vad.vad_analyzer import VADParams  # noqa: E402
from pipecat.frames.frames import (InputAudioRawFrame, InterruptionFrame, OutputAudioRawFrame,  # noqa: E402
                                   StartFrame, TranscriptionFrame)
from pipecat.pipeline.task import PipelineParams  # noqa: E402
from pipecat.processors.aggregators.llm_response_universal import LLMUserAggregatorParams  # noqa: E402
from pipecat.processors.audio.vad_processor import VADProcessor  # noqa: E402
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor  # noqa: E402
from pipecat.transports.base_input import BaseInputTransport  # noqa: E402
from pipecat.transports.base_output import BaseOutputTransport  # noqa: E402
from pipecat.transports.base_transport import TransportParams  # noqa: E402

import mock_tools  # noqa: E402
from brain import Brain  # noqa: E402
from mock_tools import MockVyapar  # noqa: E402

SR = 16000
CH = SR // 50          # 20 ms
EV: list[tuple[float, str, str]] = []      # (time, kind, detail)
AUDIO_T: list[float] = []                  # time of every bot audio frame actually played


def ev(kind, detail=""):
    EV.append((time.perf_counter(), kind, detail))


def render_user_voice(texts):
    """Shopkeeper voice (a different SAPI voice than the bot where available) -> int16 PCM per utterance."""
    comtypes.CoInitialize()
    v = comtypes.client.CreateObject("SAPI.SpVoice")
    voices = v.GetVoices()
    names = [voices.Item(i).GetDescription() for i in range(voices.Count)]
    pick = next((i for i, n in enumerate(names) if "Zira" in n), None)
    if pick is not None:
        v.Voice = voices.Item(pick)
    v.Rate = 0
    out = []
    for t in texts:
        s = comtypes.client.CreateObject("SAPI.SpMemoryStream")
        f = comtypes.client.CreateObject("SAPI.SpAudioFormat")
        f.Type = 18
        s.Format = f
        v.AudioOutputStream = s
        v.Speak(t, 0)
        out.append(np.frombuffer(bytes(s.GetData()), dtype=np.int16))
    return out, names


class ScriptedMic(BaseInputTransport):
    """Pushes 20 ms frames in real time: silence, or the next queued utterance."""

    def __init__(self, params):
        super().__init__(params)
        self.queue: asyncio.Queue = asyncio.Queue()
        self._task = None

    async def start(self, frame: StartFrame):
        await super().start(frame)
        await self.set_transport_ready(frame)
        self._task = self.create_task(self._feed())

    async def _feed(self):
        silence = np.zeros(CH, np.int16).tobytes()
        cur, pos, label = None, 0, ""
        t_next = time.perf_counter()
        while True:
            if cur is None and not self.queue.empty():
                cur, label = self.queue.get_nowait()
                pos = 0
                ev("user_speech_start", label)
            if cur is not None:
                chunk = cur[pos:pos + CH]
                pos += CH
                data = np.pad(chunk, (0, CH - len(chunk))).tobytes()
                if pos >= len(cur):
                    ev("user_speech_end", label)
                    cur = None
            else:
                data = silence
            await self.push_audio_frame(InputAudioRawFrame(audio=data, sample_rate=SR, num_channels=1))
            t_next += 0.02
            await asyncio.sleep(max(0.0, t_next - time.perf_counter()))


class FakeSpeaker(BaseOutputTransport):
    """Real-time paced 'playback' that logs when bot audio is actually heard and when it is cut."""

    def __init__(self, params, real=None):
        super().__init__(params)
        self.real = real
        self.playing = False
        self.last_audio_t = 0.0

    async def start(self, frame: StartFrame):
        await super().start(frame)
        await self.set_transport_ready(frame)

    async def write_audio_frame(self, frame: OutputAudioRawFrame) -> bool:
        now = time.perf_counter()
        if not self.playing or now - self.last_audio_t > 0.3:
            self.playing = True
            ev("bot_audio_start")
        self.last_audio_t = now
        AUDIO_T.append(now)
        if self.real is not None:
            await asyncio.get_running_loop().run_in_executor(None, self.real.write, frame.audio)
        else:
            await asyncio.sleep(len(frame.audio) / 2 / SR)
        return True

    async def process_frame(self, frame, direction):
        if isinstance(frame, InterruptionFrame):
            ev("interruption")
        await super().process_frame(frame, direction)


class Tap(FrameProcessor):
    def __init__(self, tag):
        super().__init__()
        self.tag = tag

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame):
            ev("transcript", frame.text)
        await self.push_frame(frame, direction)


class Transport:
    def __init__(self, inp, out):
        self._i, self._o = inp, out

    def input(self):
        return self._i

    def output(self):
        return self._o


SCRIPT = [   # (utterance, barge_in_after_bot_audio_s or None, check(mock) -> True | why)
    ("Create a sale for VT Kumar Textiles. Two VT Dhoti at 350 each.", None,
     lambda m: m.bill["customer"] == "VT Kumar Textiles" and [(r["item"], r["qty"]) for r in m.bill["rows"]] == [("VT Dhoti", 2)]),
    ("Make that five.", None, lambda m: [r["qty"] for r in m.bill["rows"]] == [5]),
    ("Add one silk saree.", None, lambda m: any(r["item"] == "VT Silk Saree" for r in m.bill["rows"])),
    ("Read me every item on this bill with its quantity and rate.", None, lambda m: True),
    ("Stop. Remove the saree.", 0.4, lambda m: [r["item"] for r in m.bill["rows"]] == ["VT Dhoti"]),
    ("Bill for Lakshmi.", None, lambda m: not m.bill["customer"] or m.bill["customer"] == "VT Kumar Textiles" or len(m.tabs) > 1),
]


async def main(real_speaker=False):
    mock_tools.PARTIES[:] = list(mock_tools.PARTIES)
    pcm, voices = render_user_voice([s[0] for s in SCRIPT])
    print("SAPI voices:", voices)
    t_load = time.perf_counter()
    stt = ExistingWhisperSTT()
    print(f"Whisper (existing TwoTierASR) loaded in {time.perf_counter() - t_load:.1f}s")
    tts = SapiTTS()
    p = TransportParams(audio_in_enabled=True, audio_in_sample_rate=SR, audio_out_enabled=True,
                        audio_out_sample_rate=SR)
    real = None
    if real_speaker:
        import pyaudio
        pa = pyaudio.PyAudio()
        real = pa.open(format=pa.get_format_from_width(2), channels=1, rate=SR, output=True)
    mic, spk = ScriptedMic(p), FakeSpeaker(p, real)
    vad = VADProcessor(vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=0.4)))
    from brain import ScreenInjector
    holder = {}
    inj = ScreenInjector(None)
    b = Brain(mock=MockVyapar(), front=[mic, vad, stt, Tap("stt"), inj], back=[tts, spk],
              params=PipelineParams(enable_metrics=True, audio_in_sample_rate=SR, audio_out_sample_rate=SR))
    inj.brain = b
    holder["b"] = b
    await b.start()
    results = []
    for i, (utt, barge, check) in enumerate(SCRIPT):
        n_ev = len(EV)
        n_tools = len(b.tool_log)
        await mic.queue.put((pcm[i], utt))
        # wait: bot replied and finished speaking (or 90 s)
        t0 = time.perf_counter()
        nxt = SCRIPT[i + 1] if i + 1 < len(SCRIPT) else None
        barge_next = nxt is not None and nxt[1] is not None
        while time.perf_counter() - t0 < 90:
            await asyncio.sleep(0.05)
            started = [e for e in EV[n_ev:] if e[1] == "bot_audio_start"]
            if barge_next and started and time.perf_counter() - started[0][0] >= nxt[1]:
                break                                  # next utterance barges in while the bot talks
            if started and spk.playing and time.perf_counter() - spk.last_audio_t > 0.6:
                break
        spk.playing = False if not barge_next else spk.playing
        evs = EV[n_ev:]
        t = {k: next((e[0] for e in evs if e[1] == k), None) for k in
             ("user_speech_start", "user_speech_end", "transcript", "bot_audio_start", "interruption")}
        heard = next((e[2] for e in evs if e[1] == "transcript"), "")
        ok = check(b.mock)
        r = {"utterance": utt, "heard": heard, "pass": ok is True,
             "e2e_voice_s": round(t["bot_audio_start"] - t["user_speech_end"], 2) if t["bot_audio_start"] and t["user_speech_end"] else None,
             "speech_end_to_transcript_s": round(t["transcript"] - t["user_speech_end"], 2) if t["transcript"] and t["user_speech_end"] else None,
             "tools": [x["name"] + "->" + str(x["status"]) for x in b.tool_log[n_tools:]],
             "state": b.mock.state_line()}
        results.append(r)
        print(json.dumps(r))
    await asyncio.sleep(2)
    await b.stop()
    # barge-in analysis: for every interruption, how long bot audio kept playing after the user started
    barge = []
    for k, e in enumerate(EV):
        if e[1] == "user_speech_start":
            prev_audio = [x for x in EV[:k] if x[1] == "bot_audio_start"]
            intr = next((x for x in EV[k:] if x[1] == "interruption"), None)
            if intr and prev_audio and intr[0] - e[0] < 5:
                after = [a for a in AUDIO_T if e[0] <= a <= intr[0] + 3]
                nxt_start = next((x[0] for x in EV[k:] if x[1] == "bot_audio_start" and x[0] > intr[0]), 1e18)
                played_after = [a for a in after if a < nxt_start]
                barge.append({"user": e[2], "interruption_after_speech_start_s": round(intr[0] - e[0], 2),
                              "bot_audio_after_user_started_s": round(max(played_after) - e[0], 2) if played_after else 0.0,
                              "bot_frames_after_interruption": sum(1 for a in played_after if a > intr[0])})
    out = {"turns": results, "stt": STT_LOG, "tts": TTS_LOG, "barge": barge,
           "events": [(round(t - EV[0][0], 3), k, d) for t, k, d in EV]}
    pth = os.path.join(r"E:\vyaparDOC\poc\logs", f"voice_{time.strftime('%H%M%S')}.json")
    json.dump(out, open(pth, "w", encoding="utf-8"), indent=1, default=str)
    print("barge-in:", barge, "\nlog:", pth)


if __name__ == "__main__":
    asyncio.run(main("--speaker" in sys.argv))
