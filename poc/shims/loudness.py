"""Pure-Python replacement for the `loudness` wheel (its native .pyd is blocked by Windows Smart App Control).

Pipecat uses only loudness.integrated_loudness(samples_float32, sample_rate) -> LUFS, inside
pipecat.audio.utils.calculate_audio_volume, to feed the VAD's min_volume gate. This version follows ITU-R BS.1770
(K-weighting pre-filter + high-pass, 400 ms blocks with 75% overlap, -70 LUFS absolute gate, -10 LU relative gate)
using numpy only. Silence returns -inf like the original.
"""
from __future__ import annotations

import math

import numpy as np

__version__ = "0.0-poc-shim"


def _biquad(x: np.ndarray, b, a) -> np.ndarray:
    """Direct form I biquad, vectorised per block with scipy-free recursion (inputs are short: <= a few seconds)."""
    y = np.zeros_like(x)
    x1 = x2 = y1 = y2 = 0.0
    b0, b1, b2 = b
    _, a1, a2 = a
    for i in range(x.shape[0]):
        xi = x[i]
        yi = b0 * xi + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, xi, y1, yi
        y[i] = yi
    return y


def _coeffs(fs: int):
    # BS.1770 stage 1 (high shelf) and stage 2 (RLB high-pass), recomputed for fs (Brecht De Man's derivation).
    f0, G, Q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    K = math.tan(math.pi * f0 / fs)
    Vh, Vb = 10 ** (G / 20), (10 ** (G / 20)) ** 0.4996667741545416
    a0 = 1 + K / Q + K * K
    shelf = ((Vh + Vb * K / Q + K * K) / a0, 2 * (K * K - Vh) / a0, (Vh - Vb * K / Q + K * K) / a0), \
            (1.0, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0)
    f0, Q = 38.13547087602444, 0.5003270373238773
    K = math.tan(math.pi * f0 / fs)
    a0 = 1 + K / Q + K * K
    hp = (1.0, -2.0, 1.0), (1.0, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0)
    return shelf, hp


_cache: dict = {}


def _h2(fs: int, n: int) -> np.ndarray:
    """|H(f)|^2 of the two BS.1770 stages on the rfft grid of an n-sample block."""
    shelf, hp = _coeffs(fs)
    z = np.exp(-1j * 2 * np.pi * np.fft.rfftfreq(n, 1.0 / fs) / fs)
    h = 1.0
    for b, a in (shelf, hp):
        h = h * (b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z)
    return np.abs(h) ** 2


def integrated_loudness(data, rate: int) -> float:
    """Block powers via FFT + Parseval with the K-weighting magnitude response (vectorised, ~0.3 ms per 400 ms)."""
    x = np.asarray(data, dtype=np.float64)
    chans = [x[:, c] for c in range(x.shape[1])] if x.ndim > 1 else [x]
    blk, hop = int(0.4 * rate), int(0.1 * rate)
    if chans[0].shape[0] < blk:
        raise ValueError("audio shorter than one 400 ms gating block")
    key = (rate, blk)
    if key not in _cache:
        _cache[key] = _h2(rate, blk)
    h2 = _cache[key]
    w = np.full(blk // 2 + 1, 2.0)
    w[0] = 1.0
    if blk % 2 == 0:
        w[-1] = 1.0
    power = None
    for ch in chans:
        starts = np.arange(0, ch.shape[0] - blk + 1, hop)
        frames = np.stack([ch[s:s + blk] for s in starts])
        X = np.fft.rfft(frames, axis=1)
        ms = (np.abs(X) ** 2 * h2 * w).sum(axis=1) / (blk * blk)
        power = ms if power is None else power + ms
    with np.errstate(divide="ignore"):
        lk = -0.691 + 10 * np.log10(power)
    abs_gated = power[lk > -70.0]
    if abs_gated.size == 0:
        return float("-inf")
    rel = -0.691 + 10 * np.log10(abs_gated.mean()) - 10.0
    with np.errstate(divide="ignore"):
        lk2 = -0.691 + 10 * np.log10(abs_gated)
    final = abs_gated[lk2 > rel]
    if final.size == 0:
        return float("-inf")
    return float(-0.691 + 10 * np.log10(final.mean()))
