"""Pure-numpy stand-in for `pipecat-resampler` (its native _resampler.pyd is blocked by Windows Smart App Control).

Same API as the original (Resampler, StreamResampler) for mono/interleaved 16-bit PCM. Equal rates are a passthrough;
different rates use linear interpolation (adequate for speech at 16/22.05/24/44.1/48 kHz; the POC runs mic and
Whisper at 16 kHz so the speech path is normally a passthrough).
"""
from __future__ import annotations

import numpy as np

__all__ = ["Resampler", "StreamResampler"]


def _filter_count() -> int:
    return 0


class Resampler:
    def __init__(self, in_rate: int, out_rate: int, channels: int = 1) -> None:
        self._in, self._out, self._ch = int(in_rate), int(out_rate), int(channels)

    in_rate = property(lambda s: s._in)
    out_rate = property(lambda s: s._out)
    channels = property(lambda s: s._ch)
    kernel = property(lambda s: "numpy-linear")

    def resample(self, audio) -> bytes:
        x = np.frombuffer(bytes(audio), dtype=np.int16)
        if self._in == self._out or x.size == 0:
            return x.tobytes()
        x = x.reshape(-1, self._ch).astype(np.float64)
        n_out = int(round(x.shape[0] * self._out / self._in))
        pos = np.arange(n_out) * (self._in / self._out)
        idx = np.arange(x.shape[0])
        y = np.stack([np.interp(pos, idx, x[:, c]) for c in range(self._ch)], axis=1)
        return np.clip(np.round(y), -32768, 32767).astype(np.int16).tobytes()


class StreamResampler:
    def __init__(self, in_rate: int, out_rate: int, channels: int = 1) -> None:
        self._in, self._out, self._ch = int(in_rate), int(out_rate), int(channels)
        self.reset()

    in_rate = property(lambda s: s._in)
    out_rate = property(lambda s: s._out)
    channels = property(lambda s: s._ch)
    delay = property(lambda s: 1 if s._in != s._out else 0)
    kernel = property(lambda s: "numpy-linear")

    def reset(self) -> None:
        self._last = None          # last input frame (for interpolation across chunk boundaries)
        self._t = 0.0              # next output position, in input frames, relative to self._last
        self._fed = False

    def process(self, audio) -> bytes:
        x = np.frombuffer(bytes(audio), dtype=np.int16)
        if self._in == self._out:
            return x.tobytes()
        if x.size == 0:
            return b""
        self._fed = True
        x = x.reshape(-1, self._ch).astype(np.float64)
        buf = x if self._last is None else np.vstack([self._last, x])
        step = self._in / self._out
        end = buf.shape[0] - 1                      # can interpolate up to the last frame
        pos = np.arange(self._t, end, step) if end > self._t else np.array([])
        idx = np.arange(buf.shape[0])
        if pos.size:
            y = np.stack([np.interp(pos, idx, buf[:, c]) for c in range(self._ch)], axis=1)
            self._t = pos[-1] + step - end
        else:
            y = np.zeros((0, self._ch))
            self._t -= end
        self._last = buf[-1:].copy()
        return np.clip(np.round(y), -32768, 32767).astype(np.int16).tobytes()

    def flush(self) -> bytes:
        if not self._fed or self._last is None or self._in == self._out:
            self.reset()
            return b""
        out = self._last.astype(np.int16).tobytes()
        self.reset()
        return out
