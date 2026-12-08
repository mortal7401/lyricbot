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



def _noise(n, seed):
    return np.random.RandomState(seed).randn(n).astype(np.float32)


def vinyl(dur, peak=0.10):
    n = int(dur * SR)
    rng = np.random.RandomState(31)
    y = _noise(n, 32) * 0.015
    for _ in range(int(dur * 18)):
        i = rng.randint(0, max(1, n - 400))
        L = rng.randint(20, 300)
        y[i:i + L] += rng.randn(L) * np.exp(-np.arange(L) / (L / 4)) * rng.uniform(0.2, 0.9)
    return _st(y * peak * 5)


def paper(dur, peak=0.30):
    n = int(dur * SR)
    t = np.arange(n) / SR
    y = _noise(n, 41)
    y = y - _lp(y, 0.25)                                            # bright rustle
    env = np.zeros(n, np.float32)
    rng = np.random.RandomState(42)
    for _ in range(max(2, int(dur * 5))):
        c, w = rng.uniform(0, dur), rng.uniform(0.04, 0.16)
        env += np.exp(-((t - c) / w) ** 2) * rng.uniform(0.3, 1.0)
    return _st(y * np.clip(env, 0, 1) * peak * 2)


def pen(dur, peak=0.22):
    n = int(dur * SR)
    t = np.arange(n) / SR
    y = _noise(n, 51)
    y = y - _lp(y, 0.3)
    return _st(y * (0.5 + 0.5 * np.sin(2 * np.pi * 7 * t)) ** 2 * np.minimum(1, t / 0.1) * peak * 2)


def page_turn(peak=0.45):
    return whoosh(0.7, peak) * 0.9 + paper(0.7, 0.25)


def kick808(dur=1.2, peak=0.85):
    n = int(dur * SR)
    t = np.arange(n) / SR
    ph = np.cumsum(2 * np.pi * (55 + 120 * np.exp(-t * 14)) / SR)
    return _st((np.sin(ph) * np.exp(-t * 2.4) + np.tanh(np.sin(ph) * 2) * 0.2 * np.exp(-t * 6)) * peak)


def glitch_hit(peak=0.5):
    n = int(0.5 * SR)
    t = np.arange(n) / SR
    y = np.sign(np.sin(2 * np.pi * (900 * np.exp(-t * 7) + 80) * t)) * np.exp(-t * 9)
    steps = (np.floor(y * 6) / 6)                                    # bit-crushed
    gate = (np.sin(2 * np.pi * 22 * t) > -0.2).astype(np.float32)
    return _st(steps * gate * peak)


def big_impact(peak=0.95):
    n = int(2.0 * SR)
    sub = np.sin(2 * np.pi * 38 * np.arange(n) / SR) * np.exp(-np.arange(n) / SR * 1.2) * 0.35
    return impact(2.0, peak) + _st(sub)


# pack key -> (title, description, vibes it suits, recipe)
PACKS = {
    "cinematic": ("Cinematic", "deep drone, heartbeat, riser, bass impact", ("royal", "calm", "romantic", "modern"),
                  dict(bed="drone", thumps=True, riser=("whoosh", "cymbal"), hit="impact", final="impact", out="boom")),
    "street": ("Street / Hip-hop", "vinyl crackle, 808 hit, tape-stop", ("street", "aggressive", "raw"),
               dict(bed="vinyl", thumps=False, riser=("cymbal",), hit="808", final="808", out="808")),
    "paper": ("Paper & Ink", "paper rustle, pen scratch, page-turn, soft thump", ("romantic", "sad", "calm", "playful"),
              dict(bed="paper", thumps=True, riser=("page",), hit="soft", final="page", out="soft")),
    "glitch": ("Glitch / Digital", "zaps, bit-crushed hits, stutter", ("party", "modern", "raw", "playful"),
               dict(bed=None, thumps=False, riser=("zap",), hit="glitch", final="glitch", out="glitch")),
    "epic": ("Epic Trailer", "huge impact, long riser, sub drop", ("royal", "aggressive"),
             dict(bed="drone", thumps=False, riser=("whoosh", "cymbal"), hit="impact", final="big", out="big")),
    "lofi": ("Lo-fi Soft", "vinyl, soft thumps, gentle whoosh", ("calm", "romantic", "sad"),
             dict(bed="vinyl", thumps=True, riser=("soft",), hit="soft", final="soft", out="soft")),
    "minimal": ("Minimal", "one soft whoosh + light hit", ("modern", "calm"),
                dict(bed=None, thumps=False, riser=("soft",), hit=None, final="soft", out="soft")),
    "none": ("No SFX", "silence - only your song", (), None),
}


def suggest_pack(vibes, top=3):
    """AI pick: rank packs by how well they match the song's vibe."""
    out = []
    for k, (title, desc, tags, rec) in PACKS.items():
        if rec is None:
            continue
        sc = sum(vibes.get(t, 0) for t in tags) / max(1, len(tags)) ** 0.5
        hit = [t for t in tags if t in sorted(vibes, key=vibes.get, reverse=True)[:3]]
        out.append((k, sc, f"{', '.join(hit) or tags[0]} vibe - {desc}"))
    out.sort(key=lambda x: -x[1])
    return out[:top]


