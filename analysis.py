"""Listens to the song: loudness, spectrum, beats, line features, sections, hook."""
import difflib, re, subprocess
from dataclasses import dataclass

import numpy as np
from common import ffmpeg_exe

NB = 24
SR = 16000


def decode(path, sr=SR, ch=1, ss=None, t=None):
    cmd = [ffmpeg_exe(), "-v", "error"]
    if ss is not None:
        cmd += ["-ss", f"{ss:.3f}"]
    if t is not None:
        cmd += ["-t", f"{t:.3f}"]
    cmd += ["-i", path, "-f", "f32le", "-ac", str(ch), "-ar", str(sr), "-"]
    r = subprocess.run(cmd, capture_output=True)
    return np.frombuffer(r.stdout, dtype=np.float32)


def _loudness(x):
    hop = 160
    n = len(x) // hop
    if n < 30:
        return np.zeros(30, np.float32), np.zeros(30, np.float32)
    rms = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(axis=1))
    e = np.clip(rms / (np.percentile(rms, 95) + 1e-6), 0, 1.2)
    env = np.zeros_like(e)
    v = 0.0
    for i in range(n):
        v += (e[i] - v) * (0.5 if e[i] > v else 0.06)
        env[i] = v
    ma = np.convolve(env, np.ones(50) / 50, mode="same")
    return np.clip(env, 0, 1), np.clip((env - ma) * 4.0, 0, 1)


def _spectrum(x):
    win, hop = 1024, 320
    n = (len(x) - win) // hop
    if n < 30:
        return np.zeros((30, NB), np.float32)
    edges = np.geomspace(40, 7500, NB + 1) * win / SR
    lo = np.maximum(1, edges[:-1].astype(int)); hi = np.maximum(lo + 1, edges[1:].astype(int))
    out = np.zeros((n, NB), np.float32)
    w = np.hanning(win).astype(np.float32)
    for s in range(0, n, 3000):
        e = min(n, s + 3000)
        idx = np.arange(win)[None, :] + hop * np.arange(s, e)[:, None]
        mag = np.abs(np.fft.rfft(x[idx] * w, axis=1))
        for b in range(NB):
            out[s:e, b] = mag[:, lo[b]:hi[b]].mean(axis=1)
    out = np.log1p(out * 6)
    out /= (np.percentile(out, 95, axis=0) + 1e-6)
    sm = np.zeros_like(out)
    v = np.zeros(NB, np.float32)
    for i in range(n):
        v = np.where(out[i] > v, v + (out[i] - v) * 0.7, v + (out[i] - v) * 0.15)
        sm[i] = v
    return np.clip(sm, 0, 1)


def _beats(kick):
    bt, last = [], -99
    for i in range(2, len(kick) - 2):
        if kick[i] > 0.32 and kick[i] >= kick[i - 1] and kick[i] >= kick[i + 1] and i - last >= 22:
            bt.append((i / 100.0, float(kick[i]))); last = i
    return bt


def _norm(text):
    return re.sub(r"[^\w\u0900-\u097F]+", " ", text.lower()).strip()


@dataclass
class Analysis:
    env: np.ndarray
    kick: np.ndarray
    bands: np.ndarray
    beat_times: list
    beat_str: list
    li: list
    hook: tuple          # (a, b, first_line, last_line) or None


def analyze(audio_path, lines, clip, reactive=True):
    x = decode(audio_path) if reactive else np.zeros(0, np.float32)
    env, kick = _loudness(x)
    bands = _spectrum(x) if reactive else np.zeros((30, NB), np.float32)
    beats = _beats(kick)

    # ----- per line features
    norms = [_norm(" ".join(w for w, _, _ in l.words)) for l in lines]
    reps, gid = [], []
    for nm in norms:
        for k, r in enumerate(reps):
            if difflib.SequenceMatcher(None, nm, r).ratio() >= 0.8:
                gid.append(k); break
        else:
            reps.append(nm); gid.append(len(reps) - 1)
    counts = {g: gid.count(g) for g in set(gid)}
    li = []
    for i, l in enumerate(lines):
        seg = env[int(l.start * 100):int(l.end * 100) + 1]
        txt = " ".join(w for w, _, _ in l.words).strip()
        kk = kick[int(l.start * 100):int(l.end * 100) + 1]
        li.append(dict(energy=float(seg.mean()) if len(seg) else 0.0,
                       peak=float(seg.max()) if len(seg) else 0.0,
                       kdens=float(kk.mean()) if len(kk) else 0.0,
                       repeat=counts[gid[i]], adlib=txt.startswith("(") and txt.endswith(")"),
                       gap_before=(l.start - lines[i - 1].end) if i else 99.0))
    es = np.array([d["energy"] for d in li]) if li else np.zeros(1)
    for d in li:
        rank = float((es < d["energy"]).mean())
        d["level"] = 0 if rank < 0.33 else (1 if rank < 0.7 else 2)
        if d["repeat"] >= 2 and d["energy"] > np.median(es):
            d["level"] = 2
    # ----- sections
    sec, cur, start = [], 0, 0
    for i, d in enumerate(li):
        if i and (d["gap_before"] >= 1.6 or i - start >= 8):
            cur += 1; start = i
        sec.append(cur)
    for i, d in enumerate(li):
        d["section"] = sec[i]
        d["sec_first"] = (i == 0 or sec[i] != sec[i - 1])
    return Analysis(env, kick, bands, [b[0] for b in beats], [b[1] for b in beats], li,
                    _pick_hook(lines, li, clip))


def _pick_hook(lines, li, clip):
    if not lines:
        return None
    ca, cb = clip
    cand = [i for i, l in enumerate(lines) if l.start >= ca - 0.01 and l.end <= cb + 0.01
            and not li[i]["adlib"]]
    if not cand:
        return None

    def score(i):
        d = li[i]
        return d["energy"] + 0.5 * d["peak"] + 0.3 * d["kdens"] + 0.25 * min(d["repeat"] - 1, 3) / 3

    best = max(cand, key=score)
    a, b, i1 = lines[best].start - 0.05, lines[best].end + 0.25, best
    while b - a < 4.0 and i1 + 1 in cand:
        i1 += 1; b = lines[i1].end + 0.25
    b = min(b, a + 7.0)
    return (max(a, ca), b, best, i1)
