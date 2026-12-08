"""Reel settings: defaults, prompt parsing, summary text."""
import copy, re

import fontlib
import palettes
from render import Style

COLORS = {
    "red": (255, 40, 60), "crimson": (220, 20, 70), "orange": (255, 140, 40),
    "gold": (255, 190, 40), "yellow": (255, 215, 40), "lime": (150, 230, 50),
    "green": (30, 215, 96), "teal": (20, 190, 170), "cyan": (40, 220, 230),
    "blue": (60, 140, 255), "purple": (170, 90, 255), "violet": (130, 80, 255),
    "pink": (255, 90, 170), "magenta": (255, 40, 200), "white": (230, 230, 235),
}
RATIOS = ["9:16", "16:9", "1:1", "4:5"]
THEME_NAMES = {"persp": "3D Perspective", "card": "Spotify card", "bold": "Big bold", "story": "Storyline (paper)", "wide": "Player (wide)", "artbook": "Artbook (/edit)"}

DEFAULT = dict(accent=(255, 40, 60), accent2=None, ratio="9:16", hd=False, fps=24, theme="card",
               intro=True, hook=True, outro=True, sfx=True, sfx_pack="auto", reactive=True, clip=None, clip_auto=None,
               font="auto", wide="60:9", cover_left=False, title="", artist="", bg=None, grad=None, mg=2)

ALL = palettes.all_colors()
ALL.update(COLORS)
_COL_RE = re.compile(r"#[0-9a-fA-F]{6}\b|\b(?:%s)\b" % "|".join(sorted(ALL, key=len, reverse=True)))


def new_cfg():
    return copy.deepcopy(DEFAULT)


def parse_time(s):
    parts = [float(x) for x in s.split(":")]
    return parts[0] * 60 + parts[1] if len(parts) == 2 else parts[0]


def size_for(ratio, hd, theme="card", wide="60:9"):
    if theme == "wide":
        if wide == "16:9":
            return (1920, 1080) if hd else (1280, 720)
        return (3600, 540) if hd else (2400, 360)           # fixed 60:9
    a, b = (int(x) for x in ratio.split(":"))
    r = max(9 / 21, min(21 / 9, a / b))
    short = 1080 if hd else 720
    w, h = (short * r, short) if r >= 1 else (short, short / r)
    k = min(1.0, 2000 / max(w, h))
    return int(w * k) // 2 * 2, int(h * k) // 2 * 2


def color_name(c):
    for k, v in ALL.items():
        if tuple(v) == tuple(c):
            return k
    return "#%02x%02x%02x" % tuple(c)


def _to_rgb(tok):
    tok = tok.lower()
    return tuple(int(tok[i:i + 2], 16) for i in (1, 3, 5)) if tok.startswith("#") else ALL[tok]


