"""Pre-roll audio: hook teaser + whoosh riser + song start with a bass impact."""
import wave
import numpy as np
from analysis import decode

SR = 44100


def _seg(path, ss, dur):
    x = decode(path, SR, 2, ss, dur)
    x = x[: len(x) // 2 * 2].reshape(-1, 2)
    need = int(dur * SR)
    if len(x) < need:
        x = np.vstack([x, np.zeros((need - len(x), 2), np.float32)])
    return x[:need].copy()


def _whoosh(dur):
    n = int(dur * SR)
    rng = np.random.RandomState(2)
    noise = rng.randn(n).astype(np.float32)
    a = np.linspace(0.01, 0.55, n) ** 1.5
    y = np.zeros(n, np.float32)
    v = 0.0
    for i in range(n):                     # one-pole low-pass sweeping upward = riser
        v += a[i] * (noise[i] - v)
        y[i] = v
    env = (np.linspace(0, 1, n) ** 2.2) * np.minimum(1, (n - np.arange(n)) / (0.05 * SR))
    y *= env * 2.2
    return np.stack([y, y], axis=1) * 0.45


def _impact(dur=1.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 110 * np.exp(-t * 5) + 38
    ph = np.cumsum(2 * np.pi * f / SR)
    body = np.sin(ph) * np.exp(-t * 3.2)
    rng = np.random.RandomState(4)
    click = rng.randn(n) * np.exp(-t * 40) * 0.35
    y = (body + click).astype(np.float32) * 0.8
    return np.stack([y, y], axis=1)


def build_preroll(audio_path, out_wav, hook, intro_len, song_a, clip_len, sfx):
    """Returns the wav duration (pre-roll + 1 s of the song)."""
    parts = []
    if hook:
        a, b = hook[0], hook[1]
        seg = _seg(audio_path, a, b - a)
        n = len(seg)
        fi, fo = int(0.04 * SR), int(0.28 * SR)
        seg[:fi] *= np.linspace(0, 1, fi)[:, None]
        seg[-fo:] *= np.linspace(1, 0, fo)[:, None]
        parts.append(seg)
    if intro_len > 0:
        sil = np.zeros((int(intro_len * SR), 2), np.float32)
        if sfx:
            w = _whoosh(min(intro_len, 2.0))
            sil[-len(w):] += w
        parts.append(sil)
    first_len = 1.0 if clip_len >= 3 else min(1.0, clip_len)
    first = _seg(audio_path, song_a, first_len)
    if sfx and parts:
        imp = _impact(first_len)
        first[:len(imp)] += imp[:len(first)]
    parts.append(first)
    y = np.vstack(parts)
    y = np.clip(y, -1, 1)
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((y * 32767).astype(np.int16).tobytes())
    return len(y) / SR, first_len
