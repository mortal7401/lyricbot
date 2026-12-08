"""Every CSS colour (140+) + premium extras, and ~55 gradients (incl. black/white/purple combos)."""
import colorsys

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFont

EXTRA = {"ruby": (224, 17, 95), "emerald": (80, 200, 120), "sapphire": (15, 82, 186), "amethyst": (153, 102, 204),
         "rosegold": (183, 110, 121), "champagne": (247, 231, 206), "platinum": (229, 228, 226), "obsidian": (18, 18, 24),
         "bronze": (205, 127, 50), "copper": (184, 115, 51), "burgundy": (128, 0, 32), "neonpink": (255, 20, 147),
         "neonblue": (31, 81, 255), "neongreen": (57, 255, 20), "electricblue": (44, 117, 255), "hotmagenta": (255, 0, 180),
         "charcoal": (54, 69, 79), "blush": (222, 93, 131), "mint": (62, 180, 137), "tangerine": (242, 133, 0),
         "royalpurple": (120, 81, 169), "turquoiseblue": (0, 199, 214), "sunsetorange": (253, 94, 83)}


def all_colors():
    d = {}
    for name, hx in ImageColor.colormap.items():
        try:
            d[name] = tuple(ImageColor.getrgb(hx))
        except Exception:
            pass
    d.update(EXTRA)
    return d


CATEGORIES = {
    "Reds": "red crimson firebrick darkred indianred tomato orangered salmon lightcoral ruby burgundy maroon",
    "Oranges": "orange darkorange coral peachpuff sandybrown tangerine sunsetorange bronze copper orangered",
    "Yellows": "yellow gold goldenrod khaki lemonchiffon lightyellow champagne palegoldenrod darkkhaki lightgoldenrodyellow",
    "Greens": "green lime limegreen forestgreen seagreen mediumseagreen springgreen chartreuse olive darkgreen emerald mint neongreen yellowgreen",
    "Teals": "cyan aqua teal turquoise darkturquoise cadetblue lightseagreen aquamarine paleturquoise turquoiseblue darkcyan",
    "Blues": "blue royalblue dodgerblue deepskyblue skyblue steelblue navy midnightblue cornflowerblue slateblue sapphire electricblue neonblue",
    "Purples": "purple indigo darkviolet blueviolet mediumpurple violet orchid plum magenta fuchsia amethyst royalpurple hotmagenta",
    "Pinks": "pink hotpink deeppink lightpink palevioletred mediumvioletred rosegold neonpink blush lavenderblush rosybrown",
    "Browns": "brown saddlebrown sienna chocolate peru tan burlywood wheat rosybrown maroon",
    "Neutrals": "white snow ivory silver gray darkgray dimgray slategray black platinum obsidian charcoal darkslategray gainsboro",
}