def parse_prompt(cfg, text):
    t = text or ""
    for key in ("title", "artist"):
        m = re.search(key + r"\s*[:=]\s*([^|\n]+)", t, re.I)
        if m:
            cfg[key] = m.group(1).strip()[:60]; t = t.replace(m.group(0), " ")
    m = re.search(r"\bfont\s*[:=]?\s*", t, re.I)
    if m:
        rest = t[m.end():]
        names = sorted(fontlib.library(), key=len, reverse=True)
        hit = next((n for n in names if rest.lower().startswith(n.lower())), None)
        if hit is None and rest.lower().startswith("auto"):
            cfg["font"] = "auto"; t = t[:m.start()] + " " + rest[4:]
        else:
            if hit is None:
                tok = (rest.split() or [""])[0].lower()
                hit = next((n for n in names if tok and tok in n.lower()), None)
                cut = len(tok)
            else:
                cut = len(hit)
            if hit:
                cfg["font"] = hit; t = t[:m.start()] + " " + rest[cut:]
    low = t.lower()
    m = re.search(r"clip\s*auto\s*(\d+)?", low)
    if m:
        cfg["clip_auto"] = max(10, min(120, int(m.group(1) or 45))); cfg["clip"] = None
        low = low.replace(m.group(0), " ")
    m = re.search(r"clip\s*(\d+(?::\d+)?)\s*(?:-|to)\s*(\d+(?::\d+)?)", low)
    if m:
        a, b = parse_time(m.group(1)), parse_time(m.group(2))
        cfg["clip"] = (a, b) if b > a else None
        if cfg["clip"]:
            cfg["clip_auto"] = None
        low = low.replace(m.group(0), " ")
    if re.search(r"\b(full song|no clip)\b", low):
        cfg["clip"], cfg["clip_auto"] = None, None
    m = re.search(r"\b(?:motion|mg)\s*(off|low|high|max)\b", low)
    if m:
        cfg["mg"] = {"off": 0, "low": 1, "high": 2, "max": 2}[m.group(1)]
        low = low.replace(m.group(0), " ")
    gkey, gcand = palettes.find_gradient(low)
    if gkey:
        cfg["grad"], cfg["accent2"] = gkey, None
        low = low.replace(gcand, " ")
    cols = [_to_rgb(x.group(0)) for x in _COL_RE.finditer(low)]
    if cols:
        cfg["accent"] = cols[0]; cfg["accent2"] = cols[1] if len(cols) > 1 else None
        if not gkey:
            cfg["grad"] = [cols[0], cols[1]] if (len(cols) > 1 and re.search(r"\bto\b", low)) else None
    if re.search(r"\b60\s*:\s*9\b", low):
        cfg["theme"], cfg["wide"] = "wide", "60:9"
        low = re.sub(r"\b60\s*:\s*9\b", " ", low)
    if re.search(r"\bplayer\b|\bwide\b", low):
        cfg["theme"] = "wide"
    m = re.search(r"\b(\d{1,2})\s*:\s*(\d{1,2})\b", low)
    if m and int(m.group(2)) > 0 and int(m.group(1)) > 0:
        if cfg["theme"] == "wide" and f"{int(m.group(1))}:{int(m.group(2))}" == "16:9":
            cfg["wide"] = "16:9"
        else:
            cfg["ratio"] = f"{int(m.group(1))}:{int(m.group(2))}"
    elif re.search(r"landscape|youtube|horizontal", low):
        cfg["ratio"] = "16:9"
    elif "square" in low:
        cfg["ratio"] = "1:1"
    elif re.search(r"vertical|portrait|reel|shorts", low):
        cfg["ratio"] = "9:16"
    m = re.search(r"(\d{2})\s*fps|fps\s*[:=]?\s*(\d{2})", low)
    if m:
        cfg["fps"] = max(15, min(60, int(m.group(1) or m.group(2))))
    if re.search(r"\bperspective\b|\bpersp\b|\b3d\b|\bcorridor\b", low):
        cfg["theme"] = "persp"
        if cfg["ratio"] == "9:16":
            cfg["ratio"] = "16:9"
    if re.search(r"\bpop\b|\bbold\b|\bbig\b|\bposter\b|\bmotion\b", low): cfg["theme"] = "bold"
    if re.search(r"\bcard\b|\bspotify\b", low) and "player" not in low: cfg["theme"] = "card"
    if re.search(r"\bstory\b|\bstoryline\b|\bpaper\b|\bnotebook\b|\bdiary\b|\bhandwrit", low): cfg["theme"] = "story"
    if re.search(r"cover left", low): cfg["cover_left"] = True
    if re.search(r"cover right", low): cfg["cover_left"] = False
    if re.search(r"no hook|hook off|skip hook", low): cfg["hook"] = False
    if re.search(r"hook on", low): cfg["hook"] = True
    if re.search(r"no outro|outro off", low): cfg["outro"] = False
    if re.search(r"outro on", low): cfg["outro"] = True
    m = re.search(r"sfx\s*[:=]\s*([a-z]+)", low)
    if m:
        from sfx import PACKS
        key = next((k for k, v in PACKS.items() if m.group(1) in (k, v[0].lower().split()[0])), None)
        if key:
            cfg["sfx_pack"] = key
            cfg["sfx"] = key != "none"
    if re.search(r"no sfx|sfx off|no sound ?fx", low): cfg["sfx"] = False
    if re.search(r"sfx on", low): cfg["sfx"] = True
    if re.search(r"\bhd\b|1080", low): cfg["hd"] = True
    if re.search(r"\bsd\b|720", low): cfg["hd"] = False
    if re.search(r"no intro|intro off|skip intro", low): cfg["intro"] = False
    if re.search(r"intro on", low): cfg["intro"] = True
    if re.search(r"no react|react off|static", low): cfg["reactive"] = False
    if re.search(r"react on|beat", low): cfg["reactive"] = True
    return cfg


