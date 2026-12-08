"""Word-level forced alignment of lyrics to audio (stable-ts / Whisper) with several fallbacks.
The audio is decoded by OUR ffmpeg and handed to Whisper as an array, so a missing system
ffmpeg can no longer break the sync."""
import logging, os, re

from analysis import decode
from common import Line, audio_duration

log = logging.getLogger("align")
LAST_ERROR = ""
_model = None


def _get_model():
    global _model
    if _model is None:
        import stable_whisper
        name = os.getenv("WHISPER_MODEL", "base")
        try:
            _model = stable_whisper.load_model(name, device="cpu")
        except TypeError:
            _model = stable_whisper.load_model(name)
    return _model


def _lang(text):
    return "hi" if re.search(r"[\u0900-\u097F]", text) else "en"


def even_split(lines, duration):
    t0, t1 = min(1.0, duration * 0.05), max(duration - 1.0, duration * 0.95)
    weights = [max(1, len(l)) for l in lines]
    tot = sum(weights)
    out, t = [], t0
    for text, w in zip(lines, weights):
        span = (t1 - t0) * w / tot
        words = text.split() or [text]
        n = len(words)
        out.append(Line([(wd, t + span * k / n, t + span * (k + 1) / n) for k, wd in enumerate(words)]))
        t += span
    return out


def _to_lines(res, lines, split_ok):
    if split_ok:
        out = []
        for seg in res.segments:
            ws = [(w.word.strip(), float(w.start), float(w.end)) for w in seg.words if w.word.strip()]
            if ws:
                out.append(Line(ws))
        if len(out) >= max(1, int(len(lines) * 0.6)):
            return out
        return None
    flat = [(w.word.strip(), float(w.start), float(w.end)) for seg in res.segments for w in seg.words if w.word.strip()]
    counts = [len(l.split()) or 1 for l in lines]
    if len(flat) < 0.6 * sum(counts):
        return None
    out, k = [], 0
    for l, c in zip(lines, counts):
        chunk = flat[k:k + c]
        k += c
        if not chunk:
            break
        orig = l.split()
        if len(orig) == len(chunk):
            chunk = [(o, s, e) for o, (_, s, e) in zip(orig, chunk)]
        out.append(Line(chunk))
    return out if len(out) >= max(1, int(len(lines) * 0.6)) else None


def align_lyrics(audio_path, lyrics, duration=None):
    """Returns (lines, mode). mode is 'aligned' or 'even'. On failure align.LAST_ERROR says why."""
    global LAST_ERROR
    LAST_ERROR = ""
    duration = duration or audio_duration(audio_path)
    lines = [l.strip() for l in lyrics.splitlines() if l.strip()]
    try:
        import torch
        model = _get_model()
        pcm = decode(audio_path, 16000, 1)
        if len(pcm) < 16000:
            raise RuntimeError("could not decode the audio (ffmpeg failed)")
        audio = torch.from_numpy(pcm.copy())
        text, lang, last = "\n".join(lines), _lang(lyrics), None
        for kw in (dict(original_split=True), dict()):
            try:
                res = model.align(audio, text, language=lang, **kw)
                out = _to_lines(res, lines, bool(kw))
                if out:
                    return out, "aligned"
                last = RuntimeError("alignment found too few words - vocals unclear? try a vocals-only file")
            except Exception as e:                      # try the next strategy
                last = e
                log.exception("align attempt %s failed", kw)
        raise last or RuntimeError("alignment failed")
    except Exception as e:
        LAST_ERROR = f"{type(e).__name__}: {e}"[:220]
        log.exception("alignment failed, falling back to even split")
    return even_split(lines, duration), "even"
