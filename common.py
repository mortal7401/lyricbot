"""Shared helpers, data classes, fonts."""
import glob, os, re, shutil, subprocess
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from PIL import Image, ImageFont


class Cancelled(Exception):
    pass


@dataclass
class Line:
    words: list            # [(word, start, end)]

    @property
    def start(self): return self.words[0][1]
    @property
    def end(self): return self.words[-1][2]


@dataclass
class Style:
    accent: tuple = (255, 40, 60)
    accent2: tuple = None
    size: tuple = (720, 1280)
    fps: int = 24
    theme: str = "card"          # card | bold | story
    intro: bool = True           # headphone intro
    hook: bool = True            # hook teaser before the intro
    sfx: bool = True             # whoosh / impact on the intro
    sfx_pack: str = "auto"       # auto = AI picks by the song's vibe
    reactive: bool = True
    grad: tuple = None           # gradient stops (top -> bottom) or None
    mg: int = 2                  # motion-graphics level 0 off / 1 low / 2 high
    outro: bool = True
    font: str = "auto"
    wide: str = "60:9"           # player theme only: "60:9" or "16:9"
    cover_left: bool = False
    clip: tuple = None
    title: str = ""
    artist: str = ""
    bg_image: str = None
    crf: int = 21


# ---------------- ffmpeg ----------------
def ffmpeg_exe():
    p = shutil.which("ffmpeg")
    if p:
        return p
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _ensure_ffmpeg():
    """Make a plain `ffmpeg` command available even when the machine has none."""
    if shutil.which("ffmpeg"):
        return
    try:
        import imageio_ffmpeg, pathlib, tempfile
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        d = pathlib.Path(tempfile.gettempdir()) / "lyricbot_ffbin"
        d.mkdir(exist_ok=True)
        link = d / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        if not link.exists():
            try:
                link.symlink_to(exe)
            except Exception:
                shutil.copy(exe, link)
        os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass


_ensure_ffmpeg()


def audio_duration(path):
    r = subprocess.run([ffmpeg_exe(), "-i", path], capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", r.stderr)
    if not m:
        raise RuntimeError("Could not read audio duration")
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def extract_cover(audio_path, out_path):
    try:
        r = subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", audio_path,
                            "-an", "-frames:v", "1", out_path], capture_output=True)
        return r.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 1000
    except Exception:
        return False


# ---------------- fonts ----------------
def _first(patterns):
    for p in patterns:
        hits = glob.glob(p, recursive=True)
        if hits:
            return hits[0]
    return None


def find_font():
    env = os.getenv("FONT_PATH")
    if env and os.path.exists(env):
        return env
    return _first(["fonts/bold*.ttf", "/usr/share/fonts/**/NotoSansDevanagari-Bold.ttf",
                   "/usr/share/fonts/**/NotoSans-Bold.ttf", "C:/Windows/Fonts/NirmalaB.ttf",
                   "C:/Windows/Fonts/mangalb.ttf", "C:/Windows/Fonts/arialbd.ttf",
                   "fonts/*.ttf", "/usr/share/fonts/**/DejaVuSans-Bold.ttf"])


def find_display_font():
    return _first(["fonts/Anton*.ttf", "fonts/display*.ttf"]) or find_font()


def find_hand_font():
    env = os.getenv("HAND_FONT")
    if env and os.path.exists(env):
        return env
    return (_first(["fonts/hand*.ttf", "fonts/Caveat*.ttf", "fonts/Kalam*.ttf",
                    "C:/Windows/Fonts/Inkfree.ttf", "C:/Windows/Fonts/segoepr.ttf",
                    "C:/Windows/Fonts/segoesc.ttf", "C:/Windows/Fonts/BRUSHSCI.TTF",
                    "/usr/share/fonts/**/Caveat*.ttf", "/usr/share/fonts/**/Kalam*.ttf",
                    "fonts/ComicRelief*.ttf"]) or find_font())


def _tt(path, size):
    try:
        return ImageFont.truetype(path, size) if path else ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default()


@lru_cache(maxsize=96)
def load_font(size):
    return _tt(find_font(), size)


_FONT = {"display": None, "hand": None}


def set_fonts(display=None, hand=None):
    """Override the display / handwriting font for the next render (paths or None)."""
    _FONT["display"], _FONT["hand"] = display, hand


@lru_cache(maxsize=96)
def _cached(path, size):
    return _tt(path, size)


def load_hand(size):
    return _cached(_FONT["hand"] or find_hand_font(), size)


def load_display(size):
    return _cached(_FONT["display"] or find_display_font(), size)


_DEV = re.compile(r"[\u0900-\u097F]")


def font_for(word, size):
    """Anton (display) for Latin words, Devanagari-capable font for Hindi."""
    return load_font(size) if _DEV.search(word) else load_display(size)


def fit_font(text, maxw, size, minsize=10):
    while size > minsize:
        f = load_font(size)
        if f.getlength(text) <= maxw:
            return f
        size = int(size * 0.92)
    return load_font(minsize)


# ---------------- small helpers ----------------
def mix(a, b, t):
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def ease(p):
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


def mmss(s):
    s = max(0, int(s))
    return f"{s // 60}:{s % 60:02d}"


def glow_sprite(r, color, scale):
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    a = np.clip(1 - np.sqrt(xx ** 2 + yy ** 2) / r, 0, 1) ** 2 * scale
    arr = np.zeros((2 * r + 1, 2 * r + 1, 4), np.uint8)
    arr[..., :3] = color
    arr[..., 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def wrap_line(words, font, maxw, align="center", getlen=None):
    """words: list of strings. Returns rows of (index, x)."""
    space = font.getlength(" ")
    rows, cur, x = [], [], 0.0
    for i, w in enumerate(words):
        wl = getlen(w) if getlen else font.getlength(w)
        if cur and x + wl > maxw:
            rows.append(cur); cur, x = [], 0.0
        cur.append((i, x, wl)); x += wl + space
    if cur:
        rows.append(cur)
    out = []
    for row in rows:
        total = row[-1][1] + row[-1][2]
        off = (maxw - total) / 2 if align == "center" else 0
        out.append([(i, x + off) for i, x, _ in row])
    return out


def perspective_coeffs(W, H, g, s):
    cx, cy = W / 2, H / 2
    D0 = s * (1 - g * cx)
    k = s * (1 - g * cx) - 1
    return ((1 + cx * s * g) / D0, 0, cx * k / D0,
            cy * s * g / D0, 1 / D0, cy * k / D0,
            g / (1 - g * cx), 0)