def grad_stops(cfg):
    g = cfg.get("grad")
    if not g:
        return None
    if isinstance(g, str):
        return palettes.GRADIENTS[g][1] if g in palettes.GRADIENTS else None
    return [tuple(c) for c in g]


def build_style(cfg):
    stops = grad_stops(cfg)
    accent = palettes.accent_from(stops) if stops else palettes.ensure_visible(tuple(cfg["accent"]), 0.10)
    accent2 = tuple(stops[-1]) if stops else (tuple(cfg["accent2"]) if cfg["accent2"] else None)
    return Style(accent=accent, accent2=accent2, grad=tuple(stops) if stops else None, mg=cfg.get("mg", 2),
                 size=size_for(cfg["ratio"], cfg["hd"], cfg["theme"], cfg["wide"]), fps=cfg["fps"], theme=cfg["theme"],
                 intro=cfg["intro"], hook=cfg["hook"], outro=cfg["outro"], sfx=cfg["sfx"], sfx_pack=cfg["sfx_pack"], reactive=cfg["reactive"],
                 font=cfg["font"], wide=cfg["wide"], cover_left=cfg["cover_left"], clip=cfg["clip"],
                 title=cfg["title"], artist=cfg["artist"], bg_image=cfg["bg"])


def _t(x):
    return f"{int(x // 60)}:{int(x % 60):02d}"


def summary(cfg):
    w, h = size_for(cfg["ratio"], cfg["hd"], cfg["theme"], cfg["wide"])
    g = cfg.get("grad")
    if g:
        col = "gradient: " + (palettes.GRADIENTS[g][0] if isinstance(g, str) and g in palettes.GRADIENTS else "custom")
    else:
        col = color_name(cfg["accent"]) + (f" -> {color_name(cfg['accent2'])}" if cfg["accent2"] else "")
    clip = f"AI best {cfg['clip_auto']}s" if cfg["clip_auto"] else (f"{_t(cfg['clip'][0])} - {_t(cfg['clip'][1])}" if cfg["clip"] else "full song")
    onoff = lambda v: "on" if v else "off"
    ratio = f"{cfg['wide']} fixed" if cfg["theme"] == "wide" else cfg["ratio"]
    story = cfg["theme"] == "story"
    return (f"🎨 Color: {col}\n📐 Ratio: {ratio} ({w}x{h}{' HD' if cfg['hd'] else ''})\n"
            f"🎞 FPS: {cfg['fps']}   🖼 Theme: {THEME_NAMES.get(cfg['theme'], cfg['theme'])}\n"
            f"🎧 Intro: {onoff(cfg['intro'])}   🔥 Hook: {onoff(cfg['hook'] and not story)}   🎬 Outro: {onoff(cfg['outro'])}   "
            f"🔊 SFX: {onoff(cfg['sfx'])}   🎵 Beat: {onoff(cfg['reactive'])}\n"
            f"✨ Motion: {['off', 'low', 'high'][cfg.get('mg', 2)]}   "
            f"🔤 Font: {'AI picks for the song' if cfg['font'] == 'auto' else cfg['font']}   "
            f"🎚 SFX pack: {'AI picks' if cfg['sfx_pack'] == 'auto' else cfg['sfx_pack']}\n"
            f"✂️ Clip: {clip}\n🏷 Title: {cfg['title'] or '-'}   Artist: {cfg['artist'] or '-'}\n"
            f"🌄 Background/cover: {'yes' if cfg['bg'] else 'none'}")
