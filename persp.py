"""3D Perspective theme: the player on the LEFT and the lyrics on the RIGHT, both tilted in perspective
(like the walls of a corridor), over a moving 3D floor grid, aurora light and beat sparks."""
import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from common import ease, font_for, glow_sprite, load_font, mix, mmss, wrap_line
from analysis import NB


def quad_coeffs(dst, w, h):
    """PIL PERSPECTIVE coefficients mapping the output quad `dst` (TL,TR,BR,BL) back to a w x h source."""
    src = [(0, 0), (w, 0), (w, h), (0, h)]
    A, B = [], []
    for (xd, yd), (xs, ys) in zip(dst, src):
        A.append([xd, yd, 1, 0, 0, 0, -xs * xd, -xs * yd]); B.append(xs)
        A.append([0, 0, 0, xd, yd, 1, -ys * xd, -ys * yd]); B.append(ys)
    return tuple(np.linalg.solve(np.array(A, np.float64), np.array(B, np.float64)))


def warp(panel, quad):
    xs, ys = [p[0] for p in quad], [p[1] for p in quad]
    bx, by = int(min(xs)) - 2, int(min(ys)) - 2
    bw, bh = int(max(xs) - bx) + 4, int(max(ys) - by) + 4
    q = [(x - bx, y - by) for x, y in quad]
    out = panel.transform((bw, bh), Image.PERSPECTIVE, quad_coeffs(q, *panel.size), Image.BICUBIC)
    return out, bx, by


