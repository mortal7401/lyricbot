"""Font library: bundled fonts + system fonts + anything dropped in fonts/ ; AI font suggestion."""
import glob, os, re
from collections import OrderedDict

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
# vibe vocabulary: aggressive street party romantic sad calm royal raw modern playful
CURATED = [
    ("Anton", ["fonts/Anton-Regular.ttf"], "display", ("aggressive", "street"), "tall poster type"),
    ("Archivo Black", ["fonts/ArchivoBlack-Regular.ttf"], "display", ("street", "party", "modern"), "heavy & wide"),
    ("Fira Black", ["fonts/FiraSans-Black.ttf"], "display", ("aggressive", "modern", "party"), "sporty punch"),
    ("Poppins Bold", ["fonts/Poppins-Bold.ttf"], "display", ("party", "modern", "playful"), "clean pop"),
    ("Poppins Light", ["fonts/Poppins-Light.ttf"], "display", ("calm", "romantic", "modern"), "soft & minimal"),
    ("Crimson Bold", ["fonts/CrimsonText-Bold.ttf"], "serif", ("romantic", "sad", "royal"), "elegant serif"),
    ("Cardo Bold", ["fonts/Cardo-Bold.ttf"], "serif", ("royal", "sad", "calm"), "classic cinematic serif"),
    ("Anonymous Pro", ["fonts/AnonymousPro-Bold.ttf"], "mono", ("raw", "aggressive"), "raw typewriter"),
    ("Comic Relief", ["fonts/ComicRelief-Regular.ttf"], "hand", ("playful",), "casual hand-lettering"),
    # system fonts (Windows / mac / linux) - used only when found
    ("Impact", ["C:/Windows/Fonts/impact.ttf", "/Library/Fonts/Impact.ttf"], "display", ("aggressive", "street"), "classic poster"),
    ("Arial Black", ["C:/Windows/Fonts/ariblk.ttf"], "display", ("street", "party"), "heavy sans"),
    ("Bahnschrift", ["C:/Windows/Fonts/bahnschrift.ttf"], "display", ("modern", "raw"), "technical sans"),
    ("Segoe UI Black", ["C:/Windows/Fonts/seguibl.ttf"], "display", ("modern", "party"), "bold UI"),
    ("Rockwell Extra Bold", ["C:/Windows/Fonts/ROCKEB.TTF"], "display", ("street", "royal"), "slab"),
    ("Georgia Bold", ["C:/Windows/Fonts/georgiab.ttf"], "serif", ("romantic", "sad", "royal"), "warm serif"),
    ("Ink Free", ["C:/Windows/Fonts/Inkfree.ttf"], "hand", ("playful", "sad", "calm"), "pen handwriting"),
    ("Segoe Script", ["C:/Windows/Fonts/segoesc.ttf"], "hand", ("romantic", "royal"), "flowing script"),
    ("Segoe Print", ["C:/Windows/Fonts/segoepr.ttf"], "hand", ("playful",), "print handwriting"),
    ("Brush Script", ["C:/Windows/Fonts/BRUSHSCI.TTF"], "hand", ("romantic", "party"), "brush script"),
    ("Gabriola", ["C:/Windows/Fonts/Gabriola.ttf"], "hand", ("royal", "romantic"), "ornate script"),
    ("Bradley Hand", ["C:/Windows/Fonts/BRADHITC.TTF"], "hand", ("sad", "playful"), "casual hand"),
]
_cache = None


def _find(pats):
    for p in pats:
        for q in (p, os.path.join(HERE, p)):
            hits = glob.glob(q)
            if hits:
                return hits[0]
    return None


def _guess(stem):
    s = stem.lower()
    if re.search(r"script|hand|brush|marker|pen|sketch|ink|caveat|kalam", s):
        return "hand", ("playful", "sad", "romantic")
    if re.search(r"serif|roman|georgia|times|garamond|playfair|lora|crimson|cardo|bitter", s) and "sans" not in s:
        return "serif", ("romantic", "royal", "sad")
    if re.search(r"mono|code|courier", s):
        return "mono", ("raw",)
    if re.search(r"black|heavy|impact|condensed|extra|bold|display", s):
        return "display", ("aggressive", "street", "party")
    return "display", ("modern", "calm")


def library(refresh=False):
    global _cache
    if _cache is not None and not refresh:
        return _cache
    lib = OrderedDict()
    used = set()
    for name, pats, kind, tags, desc in CURATED:
        p = _find(pats)
        if p:
            lib[name] = dict(path=p, kind=kind, tags=tags, desc=desc)
            used.add(os.path.normcase(os.path.abspath(p)))
    for p in sorted(glob.glob(os.path.join(HERE, "fonts", "*.[to]tf"))):
        if os.path.normcase(os.path.abspath(p)) in used:
            continue
        stem = os.path.splitext(os.path.basename(p))[0]
        kind, tags = _guess(stem)
        lib[stem.replace("-", " ").replace("_", " ")] = dict(path=p, kind=kind, tags=tags, desc="your font")
    _cache = lib
    return lib


def path_of(name):
    f = library().get(name)
    return f["path"] if f else None


def kind_of(name):
    f = library().get(name)
    return f["kind"] if f else None


def suggest(vibes, top=3, kinds=("display", "serif", "mono", "hand")):
    """Rank fonts for a vibe dict {aggressive:0.7,...}. Returns [(name, score, reason)]."""
    lib = library()
    best = sorted(vibes.items(), key=lambda kv: -kv[1])
    top_v = [k for k, _ in best[:3]]
    out = []
    for name, f in lib.items():
        if f["kind"] not in kinds:
            continue
        sc = sum(vibes.get(t, 0) for t in f["tags"]) / max(1, len(f["tags"])) ** 0.5
        hit = [t for t in f["tags"] if t in top_v]
        out.append((name, sc, f"{', '.join(hit) or f['tags'][0]} vibe - {f['desc']}"))
    out.sort(key=lambda x: -x[1])
    return out[:top]


def preview(names, sample="Full Set", sub="re mai khud ni bulaye", w=900, accent=(255, 60, 80)):
    """Grid image showing each font name rendered in itself."""
    lib = library()
    rows = [n for n in names if n in lib]
    rh = 150
    im = Image.new("RGB", (w, rh * max(1, len(rows)) + 20), (14, 14, 18))
    d = ImageDraw.Draw(im)
    for i, n in enumerate(rows):
        y = 10 + i * rh
        d.rounded_rectangle((12, y, w - 12, y + rh - 10), 18, fill=(28, 28, 36))
        try:
            f = ImageFont.truetype(lib[n]["path"], 62)
            g = ImageFont.truetype(lib[n]["path"], 34)
        except Exception:
            f = g = ImageFont.load_default()
        d.text((34, y + 14), sample, font=f, fill=(255, 255, 255))
        d.text((34, y + 90), sub, font=g, fill=(170, 170, 185))
        d.text((w - 34, y + 22), n, font=ImageFont.load_default(26), fill=accent, anchor="ra")
    return im
