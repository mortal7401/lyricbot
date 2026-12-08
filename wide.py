"""Player theme (fixed ultra-wide 60:9 or 16:9): a 1:1 Spotify-style lyrics player in the centre,
blurred + colour-graded cover art behind it, slow title lines, bokeh, light sweeps, spectrum wings."""
import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

import palettes
from analysis import NB
from common import ease, font_for, glow_sprite, load_display, load_font, mix, mmss, wrap_line


class Wide:
    def __init__(self, sc):
        self.sc = sc
        W, H = sc.W, sc.H
        S = self.S = int(H * 0.9) // 2 * 2
        self.px, self.py = (W - S) // 2, (H - S) // 2
        self.pad = int(S * 0.075)
        self.bg = self._bg()
        self._card_assets()
        self._title_rows()
        rnd = np.random.RandomState(21)
        self.orbs = [(rnd.rand() * W, rnd.rand() * H, rnd.choice([0.05, 0.09, 0.16]) * H, rnd.uniform(0.15, 0.5),
                      rnd.rand() * 6.28, rnd.randint(0, 2)) for _ in range(16)]
        c1, c2 = sc.acc_light, mix(sc.acc2, (255, 255, 255), 0.4)
        self.orb_sprites = {(int(r), c): glow_sprite(int(r), (c1, c2)[c], 0.42) for _, _, r, _, _, c in self.orbs}
        self.rst = dict(ring=sc.acc_light)
        # light sweep band
        bw = int(W * 0.16)
        a = (np.sin(np.linspace(0, np.pi, bw)) ** 2 * 255 * 0.34).astype(np.uint8)
        band = Image.fromarray(np.tile(a, (int(H * 1.6), 1)), "L").rotate(18, expand=True, resample=Image.BILINEAR)
        self.sweep = band
        # halo (glow behind the player)
        halo = Image.new("L", (W, H), 0)
        ImageDraw.Draw(halo).rounded_rectangle((self.px, self.py, self.px + S, self.py + S), int(S * 0.05), fill=255)
        self.halo = halo.resize((W // 4, H // 4)).filter(ImageFilter.GaussianBlur(S * 0.07 / 4)).resize((W, H), Image.BILINEAR)
        self.halo_lv = [self.halo.point(lambda v, a=a: int(v * a)) for a in np.linspace(0.38, 0.88, 6)]
        self.lay_cache = {}

    # ---------- assets
    def _bg(self):
        sc = self.sc
        W, H = sc.W, sc.H
        if sc.cover is not None:
            im = ImageOps.fit(sc.cover, (W, H))
        else:                                                         # no cover art: colour-mesh
            yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
            arr = np.zeros((H, W, 3), np.float32) + 18
            rnd = np.random.RandomState(4)
            for k in range(5):
                cx, cy = rnd.rand() * W, rnd.rand() * H
                r = H * rnd.uniform(0.8, 1.6)
                g = np.exp(-(((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * (r * 0.5) ** 2)))
                arr += g[..., None] * np.array(sc.acc if k % 2 == 0 else sc.acc2, np.float32) * 0.9
            im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        sm = im.resize((max(8, W // 10), max(8, H // 10)), Image.BILINEAR).filter(ImageFilter.GaussianBlur(4)).resize((W, H), Image.BICUBIC)
        if sc.s.grad:
            sm = Image.blend(sm, palettes.gradient_image(W, H, list(sc.s.grad)), 0.5)
        else:
            sm = Image.blend(sm, Image.new("RGB", (W, H), sc.acc), 0.36)       # colour effect in the chosen colour
        return Image.blend(sm, Image.new("RGB", (W, H), (0, 0, 0)), 0.40)

    def _card_assets(self):
        sc, S = self.sc, self.S
        crop = Image.blend(self.bg.crop((self.px, self.py, self.px + S, self.py + S)), Image.new("RGB", (S, S), (0, 0, 0)), 0.38)
        yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
        arr = np.array(crop).astype(np.float32) + (np.clip(1 - (xx + yy) / (1.6 * S), 0, 1) * 26)[..., None]
        self.card_bg = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")
        r = int(S * 0.05)
        self.card_mask = Image.new("L", (S, S), 0)
        ImageDraw.Draw(self.card_mask).rounded_rectangle((0, 0, S - 1, S - 1), r, fill=255)
        border = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        ImageDraw.Draw(border).rounded_rectangle((0, 0, S - 1, S - 1), r, outline=(255, 255, 255, 46), width=max(2, S // 220))
        self.card_bg.alpha_composite(border)
        sh = Image.new("L", (S + 80, S + 80), 0)
        ImageDraw.Draw(sh).rounded_rectangle((40, 40, S + 40, S + 40), r, fill=150)
        self.shadow = sh.filter(ImageFilter.GaussianBlur(S * 0.03))
        cs = self.cs = int(S * 0.19)
        if sc.cover is not None:
            th = ImageOps.fit(sc.cover, (cs, cs))
        else:
            g = np.linspace(0, 1, cs)
            m = (g[:, None] + g[None, :]) / 2
            arr = np.array(sc.acc, np.float32) * (1 - m[..., None]) + np.array(sc.acc2 if sc.s.accent2 else mix(sc.acc, (0, 0, 0), 0.5), np.float32) * m[..., None]
            th = Image.fromarray(arr.astype(np.uint8))
            d = ImageDraw.Draw(th)
            d.ellipse((cs * 0.28, cs * 0.55, cs * 0.5, cs * 0.77), fill=(255, 255, 255))
            d.rectangle((cs * 0.47, cs * 0.2, cs * 0.52, cs * 0.66), fill=(255, 255, 255))
            d.polygon([(cs * 0.52, cs * 0.2), (cs * 0.72, cs * 0.3), (cs * 0.52, cs * 0.38)], fill=(255, 255, 255))
        th = th.convert("RGBA")
        mk = Image.new("L", (cs, cs), 0)
        ImageDraw.Draw(mk).rounded_rectangle((0, 0, cs - 1, cs - 1), int(cs * 0.12), fill=255)
        th.putalpha(mk)
        self.thumb = th

    def _title_rows(self):
        sc = self.sc
        W, H = sc.W, sc.H
        text = (sc.s.title or "LYRICS").upper()
        fsz = int(H * 0.30)
        f = font_for(text, fsz)
        unit = text + "   "
        uw = f.getlength(unit)
        k = int(W * 2.6 / max(1, uw)) + 2
        m = Image.new("L", (int(uw * k) + 20, int(fsz * 1.35)), 0)
        ImageDraw.Draw(m).text((10, m.height / 2), unit * k, font=f, fill=0, stroke_width=max(2, int(fsz * 0.02)), stroke_fill=255, anchor="lm")
        self.row_mask, self.row_uw = m.point(lambda v: int(v * 0.16)), uw
        self.row_ys = [H * 0.14, H * 0.40, H * 0.66, H * 0.92]

    # ---------- player card
    def _wrap(self, ln, size):
        key = (id(ln), size)
        r = self.lay_cache.get(key)
        if r is None:
            r = self.lay_cache[key] = wrap_line([w for w, _, _ in ln.words], load_font(size), self.S - 2 * self.pad, "left",
                                                getlen=lambda w, s=size: font_for(w, s).getlength(w))
        return r

    def _draw_line(self, d, ln, rows, y, size, alpha, t, hl):
        lh = int(size * 1.28)
        for r, row in enumerate(rows):
            for wi, x in row:
                w, s, _ = ln.words[wi]
                a = alpha if (not hl or t >= s) else alpha * 0.55
                d.text((self.pad + x, y + r * lh), w, font=font_for(w, size), fill=(255, 255, 255, int(255 * a)))

    def _controls(self, d, y, kick):
        S, acc = self.S, self.sc.acc_light
        r = int(S * 0.034)
        xs = [int(S * f) for f in (0.12, 0.31, 0.5, 0.69, 0.88)]
        w = (235, 235, 240, 255)
        # shuffle
        x = xs[0]
        d.line([(x - r, y - r * 0.6), (x + r, y + r * 0.6)], fill=acc + (255,), width=max(2, r // 5))
        d.line([(x - r, y + r * 0.6), (x + r, y - r * 0.6)], fill=acc + (255,), width=max(2, r // 5))
        d.polygon([(x + r, y - r * 0.6), (x + r * 0.45, y - r * 0.95), (x + r * 0.45, y - r * 0.25)], fill=acc + (255,))
        d.polygon([(x + r, y + r * 0.6), (x + r * 0.45, y + r * 0.25), (x + r * 0.45, y + r * 0.95)], fill=acc + (255,))
        # prev / next
        x = xs[1]
        d.polygon([(x + r * 0.7, y - r * 0.8), (x + r * 0.7, y + r * 0.8), (x - r * 0.5, y)], fill=w)
        d.rectangle((x - r * 0.9, y - r * 0.8, x - r * 0.65, y + r * 0.8), fill=w)
        x = xs[3]
        d.polygon([(x - r * 0.7, y - r * 0.8), (x - r * 0.7, y + r * 0.8), (x + r * 0.5, y)], fill=w)
        d.rectangle((x + r * 0.65, y - r * 0.8, x + r * 0.9, y + r * 0.8), fill=w)
        # play / pause (pulses with the beat)
        x, R = xs[2], r * 1.55 * (1 + 0.07 * kick)
        d.ellipse((x - R, y - R, x + R, y + R), fill=(255, 255, 255, 255))
        d.rectangle((x - R * 0.34, y - R * 0.38, x - R * 0.1, y + R * 0.38), fill=(18, 18, 22, 255))
        d.rectangle((x + R * 0.1, y - R * 0.38, x + R * 0.34, y + R * 0.38), fill=(18, 18, 22, 255))
        # repeat
        x = xs[4]
        d.rounded_rectangle((x - r, y - r * 0.55, x + r, y + r * 0.55), int(r * 0.4), outline=acc + (255,), width=max(2, r // 5))
        d.polygon([(x + r * 0.2, y - r * 0.95), (x + r * 0.2, y - r * 0.15), (x + r * 0.75, y - r * 0.55)], fill=acc + (255,))

    def _card(self, t, ts, kick):
        sc, S, pad = self.sc, self.S, self.pad
        card = self.card_bg.copy()
        d = ImageDraw.Draw(card)
        cs, flip = self.cs, sc.s.cover_left
        card.alpha_composite(self.thumb, (pad if flip else S - pad - cs, pad))
        gap = int(S * 0.04)
        tx = pad + cs + gap if flip else pad
        tw = S - 2 * pad - cs - gap
        title = sc.s.title or "Now Playing"
        size = int(S * 0.078)
        while size > 12 and font_for(title, size).getlength(title) > tw:
            size = int(size * 0.93)
        d.text((tx, pad + cs * 0.16), "NOW PLAYING", font=load_font(max(10, int(S * 0.027))), fill=sc.acc_light + (255,), anchor="ls")
        d.text((tx, pad + cs * 0.24), title, font=font_for(title, size), fill=(255, 255, 255, 255))
        if sc.s.artist:
            d.text((tx, pad + cs * 0.24 + size * 1.25), sc.s.artist, font=load_font(int(S * 0.044)), fill=(190, 190, 202, 255))

        # lyrics - fade in / fade out, one line at a time
        lay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        i = sc._cur(t)
        ln = sc.lines[i]
        u = t - ln.start
        nxt = sc.lines[i + 1] if i + 1 < len(sc.lines) else None
        prv = sc.lines[i - 1] if i > 0 else None
        fs = int(S * 0.084)
        rows = self._wrap(ln, fs)
        if len(rows) > 3:
            fs = int(S * 0.066); rows = self._wrap(ln, fs)
        lh = int(fs * 1.28)
        yc = (S * 0.30 + S * 0.70) / 2
        a_in = ease(u / 0.3)
        out_gap = nxt is not None and nxt.start - ln.end > 0.8
        a_out = 1 - ease((t - (ln.end + 0.2)) / 0.3) if (t > ln.end + 0.2 and (out_gap or nxt is None)) else 1.0
        a = a_in * a_out
        slide = (1 - ease(u / 0.35)) * lh * 0.4
        top = yc - len(rows) * lh / 2 + slide
        self._draw_line(ld, ln, rows, top, fs, a, t, True)
        sfs = int(fs * 0.8)
        if prv is not None:
            pr = self._wrap(prv, sfs)
            self._draw_line(ld, prv, pr, top - gap - len(pr) * int(sfs * 1.28) - 6, sfs, 0.32 * (1 - ease(u / 0.5)) * a_out, t, False)
        if nxt is not None and a_out > 0.2:
            nr = self._wrap(nxt, sfs)
            self._draw_line(ld, nxt, nr, top + len(rows) * lh + gap * 0.6, sfs, (0.20 + 0.14 * ease(u / 0.5)) * a_out, t, False)
        if a_out < 0.15 and nxt is not None:                         # instrumental gap: pulsing dots
            for k in range(3):
                p = 0.5 + 0.5 * math.sin(t * 5 - k * 0.8)
                r = S * 0.014 * (0.7 + 0.6 * p)
                ld.ellipse((pad + k * S * 0.05, yc - r, pad + k * S * 0.05 + 2 * r, yc + r), fill=(255, 255, 255, int(120 + 120 * p)))
        card.alpha_composite(lay)

        # progress + controls
        py = int(S * 0.797)
        x0, x1 = pad, S - pad
        frac = min(1, max(0, ts / sc.clip_len))
        d.rounded_rectangle((x0, py, x1, py + max(4, S // 90)), 3, fill=(255, 255, 255, 70))
        d.rounded_rectangle((x0, py, x0 + max(6, (x1 - x0) * frac), py + max(4, S // 90)), 3, fill=(255, 255, 255, 255))
        kx = x0 + (x1 - x0) * frac
        d.ellipse((kx - S * 0.012, py + S * 0.005 - S * 0.012, kx + S * 0.012, py + S * 0.005 + S * 0.012), fill=(255, 255, 255, 255))
        tf = load_font(max(10, int(S * 0.03)))
        d.text((x0, py + S * 0.03), mmss(t), font=tf, fill=(190, 190, 200, 255))
        d.text((x1, py + S * 0.03), mmss(sc.t0 + sc.clip_len), font=tf, fill=(190, 190, 200, 255), anchor="ra")
        self._controls(d, int(S * 0.918), kick)
        card.putalpha(self.card_mask)
        return card

    # ---------- frame
    def frame(self, t, ts, hype=1.0, n=0):
        sc = self.sc
        W, H, base = sc.W, sc.H, sc.base
        ev, kick = sc._e(t)
        img = self.bg.copy()
        layer = Image.new("L", (W, H), 0)
        for r, y in enumerate(self.row_ys):                             # slow-motion title lines
            off = (t * H * 0.035) % self.row_uw
            x = -off if r % 2 == 0 else -self.row_uw + off
            img.paste(sc.acc_light, (int(x), int(y - self.row_mask.height / 2), int(x) + self.row_mask.width,
                                     int(y - self.row_mask.height / 2) + self.row_mask.height), self.row_mask)
        for (x, y, r, sp, ph, c) in self.orbs:                          # bokeh
            sprite = self.orb_sprites[(int(r), c)]
            ox = (x + math.sin(t * sp + ph) * H * 0.3 + t * H * 0.02 * (1 if c else -1)) % (W + 2 * r) - r
            oy = y + math.cos(t * sp * 0.8 + ph) * H * 0.12
            img.paste(sprite, (int(ox - r), int(oy - r)), sprite)
        sw = self.sweep
        sx = (t * W * 0.11) % (W * 1.5) - W * 0.4
        img.paste(sc.acc_light, (int(sx), int(H / 2 - sw.height / 2), int(sx) + sw.width, int(H / 2 - sw.height / 2) + sw.height), sw)
        sc.mg.draw(img, t, ev, kick, sc.beat_times, sc.beat_str, sc.s.mg, center=(W / 2, H / 2))
        # spectrum wings
        b = sc.bands_at(t)
        wing = self.px - int(W * 0.02)
        if wing > H * 0.3:
            nb = max(14, int((wing - W * 0.04) / (H * 0.07)))
            gapx = 3
            bw = (wing - W * 0.04 - gapx * nb) / nb
            for side in (0, 1):
                x_off = int(W * 0.04) if side == 0 else self.px + self.S + int(W * 0.02)
                ov = Image.new("RGBA", (wing, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
                for k in range(nb):
                    hh = max(4, float(b[min(NB - 1, int(k * NB / nb))]) * H * 0.42)
                    xx = k * (bw + gapx) if side == 0 else (nb - 1 - k) * (bw + gapx)
                    od.rounded_rectangle((xx, H / 2 - hh / 2, xx + bw, H / 2 + hh / 2), bw / 2, fill=sc.acc_light + (150,))
                img.paste(ov, (x_off, 0), ov)
        sc.bold.rings(img, t, self.rst, hype, 0.5)
        img.paste(sc.acc, (0, 0), self.halo_lv[min(5, int(ev * 5.99))])
        # player
        sh = self.shadow
        img.paste((0, 0, 0), (self.px - 40, self.py - 40 + int(self.S * 0.03), self.px - 40 + sh.width, self.py - 40 + int(self.S * 0.03) + sh.height), sh)
        card = self._card(t, ts, kick)
        img.paste(card, (self.px, self.py), card)
        zoom = 1.0 + 0.012 * math.sin(t * 0.4) + 0.02 * kick * hype
        img = sc.fx.camera(img, zoom, 0, 0, 0, (8, 8, 10))
        glitch = 0.5 * kick if hype > 1.2 else 0.0
        return sc.fx.post(img, n=n, rgb=min(6, int(base * 0.004 * (1 + 2 * kick) * hype)) if hype > 1.2 else 0,
                          glitch=glitch, vig=0.5, bloom=0.5, scan=glitch > 0.3, seed=n)
