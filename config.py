"""Reel settings: defaults, prompt parsing, summary text."""
import copy, re
from render import Style

COLORS = {
    "red": (255, 40, 60), "crimson": (220, 20, 70), "orange": (255, 140, 40),
    "gold": (255, 190, 40), "yellow": (255, 215, 40), "lime": (150, 230, 50),
    "green": (30, 215, 96), "teal": (20, 190, 170), "cyan": (40, 220, 230),
    "blue": (60, 140, 255), "purple": (170, 90, 255), "violet": (130, 80, 255),
    "pink": (255, 90, 170), "magenta": (255, 40, 200), "white": (230, 230, 235),
}
RATIOS = ["9:16", "16:9", "1:1", "4:5"]

DEFAULT = dict(accent=(255, 40, 60), accent2=None, ratio="9:16", hd=False, fps=24,
               theme="card", intro=True, hook=True, sfx=True, reactive=True, clip=None,
               title="", artist="", bg=None)

_COL_RE = re.compile(r"#[0-9a-fA-F]{6}\b|\b(?:%s)\b" % "|".join(COLORS))


def new_cfg():
    return copy.deepcopy(DEFAULT)


def parse_time(s):
    parts = [float(x) for x in s.split(":")]
    return parts[0] * 60 + parts[1] if len(parts) == 2 else parts[0]


def size_for(ratio, hd):
    a, b = (int(x) for x in ratio.split(":"))
    r = max(9 / 21, min(21 / 9, a / b))
    short = 1080 if hd else 720
    w, h = (short * r, short) if r >= 1 else (short, short / r)
    k = min(1.0, 2000 / max(w, h))
    return int(w * k) // 2 * 2, int(h * k) // 2 * 2


def color_name(c):
    for k, v in COLORS.items():
        if tuple(v) == tuple(c):
            return k
    return "#%02x%02x%02x" % tuple(c)


def _to_rgb(tok):
    tok = tok.lower()
    if tok.startswith("#"):
        return tuple(int(tok[i:i + 2], 16) for i in (1, 3, 5))
    return COLORS[tok]


def parse_prompt(cfg, text):
    """Update cfg from a free-text style prompt. Returns cfg."""
    t = text or ""
    m = re.search(r"title\s*[:=]\s*([^|\n]+)", t, re.I)
    if m:
        cfg["title"] = m.group(1).strip()[:60]; t = t.replace(m.group(0), " ")
    m = re.search(r"artist\s*[:=]\s*([^|\n]+)", t, re.I)
    if m:
        cfg["artist"] = m.group(1).strip()[:60]; t = t.replace(m.group(0), " ")
    low = t.lower()
    m = re.search(r"clip\s*(\d+(?::\d+)?)\s*(?:-|to)\s*(\d+(?::\d+)?)", low)
    if m:
        a, b = parse_time(m.group(1)), parse_time(m.group(2))
        cfg["clip"] = (a, b) if b > a else None
        low = low.replace(m.group(0), " ")
    if re.search(r"\b(full song|no clip)\b", low):
        cfg["clip"] = None
    cols = [_to_rgb(x.group(0)) for x in _COL_RE.finditer(low)]
    if cols:
        cfg["accent"] = cols[0]
        cfg["accent2"] = cols[1] if len(cols) > 1 else None
    m = re.search(r"\b(\d{1,2})\s*:\s*(\d{1,2})\b", low)
    if m and int(m.group(2)) > 0 and int(m.group(1)) > 0:
        cfg["ratio"] = f"{int(m.group(1))}:{int(m.group(2))}"
    elif re.search(r"landscape|youtube|horizontal", low):
        cfg["ratio"] = "16:9"
    elif "square" in low:
        cfg["ratio"] = "1:1"
    elif re.search(r"vertical|portrait|reel|shorts", low):
        cfg["ratio"] = "9:16"
    m = re.search(r"(\d{2})\s*fps|fps\s*[:=]?\s*(\d{2})", low)
    if m:
        cfg["fps"] = max(15, min(30, int(m.group(1) or m.group(2))))
    if re.search(r"\bpop\b|\bbold\b|\bbig\b|\bposter\b|\bmotion\b", low): cfg["theme"] = "bold"
    if re.search(r"\bcard\b|\bspotify\b", low): cfg["theme"] = "card"
    if re.search(r"\bstory\b|\bstoryline\b|\bpaper\b|\bnotebook\b|\bdiary\b|\bhandwrit", low): cfg["theme"] = "story"
    if re.search(r"no hook|hook off|skip hook", low): cfg["hook"] = False
    if re.search(r"hook on", low): cfg["hook"] = True
    if re.search(r"no sfx|sfx off|no sound ?fx", low): cfg["sfx"] = False
    if re.search(r"sfx on", low): cfg["sfx"] = True
    if re.search(r"\bhd\b|1080", low): cfg["hd"] = True
    if re.search(r"\bsd\b|720", low): cfg["hd"] = False
    if re.search(r"no intro|intro off|skip intro", low): cfg["intro"] = False
    if re.search(r"intro on", low): cfg["intro"] = True
    if re.search(r"no react|react off|static", low): cfg["reactive"] = False
    if re.search(r"react on|beat", low): cfg["reactive"] = True
    return cfg


def build_style(cfg):
    return Style(accent=tuple(cfg["accent"]),
                 accent2=tuple(cfg["accent2"]) if cfg["accent2"] else None,
                 size=size_for(cfg["ratio"], cfg["hd"]), fps=cfg["fps"], theme=cfg["theme"],
                 intro=cfg["intro"], hook=cfg["hook"], sfx=cfg["sfx"], reactive=cfg["reactive"], clip=cfg["clip"],
                 title=cfg["title"], artist=cfg["artist"], bg_image=cfg["bg"])


def summary(cfg):
    w, h = size_for(cfg["ratio"], cfg["hd"])
    col = color_name(cfg["accent"]) + (f" -> {color_name(cfg['accent2'])}" if cfg["accent2"] else "")
    clip = "full song" if not cfg["clip"] else \
        f"{int(cfg['clip'][0] // 60)}:{int(cfg['clip'][0] % 60):02d} - {int(cfg['clip'][1] // 60)}:{int(cfg['clip'][1] % 60):02d}"
    bg = "your photo / cover art" if cfg["bg"] else "gradient"
    names = {"card": "Spotify card", "bold": "Big bold", "story": "Storyline (paper)"}
    onoff = lambda v: "on" if v else "off"
    return (f"🎨 Color: {col}\n📐 Ratio: {cfg['ratio']} ({w}x{h}{' HD' if cfg['hd'] else ''})\n"
            f"🎞 FPS: {cfg['fps']}   🖼 Theme: {names.get(cfg['theme'], cfg['theme'])}\n"
            f"🎧 Intro: {onoff(cfg['intro'])}   🔥 Hook teaser: {onoff(cfg['hook'] and cfg['theme'] != 'story')}   "
            f"🔊 SFX: {onoff(cfg['sfx'])}   🎵 Beat-reactive: {onoff(cfg['reactive'])}\n"
            f"✂️ Clip: {clip}\n🏷 Title: {cfg['title'] or '-'}   Artist: {cfg['artist'] or '-'}\n🌄 Background: {bg}")
