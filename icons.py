"""Keyword -> icon mapping and hand-drawn icon polylines (shared by story / bold)."""
import math
import numpy as np

KEYS = {
    "heart": ["dil", "pyar", "pyaar", "ishq", "love", "mohabbat", "heart", "yaad", "jaan", "इश्क", "दिल", "प्यार"],
    "moon": ["chand", "chaand", "raat", "night", "moon", "neend", "चाँद", "रात"],
    "star": ["taare", "tare", "sitare", "star", "stars", "तारे"],
    "sun": ["suraj", "sun", "dhoop", "roshni", "subah", "morning", "सूरज"],
    "flame": ["aag", "fire", "jal", "aatish", "burn", "garmi", "आग"],
    "crown": ["raja", "king", "badshah", "taj", "crown", "queen", "rani", "shehenshah", "राजा"],
    "car": ["gaadi", "gadi", "car", "maruti", "road", "safar", "rasta", "drive", "thar", "bullet", "गाड़ी"],
    "eye": ["aankh", "aankhein", "ankhein", "nazar", "nazrein", "eyes", "eye", "आँख"],
    "rain": ["baarish", "barish", "rain", "saawan", "aansu", "tears", "बारिश"],
    "note": ["gaana", "gana", "song", "music", "beat", "mic", "sur", "awaaz", "awaz", "गाना"],
    "money": ["paisa", "paise", "cash", "money", "daulat", "rupya", "dollar", "bank", "पैसा"],
    "clock": ["waqt", "time", "ghadi", "samay", "intezaar", "wait", "वक़्त"],
}
FALLBACK = ["star", "spiral", "arrow", "squiggle", "sun"]


def circ(cx, cy, r, a0=0.0, a1=2 * math.pi, n=40, ry=None):
    ry = r if ry is None else ry
    return [(cx + r * math.cos(a0 + (a1 - a0) * k / n), cy + ry * math.sin(a0 + (a1 - a0) * k / n))
            for k in range(n + 1)]