_G = [  # key, title, stops (top -> bottom)
    ("white_black", "White to Black", [(255, 255, 255), (0, 0, 0)]), ("black_white", "Black to White", [(0, 0, 0), (255, 255, 255)]),
    ("black_purple", "Black to Purple", [(0, 0, 0), (128, 0, 160)]), ("purple_black", "Purple to Black", [(128, 0, 160), (0, 0, 0)]),
    ("black_blue", "Black to Blue", [(0, 0, 0), (20, 60, 220)]), ("blue_black", "Blue to Black", [(20, 60, 220), (0, 0, 0)]),
    ("black_red", "Black to Red", [(0, 0, 0), (220, 20, 40)]), ("red_black", "Red to Black", [(220, 20, 40), (0, 0, 0)]),
    ("black_gold", "Black to Gold", [(0, 0, 0), (255, 200, 40)]), ("gold_black", "Gold to Black", [(255, 200, 40), (0, 0, 0)]),
    ("black_green", "Black to Green", [(0, 0, 0), (20, 180, 90)]), ("green_black", "Green to Black", [(20, 180, 90), (0, 0, 0)]),
    ("black_pink", "Black to Pink", [(0, 0, 0), (255, 70, 160)]), ("pink_black", "Pink to Black", [(255, 70, 160), (0, 0, 0)]),
    ("black_cyan", "Black to Cyan", [(0, 0, 0), (0, 220, 235)]), ("cyan_black", "Cyan to Black", [(0, 220, 235), (0, 0, 0)]),
    ("black_orange", "Black to Orange", [(0, 0, 0), (255, 120, 20)]), ("orange_black", "Orange to Black", [(255, 120, 20), (0, 0, 0)]),
    ("white_purple", "White to Purple", [(255, 255, 255), (110, 40, 190)]), ("purple_white", "Purple to White", [(110, 40, 190), (255, 255, 255)]),
    ("white_blue", "White to Blue", [(255, 255, 255), (30, 90, 230)]), ("white_red", "White to Red", [(255, 255, 255), (220, 30, 50)]),
    ("black_silver", "Black to Silver", [(0, 0, 0), (200, 200, 210)]), ("silver_black", "Silver to Black", [(210, 210, 220), (0, 0, 0)]),
    ("royal_purple", "Royal Purple", [(18, 8, 38), (88, 28, 135), (168, 85, 247)]),
    ("midnight", "Midnight", [(0, 0, 0), (12, 18, 70), (25, 25, 112)]),
    ("gold_luxe", "Gold Luxe", [(120, 80, 20), (252, 235, 150), (179, 135, 40)]),
    ("rose_gold", "Rose Gold", [(120, 60, 70), (246, 205, 196), (183, 110, 121)]),
    ("platinum_g", "Platinum", [(40, 40, 50), (170, 170, 180), (240, 240, 245)]),
    ("champagne_g", "Champagne", [(60, 45, 20), (212, 175, 55), (247, 231, 206)]),
    ("emerald_night", "Emerald Night", [(0, 14, 8), (0, 100, 60), (80, 200, 120)]),
    ("ruby_velvet", "Ruby Velvet", [(26, 0, 8), (155, 17, 30), (224, 17, 95)]),
    ("sapphire_sky", "Sapphire Sky", [(4, 8, 36), (15, 82, 186), (120, 190, 255)]),
    ("amethyst_dream", "Amethyst Dream", [(16, 0, 36), (153, 102, 204), (240, 200, 255)]),
    ("sunset", "Sunset", [(40, 8, 70), (200, 50, 90), (255, 160, 60)]),
    ("aurora", "Aurora", [(0, 16, 36), (0, 200, 160), (130, 80, 230)]),
    ("ocean", "Deep Ocean", [(0, 8, 26), (0, 90, 160), (0, 200, 220)]),
    ("lava", "Lava", [(16, 0, 0), (200, 30, 0), (255, 170, 0)]),
    ("ice", "Ice", [(240, 250, 255), (130, 200, 240), (30, 80, 160)]),
    ("neon_night", "Neon Night", [(8, 0, 28), (255, 0, 170), (0, 220, 255)]),
    ("cyber", "Cyber", [(0, 0, 18), (120, 0, 255), (0, 255, 200)]),
    ("velvet_black", "Velvet Black", [(0, 0, 0), (44, 10, 64), (0, 0, 0)]),
    ("imperial", "Imperial", [(10, 0, 20), (120, 0, 60), (212, 175, 55)]),
    ("obsidian_g", "Obsidian", [(0, 0, 0), (30, 30, 42), (74, 74, 96)]),
    ("twilight", "Twilight", [(18, 10, 50), (90, 50, 140), (240, 130, 120)]),
    ("dawn", "Dawn", [(30, 30, 70), (240, 140, 130), (255, 220, 150)]),
    ("forest", "Forest", [(0, 14, 5), (20, 90, 40), (130, 190, 80)]),
    ("peacock", "Peacock", [(0, 28, 38), (0, 120, 130), (70, 60, 170)]),
    ("mocha", "Mocha", [(18, 8, 4), (110, 70, 50), (210, 170, 140)]),
    ("bronze_g", "Bronze", [(36, 22, 8), (160, 100, 40), (240, 190, 100)]),
    ("candy", "Candy", [(255, 120, 200), (160, 120, 255), (100, 200, 255)]),
    ("citrus", "Citrus", [(255, 210, 0), (255, 120, 0), (200, 0, 40)]),
    ("blush_g", "Blush", [(255, 225, 235), (240, 150, 180), (150, 50, 90)]),
    ("mystic", "Mystic", [(8, 4, 28), (70, 20, 110), (190, 60, 160)]),
    ("royal_gold", "Royal Blue & Gold", [(8, 16, 80), (40, 70, 200), (255, 200, 60)]),
    ("purple_gold", "Purple & Gold", [(30, 0, 60), (120, 40, 160), (255, 200, 60)]),
    ("black_gold_black", "Black Gold Black", [(0, 0, 0), (140, 105, 20), (0, 0, 0)]),
    ("steel", "Steel", [(10, 14, 20), (70, 90, 110), (170, 190, 210)]),
]
GRADIENTS = {k: (title, [tuple(c) for c in stops]) for k, title, stops in _G}