class Persp:
    def __init__(self, sc):
        self.sc = sc
        W, H = sc.W, sc.H
        if W >= H:
            ph = int(H * 0.66); pw = int(ph * 0.76); lw = int(W * 0.34)
            self.cl, self.cr = (W * 0.27, H * 0.46), (W * 0.73, H * 0.46)
        else:
            ph = int(H * 0.38); pw = int(W * 0.44); lw = int(W * 0.44)
            self.cl, self.cr = (W * 0.255, H * 0.44), (W * 0.745, H * 0.44)
        self.pw, self.lw, self.ph = pw, lw, ph
        self.glass_p, self.glass_l = self._glass(pw, ph), self._glass(lw, ph)
        self.thumb = self._cover(int(pw * 0.86))
        self.halo = glow_sprite(int(ph * 0.7), sc.acc, 0.5)
        self.rst = dict(ring=sc.acc_light)
        self.cache = {}
        self.refl_grad = {}

    # ---------- flat panels
    def _glass(self, w, h):
        sc = self.sc
        im = Image.new("RGBA", (w, h), (12, 12, 18, 214))
        d = ImageDraw.Draw(im)
        r = int(min(w, h) * 0.05)
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
        d.rectangle((0, 0, w, max(4, h // 90)), fill=tuple(sc.acc) + (255,))
        d.rounded_rectangle((0, 0, w - 1, h - 1), r, outline=(255, 255, 255, 56), width=max(2, w // 200))
        im.putalpha(ImageChops.multiply(im.getchannel("A"), m))
        return im

    def _cover(self, cs):
        sc = self.sc
        if sc.cover is not None:
            th = ImageOps.fit(sc.cover, (cs, cs))
        else:
            g = np.linspace(0, 1, cs)
            m = (g[:, None] + g[None, :]) / 2
            a = np.array(sc.acc, np.float32) * (1 - m[..., None]) + np.array(sc.acc2 if sc.s.accent2 else mix(sc.acc, (0, 0, 0), 0.5), np.float32) * m[..., None]
            th = Image.fromarray(a.astype(np.uint8))
            d = ImageDraw.Draw(th)
            d.ellipse((cs * 0.28, cs * 0.55, cs * 0.5, cs * 0.77), fill=(255, 255, 255))
            d.rectangle((cs * 0.47, cs * 0.2, cs * 0.52, cs * 0.66), fill=(255, 255, 255))
            d.polygon([(cs * 0.52, cs * 0.2), (cs * 0.72, cs * 0.3), (cs * 0.52, cs * 0.38)], fill=(255, 255, 255))
        th = th.convert("RGBA")
        mk = Image.new("L", (cs, cs), 0)
        ImageDraw.Draw(mk).rounded_rectangle((0, 0, cs - 1, cs - 1), int(cs * 0.06), fill=255)
        th.putalpha(mk)
        return th

    def _player(self, t, ts, kick):
        sc = self.sc
        card = self.glass_p.copy()
        d = ImageDraw.Draw(card)
        pw, ph = self.pw, self.ph
        pad = int(pw * 0.07)
        cs = self.thumb.width
        card.alpha_composite(self.thumb, (pad, pad + int(ph * 0.012)))
        b = sc.bands_at(t)                                              # spectrum bars along the cover's bottom edge
        n = 22
        bw = cs / n
        base_y = pad + int(ph * 0.012) + cs
        for k in range(n):
            h = max(3, float(b[int(k * NB / n)]) * cs * 0.22)
            d.rectangle((pad + k * bw + 1, base_y - h, pad + (k + 1) * bw - 1, base_y), fill=tuple(sc.acc_light) + (190,))
        y = base_y + int(ph * 0.025)
        title = sc.s.title or "Now Playing"
        size = int(ph * 0.055)
        while size > 10 and font_for(title, size).getlength(title) > pw - 2 * pad:
            size = int(size * 0.93)
        d.text((pad, y), title, font=font_for(title, size), fill=(255, 255, 255, 255))
        if sc.s.artist:
            d.text((pad, y + size * 1.22), sc.s.artist, font=load_font(int(ph * 0.037)), fill=(190, 190, 206, 255))
        py = int(ph * 0.865)
        frac = min(1, max(0, ts / sc.clip_len))
        x0, x1 = pad, pw - pad
        hh = max(4, ph // 120)
        d.rounded_rectangle((x0, py, x1, py + hh), 3, fill=(255, 255, 255, 70))
        d.rounded_rectangle((x0, py, x0 + max(6, (x1 - x0) * frac), py + hh), 3, fill=(255, 255, 255, 255))
        kx = x0 + (x1 - x0) * frac
        d.ellipse((kx - hh * 1.5, py + hh / 2 - hh * 1.5, kx + hh * 1.5, py + hh / 2 + hh * 1.5), fill=(255, 255, 255, 255))
        tf = load_font(max(9, int(ph * 0.028)))
        d.text((x0, py + hh * 3), mmss(t), font=tf, fill=(190, 190, 202, 255))
        d.text((x1, py + hh * 3), mmss(sc.t0 + sc.clip_len), font=tf, fill=(190, 190, 202, 255), anchor="ra")
        cy, r = int(ph * 0.945), int(ph * 0.026)
        xs = [int(pw * f) for f in (0.14, 0.32, 0.5, 0.68, 0.86)]
        acc, w = tuple(sc.acc_light) + (255,), (235, 235, 240, 255)
        d.line([(xs[0] - r, cy - r * .6), (xs[0] + r, cy + r * .6)], fill=acc, width=max(2, r // 5))
        d.line([(xs[0] - r, cy + r * .6), (xs[0] + r, cy - r * .6)], fill=acc, width=max(2, r // 5))
        d.polygon([(xs[1] + r * .7, cy - r * .8), (xs[1] + r * .7, cy + r * .8), (xs[1] - r * .5, cy)], fill=w)
        d.rectangle((xs[1] - r * .9, cy - r * .8, xs[1] - r * .65, cy + r * .8), fill=w)
        R = r * 1.5 * (1 + 0.08 * kick)
        d.ellipse((xs[2] - R, cy - R, xs[2] + R, cy + R), fill=(255, 255, 255, 255))
        d.rectangle((xs[2] - R * .34, cy - R * .38, xs[2] - R * .1, cy + R * .38), fill=(18, 18, 22, 255))
        d.rectangle((xs[2] + R * .1, cy - R * .38, xs[2] + R * .34, cy + R * .38), fill=(18, 18, 22, 255))
        d.polygon([(xs[3] - r * .7, cy - r * .8), (xs[3] - r * .7, cy + r * .8), (xs[3] + r * .5, cy)], fill=w)
        d.rectangle((xs[3] + r * .65, cy - r * .8, xs[3] + r * .9, cy + r * .8), fill=w)
        d.rounded_rectangle((xs[4] - r, cy - r * .55, xs[4] + r, cy + r * .55), int(r * .4), outline=acc, width=max(2, r // 5))
        return card

    def _wrap(self, ln, size, maxw):
        key = (id(ln), size)
        r = self.cache.get(key)
        if r is None:
            r = self.cache[key] = wrap_line([w for w, _, _ in ln.words], load_font(size), maxw, "left",
                                            getlen=lambda w, s=size: font_for(w, s).getlength(w))
        return r

    def _draw_line(self, d, ln, rows, x0, y, size, alpha, t, hl):
        lh = int(size * 1.28)
        for r, row in enumerate(rows):
            for wi, x in row:
                w, s, _ = ln.words[wi]
                a = alpha if (not hl or t >= s) else alpha * 0.5
                d.text((x0 + x, y + r * lh), w, font=font_for(w, size), fill=(255, 255, 255, int(255 * a)))

    def _lyrics(self, t, kick):
        sc = self.sc
        card = self.glass_l.copy()
        lw, ph = self.lw, self.ph
        pad = int(lw * 0.09)
        d = ImageDraw.Draw(card)
        d.text((pad, int(ph * 0.07)), "LYRICS", font=load_font(max(10, int(ph * 0.034))), fill=tuple(sc.acc_light) + (255,))
        d.line((pad, int(ph * 0.105), pad + int(lw * 0.18), int(ph * 0.105)), fill=tuple(sc.acc) + (255,), width=max(2, ph // 160))
        lay = Image.new("RGBA", (lw, ph), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        i = sc._cur(t)
        ln = sc.lines[i]
        u = t - ln.start
        nxt = sc.lines[i + 1] if i + 1 < len(sc.lines) else None
        prv = sc.lines[i - 1] if i > 0 else None
        maxw = lw - 2 * pad
        fs = int(lw * 0.092)
        rows = self._wrap(ln, fs, maxw)
        if len(rows) > 4:
            fs = int(lw * 0.07); rows = self._wrap(ln, fs, maxw)
        lh = int(fs * 1.28)
        yc = ph * 0.53
        a_in = ease(u / 0.3)
        out_gap = nxt is not None and nxt.start - ln.end > 0.8
        a_out = 1 - ease((t - (ln.end + 0.2)) / 0.3) if (t > ln.end + 0.2 and (out_gap or nxt is None)) else 1.0
        a = a_in * a_out
        top = yc - len(rows) * lh / 2 + (1 - ease(u / 0.35)) * lh * 0.4
        self._draw_line(ld, ln, rows, pad, top, fs, a, t, True)
        sfs = int(fs * 0.78)
        if prv is not None:
            pr = self._wrap(prv, sfs, maxw)
            self._draw_line(ld, prv, pr, pad, top - 10 - len(pr) * int(sfs * 1.28), sfs, 0.3 * (1 - ease(u / 0.5)) * a_out, t, False)
        if nxt is not None and a_out > 0.2:
            nr = self._wrap(nxt, sfs, maxw)
            self._draw_line(ld, nxt, nr, pad, top + len(rows) * lh + 8, sfs, (0.2 + 0.14 * ease(u / 0.5)) * a_out, t, False)
        card.alpha_composite(lay)
        return card

    # ---------- 3D placement
    def _place(self, img, panel, c, side, sway, kick, ev):
        sc = self.sc
        w, h = panel.size
        ew = w * 0.80
        near, far = h * (1.07 + 0.02 * kick), h * (0.80 + 0.05 * sway * side)
        x0, x1 = c[0] - ew / 2, c[0] + ew / 2
        if side < 0:
            quad = [(x0, c[1] - near / 2), (x1, c[1] - far / 2), (x1, c[1] + far / 2), (x0, c[1] + near / 2)]
        else:
            quad = [(x0, c[1] - far / 2), (x1, c[1] - near / 2), (x1, c[1] + near / 2), (x0, c[1] + far / 2)]
        hs = self.halo
        hm = hs.getchannel("A").point(lambda v, a=0.35 + 0.55 * ev: int(v * a))
        img.paste(tuple(sc.acc), (int(c[0] - hs.width / 2), int(c[1] - hs.height / 2), int(c[0] - hs.width / 2) + hs.width,
                                  int(c[1] - hs.height / 2) + hs.height), hm)
        out, bx, by = warp(panel, quad)
        img.paste(out, (bx, by), out)
        g = self.refl_grad.get(out.size)                                # soft reflection on the "floor"
        if g is None:
            g = self.refl_grad[out.size] = Image.linear_gradient("L").transpose(Image.FLIP_TOP_BOTTOM).resize(out.size)
        refl = out.transpose(Image.FLIP_TOP_BOTTOM)
        refl.putalpha(ImageChops.multiply(refl.getchannel("A"), g.point(lambda v: int(v * 0.26))))
        img.paste(refl, (bx, by + out.height - 2), refl)

    def _grid(self, img, t, ev):
        sc = self.sc
        W, H = sc.W, sc.H
        vx, vy = W / 2, H * 0.50
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        col = tuple(sc.acc_light)
        n = 16
        for sgn, k_a in ((1, 1.0), (-1, 0.45)):
            for k in range(n):
                z = (k + (t * 0.45) % 1) / n
                y = vy + sgn * ((H - vy) if sgn > 0 else vy) * z ** 2.3
                d.line((0, y, W, y), fill=col + (int(150 * z * k_a * (0.5 + 0.5 * ev)),), width=2 if z > 0.5 else 1)
            for j in range(-9, 10):
                d.line((vx, vy, vx + j * W * 0.16, H if sgn > 0 else 0), fill=col + (int(60 * k_a),), width=1)
        img.paste(ov, (0, 0), ov)

    # ---------- frame
    def frame(self, t, ts, hype=1.0, n=0):
        sc = self.sc
        W, H = sc.W, sc.H
        ev, kick = sc._e(t)
        img = sc.bg.copy()
        sc._particles(img, t, ev)
        self._grid(img, t, ev)
        sc.mg.draw(img, t, ev, kick, sc.beat_times, sc.beat_str, sc.s.mg, center=(W / 2, H * 0.46))
        sc.bold.rings(img, t, self.rst, hype, 0.46)
        sway = math.sin(t * 0.45)
        self._place(img, self._player(t, ts, kick), self.cl, -1, sway, kick, ev)
        self._place(img, self._lyrics(t, kick), self.cr, 1, sway, kick, ev)
        img = sc.fx.camera(img, 1.0 + 0.012 * math.sin(t * 0.3) + 0.02 * kick * hype, math.sin(t * 0.23) * sc.base * 0.006, 0, 0, (8, 8, 10))
        glitch = 0.5 * kick if hype > 1.2 else 0.0
        return sc.fx.post(img, n=n, rgb=min(6, int(sc.base * 0.004 * (1 + 2 * kick) * hype)) if hype > 1.2 else 0,
                          glitch=glitch, vig=0.5, bloom=0.5, scan=glitch > 0.3, seed=n)
