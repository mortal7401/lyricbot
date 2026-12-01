"""Sound design: hook hit + tape-stop, cinematic intro (drone, heartbeat, riser), bass impact,
outro (reverb tail + sub drop). All synthesised with numpy - no sample files needed."""
import wave
import numpy as np
from analysis import decode

SR = 44100
INTRO_THUMPS = (0.55, 1.35, 2.15)       # heartbeat times inside the intro (video syncs to these)


def _seg(path, ss, dur):
    x = decode(path, SR, 2, ss, dur)
    x = x[: len(x) // 2 * 2].reshape(-1, 2)
    need = int(dur * SR)
    if len(x) < need:
        x = np.vstack([x, np.zeros((need - len(x), 2), np.float32)])
    return x[:need].copy()


def _st(mono):
    return np.stack([mono, mono], axis=1).astype(np.float32)


def _lp(x, a):
    y = np.zeros_like(x)
    v = 0.0
    if np.isscalar(a):
        a = np.full(len(x), a)
    for i in range(len(x)):
        v += a[i] * (x[i] - v)
        y[i] = v
    return y


def whoosh(dur, peak=0.45):
    n = int(dur * SR)
    noise = np.random.RandomState(2).randn(n).astype(np.float32)
    y = _lp(noise, np.linspace(0.01, 0.55, n) ** 1.5)
    env = (np.linspace(0, 1, n) ** 2.2) * np.minimum(1, (n - np.arange(n)) / (0.05 * SR))
    return _st(y * env * 2.2 * peak)


def reverse_cymbal(dur, peak=0.22):
    n = int(dur * SR)
    noise = np.random.RandomState(6).randn(n).astype(np.float32)
    hp = noise - _lp(noise, 0.08)                                  # crude high-pass
    return _st(hp * (np.linspace(0, 1, n) ** 3) * peak)


def impact(dur=1.0, peak=0.8):
    n = int(dur * SR)
    t = np.arange(n) / SR
    ph = np.cumsum(2 * np.pi * (110 * np.exp(-t * 5) + 38) / SR)
    body = np.sin(ph) * np.exp(-t * 3.2)
    click = np.random.RandomState(4).randn(n) * np.exp(-t * 40) * 0.35
    return _st((body + click) * peak)


def thump(peak=0.7):
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    lub = np.sin(2 * np.pi * (70 * np.exp(-t * 9) + 42) * t) * np.exp(-t * 16)
    out = np.zeros(n, np.float32)
    out += lub
    d0 = int(0.17 * SR)
    out[d0:] += lub[:n - d0] * 0.6
    return _st(out * peak)


def zap(peak=0.35):
    n = int(0.12 * SR)
    t = np.arange(n) / SR
    noise = np.random.RandomState(9).randn(n) * np.exp(-t * 35)
    sweep = np.sin(2 * np.pi * (3000 * np.exp(-t * 25) + 200) * t) * np.exp(-t * 28)
    return _st((noise * 0.6 + sweep) * peak)


def drone(dur, peak=0.30):
    n = int(dur * SR)
    t = np.arange(n) / SR
    y = np.sin(2 * np.pi * 55 * t) + 0.5 * np.sin(2 * np.pi * 110.4 * t) + 0.25 * np.sin(2 * np.pi * 164.8 * t + 1)
    y *= (0.6 + 0.4 * np.sin(2 * np.pi * 0.35 * t))
    env = np.minimum(1, t / (dur * 0.7)) ** 1.5
    return _st(y * env * peak)


def tape_stop(x, dur=0.45):
    n = int(dur * SR)
    tail = x[-n:]
    speed = np.linspace(1.0, 0.04, n) ** 1.6
    pos = np.clip(np.cumsum(speed), 0, n - 1)
    out = np.stack([np.interp(pos, np.arange(n), tail[:, c]) for c in (0, 1)], axis=1)
    out *= np.linspace(1, 0, n)[:, None] ** 0.5
    x[-n:] = out
    return x


def _mix(dst, src, at):
    a = int(at * SR)
    if a < 0:
        src = src[-a:]; a = 0
    n = min(len(src), len(dst) - a)
    if n > 0:
        dst[a:a + n] += src[:n]


def _write(path, y):
    y = np.clip(y, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((y * 32767).astype(np.int16).tobytes())


def build_preroll(audio_path, out_wav, hook, intro_len, song_a, clip_len, sfx):
    """hook teaser audio -> cinematic intro sfx -> first second of the song with a bass impact.
    Returns (wav_seconds, first_len)."""
    parts = []
    if hook:
        a, b = hook[0], hook[1]
        seg = _seg(audio_path, a, b - a)
        fi = int(0.04 * SR)
        seg[:fi] *= np.linspace(0, 1, fi)[:, None]
        if sfx:
            seg = tape_stop(seg) if (b - a) > 1.5 else seg
            _mix(seg, impact(0.8, 0.55), 0.0)                  # hit on the first word of the hook
        else:
            fo = int(0.28 * SR); seg[-fo:] *= np.linspace(1, 0, fo)[:, None]
        parts.append(seg)
    if intro_len > 0:
        sil = np.zeros((int(intro_len * SR), 2), np.float32)
        if sfx:
            sil += drone(intro_len)
            for th in INTRO_THUMPS:
                if th < intro_len - 0.4:
                    _mix(sil, thump(), th)
            _mix(sil, whoosh(min(intro_len, 2.0)), intro_len - min(intro_len, 2.0))
            _mix(sil, reverse_cymbal(min(intro_len, 1.6)), intro_len - min(intro_len, 1.6))
            if hook:
                _mix(sil, zap(), 0.0)
        parts.append(sil)
    first_len = 1.0 if clip_len >= 3 else min(1.0, clip_len)
    first = _seg(audio_path, song_a, first_len)
    if sfx and parts:
        imp = impact(first_len)
        first[:len(imp)] += imp[:len(first)]
    parts.append(first)
    y = np.vstack(parts)
    _write(out_wav, y)
    return len(y) / SR, first_len


def build_outro(audio_path, clip_end, out_wav, outro_len, sfx):
    """Reverb tail of the last 2 s of the clip + sub drop + soft fade - the song rings out."""
    seg = _seg(audio_path, max(0.0, clip_end - 2.0), 2.0)
    n_ir = int(2.4 * SR)
    t = np.arange(n_ir) / SR
    rng = np.random.RandomState(12)
    ir = np.stack([rng.randn(n_ir), rng.randn(n_ir)], axis=1) * np.exp(-t * 2.6)[:, None]
    ir = _lp(ir[:, 0], 0.18)[:, None] * np.array([[1.0, 1.0]]) * 0.5 + ir * 0.0
    L = len(seg) + len(ir)
    nfft = 1 << (L - 1).bit_length()
    out = np.zeros((L, 2), np.float32)
    for c in (0, 1):
        out[:, c] = np.fft.irfft(np.fft.rfft(seg[:, c], nfft) * np.fft.rfft(ir[:, c], nfft), nfft)[:L]
    g = (np.sqrt((seg ** 2).mean()) + 1e-6) / (np.sqrt((out[:len(seg)] ** 2).mean()) + 1e-6)
    n = int(outro_len * SR)
    tail = out[len(seg):len(seg) + n] * g * 0.9
    if len(tail) < n:
        tail = np.vstack([tail, np.zeros((n - len(tail), 2), np.float32)])
    tail *= (0.5 * (1 + np.cos(np.linspace(0, np.pi, n))))[:, None]      # smooth fade to silence
    if sfx:
        sub = impact(1.6, 0.5)
        _mix(tail, sub, 0.05)
        _mix(tail, reverse_cymbal(0.8, 0.12), 0.0)
        sw = np.sin(2 * np.pi * 55 * np.arange(n) / SR) * np.exp(-np.arange(n) / SR * 1.1) * 0.12
        tail += _st(sw)
    _write(out_wav, tail)
    return out_wav
