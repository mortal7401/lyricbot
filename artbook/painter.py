"""Local painterly filters (PIL + numpy only) + paper textures + ink / paint reveal masks."""
import numpy as np
from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps

STYLES = {"watercolor": "Watercolor", "pencil": "Pencil sketch", "charcoal": "Charcoal",
          "ink": "Ink drawing", "oil": "Oil painting", "mixed": "Mixed media"}
_cache = {}


def _noise_img(W, H, cell, seed, mode="L"):
    rng = np.random.RandomState(seed)
    small = (rng.rand(max(2, H // cell + 2), max(2, W // cell + 2)) * 255).astype(np.uint8)
    return Image.fromarray(small, "L").resize((W, H), Image.BICUBIC)


def paper_tex(W, H, seed=3, tone=(244, 238, 226), amount=1.0):
    key = ("paper", W, H, seed, tone, amount)
    if key not in _cache:
        low = np.asarray(_noise_img(W, H, 14, seed), np.float32) - 128
        mid = np.asarray(_noise_img(W, H, 4, seed + 1), np.float32) - 128
        fine = np.random.RandomState(seed + 2).randn(H, W).astype(np.float32)
        arr = np.array(tone, np.float32) + (low * 0.07 + mid * 0.05 + fine * 2.2)[..., None] * amount
        _cache[key] = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    return _cache[key]


def grain_mult(W, H, seed=9, amount=1.0):
    """Near-white texture to multiply over a painting (paper tooth / canvas)."""
    key = ("grain", W, H, seed, amount)
    if key not in _cache:
        n = np.asarray(_noise_img(W, H, 3, seed), np.float32) - 128
        f = np.random.RandomState(seed).randn(H, W).astype(np.float32)
        v = np.clip(238 + (n * 0.10 + f * 2.5) * amount, 150, 255)
        _cache[key] = Image.fromarray(np.stack([v] * 3, -1).astype(np.uint8), "RGB")
    return _cache[key]


def _gray_dodge(img, radius):
    g = img.convert("L")
    b = ImageOps.invert(g).filter(ImageFilter.GaussianBlur(radius))
    a, bb = np.asarray(g, np.float32), np.asarray(b, np.float32)
    return Image.fromarray(np.minimum(255, a * 256 / (256 - bb + 1)).astype(np.uint8), "L")


def pencil(img, tint=(35, 35, 44)):
    d = ImageOps.autocontrast(_gray_dodge(img, max(2, min(img.size) * 0.012)), cutoff=2)
    return ImageOps.colorize(d, tint, (247, 242, 231))


def charcoal(img):
    d = _gray_dodge(img, max(3, min(img.size) * 0.02))
    a = (np.asarray(ImageOps.autocontrast(d, cutoff=3), np.float32) / 255) ** 1.7 * 255
    sm = Image.fromarray(a.astype(np.uint8), "L")
    sm = Image.blend(sm, sm.filter(ImageFilter.GaussianBlur(2.0)), 0.4)          # smudge
    return ImageOps.colorize(sm, (14, 14, 17), (238, 233, 224))


def ink(img):
    g = img.convert("L").filter(ImageFilter.MedianFilter(5))
    edges = ImageOps.invert(g.filter(ImageFilter.FIND_EDGES)).filter(ImageFilter.GaussianBlur(0.6))
    lines = ImageOps.autocontrast(edges, cutoff=8).point(lambda v: 0 if v < 150 else 255)
    wash = ImageOps.colorize(ImageOps.posterize(ImageOps.autocontrast(g), 2), (96, 108, 128), (246, 242, 233))
    return ImageChops.multiply(wash, Image.merge("RGB", (lines,) * 3))


def watercolor(img):
    m = img.filter(ImageFilter.MedianFilter(5))
    m = ImageOps.posterize(ImageEnhance.Color(m).enhance(1.22), 4).filter(ImageFilter.GaussianBlur(1.1))
    edges = ImageEnhance.Contrast(ImageOps.invert(m.convert("L").filter(ImageFilter.FIND_EDGES)).filter(ImageFilter.GaussianBlur(1))).enhance(1.8)
    m = ImageChops.multiply(m, Image.blend(Image.new("RGB", m.size, (255, 255, 255)), Image.merge("RGB", (edges,) * 3), 0.35))
    return Image.blend(m, Image.new("RGB", m.size, (255, 253, 247)), 0.16)          # transparent pigment


def oil(img):
    m = img.filter(ImageFilter.MedianFilter(7))
    m = ImageOps.posterize(ImageEnhance.Color(m).enhance(1.3), 5).filter(ImageFilter.SMOOTH_MORE)
    W, H = m.size
    n = np.asarray(_noise_img(W, H, 2, 5), np.float32) - 128
    n = np.asarray(Image.fromarray(np.clip(n + 128, 0, 255).astype(np.uint8)).filter(ImageFilter.BoxBlur(1)), np.float32) - 128
    arr = np.clip(np.asarray(m, np.float32) + n[..., None] * 0.10, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGB").filter(ImageFilter.EDGE_ENHANCE)


def mixed(img):
    return ImageChops.multiply(watercolor(img), pencil(img, (70, 60, 60)).point(lambda v: min(255, 150 + v * 105 // 255)))


_FN = {"watercolor": watercolor, "pencil": pencil, "charcoal": charcoal, "ink": ink, "oil": oil, "mixed": mixed}


def stylize(img, style="watercolor", keep=0.25, work=0.7):
    """img RGB -> painted RGB. keep = how much of the original (portrait likeness) survives."""
    W, H = img.size
    small = img.resize((max(16, int(W * work)), max(16, int(H * work))), Image.BILINEAR)
    out = _FN.get(style, watercolor)(small).convert("RGB").resize((W, H), Image.BICUBIC)
    return Image.blend(out, img, max(0.0, min(0.6, keep)))


# ---------------- reveal / deckle masks ----------------
def reveal_field(W, H, seed=1, origin=(0.5, 0.5)):
    """0..1 field: low = reveals first. Brush-streak noise grown outward from `origin`."""
    key = ("field", W, H, seed, origin)
    if key not in _cache:
        a = np.asarray(_noise_img(W, H, 26, seed), np.float32) / 255
        rng = np.random.RandomState(seed + 7)
        streak = Image.fromarray((rng.rand(max(2, H // 90), max(2, W // 5)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)
        streak = np.asarray(streak.rotate(22, resample=Image.BILINEAR, fillcolor=128), np.float32) / 255
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        d = np.sqrt(((xx / W - origin[0]) * 1.0) ** 2 + ((yy / H - origin[1]) * 0.6) ** 2)
        d = d / (d.max() + 1e-6)
        f = 0.45 * a + 0.2 * streak + 0.55 * d
        _cache[key] = (f - f.min()) / (f.max() - f.min() + 1e-6)
    return _cache[key]


def reveal_mask(field, p, soft=7.0):
    th = p * 1.18 - 0.09
    return Image.fromarray((np.clip((th - field) * soft, 0, 1) * 255).astype(np.uint8), "L")


def deckle(W, H, seed=4, edge=14):
    key = ("deckle", W, H, seed, edge)
    if key not in _cache:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        d = np.minimum(np.minimum(xx, W - 1 - xx), np.minimum(yy, H - 1 - yy))
        n = np.asarray(_noise_img(W, H, 5, seed), np.float32) / 255
        m = np.clip((d - n * edge) / 5.0, 0, 1)
        _cache[key] = Image.fromarray((m * 255).astype(np.uint8), "L")
    return _cache[key]
