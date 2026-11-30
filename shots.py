"""Bold theme: auto-directed kinetic-typography shots + motion graphics."""
import math
from bisect import bisect_right

import numpy as np
from PIL import Image, ImageDraw

from analysis import NB
from common import ease, font_for, load_display, mix
from common import wrap_line


# ---------------- the director ----------------
def plan_shots(lines, an):
    cyc = ["stack", "split", "marquee", "slam", "tunnel"]
    plan, prev, k, last_hi = [], None, 0, "light"
    for i, l in enumerate(lines):
        d, n, lvl = an.li[i], len(l.words), an.li[i]["level"]
        if d["adlib"]:
            typ = "split"
        elif n <= 3:
            typ = "slam" if lvl >= 1 else "marquee"
        elif d["repeat"] >= 2 and lvl == 2:
            typ = ("tunnel", "stack")[k % 2]; k += 1
        elif n >= 9:
            typ = "stack" if lvl >= 1 else "marquee"
        elif lvl == 0:
            typ = "marquee"
        else:
            typ = cyc[(i + k) % len(cyc)]
        if typ == prev:
            typ = cyc[(cyc.index(typ) + 1) % len(cyc)]
        prev = typ
        if lvl == 2:
            st = "light" if last_hi == "color" else "color"; last_hi = st
        else:
            st = "dark" if lvl == 1 else "black"
        plan.append(dict(type=typ, style=st, glitch=lvl >= 1, insert=False))
    last, cnt = -9, 0
    for i, d in enumerate(an.li):
        if d["level"] == 2 and (d["repeat"] >= 2 or d["sec_first"]) and not d["adlib"] \
                and i - last >= 2 and cnt <= 0.4 * (i + 1):
            plan[i]["insert"] = True; last = i; cnt += 1
    return plan


