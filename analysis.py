"""Listens to the song: loudness, spectrum, beats, line features, sections, hook."""
import difflib, re, subprocess
from dataclasses import dataclass

import numpy as np
from common import ffmpeg_exe
from icons import TINT, find_kw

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


def analyze_audio(audio_path, reactive=True):
    """(env, kick, bands, beats) - the slow part, can be cached."""
    x = decode(audio_path) if reactive else np.zeros(0, np.float32)
    env, kick = _loudness(x)
    bands = _spectrum(x) if reactive else np.zeros((30, NB), np.float32)
    return env, kick, bands, _beats(kick)


def analyze(audio_path, lines, clip, reactive=True, feats=None):
    env, kick, bands, beats = feats or analyze_audio(audio_path, reactive)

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
                       kw=find_kw([w for w, _, _ in l.words]),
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
        d["tint"] = TINT.get(d["kw"]) if d["kw"] else None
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


# ---------------- vibe (for font suggestion) ----------------
_KW = {
    "aggressive": ["dushman", "jung", "war", "badla", "khatarnak", "aag", "fire", "danger", "attack", "gussa", "tod", "maar"],
    "street": ["yo", "sauda", "dhandha", "game", "block", "gali", "street", "hood", "paisa", "bhai", "gang", "rap", "swag"],
    "party": ["party", "dance", "nach", "dj", "club", "baby", "tonight", "masti", "dhol", "drinks", "pub"],
    "romantic": ["love", "dil", "pyar", "pyaar", "ishq", "mohabbat", "tera", "meri", "jaan", "sanam", "kiss"],
    "sad": ["judai", "aansu", "tanha", "yaad", "dard", "alone", "tears", "broken", "dukh", "bewafa", "rona"],
    "royal": ["raja", "king", "badshah", "taj", "empire", "queen", "rani", "shehenshah", "crown", "takht"],
    "raw": ["dark", "underground", "ground", "shadow", "andhera", "blood", "khoon", "raat", "ghost"],
}


def vibe_from(feats, lyrics):
    env, kick, bands, beats = feats
    bt = np.array([b[0] for b in beats])
    bpm = 110.0
    if len(bt) > 8:
        bpm = 60.0 / max(0.2, float(np.median(np.diff(bt))))
        while bpm < 70: bpm *= 2
        while bpm > 180: bpm /= 2
    energy, kd = float(env.mean()), float(kick.mean())
    prof = bands.mean(0) if len(bands) else np.ones(NB)
    cent = float((prof * np.arange(NB)).sum() / (prof.sum() + 1e-6) / NB)
    bass = float(bands[:, :6].mean()) if len(bands) else 0.3
    words = re.findall(r"[a-zA-Z\u0900-\u097F']+", lyrics.lower())
    ln = [l for l in lyrics.splitlines() if l.strip()]
    short = sum(1 for l in ln if len(l.split()) <= 4) / max(1, len(ln))
    kw = {k: min(1.0, sum(w in set(v) for w in words) / 3) for k, v in _KW.items()}
    tempo = min(1, max(0, (bpm - 70) / 110))
    v = dict(
        aggressive=0.5 * energy + 0.8 * kd * 3 + 0.3 * tempo + 0.25 * kw["aggressive"],
        street=0.4 * bass + 0.3 * energy + 0.4 * short + 0.3 * kw["street"],
        party=0.5 * tempo + 0.4 * cent + 0.3 * kw["party"],
        romantic=0.6 * (1 - energy) + 0.3 * (1 - tempo) + 0.5 * kw["romantic"],
        sad=0.5 * (1 - energy) + 0.3 * (1 - cent) + 0.5 * kw["sad"],
        calm=0.6 * (1 - energy) + 0.3 * (1 - tempo) + 0.2 * (1 - kd),
        royal=0.5 * kw["royal"] + 0.2 * float(env.std()),
        raw=0.4 * (1 - cent) + 0.3 * energy + 0.3 * kw["raw"],
        modern=0.35, playful=0.2 + 0.3 * cent)
    dev = len(re.findall(r"[\u0900-\u097F]", lyrics)) > len(lyrics) * 0.25
    return dict(vibes=v, bpm=round(bpm), energy=round(energy, 2), devanagari=dev)


# ---------------- smart clip ----------------
def best_clip(feats, lines, length, total):
    """Pick the most energetic, chorus-heavy window of ~length seconds, aligned to lyric lines."""
    env = feats[0]
    norms = [_norm(" ".join(w for w, _, _ in l.words)) for l in lines]
    rep = [sum(1 for m in norms if difflib.SequenceMatcher(None, n, m).ratio() >= 0.8) for n in norms]
    best, bs = None, -1
    for i, l in enumerate(lines):
        a = max(0.0, l.start - 0.25)
        b = min(total, a + length)
        if b - a < min(length, total) * 0.6:
            continue
        inside = [j for j, m in enumerate(lines) if m.start >= a and m.end <= b]
        if not inside:
            continue
        seg = env[int(a * 100):int(b * 100)]
        sc = (float(seg.mean()) if len(seg) else 0) + 0.35 * sum(1 for j in inside if rep[j] >= 2) / len(inside)
        if sc > bs:
            best, bs = (a, min(total, lines[inside[-1]].end + 0.5)), sc
    return best or (0.0, min(total, float(length)))
