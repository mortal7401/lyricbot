"""Word-level forced alignment of lyrics to audio (stable-ts / Whisper)."""
import logging, os, re
from render import Line, audio_duration

log = logging.getLogger("align")
_model = None


def _get_model():
    global _model
    if _model is None:
        import stable_whisper
        _model = stable_whisper.load_model(os.getenv("WHISPER_MODEL", "base"))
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
        words = text.split()
        n = max(1, len(words))
        ws = [(wd, t + span * k / n, t + span * (k + 1) / n) for k, wd in enumerate(words)]
        out.append(Line(ws)); t += span
    return out


def align_lyrics(audio_path, lyrics, duration=None):
    """Returns (lines, mode) where mode is 'aligned' or 'even'."""
    duration = duration or audio_duration(audio_path)
    lines = [l.strip() for l in lyrics.splitlines() if l.strip()]
    try:
        model = _get_model()
        res = model.align(audio_path, "\n".join(lines), language=_lang(lyrics),
                          original_split=True)
        out = []
        for seg in res.segments:
            ws = [(w.word.strip(), float(w.start), float(w.end)) for w in seg.words if w.word.strip()]
            if ws:
                out.append(Line(ws))
        if len(out) >= max(1, int(len(lines) * 0.6)):
            return out, "aligned"
        log.warning("alignment returned too few lines, falling back")
    except Exception:
        log.exception("alignment failed, falling back to even split")
    return even_split(lines, duration), "even"