# ---------------- renderer ----------------
class Bold:
    def __init__(self, sc):
        self.sc = sc
        W, H, base = sc.W, sc.H, sc.base
        self.big = int(base * 0.34)
        self.plan = plan_shots(sc.lines, sc.an)
        acc, acc2, accl = sc.acc, sc.acc2, sc.acc_light
        ink = (14, 14, 18)
        self.styles = {
            "dark": dict(fg=(255, 255, 255), hi=accl, dim=(92, 92, 106), ring=accl, bars=accl, onhi=(12, 12, 14),
                         chrome=((255, 255, 255), (170, 170, 178), (70, 70, 75))),
            "color": dict(fg=ink, hi=(255, 255, 255), dim=mix(acc, (0, 0, 0), 0.4), ring=(255, 255, 255),
                          bars=ink, onhi=ink, chrome=(ink, (50, 50, 56), (255, 255, 255))),
            "light": dict(fg=ink, hi=acc, dim=(172, 172, 168), ring=acc, bars=acc, onhi=(255, 255, 255),
                          chrome=(ink, (90, 90, 94), (200, 200, 196))),
            "black": dict(fg=(255, 255, 255), hi=acc, dim=(70, 70, 76), ring=(255, 255, 255),
                          bars=(255, 255, 255), onhi=(255, 255, 255),
                          chrome=((255, 255, 255), (150, 150, 158), (60, 60, 64))),
        }
        g = np.linspace(0, 1, H)[:, None, None]
        grad = lambda a, b: Image.fromarray(np.repeat(np.array(a) * (1 - g) + np.array(b) * g, W, axis=1)
                                            .astype(np.uint8), "RGB")
        c2 = mix(acc2 if sc.s.accent2 else acc, (0, 0, 0), 0.38)
        self.bgs = {"dark": sc.bg, "black": Image.new("RGB", (W, H), (5, 5, 7)),
                    "color": grad(acc, c2), "light": grad((246, 246, 242), (224, 224, 220))}
        self.fill = {"dark": (10, 10, 12), "black": (5, 5, 7), "color": acc, "light": (240, 240, 236)}
        D = int(math.hypot(W, H)) + 4
        rays = Image.new("RGBA", (D, D), (0, 0, 0, 0))
        rd = ImageDraw.Draw(rays)
        for k in range(0, 24, 2):
            a0, a1 = math.radians(k * 15), math.radians(k * 15 + 7.5)
            rd.polygon([(D / 2, D / 2), (D / 2 + D * math.cos(a0), D / 2 + D * math.sin(a0)),
                        (D / 2 + D * math.cos(a1), D / 2 + D * math.sin(a1))], fill=(255, 255, 255, 40))
        self.rays, self.D = rays, D
        self.mc, self.blocks = {}, {}

    # ---- mask utils
    def mask(self, word, size, kind="fill"):
        key = (word, size, kind)
        m = self.mc.get(key)
        if m is None:
            f = font_for(word, size)
            pad = int(size * 0.12) + 4
            h = int(size * 1.45)
            m = Image.new("L", (int(f.getlength(word)) + 2 * pad, h), 0)
            d = ImageDraw.Draw(m)
            if kind == "fill":
                d.text((pad, h / 2), word, font=f, fill=255, anchor="lm")
            else:
                d.text((pad, h / 2), word, font=f, fill=0, stroke_width=max(2, int(size * 0.03)),
                       stroke_fill=255, anchor="lm")
            self.mc[key] = m
        return m

    @staticmethod
    def put(layer, m, cx, cy, scale=1.0, rot=0.0, color=(255, 255, 255), alpha=1.0):
        if abs(scale - 1) > 0.005:
            m = m.resize((max(1, int(m.width * scale)), max(1, int(m.height * scale))), Image.BILINEAR)
        if rot:
            m = m.rotate(rot, resample=Image.BILINEAR, expand=True)
        if alpha < 0.98:
            m = m.point(lambda v, a=alpha: int(v * a))
        x, y = int(cx - m.width / 2), int(cy - m.height / 2)
        layer.paste(tuple(color) + (255,), (x, y, x + m.width, y + m.height), m)

    def _word(self, ln, t):
        j = 0
        for k, (_, s, _) in enumerate(ln.words):
            if s <= t:
                j = k
        return j

    def block(self, ln):
        b = self.blocks.get(id(ln))
        if b is None:
            sc = self.sc
            up = [w.upper() for w, _, _ in ln.words]
            for f in (0.15, 0.125, 0.105, 0.09, 0.075, 0.06):
                size = int(sc.base * f)
                rows = wrap_line(up, load_display(size), sc.W * 0.9,
                                 getlen=lambda w, s=size: font_for(w, s).getlength(w))
                if len(rows) * size * 1.2 <= sc.H * 0.60:
                    break
            b = self.blocks[id(ln)] = (size, rows, up)
        return b

    def context(self, d, ln, t, st, cy):
        sc = self.sc
        W = sc.W
        rows = sc._rows(ln, sc.sfont, W * 0.86)
        lh = int(sc.sfont.size * 1.35)
        y0 = cy - len(rows) * lh / 2
        left = (W - W * 0.86) / 2
        for r, row in enumerate(rows):
            for wi, x in row:
                w, s, _ = ln.words[wi]
                d.text((left + x, y0 + r * lh + lh / 2), w, font=sc.sfont,
                       fill=(st["fg"] if t >= s else st["dim"]) + (255,), anchor="lm")

    # ---- shots (all: layer, d, st, ln, t, u, hype, kick)
    def shot_slam(self, layer, d, st, ln, t, u, hype, kick):
        W, H = self.sc.W, self.sc.H
        j = self._word(ln, t)
        w, s, _ = ln.words[j]
        uw = max(0.0, t - s)
        key = w.upper()
        m, om = self.mask(key, self.big), self.mask(key, self.big, "outline")
        fit = min(W * 0.9 / m.width, H * 0.30 / m.height)
        pop = 1 + 1.1 * hype * math.exp(-uw / 0.07)
        rot = ((sum(map(ord, w)) % 7) - 3) * 1.6
        cx, cy = W / 2, H * 0.40
        for k in (3, 2, 1):
            self.put(layer, om, cx, cy, fit * pop * (1 + 0.10 * k), rot, st["hi"], 0.6 / k)
        self.put(layer, m, cx, cy, fit * pop, rot, st["fg"] if j % 2 == 0 else st["hi"])
        self.context(d, ln, t, st, H * 0.70)

    def shot_stack(self, layer, d, st, ln, t, u, hype, kick, calm=False):
        W, H = self.sc.W, self.sc.H
        size, rows, up = self.block(ln)
        lh = int(size * 1.18)
        y0 = H * 0.46 - len(rows) * lh / 2
        left = (W - W * 0.9) / 2
        j = self._word(ln, t)
        pad = int(size * 0.12) + 4
        for r, row in enumerate(rows):
            cy = y0 + r * lh + lh / 2
            for wi, x in row:
                s = ln.words[wi][1]
                m, om = self.mask(up[wi], size), self.mask(up[wi], size, "outline")
                cx = left + x + (m.width - 2 * pad) / 2
                if wi == j and t >= s:
                    sc_ = 1 + 0.35 * hype * math.exp(-(t - s) / 0.1)
                    if calm:
                        self.put(layer, m, cx, cy, sc_, 0, st["hi"])
                        continue
                    for k in (2, 1):
                        self.put(layer, om, cx, cy, sc_ * (1 + 0.14 * k), 0, st["hi"], 0.5 / k)
                    bw, bh = (m.width - 2 * pad) * sc_ + size * 0.3, size * 1.0
                    d.rectangle((cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2), fill=st["hi"] + (255,))
                    self.put(layer, m, cx, cy, sc_, 0, st["onhi"])
                elif t >= s:
                    self.put(layer, m, cx, cy, 1, 0, st["fg"])
                else:
                    self.put(layer, om, cx, cy, 1, 0, st["dim"])

    def shot_tunnel(self, layer, d, st, ln, t, u, hype, kick):
        W, H = self.sc.W, self.sc.H
        j = self._word(ln, t)
        w, s, _ = ln.words[j]
        uw = max(0.0, t - s)
        key = w.upper()
        m, om = self.mask(key, self.big), self.mask(key, self.big, "outline")
        fit = min(W * 0.78 / m.width, H * 0.26 / m.height)
        cx, cy = W / 2, H * 0.42
        for k in range(6):
            ph = (uw * 1.6 + k / 6) % 1.0
            self.put(layer, om, cx, cy, fit * (0.7 + 2.6 * ph), (ph - 0.5) * 9, st["hi"], (1 - ph) ** 1.3 * 0.75)
        pop = 1 + 0.9 * hype * math.exp(-uw / 0.08)
        self.put(layer, m, cx, cy, fit * pop, 0, st["fg"])
        self.context(d, ln, t, st, H * 0.78)

    def shot_split(self, layer, d, st, ln, t, u, hype, kick):
        W, H, base = self.sc.W, self.sc.H, self.sc.base
        n = len(ln.words)
        j = self._word(ln, t)
        idxs = list(range(n)) if n <= 6 else list(range(max(0, min(j - 2, n - 6)), max(0, min(j - 2, n - 6)) + 6))
        size = int(base * 0.15)
        margin = W * 0.07
        for q, wi in enumerate(idxs):
            w, s, e = ln.words[wi]
            m, om = self.mask(w.upper(), size), self.mask(w.upper(), size, "outline")
            pad = int(size * 0.12) + 4
            ww = m.width - 2 * pad
            cy = H * (0.22 + 0.56 * q / max(1, len(idxs) - 1))
            cx = margin + ww / 2 if q % 2 == 0 else W - margin - ww / 2
            rot = -4 if q % 2 == 0 else 4
            if wi == j and t >= s:
                frac = ease((t - s) / max(0.12, min(0.4, e - s)))
                bw = (ww + size * 0.3) * frac
                x0 = cx - (ww + size * 0.3) / 2
                d.rectangle((x0, cy - size * 0.5, x0 + bw, cy + size * 0.5), fill=st["hi"] + (255,))
                self.put(layer, m, cx, cy, 1 + 0.25 * math.exp(-(t - s) / 0.1), rot, st["onhi"])
            elif t >= s:
                self.put(layer, m, cx, cy, 1, rot, st["fg"])
            else:
                self.put(layer, om, cx, cy, 1, rot, st["dim"])

    def shot_marquee(self, layer, d, st, ln, t, u, hype, kick):
        W, H, base = self.sc.W, self.sc.H, self.sc.base
        word = max((w for w, _, _ in ln.words), key=len).upper()
        size = int(base * 0.16)
        unit = word + "  //  "
        uw = font_for(unit, size).getlength(unit)
        k = int(W * 2.2 / max(1, uw)) + 2
        for row, (yy, kind, spd) in enumerate(((H * 0.11, "outline", 1), (H * 0.82, "fill", -1))):
            m = self.mask(unit * k, size, kind)
            off = (t * base * 0.35 * spd) % uw
            x = -off if spd > 0 else -uw + off
            col = st["dim"]
            layer.paste(col + (255,), (int(x), int(yy - m.height / 2), int(x) + m.width, int(yy - m.height / 2) + m.height), m)
        self.shot_stack(layer, d, st, ln, t, u, hype, kick, calm=True)

    def shot_eq(self, layer, d, st, ln, t, u, hype, kick):
        sc = self.sc
        W, H, base = sc.W, sc.H, sc.base
        b = sc.bands_at(t)
        cy, area = H * 0.58, W * 0.88
        gap = max(3, int(W * 0.006))
        bw = (area - gap * (NB - 1)) / NB
        x0 = (W - area) / 2
        for k in range(NB):
            h = max(6, float(b[k]) * H * 0.26)
            x = x0 + k * (bw + gap)
            d.rounded_rectangle((x, cy - h, x + bw, cy + h), radius=bw / 2, fill=st["hi"] + (255,))
        title = (sc.s.title or "").upper()
        if title:
            size = int(base * 0.12)
            m = self.mask(title, size)
            fit = min(1.0, W * 0.88 / m.width)
            self.put(layer, m, W / 2, H * 0.20, fit, 0, st["fg"])
            if sc.s.artist:
                a = self.mask(sc.s.artist.upper(), int(base * 0.055))
                self.put(layer, a, W / 2, H * 0.20 + size * 0.95, min(1.0, W * 0.8 / a.width), 0, st["dim"])

    # ---- overlays
    def rings(self, img, t, st, hype):
        sc = self.sc
        bt = sc.beat_times
        k = bisect_right(bt, t)
        ov = None
        for j in range(max(0, k - 4), k):
            age = t - bt[j]
            if age > 0.7:
                continue
            p = age / 0.7
            if ov is None:
                ov = Image.new("RGBA", img.size, (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
            r = sc.base * (0.08 + 1.2 * p)
            a = int(170 * (1 - p) * min(1.0, sc.beat_str[j] * 1.6) * min(1.0, hype))
            cx, cy = sc.W / 2, sc.H * 0.42
            od.ellipse((cx - r, cy - r, cx + r, cy + r), outline=st["ring"] + (a,),
                       width=max(2, int(sc.base * 0.014 * (1 - p)) + 2))
        if ov is not None:
            img.paste(ov, (0, 0), ov)

    def bars(self, img, t, st):
        sc = self.sc
        W, H = sc.W, sc.H
        b = sc.bands_at(t)
        area, gap = W * 0.92, 2
        bw = (area - gap * (NB - 1)) / NB
        x0, y1, mh = (W - area) / 2, H * 0.94, H * 0.06
        d = ImageDraw.Draw(img)
        for k in range(NB):
            h = max(3, float(b[k]) * mh)
            x = x0 + k * (bw + gap)
            d.rounded_rectangle((x, y1 - h, x + bw, y1), radius=min(bw / 2, 3), fill=st["bars"])

    # ---- frame
    def frame(self, t, ts, hype=1.0, n=0):
        sc = self.sc
        W, H, base = sc.W, sc.H, sc.base
        i = sc._cur(t)
        ln, pl = sc.lines[i], self.plan[i]
        gap = (t > ln.end + 0.7 and (i + 1 >= len(sc.lines) or sc.lines[i + 1].start - t > 0.5)) \
            or t < sc.lines[0].start - 0.3
        typ = "eq" if gap else pl["type"]
        sname = "dark" if gap else pl["style"]
        st = self.styles[sname]
        u = 9.0 if gap else t - ln.start
        ev, kick = sc._e(t)
        img = self.bgs[sname].copy()
        if sname in ("dark", "black"):
            sc._particles(img, t, ev)
        elif sname == "color":
            r = self.rays.rotate(t * 6, resample=Image.BILINEAR)
            ox, oy = (self.D - W) // 2, (self.D - H) // 2
            r = r.crop((ox, oy, ox + W, oy + H))
            img.paste(r, (0, 0), r)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        getattr(self, "shot_" + typ)(layer, d, st, ln, t, u, hype, kick)
        img.paste(layer, (0, 0), layer)
        self.rings(img, t, st, hype)
        if typ != "eq":
            self.bars(img, t, st)
        sc._chrome(img, ts, t, int(H * 0.955), *st["chrome"])
        punch = 0.10 * math.exp(-u / 0.14) if 0 <= u < 1.0 else 0.0
        zoom = 1.0 + 0.045 * kick * hype + punch + (0.03 if hype > 1 else 0.0)
        amp = base * 0.014 * math.exp(-max(u, 0) / 0.1) * hype if not gap else 0.0
        rng = np.random.RandomState(n % 10000)
        dx, dy = (rng.uniform(-amp, amp, 2) if amp > 0.3 else (0.0, 0.0))
        img = sc.fx.camera(img, zoom, dx, dy, 0.0, self.fill[sname])
        glitch = (0.9 if (0 <= u < 0.18 and pl["glitch"] and not gap) else 0.0) + (0.5 * kick if hype > 1.2 else 0.0)
        flash = (1 - u / 0.09) * 0.55 if (0 <= u < 0.09 and not gap) else 0.0
        rgb = min(6, int(round(base * 0.0032 * (0.6 + 1.6 * kick) * hype)))
        return sc.fx.post(img, n=n, rgb=rgb, glitch=glitch, flash=flash, vig=0.5,
                          scan=glitch > 0.3, seed=n)