def find_gradient(text):
    """'royal purple' / 'gold luxe' / 'black to purple' -> key or None. Longest title wins."""
    t = " " + text.lower().replace("→", " to ").replace("-", " ") + " "
    best = None
    for k, (title, _) in GRADIENTS.items():
        tl = title.lower().replace("&", "and")
        for cand in (tl, k.replace("_", " ")):
            if f" {cand} " in t and (best is None or len(cand) > best[0]):
                best = (len(cand), k, cand)
    return (best[1], best[2]) if best else (None, None)


def lum(c):
    return (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) / 255


def lift(stops, lo=0.32):
    out = []
    for c in stops:
        t = 0.0
        while lum(tuple(int(c[i] * (1 - t) + 255 * t) for i in range(3))) < lo and t < 1:
            t += 0.05
        out.append(tuple(int(c[i] * (1 - t) + 255 * t) for i in range(3)))
    return out


def ensure_visible(c, lo=0.22):
    return lift([c], lo)[0]


def accent_from(stops):
    best, bs = stops[0], -1
    for c in stops:
        h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in c))
        sc = s * 0.6 + v * 0.4
        if sc > bs:
            best, bs = c, sc
    return ensure_visible(tuple(best))


def gradient_image(W, H, stops, scrim=0.0):
    st = np.array(stops, np.float32)
    pos = np.linspace(0, 1, len(st))
    t = np.linspace(0, 1, H)
    col = np.stack([np.interp(t, pos, st[:, k]) for k in range(3)], -1)
    arr = np.repeat(col[:, None, :], W, axis=1)
    if scrim > 0:
        arr = arr * (1 - scrim)
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def auto_scrim(stops):
    avg = sum(lum(c) for c in stops) / len(stops)
    return min(0.62, max(0.0, avg * 0.95 - 0.12))


def _font(size):
    try:
        return ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default()


def color_sheet(names, w=900, cols=4):
    cs = all_colors()
    rows = (len(names) + cols - 1) // cols
    cw, ch = w // cols, 96
    im = Image.new("RGB", (w, rows * ch + 8), (16, 16, 20))
    d = ImageDraw.Draw(im)
    for i, n in enumerate(names):
        x, y = (i % cols) * cw + 6, (i // cols) * ch + 6
        d.rounded_rectangle((x, y, x + cw - 12, y + ch - 12), 14, fill=cs[n])
        c = cs[n]
        d.text((x + 14, y + ch - 44), n, font=_font(24), fill=(0, 0, 0) if lum(c) > 0.55 else (255, 255, 255))
    return im


def gradient_sheet(keys, w=900):
    rh = 92
    im = Image.new("RGB", (w, rh * len(keys) + 8), (16, 16, 20))
    d = ImageDraw.Draw(im)
    for i, k in enumerate(keys):
        title, stops = GRADIENTS[k]
        xs, pos = np.linspace(0, 1, w - 24), np.linspace(0, 1, len(stops))
        row = np.stack([np.interp(xs, pos, [c[j] for c in stops]) for j in range(3)], -1)
        bar = Image.fromarray(np.repeat(row[None, :, :], rh - 14, axis=0).astype(np.uint8), "RGB")
        y = i * rh + 6
        im.paste(bar, (12, y))
        mid = stops[len(stops) // 2]
        d.text((26, y + 20), f"{i + 1}. {title}", font=_font(30), fill=(0, 0, 0) if lum(mid) > 0.55 else (255, 255, 255))
    return im