def icon(name):
    if name == "heart":
        ts = np.linspace(0, 2 * math.pi, 70)
        return [[(16 * math.sin(t) ** 3 / 17, -(13 * math.cos(t) - 5 * math.cos(2 * t)
                                                  - 2 * math.cos(3 * t) - math.cos(4 * t)) / 17) for t in ts]]
    if name == "star":
        return [[(math.cos(math.radians(-90 + k * 36)) * (1 if k % 2 == 0 else 0.42),
                  math.sin(math.radians(-90 + k * 36)) * (1 if k % 2 == 0 else 0.42)) for k in range(11)]]
    if name == "sun":
        rays = [[(0.62 * math.cos(k * math.pi / 4), 0.62 * math.sin(k * math.pi / 4)),
                 (0.97 * math.cos(k * math.pi / 4), 0.97 * math.sin(k * math.pi / 4))] for k in range(8)]
        return [circ(0, 0, 0.42)] + rays
    if name == "moon":
        ta = math.radians(105); tip = (0.9 * math.cos(ta), 0.9 * math.sin(ta))
        c = 0.45; r2 = math.hypot(tip[0] - c, tip[1]); a = math.atan2(tip[1], tip[0] - c)
        return [circ(0, 0, 0.9, ta, 2 * math.pi - ta), circ(c, 0, r2, 2 * math.pi - a, a, 30)[::-1]]
    if name == "flame":
        return [[(0, -1), (0.3, -0.55), (0.55, -0.05), (0.5, 0.5), (0.2, 0.9), (0, 0.95), (-0.3, 0.88), (-0.55, 0.5),
                 (-0.55, 0.05), (-0.3, -0.3), (-0.15, 0.0), (0, -1)],
                [(0, 0.2), (0.2, 0.55), (0, 0.8), (-0.2, 0.55), (0, 0.2)]]
    if name == "crown":
        return [[(-0.9, 0.6), (-0.9, -0.4), (-0.4, 0.1), (0, -0.7), (0.4, 0.1), (0.9, -0.4), (0.9, 0.6), (-0.9, 0.6)],
                circ(-0.9, -0.5, 0.08, n=10), circ(0, -0.8, 0.08, n=10), circ(0.9, -0.5, 0.08, n=10)]
    if name == "car":
        return [[(-0.95, 0.3), (-0.95, -0.05), (-0.6, -0.12), (-0.35, -0.5), (0.35, -0.5), (0.6, -0.12),
                 (0.95, -0.05), (0.95, 0.3), (-0.95, 0.3)], circ(-0.5, 0.35, 0.2, n=20), circ(0.5, 0.35, 0.2, n=20),
                [(-0.3, -0.12), (0.3, -0.12)], [(0, -0.45), (0, -0.12)]]
    if name == "eye":
        top = [(x, -0.55 * (1 - x * x)) for x in np.linspace(-1, 1, 20)]
        bot = [(x, 0.55 * (1 - x * x)) for x in np.linspace(1, -1, 20)]
        return [top + bot, circ(0, 0, 0.3, n=24), circ(0, 0, 0.1, n=12)]
    if name == "rain":
        cloud = circ(-0.4, 0, 0.35, math.pi * 0.9, math.pi * 2.1, 14) + circ(0.0, -0.25, 0.4, math.pi, 2 * math.pi, 16) \
            + circ(0.45, 0.0, 0.3, math.pi * 1.5, math.pi * 2.6, 14) + [(0.7, 0.3), (-0.65, 0.3)]
        return [cloud] + [[(x, 0.5), (x - 0.12, 0.9)] for x in (-0.4, 0.0, 0.4)]
    if name == "note":
        return [circ(-0.3, 0.6, 0.25, n=20), [(-0.05, 0.6), (-0.05, -0.85)],
                [(-0.05, -0.85), (0.3, -0.7), (0.45, -0.35), (0.1, -0.45), (-0.05, -0.4)]]
    if name == "money":
        return [circ(0, 0, 0.9), circ(0, 0, 0.7, n=30), [(0, -0.6), (0, 0.6)],
                [(0.28, -0.3), (0.0, -0.45), (-0.28, -0.3), (-0.28, -0.1), (0.28, 0.1), (0.28, 0.3), (0, 0.45), (-0.28, 0.3)]]
    if name == "clock":
        ticks = [[(0.8 * math.cos(k * math.pi / 6), 0.8 * math.sin(k * math.pi / 6)),
                  (0.92 * math.cos(k * math.pi / 6), 0.92 * math.sin(k * math.pi / 6))] for k in range(12)]
        return [circ(0, 0, 0.95), [(0, 0), (0, -0.55)], [(0, 0), (0.4, 0.1)]] + ticks
    if name == "arrow":
        arc = [(-0.9 + 1.7 * k / 20, 0.5 - 1.3 * math.sin(math.pi * k / 20 * 0.85)) for k in range(21)]
        e = arc[-1]
        return [arc, [(e[0] - 0.28, e[1] - 0.12), e, (e[0] - 0.05, e[1] + 0.3)]]
    if name == "spiral":
        return [[(0.07 * th * math.cos(th) / 2.2, 0.07 * th * math.sin(th) / 2.2) for th in np.linspace(0, 6 * math.pi, 80)]]
    return [[(-0.95 + 1.9 * k / 40, 0.25 * math.sin(k * 0.8)) for k in range(41)]]   # squiggle



TINT = {"heart": (255, 80, 150), "moon": (90, 130, 255), "star": (255, 220, 90), "sun": (255, 190, 60),
        "flame": (255, 110, 30), "crown": (255, 200, 60), "car": (60, 200, 255), "eye": (170, 100, 255),
        "rain": (60, 170, 255), "note": (40, 220, 130), "money": (255, 200, 40), "clock": (200, 200, 215)}


def find_kw(words):
    """words: list of strings -> icon name or None."""
    ws = [w.lower().strip(".,!?()'\"") for w in words]
    for name, keys in KEYS.items():
        if any(w == k or (len(k) >= 4 and w.startswith(k)) for w in ws for k in keys):
            return name
    return None
