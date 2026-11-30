"""Speech input: push-to-talk microphone recorder (WASAPI, device native rate -> 16 kHz mono float32).

The input stream is opened ONCE and stays open: pressing talk only starts keeping the samples. Opening a stream per
press lost the first words on Bluetooth headsets (hands-free link start-up; audit 2026-11-27).
The device is the Windows default input unless config "input_device" names another one.
"""
from __future__ import annotations

import threading
import wave

import numpy as np
import sounddevice as sd

TARGET_SR = 16000
SILENT_PEAK = 0.003          # below this the whole clip is treated as "no sound from the microphone"
_SKIP = ("Stereo Mix", "Sound Mapper", "Primary Sound")


def input_devices() -> list[dict]:
    """Usable capture devices: [{index, api, rate, name}] (WASAPI first)."""
    apis = sd.query_hostapis()
    order = {"Windows WASAPI": 0, "Windows DirectSound": 1, "MME": 2}
    out = []
    for i, d in enumerate(sd.query_devices()):
        api = apis[d["hostapi"]]["name"]
        if d["max_input_channels"] <= 0 or api not in order or any(s in d["name"] for s in _SKIP):
            continue
        out.append({"index": i, "api": api, "rank": order[api], "rate": int(d["default_samplerate"]), "name": d["name"]})
    out.sort(key=lambda x: (x["rank"], x["index"]))
    return out


def _base(name: str) -> str:
    return name.split("(")[0].strip().lower() + "|" + (name.split("(", 1)[1].lower()[:20] if "(" in name else "")


def pick_input_device(pref: str | int | None = "default") -> tuple[int, int, str]:
    """(index, rate, name). pref: 'default' (Windows default input), a device index, or part of a device name.
    WASAPI is preferred (MME open fails on this PC: 'MME error 1')."""
    devs = input_devices()
    if not devs:
        raise RuntimeError("No usable microphone found. Check Windows Sound settings > Input.")
    pick = None
    if isinstance(pref, int) or (isinstance(pref, str) and pref.strip().isdigit()):
        pick = next((d for d in devs if d["index"] == int(pref)), None)
    elif pref and str(pref).lower() != "default":
        hits = [d for d in devs if str(pref).lower() in d["name"].lower()]
        pick = hits[0] if hits else None
        if pick is None:
            raise RuntimeError(f"Microphone '{pref}' not found. Available: " + "; ".join(sorted({d['name'] for d in devs})))
    if pick is None:                       # Windows default input -> the same device on the best host API
        try:
            default_idx = sd.default.device[0]
            dname = sd.query_devices(default_idx)["name"] if default_idx is not None and default_idx >= 0 else None
        except Exception:
            dname = None
        if dname:
            same = [d for d in devs if _base(d["name"]) == _base(dname) or d["name"].startswith(dname[:28])]
            pick = same[0] if same else None
    pick = pick or devs[0]
    return pick["index"], pick["rate"], pick["name"]


def resample(x: np.ndarray, sr: int, target: int = TARGET_SR) -> np.ndarray:
    if sr == target or len(x) == 0:
        return x.astype(np.float32)
    if sr % target == 0:  # 48k -> 16k: box-filter then decimate (adequate for speech)
        f = sr // target
        n = len(x) // f * f
        return x[:n].reshape(-1, f).mean(axis=1).astype(np.float32)
    t_new = np.arange(int(len(x) * target / sr)) * (sr / target)
    return np.interp(t_new, np.arange(len(x)), x).astype(np.float32)


class Recorder:
    """start() / stop() -> 16 kHz float32 audio. The stream stays open; level is updated live for the UI meter."""

    def __init__(self, pref: str | int | None = "default"):
        self.dev, self.sr, self.name = pick_input_device(pref)
        self._chunks: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._rec = False
        self._stream = None
        self.level = 0.0
        self.last_peak = 0.0
        self._open()

    def _open(self):
        if self._stream is not None:
            try:
                self._stream.close()
            except Exception:
                pass
        self._stream = sd.InputStream(device=self.dev, samplerate=self.sr, channels=1, dtype="float32",
                                      callback=self._cb, blocksize=int(self.sr * 0.05))
        self._stream.start()

    def _cb(self, indata, frames, t, status):
        a = indata[:, 0].copy()
        self.level = float(np.sqrt((a ** 2).mean()))
        if self._rec:
            with self._lock:
                self._chunks.append(a)

    def start(self):
        with self._lock:
            self._chunks = []
        if self._stream is None or not self._stream.active:      # device dropped (e.g. headset switched off)
            self._open()
        self._rec = True

    def stop(self) -> np.ndarray:
        self._rec = False
        with self._lock:
            a = np.concatenate(self._chunks) if self._chunks else np.zeros(0, np.float32)
            self._chunks = []
        self.last_peak = float(np.abs(a).max()) if len(a) else 0.0
        return resample(a, self.sr)

    def close(self):
        self._rec = False
        if self._stream is not None:
            self._stream.close()
            self._stream = None

    @property
    def recording(self) -> bool:
        return self._rec


def save_wav(path: str, audio16k: np.ndarray):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TARGET_SR)
        w.writeframes((np.clip(audio16k, -1, 1) * 32767).astype("<i2").tobytes())


def load_wav(path: str) -> np.ndarray:
    with wave.open(path, "rb") as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
    if ch > 1:
        raw = raw.reshape(-1, ch).mean(axis=1)
    return resample(raw, sr)
