"""Storyline theme: hand-written lyrics on notebook paper with pen, doodles, page turns."""
import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from common import ease, load_hand, mix, wrap_line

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


class Story:
    def __init__(self, sc):
        self.sc = sc
        W, H, base = sc.W, sc.H, sc.base
        self.fs = int(base * 0.068)
        self.font = load_hand(self.fs)
        self.lh = int(self.fs * 1.55)
        self.left, self.textw, self.top = W * 0.15, W * 0.78, H * 0.13
        self.ink = (28, 30, 50)
        self.red = mix(sc.acc, (0, 0, 0), 0.12)
        self.mc = {}
        self.paper = self._paper()
        rng = np.random.RandomState(8)
        low = np.array(Image.fromarray((rng.rand(H // 6 + 1, W // 6 + 1) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC))
        self.inktex = Image.fromarray((205 + low.astype(np.int32) * 50 // 255).astype(np.uint8), "L")
        self._pages()
        self.pen, self.pen_tip = self._pen()
        ws = int(W * 0.07)
        a = (np.linspace(1, 0, ws) ** 2 * 120).astype(np.uint8)
        self.shadow = (Image.fromarray(np.tile(a, (H, 1)), "L"), ws)
        self.dust = [(rng.rand(), rng.rand(), rng.rand() * 6.28, 0.5 + rng.rand()) for _ in range(22)]

    # ---------- assets
    def _paper(self):
        W, H, base = self.sc.W, self.sc.H, self.sc.base
        rng = np.random.RandomState(11)
        low = np.array(Image.fromarray((rng.rand(H // 9 + 1, W // 9 + 1) * 255).astype(np.uint8))
                       .resize((W, H), Image.BICUBIC)).astype(np.float32) - 128
        fine = rng.randn(H, W).astype(np.float32)
        arr = np.array((245, 239, 226), np.float32) + (low * 0.06 + fine * 2.0)[..., None]
        img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
        d = ImageDraw.Draw(img)
        y = self.top + self.lh
        while y < H * 0.97:
            d.line((0, y, W, y), fill=(198, 212, 230), width=max(1, int(base * 0.0022)))
            y += self.lh
        d.line((W * 0.105, 0, W * 0.105, H), fill=(226, 150, 150), width=max(2, int(base * 0.003)))
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        cx, cy, r = W * 0.82, H * 0.88, base * 0.09        # coffee ring
        od.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(150, 105, 60, 38), width=max(3, int(base * 0.008)))
        ov = ov.filter(ImageFilter.GaussianBlur(2))
        img.paste(ov, (0, 0), ov)
        return img

    def _pen(self):
        base = self.sc.base
        L = int(base * 0.34); S = int(L * 1.25); k = 3
        im = Image.new("RGBA", (S * k, S * k), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        tip = (S * k * 0.08, S * k * 0.92)
        ang = math.radians(58)
        dx, dy = math.cos(ang), -math.sin(ang)
        nx, ny = -dy, dx
        Lk, wd = L * k, base * 0.026 * k

        def pt(a, b):
            return (tip[0] + dx * Lk * a + nx * wd * b, tip[1] + dy * Lk * a + ny * wd * b)
        d.polygon([pt(0, 0), pt(0.11, -0.32), pt(0.11, 0.32)], fill=(196, 198, 205, 255))
        d.polygon([pt(0.11, -0.5), pt(0.11, 0.5), pt(0.62, 0.5), pt(0.62, -0.5)], fill=(34, 46, 88, 255))
        d.polygon([pt(0.62, -0.5), pt(0.62, 0.5), pt(0.66, 0.5), pt(0.66, -0.5)], fill=tuple(self.sc.acc) + (255,))
        d.polygon([pt(0.66, -0.5), pt(0.66, 0.5), pt(1.0, 0.5), pt(1.0, -0.5)], fill=(34, 46, 88, 255))
        d.line([pt(0.12, -0.28), pt(0.98, -0.28)], fill=(90, 110, 170, 255), width=max(2, int(k * 1.5)))
        return im.resize((S, S), Image.LANCZOS), (tip[0] / k, tip[1] / k)

    # ---------- layout
    def hmask(self, word, scale=1.0):
        key = (word, scale)
        m = self.mc.get(key)
        if m is None:
            f = load_hand(int(self.fs * scale)) if scale != 1.0 else self.font
            pad = int(self.fs * 0.2)
            wl = int(f.getlength(word)); h = int(self.fs * scale * 1.9)
            im = Image.new("L", (wl + 2 * pad, h), 0)
            ImageDraw.Draw(im).text((pad, int(h * 0.72)), word, font=f, fill=255, anchor="ls")
            ang = ((sum(map(ord, word)) * 37) % 100 - 50) / 50 * 2.2
            m = self.mc[key] = (im.rotate(ang, resample=Image.BICUBIC, expand=True), wl)
        return m

    def _pages(self):
        sc = self.sc
        W, H = sc.W, sc.H
        lines, an = sc.lines, sc.an
        cap = int((H * 0.80 - self.top) / self.lh)
        pages, cur, used = [], None, 0
        for i, l in enumerate(lines):
            rows = wrap_line([w for w, _, _ in l.words], self.font, self.textw, align="left")
            sf = an.li[i]["sec_first"]
            need = len(rows) + (1 if sf and cur and cur["lines"] else 0)
            if cur is None or used + need > cap or (i > 0 and an.li[i]["gap_before"] >= 2.6):
                cur = dict(lines=[], rows={}, y0={}, t0=(0.0 if not pages else l.start - 0.3))
                pages.append(cur); used = 2 if len(pages) == 1 else 0
            elif sf and cur["lines"]:
                used += 1
            cur["lines"].append(i); cur["rows"][i] = rows; cur["y0"][i] = used; used += len(rows)
        self.pages = pages
        self.emph, self.icon = {}, {}
        for i, l in enumerate(lines):
            if an.li[i]["adlib"]:
                self.emph[i] = None
                continue
            best, bs = None, -1
            for k, (w, s, _) in enumerate(l.words):
                if len(w.strip(".,!?()'\"")) < 3:
                    continue
                v = float(sc.env[min(int(s * 100), len(sc.env) - 1)]) + 0.04 * len(w)
                if v > bs:
                    best, bs = k, v
            self.emph[i] = best
        slots = [0.25, 0.5, 0.75]
        for p in pages:
            chosen = []
            for i in p["lines"]:
                words = [w.lower().strip(".,!?()'\"") for w, _, _ in lines[i].words]
                for name, keys in KEYS.items():
                    if any(w == k or (len(k) >= 4 and w.startswith(k)) for w in words for k in keys):
                        chosen.append((i, name)); break
            for n_, i in enumerate(p["lines"]):
                if len(chosen) >= 3:
                    break
                if n_ % 2 == 1 and all(c[0] != i for c in chosen):
                    chosen.append((i, FALLBACK[(i + n_) % len(FALLBACK)]))
            for (i, name), sx in zip(chosen[:3], slots):
                self.icon[i] = (name, W * sx, H * 0.895)

    # ---------- drawing
    def stroke(self, dd, polys, cx, cy, size, prog, width, seed=0.0):
        total = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for p in polys for a, b in zip(p, p[1:])) * size
        target, done = total * prog, 0.0
        r = width / 2
        for p in polys:
            pts = [(cx + x * size + math.sin(k * 12.9 + seed) * size * 0.012,
                    cy + y * size + math.cos(k * 7.7 + seed) * size * 0.012) for k, (x, y) in enumerate(p)]
            for a, b in zip(pts, pts[1:]):
                L = math.hypot(b[0] - a[0], b[1] - a[1])
                if done + L <= target:
                    dd.line([a, b], fill=255, width=int(width))
                    dd.ellipse((b[0] - r, b[1] - r, b[0] + r, b[1] + r), fill=255)
                    done += L
                else:
                    f = (target - done) / L if L > 0 else 0
                    if f > 0:
                        e = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
                        dd.line([a, e], fill=255, width=int(width))
                        dd.ellipse((e[0] - r, e[1] - r, e[0] + r, e[1] + r), fill=255)
                        return e
                    return a
        return None

    def write_words(self, target, words, t, t0, per, cx, base_y, scale, align="center", left=None):
        ms = [self.hmask(w, scale) for w in words]
        sp = self.fs * scale * 0.28
        total = sum(m[1] for m in ms) + sp * (len(words) - 1)
        x = (cx - total / 2) if align == "center" else left
        pen = None
        for k, (w, (mr, wl)) in enumerate(zip(words, ms)):
            f = (t - (t0 + k * per)) / per
            cxw = x + wl / 2
            lft, top = int(cxw - mr.width / 2), int(base_y - 0.72 * mr.height)
            if f >= 1:
                target.paste(255, (lft, top, lft + mr.width, top + mr.height), mr)
            elif f > 0:
                cut = max(1, int(mr.width * f))
                target.paste(255, (lft, top, lft + cut, top + mr.height), mr.crop((0, 0, cut, mr.height)))
                pen = (lft + cut, base_y)
            x += wl + sp
        return pen

    def _compose(self, img, ink, red, dl):
        if dl is not None:
            red = ImageChops.lighter(red, dl.reduce(2))
        ink = ImageChops.multiply(ink, self.inktex)
        red = ImageChops.multiply(red, self.inktex)
        sh = ImageChops.offset(ink, 2, 3).point(lambda v: int(v * 0.25))
        img.paste((120, 112, 100), (0, 0), sh)
        img.paste(self.ink, (0, 0), ink)
        img.paste(self.red, (0, 0), red)

    def page_img(self, p, t, ts):
        sc = self.sc
        W, H, base = sc.W, sc.H, sc.base
        img = self.paper.copy()
        ink = Image.new("L", (W, H), 0); red = Image.new("L", (W, H), 0)
        dl = Image.new("L", (2 * W, 2 * H), 0); dd = ImageDraw.Draw(dl)
        pen, last_end = None, None
        lw = max(2, int(base * 0.0048)) * 2
        if p is self.pages[0]:                                  # heading = song title
            title = (sc.s.title or "").split()[:4]
            if title:
                by = self.top + self.lh * 1.35
                pen = self.write_words(ink, title, ts, 0.1, 0.35, 0, by, 1.35, "left", self.left)
                tw = sum(self.hmask(w, 1.35)[1] for w in title) + len(title) * self.fs * 0.38
                tp = (ts - (0.1 + 0.35 * len(title))) / 0.5
                if tp > 0:
                    self.stroke(dd, [[(k / 20 * tw, math.sin(k * 0.9) * 3) for k in range(21)]],
                                self.left * 2, (by + self.fs * 0.32) * 2, 2, min(1, tp), lw, 2.0)
        for i in p["lines"]:
            ln = sc.lines[i]
            if t < ln.start - 0.05:
                break
            emph, rows, y0 = self.emph[i], p["rows"][i], p["y0"][i]
            box = None
            for r, row in enumerate(rows):
                base_y = self.top + (y0 + r + 1) * self.lh - self.fs * 0.10
                for wi, x in row:
                    w, s, e = ln.words[wi]
                    if t < s:
                        continue
                    mr, wl = self.hmask(w)
                    f = (t - s) / max(0.1, min(0.45, e - s))
                    cxw = self.left + x + wl / 2
                    by = base_y + math.sin(sum(map(ord, w)) * 1.7) * self.fs * 0.05
                    lft, top = int(cxw - mr.width / 2), int(by - 0.72 * mr.height)
                    tgt = red if wi == emph else ink
                    if f >= 1:
                        tgt.paste(255, (lft, top, lft + mr.width, top + mr.height), mr)
                        last_end = (lft + mr.width * 0.88, by)
                    else:
                        cut = max(1, int(mr.width * f))
                        tgt.paste(255, (lft, top, lft + cut, top + mr.height), mr.crop((0, 0, cut, mr.height)))
                        pen = (lft + cut - self.fs * 0.1, by)
                    if wi == emph:
                        box = (self.left + x, self.left + x + wl, by, e)
            if box and t > box[3] + 0.1:                         # underline / circle in red pen
                pr = min(1.0, (t - box[3] - 0.1) / 0.5)
                cx, cy = (box[0] + box[1]) / 2, box[2]
                wl = box[1] - box[0]
                if i % 2 == 0:
                    self.stroke(dd, [[(-1 + 2 * k / 16, 0.07 * math.sin(k * 1.3)) for k in range(17)]],
                                cx * 2, (cy + self.fs * 0.18) * 2, wl, pr, lw, float(i))
                else:
                    rx, ry = wl * 0.62 + self.fs * 0.15, self.fs * 0.62
                    pts = [(2 * rx * math.cos(a_), 2 * ry * math.sin(a_)) for a_ in np.linspace(-2.4, 2 * math.pi - 1.5, 44)]
                    self.stroke(dd, [pts], cx * 2, (cy - self.fs * 0.3) * 2, 1, pr, lw, float(i))
            if i in self.icon and t > ln.start + 0.4:
                name, ix, iy = self.icon[i]
                self.stroke(dd, icon(name), ix * 2, iy * 2, base * 0.075 * 2, min(1.0, (t - ln.start - 0.4) / 0.9), lw, float(i))
        self._compose(img, ink, red, dl)
        d = ImageDraw.Draw(img)
        d.text((W / 2, H * 0.962), f"- {self.pages.index(p) + 1} -", font=load_hand(int(self.fs * 0.55)),
               fill=(130, 120, 108), anchor="mm")
        frac = min(1, max(0, ts / sc.clip_len))
        d.line((W * 0.15, H * 0.985, W * 0.15 + W * 0.7 * frac, H * 0.985), fill=(150, 140, 128), width=max(2, int(base * 0.003)))
        return img, (pen or last_end)

    def turn(self, old, new, p):
        W, H = old.size
        e = ease(p)
        out = Image.new("RGB", (W, H), (30, 28, 26))
        out.paste(old, (-int(W * 0.22 * e), 0))
        out = Image.blend(out, Image.new("RGB", (W, H), (0, 0, 0)), 0.3 * e)
        x = int(W * (1 - e))
        out.paste(new, (x, 0))
        sh, ws = self.shadow
        out.paste((0, 0, 0), (x - ws, 0, x, H), sh.resize((ws, H)).transpose(Image.FLIP_LEFT_RIGHT))
        return out

    def _decor(self, img, t, pen):
        sc = self.sc
        W, H = sc.W, sc.H
        d = ImageDraw.Draw(img)
        for (x, y, ph, sp) in self.dust:
            px = (x * W + math.sin(t * 0.3 * sp + ph) * 30) % W
            py = (y * H - t * 6 * sp) % H
            d.ellipse((px - 1.5, py - 1.5, px + 1.5, py + 1.5), fill=(170, 160, 148))
        if pen:
            x, y = pen
            ox, oy = self.pen_tip
            px, py = int(x - ox + math.sin(t * 9) * 1.5), int(y - oy + 4)
            sh = Image.new("RGBA", self.pen.size, (90, 80, 70, 0))
            sh.putalpha(self.pen.getchannel("A").point(lambda v: int(v * 0.22)))
            img.paste(sh, (px + 10, py + 12), sh)
            img.paste(self.pen, (px, py), self.pen)

    def frame(self, t, ts, n=0):
        sc = self.sc
        k = max([i for i, p in enumerate(self.pages) if p["t0"] <= t] or [0])
        img, pen = self.page_img(self.pages[k], t, ts)
        since = t - self.pages[k]["t0"]
        if k > 0 and since < 0.55:
            old, _ = self.page_img(self.pages[k - 1], self.pages[k]["t0"], ts)
            img = self.turn(old, img, since / 0.55); pen = None
        self._decor(img, t, pen)
        z = 1.02 + 0.012 * math.sin(t * 0.35)
        img = sc.fx.camera(img, z, math.sin(t * 0.23) * sc.base * 0.006, math.cos(t * 0.19) * sc.base * 0.006,
                           math.sin(t * 0.3) * 0.003, (232, 226, 212))
        return sc.fx.post(img, n=n, vig=0.28)

    def intro(self, t, dur):
        sc = self.sc
        W, H, base = sc.W, sc.H, sc.base
        img = self.paper.copy()
        ink = Image.new("L", (W, H), 0); red = Image.new("L", (W, H), 0)
        dl = Image.new("L", (2 * W, 2 * H), 0); dd = ImageDraw.Draw(dl)
        lw = max(2, int(base * 0.005)) * 2
        R = base * 0.17
        cx, cy = W / 2, H * 0.34
        band = [circ(0, 0, 0.8, math.radians(185), math.radians(355), 30)]
        cup = lambda sx: [(sx * 0.8 + dx, -0.05 + dy) for dx, dy in ((-0.14, -0.1), (0.14, -0.1), (0.14, 0.5), (-0.14, 0.5), (-0.14, -0.1))]
        pr = ease(t / 1.8)
        self.stroke(dd, band + [cup(-1), cup(1)], cx * 2, cy * 2, R * 2, pr, lw, 1.0)
        pen = self.write_words(ink, ["use", "headphones"], t, 0.6, 0.55, W / 2, H * 0.60, 1.5)
        pn = self.write_words(red, ["for", "the", "best", "experience"], t, 1.8, 0.28, W / 2, H * 0.70, 0.95)
        pen = pn or pen
        self._compose(img, ink, red, dl)
        if pen is None and pr < 1:
            pen = (cx + R * math.cos(math.pi * (1 + pr)), cy + R * math.sin(math.pi * (1 + pr)))
        self._decor(img, t, pen)
        if t > dur - 0.4:
            img = Image.blend(img, self.paper, ease((t - (dur - 0.4)) / 0.4))
        img = sc.fx.camera(img, 1.02 + 0.012 * math.sin(t * 0.35), 0, 0, 0, (232, 226, 212))
        return sc.fx.post(img, n=int(t * 24), vig=0.28)
