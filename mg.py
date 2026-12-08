"""Extra motion-graphics layer (aurora blobs, light sweeps, beat sparks, orbit rings, floaters, corner brackets)."""
import math
from bisect import bisect_right

import numpy as np
from PIL import Image, ImageDraw

from common import glow_sprite, mix


class MotionGraphics:
    def __init__(self, W, H, acc, acc2, light):
        self.W, self.H = W, H
        self.base = base = min(W, H)
        self.cols = [acc, light, acc2 if acc2 != acc else mix(acc, (255, 255, 255), 0.7)]
        r = int(base * 0.55)
        self.blobs = [glow_sprite(r, c, 0.34) for c in self.cols]
        bw = int(base * 0.30)
        a = (np.sin(np.linspace(0, np.pi, bw)) ** 2 * 255 * 0.42).astype(np.uint8)
        self.band = Image.fromarray(np.tile(a, (int(max(W, H) * 1.5), 1)), "L").rotate(24, expand=True, resample=Image.BILINEAR)
        rnd = np.random.RandomState(77)
        self.floaters = [(rnd.rand(), rnd.rand(), rnd.uniform(0.02, 0.06), rnd.uniform(0.01, 0.04), rnd.rand() * 6.28,
                          int(rnd.randint(3, 7)), rnd.uniform(-1, 1)) for _ in range(9)]

    def draw(self, img, t, ev, kick, bt, bs, level=2, colors=None, center=None, strength=1.0):
        if level <= 0:
            return
        W, H, base = self.W, self.H, self.base
        cols = colors or self.cols
        cx, cy = center or (W / 2, H * 0.42)
        k = 0.55 if level == 1 else 1.0
        # 1) aurora blobs drifting on lissajous paths
        for i, sp in enumerate(self.blobs):
            x = W * (0.5 + 0.42 * math.sin(t * 0.21 + i * 2.1)) - sp.width / 2
            y = H * (0.5 + 0.38 * math.cos(t * 0.17 + i * 1.7)) - sp.height / 2
            if strength >= 0.99:
                img.paste(sp, (int(x), int(y)), sp)
            else:
                m = sp.getchannel("A").point(lambda v, s=strength: int(v * s))
                img.paste(tuple(cols[i % len(cols)]), (int(x), int(y), int(x) + sp.width, int(y) + sp.height), m)
        # 2) light sweeps (slow + one on every strong beat)
        sx = ((t * 0.16) % 1.7 - 0.35) * W
        img.paste(tuple(cols[1 % len(cols)]), (int(sx), int(H / 2 - self.band.height / 2), int(sx) + self.band.width,
                                               int(H / 2 - self.band.height / 2) + self.band.height),
                  self.band.point(lambda v, s=0.55 * strength * k: int(v * s)))
        if level < 2:
            return
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        # 3) beat sparks
        j1 = bisect_right(bt, t)
        for j in range(max(0, j1 - 2), j1):
            age = t - bt[j]
            if age > 0.55:
                continue
            p = age / 0.55
            ox, oy = cx + math.sin(j * 2.3) * W * 0.12, cy + math.cos(j * 1.9) * H * 0.08
            a = int(230 * (1 - p) * min(1.0, bs[j] * 1.6) * strength)
            for q in range(16):
                ang = q * math.tau / 16 + j
                r0, r1 = base * (0.05 + 0.5 * p), base * (0.09 + 0.62 * p)
                d.line((ox + math.cos(ang) * r0, oy + math.sin(ang) * r0, ox + math.cos(ang) * r1, oy + math.sin(ang) * r1),
                       fill=tuple(cols[q % len(cols)]) + (a,), width=max(2, int(base * 0.004)))
        # 4) orbit rings
        for ring, (rx, ry, spd) in enumerate(((0.34, 0.12, 0.7), (0.46, 0.17, -0.45))):
            R, Ry = base * rx * (1 + 0.04 * kick), base * ry
            st = (t * spd * 60 + ring * 120) % 360
            for seg in range(3):
                a0 = st + seg * 120
                d.arc((cx - R * 1.4, cy - Ry * 1.4, cx + R * 1.4, cy + Ry * 1.4), a0, a0 + 52,
                      fill=tuple(cols[(ring + seg) % len(cols)]) + (int(150 * strength),), width=max(2, int(base * 0.004)))
        # 5) geometric floaters
        for (fx, fy, fs, fsp, ph, sides, rot) in self.floaters:
            x = (fx * W + math.sin(t * 0.3 + ph) * W * 0.05) % W
            y = (fy * H - t * fsp * H) % H
            r = fs * base
            ang = t * rot * 0.6 + ph
            pts = [(x + r * math.cos(ang + i * math.tau / sides), y + r * math.sin(ang + i * math.tau / sides)) for i in range(sides)]
            d.line(pts + [pts[0]], fill=tuple(cols[sides % len(cols)]) + (int(90 * strength),), width=max(1, int(base * 0.002)))
        # 6) corner brackets that breathe with the kick
        L = base * (0.05 + 0.035 * kick)
        m = base * 0.03
        w = max(2, int(base * 0.003))
        c = tuple(cols[1 % len(cols)]) + (int(170 * strength),)
        for (px, py, sx_, sy_) in ((m, m, 1, 1), (W - m, m, -1, 1), (m, H - m, 1, -1), (W - m, H - m, -1, -1)):
            d.line((px, py, px + sx_ * L, py), fill=c, width=w)
            d.line((px, py, px, py + sy_ * L), fill=c, width=w)
        img.paste(ov, (0, 0), ov)
