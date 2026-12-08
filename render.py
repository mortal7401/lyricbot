"""Lyric reel engine v4 - Scene (card / bold / story / wide player), hook teaser, cinematic intro,
outro, font selection, chunked rendering (cancel + resume)."""
import glob, hashlib, json, math, os, random, shutil, subprocess
from bisect import bisect_right
from dataclasses import asdict

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

import fontlib
from analysis import NB, analyze, analyze_audio, vibe_from
from common import (Cancelled, Line, Style, audio_duration, ease, extract_cover, ffmpeg_exe,  # noqa: F401
                    fit_font, font_for, glow_sprite, load_display, load_font, mix, mmss,
                    perspective_coeffs, set_fonts, wrap_line)
import palettes
from fx import Fx
from mg import MotionGraphics
from persp import Persp
from sfx import INTRO_THUMPS, PACKS, build_outro, build_preroll, suggest_pack
from shots import Bold
from story import Story
from wide import Wide

CODE_VERSION = "v6"
CHUNK_SECONDS = 5


class Scene:
    def __init__(self, lines, audio_path, style, feats=None):
        s = self.s = style
        self.lines = lines
        self.starts = [l.start for l in lines]
        W, H = self.W, self.H = s.size
        base = self.base = min(W, H)
        dur = audio_duration(audio_path)
        a, b = s.clip if s.clip else (0.0, dur)
        a, b = max(0.0, a), min(dur, b)
        if b - a < 1:
            raise ValueError("clip is too short")
        self.t0, self.clip_len = a, b - a
        self.theme = s.theme if s.theme in ("card", "bold", "story", "wide", "persp") else "card"
        self.fx = Fx(W, H)
        feats = feats or analyze_audio(audio_path, s.reactive)
        self.an = analyze(audio_path, lines, (a, b), s.reactive, feats)
        self.env, self.kick = self.an.env, self.an.kick
        self.beat_times, self.beat_str = self.an.beat_times, self.an.beat_str

        # ---- font choice (AI "auto" = pick by the song's vibe)
        lib = fontlib.library()
        choice = s.font
        vb = vibe_from(feats, "\n".join(" ".join(w for w, _, _ in l.words) for l in lines))
        self.vibe = vb
        self.sfx_pack = s.sfx_pack if s.sfx_pack in PACKS else (suggest_pack(vb["vibes"], 1) or [("cinematic",)])[0][0]
        if choice in (None, "", "auto"):
            sug = fontlib.suggest(vb["vibes"], 1, kinds=("display", "serif", "mono"))
            choice = sug[0][0] if sug else "Anton"
        self.font_choice = choice
        disp = hand = None
        if choice in lib:
            if lib[choice]["kind"] == "hand":
                hand = lib[choice]["path"]
            else:
                disp = lib[choice]["path"]
        set_fonts(disp, hand)

        self.hook = self.an.hook if (s.hook and self.theme != "story") else None
        self.pre_hook = (self.hook[1] - self.hook[0]) if self.hook else 0.0
        self.pre_intro = (3.2 if self.theme == "story" else 3.6) if s.intro else 0.0
        self.pre = self.pre_hook + self.pre_intro
        self.outro_len = 3.4 if s.outro else 0.0
        self.post_start = self.pre + self.clip_len
        self.total = self.post_start + self.outro_len

        self.acc = s.accent
        self.acc2 = s.accent2 or s.accent
        self.acc_light = mix(self.acc, (255, 255, 255), 0.45)
        white = self.white = (255, 255, 255)

        portrait = H >= W
        self.portrait = portrait
        self.fs = int(base * (0.075 if portrait else 0.08))
        self.font = load_font(self.fs)
        self.small = load_font(max(12, int(base * 0.034)))
        self.sfont = load_font(max(12, int(base * 0.045)))
        self.lh = int(self.fs * 1.38)
        self.gap = int(self.fs * 0.55)
        self.margin = int(W * 0.055)
        self.cw = W - 2 * self.margin
        self.chh = int(H * (0.62 if portrait else 0.66))
        self.ctop = int(H * (0.17 if portrait else 0.16))
        self.pad = int(self.cw * 0.07)
        self.inner_w = self.cw - 2 * self.pad
        self._rowcache = {}
        card_a, card_b = mix(self.acc, (0, 0, 0), 0.30), mix(self.acc2, (0, 0, 0), 0.38)
        if s.grad:
            g0, g1 = s.grad[0], s.grad[-1]
            card_a = mix(g0, (0, 0, 0), 0.35 + 0.4 * palettes.lum(g0))
            card_b = mix(g1, (0, 0, 0), 0.35 + 0.4 * palettes.lum(g1))
        mid = mix(card_a, card_b, 0.5)
        self.dim_future = mix(mid, (0, 0, 0), 0.45)
        self.dim_past = mix(white, mid, 0.55)
        g = np.linspace(0, 1, self.chh)[:, None, None]
        arr = np.repeat(np.array(card_a) * (1 - g) + np.array(card_b) * g, self.cw, axis=1).astype(np.uint8)
        self.card_base = Image.fromarray(arr, "RGB").convert("RGBA")
        self.card_mask = Image.new("L", (self.cw, self.chh), 0)
        ImageDraw.Draw(self.card_mask).rounded_rectangle((0, 0, self.cw - 1, self.chh - 1), int(base * 0.045), fill=255)

        self.thumb = None
        self.cover = None
        self.bg = self._make_bg(s.bg_image)
        rnd = random.Random(7)
        c1, c2 = mix(self.acc, white, 0.25), mix(self.acc2 if s.accent2 else self.acc, white, 0.5)
        self.sprites = {(r, ci, lv): glow_sprite(r, col, sc_)
                        for r in (4, 9, 18) for ci, col in enumerate((c1, c2)) for lv, sc_ in enumerate((0.45, 0.75, 1.0))}
        self.parts = [dict(x=rnd.random() * W, y=rnd.random() * H, sp=rnd.uniform(18, 70), r=rnd.choice((4, 4, 9, 9, 18)),
                           ph=rnd.random() * 6.28, amp=rnd.uniform(10, 40), fr=rnd.uniform(0.3, 1.1),
                           c=rnd.randint(0, 1), b=rnd.random() * 0.9) for _ in range(70)]
        self.mg = MotionGraphics(W, H, self.acc, self.acc2, self.acc_light)
        self.bold = Bold(self) if self.theme in ("card", "bold", "wide", "persp") else None
        self.wide = Wide(self) if self.theme == "wide" else None
        self.persp = Persp(self) if self.theme == "persp" else None
        self.story = Story(self) if self.theme == "story" else None
        self.hookr = self.wide or self.persp or self.bold
        self._leak = glow_sprite(int(base * 0.6), self.acc, 0.5)

    # ---------- helpers
    def _make_bg(self, img_path):
        W, H = self.W, self.H
        if img_path and os.path.exists(img_path):
            try:
                im = Image.open(img_path).convert("RGB")
                self.cover = im
                sz = int(self.base * 0.085)
                self.thumb = ImageOps.fit(im, (sz, sz))
                bgi = ImageOps.fit(im, (W, H))
                bgi = bgi.resize((max(8, W // 4), max(8, H // 4))).filter(ImageFilter.GaussianBlur(7)).resize((W, H), Image.BILINEAR)
                bgi = Image.blend(bgi, Image.new("RGB", (W, H), (0, 0, 0)), 0.6)
                return Image.blend(bgi, Image.new("RGB", (W, H), mix((0, 0, 0), self.acc, 0.5)), 0.18)
            except Exception:
                self.thumb = self.cover = None
        if self.s.grad:
            return palettes.gradient_image(W, H, list(self.s.grad), palettes.auto_scrim(self.s.grad))
        top_c, bot_c = (10, 10, 12), mix((10, 10, 12), self.acc2, 0.35)
        g = np.linspace(0, 1, H)[:, None, None]
        return Image.fromarray(np.repeat(np.array(top_c) * (1 - g) + np.array(bot_c) * g, W, axis=1).astype(np.uint8), "RGB")

    def _e(self, song_t):
        if not self.s.reactive:
            return 0.3, 0.0
        i = min(max(int(song_t * 100), 0), len(self.env) - 1)
        return float(self.env[i]), float(self.kick[i])

    def bands_at(self, t):
        if not self.s.reactive:
            return np.full(NB, 0.3, np.float32)
        b = self.an.bands
        return b[min(max(int(t * 50), 0), len(b) - 1)]

    def _cur(self, t):
        return max(0, bisect_right(self.starts, t) - 1)

    def _rows(self, line, font, maxw):
        key = (id(line), font.size, int(maxw))
        r = self._rowcache.get(key)
        if r is None:
            sz = font.size
            r = self._rowcache[key] = wrap_line([w for w, _, _ in line.words], font, maxw,
                                                getlen=lambda w: font_for(w, sz).getlength(w))
        return r

    def _particles(self, img, t, ev):
        W, H = self.W, self.H
        for p in self.parts:
            y = (p["y"] - p["sp"] * t) % (H + 40) - 20
            x = p["x"] + math.sin(t * p["fr"] + p["ph"]) * p["amp"]
            sp = self.sprites[(p["r"], p["c"], min(2, int(ev * 2.2 + p["b"])))]
            img.paste(sp, (int(x) - p["r"], int(y) - p["r"]), sp)

    def _base_with(self, t, ev):
        img = self.bg.copy()
        self._particles(img, t, ev)
        return img

    def _chrome(self, img, ts, song_t, bar_y, fg=(255, 255, 255), dim=(170, 170, 178), track=(70, 70, 75)):
        W, H, base = self.W, self.H, self.base
        dd = ImageDraw.Draw(img)
        x, y = self.margin, int(H * 0.04)
        if self.thumb is not None:
            img.paste(self.thumb, (x, y))
            x += self.thumb.width + int(base * 0.02)
        dd.text((x, y), (self.s.title or "LYRICS")[:40], font=self.small, fill=fg)
        sub = self.s.artist or ("LYRICS" if self.s.title else "")
        if sub:
            dd.text((x, y + int(base * 0.045)), sub[:40], font=self.small, fill=dim)
        bw = self.cw
        dd.rounded_rectangle((self.margin, bar_y, self.margin + bw, bar_y + 6), 3, fill=track)
        frac = min(1, max(0, ts / self.clip_len))
        dd.rounded_rectangle((self.margin, bar_y, self.margin + max(6, int(bw * frac)), bar_y + 6), 3, fill=fg)
        dd.text((self.margin, bar_y + 16), mmss(song_t), font=self.small, fill=dim)
        end = mmss(self.t0 + self.clip_len)
        dd.text((self.margin + bw - self.small.getlength(end), bar_y + 16), end, font=self.small, fill=dim)

    # ---------- cinematic intro (card / bold / wide)
    @staticmethod
    def _track(d, text, cx, cy, font, track, fill):
        ws = [font.getlength(ch) for ch in text]
        x = cx - (sum(ws) + track * (len(text) - 1)) / 2
        for ch, w in zip(text, ws):
            d.text((x, cy), ch, font=font, fill=fill, anchor="lm")
            x += w + track

    def _letterbox(self, img, h):
        if h >= 1:
            d = ImageDraw.Draw(img)
            d.rectangle((0, 0, self.W, h), fill=(0, 0, 0))
            d.rectangle((0, self.H - h, self.W, self.H), fill=(0, 0, 0))

    def _intro_cine(self, t, n):
        W, H, base = self.W, self.H, self.base
        dur = self.pre_intro
        ev = 0.3 + 0.5 * ease(t / dur)
        pulse = sum(math.exp(-((t - th) / 0.08) ** 2) for th in INTRO_THUMPS)
        img = self._base_with(t + self.pre_hook, ev)
        self.mg.draw(img, t, ev, kick, [], [], min(1, self.s.mg))
        fade = ease(t / 0.9)
        if fade < 1:
            img = Image.blend(Image.new("RGB", (W, H), (0, 0, 0)), img, 0.12 + 0.88 * fade)
        p = (t - 0.1) / 2.4                                              # warm light leak sweeping through
        if 0 < p < 1:
            r = self._leak.width // 2
            lk = self._leak.copy()
            lk.putalpha(lk.getchannel("A").point(lambda v, a=math.sin(math.pi * p) * 0.8: int(v * a)))
            img.paste(lk, (int(-W * 0.3 + W * 1.4 * p - r), int(H * 0.45 - r)), lk)
        cx, cy = W / 2, H * (0.40 if H >= W else 0.40)
        R = base * 0.15 * (1 + 0.06 * pulse)
        lw = max(3, int(R * 0.16))
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        pr = ease(t / 1.0)
        d.arc((cx - R, cy - R, cx + R, cy + R), 180, 180 + 180 * pr, fill=(255, 255, 255, 255), width=lw)
        if pr > 0.55:
            q = ease((pr - 0.55) / 0.45)
            cwid, chh = R * 0.52 * q, R * 1.0 * q
            for sx in (-1, 1):
                x = cx + sx * R
                d.rounded_rectangle((x - cwid / 2, cy - chh * 0.1, x + cwid / 2, cy + chh * 0.9), radius=max(2, cwid * 0.35),
                                    fill=self.acc + (255,), outline=(255, 255, 255, 255), width=max(2, lw // 2))
        for k in range(3):                                               # heartbeat rings
            pp = (t * 0.9 + k / 3) % 1
            rr = R * (0.9 + 0.95 * pp)
            d.ellipse((cx - rr, cy - rr + R * 0.25, cx + rr, cy + rr + R * 0.25),
                      outline=self.acc + (int(110 * (1 - pp) * fade),), width=max(2, lw // 3))
        g = layer.resize((max(8, W // 4), max(8, H // 4))).filter(ImageFilter.GaussianBlur(4)).resize((W, H), Image.BILINEAR)
        img.paste(g, (0, 0), g)
        img.paste(layer, (0, 0), layer)
        sp, fs_ = ease((t - 0.35) / 0.9), 1 - ease((t - 1.2) / 0.8)      # anamorphic streak
        L = int(W * 0.95 * sp)
        if L > 4 and fs_ > 0:
            hh = max(3, int(base * 0.007))
            a = ((1 - np.abs(np.linspace(-1, 1, L))) ** 2 * 255 * fs_).astype(np.uint8)
            img.paste(self.acc_light, (int(cx - L / 2), int(cy - hh / 2), int(cx - L / 2) + L, int(cy - hh / 2) + hh),
                      Image.fromarray(np.tile(a, (hh, 1)), "L"))
        tl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        td = ImageDraw.Draw(tl)
        ty = cy + R * 1.9
        a1 = ease((t - 0.9) / 0.8) * (1 - ease((t - (dur - 0.4)) / 0.4))
        f1 = load_display(int(base * 0.052))
        self._track(td, "USE HEADPHONES", cx, ty, f1, base * (0.05 - 0.03 * ease((t - 0.9) / 1.4)), (255, 255, 255, int(255 * a1)))
        a2 = ease((t - 1.6) / 0.7) * (1 - ease((t - (dur - 0.4)) / 0.4))
        self._track(td, "FOR THE BEST EXPERIENCE", cx, ty + f1.size * 1.2, load_font(max(10, int(base * 0.026))),
                    base * 0.012, (200, 200, 212, int(230 * a2)))
        a3 = ease((t - 2.2) / 0.7) * (1 - ease((t - (dur - 0.4)) / 0.4))
        if self.s.title:
            self._track(td, self.s.title.upper()[:30], cx, ty + f1.size * 2.5, load_display(int(base * 0.04)), base * 0.02,
                        self.acc_light + (int(255 * a3),))
            if self.s.artist:
                self._track(td, self.s.artist.upper()[:30], cx, ty + f1.size * 3.4, load_font(max(10, int(base * 0.026))),
                            base * 0.014, (170, 170, 182, int(220 * a3)))
        img.paste(tl, (0, 0), tl)
        self._letterbox(img, int(H * 0.10 * ease(t / 0.6)))
        img = self.fx.camera(img, 1.0 + 0.06 * (t / dur), 0, 0, 0, (0, 0, 0))
        flash = ease((t - (dur - 0.12)) / 0.12) * 0.85 if t > dur - 0.12 else 0.0
        return self.fx.post(img, n=n, flash=flash, vig=0.65, bloom=0.55)

    def _intro_frame(self, t, n):
        if self.theme == "story":
            return self.story.intro(t, self.pre_intro)
        return self._intro_cine(t, n)

    # ---------- outro (end card + slow fade)
    def _outro_frame(self, t, n):
        dur = self.outro_len
        if self.theme == "story":
            return self.story.outro(t, dur)
        W, H, base = self.W, self.H, self.base
        img = self._song_frame(self.t0 + self.clip_len - 0.04, self.clip_len, n)
        p = ease(t / dur)
        img = Image.blend(img, Image.new("RGB", (W, H), (0, 0, 0)), 0.2 + 0.55 * p)
        sm = img.resize((max(8, W // 6), max(8, H // 6)), Image.BILINEAR).resize((W, H), Image.BILINEAR)
        img = Image.blend(img, sm, min(1.0, p * 1.3))
        img = self.fx.camera(img, 1.0 + 0.07 * p, 0, 0, 0, (0, 0, 0))
        tl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        td = ImageDraw.Draw(tl)
        a = ease((t - 0.5) / 0.8) * (1 - ease((t - (dur - 0.9)) / 0.7))
        cx, cy = W / 2, H * 0.47
        title = (self.s.title or "THANK YOU").upper()[:30]
        f = load_display(int(base * 0.07))
        self._track(td, title, cx, cy, f, base * (0.03 - 0.012 * ease((t - 0.5) / 1.6)), (255, 255, 255, int(255 * a)))
        L = int(W * 0.30 * ease((t - 0.8) / 0.8))
        if L > 2:
            td.line((cx - L / 2, cy + f.size * 0.9, cx + L / 2, cy + f.size * 0.9), fill=self.acc_light + (int(230 * a),), width=max(2, int(base * 0.004)))
        if self.s.artist:
            self._track(td, self.s.artist.upper()[:30], cx, cy + f.size * 1.6, load_font(max(10, int(base * 0.032))),
                        base * 0.018, (190, 190, 202, int(230 * a)))
        img.paste(tl, (0, 0), tl)
        self._letterbox(img, int(H * 0.10 * ease(t / 0.5)))
        f_out = ease((t - (dur - 0.9)) / 0.9)
        if f_out > 0:
            img = Image.blend(img, Image.new("RGB", (W, H), (0, 0, 0)), f_out)
        return self.fx.post(img, n=n, vig=0.6, bloom=0.3)

    # ---------- card
    def _card(self, img, song_t, kick):
        W, H = self.W, self.H
        i = self._cur(song_t)
        n = len(self.lines)
        hs = lambda j: len(self._rows(self.lines[j], self.font, self.inner_w)) * self.lh
        since = song_t - self.lines[i].start
        shift = (hs(i - 1) + self.gap) * (1 - ease(since / 0.35)) if i > 0 else 0
        anchor = self.chh * 0.36 + shift
        card = self.card_base.copy()
        d = ImageDraw.Draw(card)
        for j in range(max(0, i - 2), min(n, i + 4)):
            off = -sum(hs(k) + self.gap for k in range(j, i)) if j < i else sum(hs(k) + self.gap for k in range(i, j))
            y0 = anchor + off
            if y0 > self.chh or y0 + hs(j) < 0:
                continue
            ln = self.lines[j]
            for r, row in enumerate(self._rows(ln, self.font, self.inner_w)):
                y = y0 + r * self.lh
                for wi, x in row:
                    w, s_, _ = ln.words[wi]
                    col = self.dim_past if j < i else self.dim_future if j > i else \
                        mix(self.dim_future, self.white, max(0, min(1, (song_t - s_) / 0.15)))
                    d.text((self.pad + x, y), w, font=font_for(w, self.fs), fill=col + (255,))
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        layer.paste(card, (self.margin, self.ctop), self.card_mask)
        tilt = 0.00010 * math.sin(song_t * 0.55)
        layer = layer.transform((W, H), Image.PERSPECTIVE, perspective_coeffs(W, H, tilt, 1 + 0.018 * kick), Image.BILINEAR)
        img.paste(layer, (0, 0), layer)

    def _card_frame(self, song_t, ts, n):
        i = self._cur(song_t)
        ln = self.lines[i]
        nxt = self.lines[i + 1].start if i + 1 < len(self.lines) else 1e9
        if self.bold.plan[i]["insert"] and ln.start - 0.02 <= song_t <= min(ln.end + 0.25, nxt):
            return self.bold.frame(song_t, ts, 1.0, n)                   # hook cut-scene
        ev, kick = self._e(song_t)
        img = self._base_with(song_t, ev)
        self.mg.draw(img, song_t, ev, kick, self.beat_times, self.beat_str, self.s.mg)
        dk = self.bold.styles["dark"]
        self.bold.rings(img, song_t, dk, 0.8)
        if self.portrait:
            self.bold.bars(img, song_t, dk)
        self._card(img, song_t, kick)
        self._chrome(img, ts, song_t, self.ctop + self.chh + int(self.H * 0.04))
        u = song_t - ln.start
        flash, glitch = 0.0, 0.0
        if i > 0 and self.bold.plan[i - 1]["insert"] and 0 <= song_t - min(self.lines[i - 1].end + 0.25, ln.start) < 0.1:
            flash = 0.45
        if self.an.li[i]["sec_first"] and 0 <= u < 0.16:
            glitch, flash = 0.7, max(flash, 0.3 * (1 - u / 0.16))
        img = self.fx.camera(img, 1.0 + 0.02 * kick + (0.04 * math.exp(-u / 0.12) if glitch else 0), 0, 0, 0, (10, 10, 12))
        return self.fx.post(img, n=n, rgb=int(round(self.base * 0.003 * (1 + kick))) if glitch else 0,
                            glitch=glitch, flash=flash, vig=0.45, seed=n, bloom=0.35)

    # ---------- public
    def _song_frame(self, song_t, ts, n):
        if self.theme == "story":
            return self.story.frame(song_t, ts, n)
        if self.theme == "bold":
            return self.bold.frame(song_t, ts, 1.0, n)
        if self.theme == "wide":
            return self.wide.frame(song_t, ts, 1.0, n)
        if self.theme == "persp":
            return self.persp.frame(song_t, ts, 1.0, n)
        return self._card_frame(song_t, ts, n)

    def frame(self, t, n=None):
        n = int(t * self.s.fps) if n is None else n
        if t >= self.post_start and self.outro_len > 0:
            return self._outro_frame(min(t - self.post_start, self.outro_len), n)
        if t < self.pre_hook:
            ts = (self.hook[0] - self.t0) + t
            img = self.hookr.frame(self.hook[0] + t, ts, 1.5, n)
            r = self.pre_hook - 0.12
            if t > r:
                img = Image.blend(img, Image.new("RGB", img.size, (255, 255, 255)), min(1.0, (t - r) / 0.12))
            return img
        t2 = t - self.pre_hook
        if t2 < self.pre_intro:
            return self._intro_frame(t2, n)
        ts = t2 - self.pre_intro
        return self._song_frame(self.t0 + ts, ts, n)

    def preview_times(self):
        out = [self.pre_hook * 0.55] if self.pre_hook else []
        if self.pre_intro:
            out.append(self.pre_hook + self.pre_intro * 0.78)
        out += [self.pre + self.clip_len * f for f in (0.2, 0.5, 0.8)]
        if self.outro_len:
            out.append(self.post_start + self.outro_len * 0.55)
        return out


# ---------------- video ----------------
def _signature(scene):
    data = json.dumps([CODE_VERSION, asdict(scene.s), [l.words for l in scene.lines], scene.total, scene.font_choice, getattr(scene, "sfx_pack", "")], default=str)
    return hashlib.md5(data.encode()).hexdigest()


_SCENE = _COUNTER = _STOP = None


def _enc_cmd(W, H, fps, crf, out, threads=2):
    return [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
            "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-threads", str(threads),
            "-crf", str(crf), "-pix_fmt", "yuv420p", "-r", str(fps), out]


def _render_chunk(job):
    """Render one 5 s chunk (runs in the main process or in a forked worker)."""
    ci, f0, f1, part, final = job
    scene, counter, cancel_ev = _SCENE, _COUNTER, _STOP
    s = scene.s
    W, H, fps = scene.W, scene.H, s.fps
    proc = subprocess.Popen(_enc_cmd(W, H, fps, s.crf, part), stdin=subprocess.PIPE)
    try:
        for n in range(f0, f1):
            if cancel_ev.is_set():
                raise Cancelled()
            proc.stdin.write(scene.frame(n / fps, n).tobytes())
            with counter.get_lock():
                counter.value += 1
        proc.stdin.close()
        proc.wait()
        if proc.returncode != 0:
            raise RuntimeError("ffmpeg failed while encoding")
        os.replace(part, final)
        return ci
    except BaseException:
        try: proc.kill()
        except Exception: pass
        try: os.remove(part)
        except Exception: pass
        raise


def render_video(scene, audio_path, out_path, workdir, progress=None, cancel=None):
    """Chunked + parallel render. Finished 5 s chunks are kept so Resume continues after a cancel.
    Uses every CPU core (set RENDER_WORKERS to override) on Linux/macOS; sequential on Windows."""
    global _SCENE, _COUNTER, _STOP
    import multiprocessing as mp, threading as _th
    s = scene.s
    fps = s.fps
    total = int(scene.total * fps)
    cf = fps * CHUNK_SECONDS
    n_chunks = math.ceil(total / cf)
    cdir = os.path.join(workdir, "chunks")
    os.makedirs(cdir, exist_ok=True)
    sig, sigf = _signature(scene), os.path.join(cdir, "sig.txt")
    if not (os.path.exists(sigf) and open(sigf).read() == sig):
        for f in glob.glob(os.path.join(cdir, "*")):
            os.remove(f)
        open(sigf, "w").write(sig)

    skipped, todo = 0, []
    for ci in range(n_chunks):
        f0, f1 = ci * cf, min(total, (ci + 1) * cf)
        final = os.path.join(cdir, f"c{ci:04d}.mp4")
        if os.path.exists(final):
            skipped += f1 - f0
        else:
            todo.append((ci, f0, f1, os.path.join(cdir, f"c{ci:04d}.part.mp4"), final))
    if progress:
        progress(skipped, total, skipped)

    workers = int(os.getenv("RENDER_WORKERS", "0") or 0) or (os.cpu_count() or 1)
    workers = max(1, min(workers, 8, len(todo) or 1))
    can_fork = "fork" in mp.get_all_start_methods() and os.name != "nt"
    _SCENE = scene
    if workers > 1 and can_fork:
        ctx = mp.get_context("fork")
        counter, stop = ctx.Value("i", 0), ctx.Event()
        _COUNTER, _STOP = counter, stop                      # inherited by the forked workers
        pool = ctx.Pool(workers)
        res = pool.map_async(_render_chunk, todo, chunksize=1)
        try:
            while not res.ready():
                if cancel is not None and cancel.is_set():
                    stop.set()
                if progress:
                    progress(skipped + counter.value, total, skipped)
                res.wait(0.25)
            pool.close()
            try:
                res.get()
            except Cancelled:
                raise
            except Exception as e:
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                raise
        except BaseException:
            pool.terminate()
            for f in glob.glob(os.path.join(cdir, "*.part.mp4")):
                try: os.remove(f)
                except Exception: pass
            raise
        finally:
            pool.join()
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        if progress:
            progress(total, total, skipped)
    else:
        class _C:                                           # thread-safe counter shim for the sequential path
            def __init__(self): self.value, self._l = 0, _th.Lock()
            def get_lock(self): return self._l
        counter = _COUNTER = _C()
        _STOP = cancel if cancel is not None else _th.Event()
        for t in todo:
            _render_chunk(t)
            if progress:
                progress(skipped + counter.value, total, skipped)

    lst = os.path.join(cdir, "list.txt")
    with open(lst, "w") as fh:
        for ci in range(n_chunks):
            fh.write("file '" + os.path.join(cdir, f"c{ci:04d}.mp4").replace("\\", "/") + "'\n")
    # ----- audio: [intro/hook pre-roll] + song + [outro tail]
    inputs, first = [], 0.0
    if scene.pre > 0:
        wav = os.path.join(workdir, "pre.wav")
        _, first = build_preroll(audio_path, wav, scene.hook, scene.pre_intro, scene.t0, scene.clip_len, s.sfx, scene.sfx_pack)
        inputs.append(["-i", wav])
    inputs.append(["-ss", f"{scene.t0 + first:.3f}", "-t", f"{max(0.1, scene.clip_len - first):.3f}", "-i", audio_path])
    if scene.outro_len > 0:
        post = os.path.join(workdir, "post.wav")
        build_outro(audio_path, scene.t0 + scene.clip_len, post, scene.outro_len, s.sfx, scene.sfx_pack)
        inputs.append(["-i", post])
    fmt = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
    chain = "".join(f"[{k + 1}:a]{fmt}[a{k}];" for k in range(len(inputs)))
    chain += "".join(f"[a{k}]" for k in range(len(inputs)))
    chain += f"concat=n={len(inputs)}:v=0:a=1,afade=t=out:st={max(0, scene.total - 1.0):.2f}:d=1.0[a]"
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst]
    for inp in inputs:
        cmd += inp
    cmd += ["-filter_complex", chain, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-t", f"{scene.total:.3f}", "-movflags", "+faststart", out_path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg mux failed: " + r.stderr[-300:])
    shutil.rmtree(cdir, ignore_errors=True)
    return out_path


def shrink_video(path, max_mb=48.0):
    """Re-encode with a higher CRF until the file fits Telegram's 50 MB bot limit."""
    for crf in (26, 29, 32, 35):
        if os.path.getsize(path) / 1e6 <= max_mb:
            return True
        tmp = path + ".tmp.mp4"
        r = subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", path, "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", str(crf), "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", tmp],
                           capture_output=True)
        if r.returncode == 0:
            os.replace(tmp, path)
    return os.path.getsize(path) / 1e6 <= max_mb