def _one(name, dur=1.0):
    return {"drone": lambda: drone(dur), "vinyl": lambda: vinyl(dur), "paper": lambda: paper(dur),
            "impact": lambda: impact(1.0, 0.8), "808": lambda: kick808(), "soft": lambda: impact(0.8, 0.35),
            "glitch": lambda: glitch_hit(), "big": lambda: big_impact(), "page": lambda: page_turn(),
            "boom": lambda: impact(1.6, 0.5), "zap": lambda: zap(0.5), "whoosh": lambda: whoosh(min(dur, 2.0)),
            "cymbal": lambda: reverse_cymbal(min(dur, 1.6))}[name]()


def _recipe(pack):
    return (PACKS.get(pack) or PACKS["cinematic"])[3]


def build_preroll(audio_path, out_wav, hook, intro_len, song_a, clip_len, sfx, pack="cinematic"):
    """hook teaser audio -> intro sfx -> first second of the song with the pack's hit.
    Returns (wav_seconds, first_len)."""
    rec = _recipe(pack) if (sfx and pack != "none") else None
    parts = []
    if hook:
        a, b = hook[0], hook[1]
        seg = _seg(audio_path, a, b - a)
        fi = int(0.04 * SR)
        seg[:fi] *= np.linspace(0, 1, fi)[:, None]
        if rec and rec["hit"]:
            seg = tape_stop(seg) if (b - a) > 1.5 else seg
            _mix(seg, _one(rec["hit"]) * 0.7, 0.0)
        else:
            fo = int(0.28 * SR); seg[-fo:] *= np.linspace(1, 0, fo)[:, None]
        parts.append(seg)
    if intro_len > 0:
        sil = np.zeros((int(intro_len * SR), 2), np.float32)
        if rec:
            if rec["bed"]:
                _mix(sil, _one(rec["bed"], intro_len), 0.0)
            if pack == "paper":
                _mix(sil, pen(1.4), 0.4)
            if rec["thumps"]:
                for th in INTRO_THUMPS:
                    if th < intro_len - 0.4:
                        _mix(sil, thump(), th)
            L = min(intro_len, 2.0)
            for r in rec["riser"]:
                _mix(sil, _one(r, L), intro_len - L)
            if hook:
                _mix(sil, zap(), 0.0)
        parts.append(sil)
    first_len = 1.0 if clip_len >= 3 else min(1.0, clip_len)
    first = _seg(audio_path, song_a, first_len)
    if rec and parts:
        imp = _one(rec["final"])[:int(first_len * SR)]
        first[:len(imp)] += imp
    parts.append(first)
    y = np.vstack(parts)
    _write(out_wav, y)
    return len(y) / SR, first_len


def build_outro(audio_path, clip_end, out_wav, outro_len, sfx, pack="cinematic"):
    """Reverb tail of the last 2 s of the clip + the pack's closing sound + soft fade."""
    rec = _recipe(pack) if (sfx and pack != "none") else None
    seg = _seg(audio_path, max(0.0, clip_end - 2.0), 2.0)
    n_ir = int(2.4 * SR)
    t = np.arange(n_ir) / SR
    ir = _lp(np.random.RandomState(12).randn(n_ir).astype(np.float32) * np.exp(-t * 2.6), 0.18) * 0.5
    L = len(seg) + n_ir
    nfft = 1 << (L - 1).bit_length()
    out = np.zeros((L, 2), np.float32)
    for c in (0, 1):
        out[:, c] = np.fft.irfft(np.fft.rfft(seg[:, c], nfft) * np.fft.rfft(ir, nfft), nfft)[:L]
    g = (np.sqrt((seg ** 2).mean()) + 1e-6) / (np.sqrt((out[:len(seg)] ** 2).mean()) + 1e-6)
    n = int(outro_len * SR)
    tail = out[len(seg):len(seg) + n] * g * 0.9
    if len(tail) < n:
        tail = np.vstack([tail, np.zeros((n - len(tail), 2), np.float32)])
    tail *= (0.5 * (1 + np.cos(np.linspace(0, np.pi, n))))[:, None]
    if rec:
        _mix(tail, _one(rec["out"]) * 0.8, 0.05)
        if pack == "paper":
            _mix(tail, paper(1.6), 0.3)
        else:
            _mix(tail, reverse_cymbal(0.8, 0.12), 0.0)
    _write(out_wav, tail)
    return out_wav


def demo(pack, out_wav):
    """6-second preview of a pack: intro bed + riser + the final hit."""
    rec = _recipe(pack)
    y = np.zeros((int(6.2 * SR), 2), np.float32)
    if rec:
        if rec["bed"]:
            _mix(y, _one(rec["bed"], 4.0), 0.0)
        if rec["thumps"]:
            for th in (0.6, 1.5, 2.4):
                _mix(y, thump(), th)
        for r in rec["riser"]:
            _mix(y, _one(r, 2.0), 2.2)
        _mix(y, _one(rec["final"]), 4.2)
    _write(out_wav, y)
    return out_wav
