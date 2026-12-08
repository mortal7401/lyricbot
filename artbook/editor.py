"""ArtScene - an open paper artbook: LEFT page = hand-written lyrics, RIGHT page = the music video
painted stroke by stroke. Implements the same interface as render.Scene so render_video can render it
(parallel chunks, cancel/resume, SFX, outro) unchanged."""
import math, os
from bisect import bisect_right

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

import fontlib
from analysis import analyze, vibe_from
from common import (audio_duration, ease, load_hand, mix, set_fonts, wrap_line)
from fx import Fx
from sfx import INTRO_THUMPS, PACKS, suggest_pack
from story import Story, circ
from . import painter, scenes

TYPOGRAPHY = {                       # preset -> preferred fonts (first one installed wins)
    "handwritten": ["Ink Free", "Segoe Print", "Comic Relief"],
    "vintage": ["Cardo Bold", "Georgia Bold", "Crimson Bold"],
    "editorial": ["Crimson Bold", "Georgia Bold", "Cardo Bold"],
    "minimal": ["Poppins Light", "Bahnschrift", "Poppins Bold"],
    "calligraphy": ["Segoe Script", "Brush Script", "Gabriola", "Crimson Bold"],
    "typewriter": ["Anonymous Pro"],
    "serif": ["Cardo Bold", "Crimson Bold"],
    "cinematic": ["Anton", "Fira Black", "Archivo Black"],
}
LEVEL = {"low": 0.5, "med": 1.0, "high": 1.6}
KEEP = {"low": 0.45, "med": 0.25, "high": 0.08}           # how much of the original face survives the paint
PAPER_TONE = {"low": (247, 243, 233), "med": (243, 236, 221), "high": (234, 224, 202)}
ORIGINS = [(0.5, 0.5), (0.1, 0.9), (0.9, 0.1), (0.5, 0.0), (0.0, 0.5), (0.95, 0.9)]


class _Page:        # what Story needs from its parent scene
    pass


def pick_font(preset, custom=None):
    lib = fontlib.library()
    if custom and custom in lib:
        return custom
    for n in TYPOGRAPHY.get(preset, TYPOGRAPHY["handwritten"]):
        if n in lib:
            return n
    return next(iter(lib), None)


def hook_candidates(lines, an, clip, n=3):
    ca, cb = clip
    idx = [i for i, l in enumerate(lines) if l.start >= ca - 0.01 and l.end <= cb + 0.01 and not an.li[i]["adlib"]]
    sc = lambda i: an.li[i]["energy"] + 0.5 * an.li[i]["peak"] + 0.3 * an.li[i]["kdens"] + 0.25 * min(an.li[i]["repeat"] - 1, 3) / 3
    out = []
    for i in sorted(idx, key=sc, reverse=True):
        if all(abs(i - j) > 1 for j in out):
            out.append(i)
        if len(out) >= n:
            break
    return out


class ArtScene:
    def __init__(self, lines, audio_path, style, feats, info, frames_dir, opts):
        s = self.s = style
        o = self.o = dict(paint="watercolor", typo="handwritten", portrait="med", paper="med", brush="med",
                          shot_seed=0, brand="ARJVX", hook_idx=0, split=0.42, fscale=1.0, lscale=1.0, ink=1.0,
                          anim=1.0, hl=None, custom_font=None)
        o.update(opts or {})
        self.lines, self.info, self.frames_dir = lines, info, frames_dir
        self.starts = [l.start for l in lines]
        W, H = self.W, self.H = s.size
        self.base = min(W, H)
        dur = audio_duration(audio_path)
        a, b = s.clip if s.clip else (0.0, dur)
        a, b = max(0.0, a), min(dur, b)
        self.t0, self.clip_len = a, b - a
        self.theme = "artbook"
        self.fx = Fx(W, H)
        self.an = analyze(audio_path, lines, (a, b), True, feats)
        self.env, self.kick = self.an.env, self.an.kick
        self.beat_times, self.beat_str = self.an.beat_times, self.an.beat_str
        vb = vibe_from(feats, "\n".join(" ".join(w for w, _, _ in l.words) for l in lines))
        self.vibe = vb
        self.sfx_pack = s.sfx_pack if s.sfx_pack in PACKS else (suggest_pack(vb["vibes"], 1) or [("paper",)])[0][0]
        self.font_choice = pick_font(o["typo"], o["custom_font"])
        lib = fontlib.library()
        set_fonts(None, lib[self.font_choice]["path"] if self.font_choice in lib else None)

        # hook: the strongest (or the manually chosen) chorus line drives the beat-cut montage
        cands = hook_candidates(lines, self.an, (a, b), 3)
        self.hook_candidates = cands
        self.hook_win = None
        if cands:
            i = cands[o["hook_idx"] % len(cands)]
            ha, hb = lines[i].start - 0.05, lines[i].end + 0.3
            j = i
            while hb - ha < 5.0 and j + 1 < len(lines) and lines[j + 1].end <= b:
                j += 1; hb = lines[j].end + 0.3
            self.hook_win = (max(a, ha), min(b, ha + 9.0, hb))
        self.hook = None                                           # no teaser: the hook is inside the film
        self.pre_hook = 0.0
        self.pre_intro = 3.4 if s.intro else 0.0
        self.pre = self.pre_intro
        self.outro_len = 3.4 if s.outro else 0.0
        self.post_start = self.pre + self.clip_len
        self.total = self.post_start + self.outro_len

        # ---- geometry of the open book
        m, top = int(W * 0.035), int(H * 0.035)
        bw, bh = W - 2 * m, H - 2 * top
        gut = max(4, int(W * 0.012))
        lw = int((bw - gut) * o["split"])
        rw = bw - gut - lw
        self.lx, self.ly, self.lw, self.lh = m, top, lw, bh
        self.rx, self.ry, self.rw, self.rh = m + lw + gut, top, rw, bh
        pad = int(rw * 0.07)
        self.pad, self.pw, self.ph = pad, rw - 2 * pad, bh - 2 * pad

        # ---- lyric page (reuses the hand-writing engine)
        hl = tuple(o["hl"]) if o["hl"] else tuple(s.accent)
        P = _Page()
        P.W, P.H, P.base, P.lines, P.an, P.env = lw, bh, min(lw, bh), lines, self.an, self.an.env
        P.acc, P.s, P.clip_len, P.t0, P.fx = hl, s, self.clip_len, self.t0, None
        P.ruled, P.fscale, P.lscale, P.ink_alpha, P.anim_speed = False, o["fscale"] * 1.6, o["lscale"], o["ink"], o["anim"]
        P.paper_rgb = PAPER_TONE[o["paper"]]
        self.story = Story(P)

        self._build_book(o)
        self.nframes = len([f for f in os.listdir(frames_dir) if f.endswith(".jpg")])
        self.src_cache, self.styled_cache = {}, {}
        self.shots = scenes.plan_shots(info, self.an, (a, b), self.hook_win, self.beat_times, vb["vibes"], o["shot_seed"])
        self.shot_starts = [x["a"] for x in self.shots]
        base_pal = [mix(hl, (255, 255, 255), 0.35), (96, 128, 176), (176, 96, 88), (104, 150, 112), (176, 140, 80)]
        self.palette = base_pal
        self._strokes = [self._stroke_mask(int(self.pw * 0.9), max(14, int(self.ph * 0.035)), k) for k in range(3)]
        self._intro_assets()
        self._final = None

    # ---------- static artwork
    def _build_book(self, o):
        W, H = self.W, self.H
        desk = painter.paper_tex(W, H, 21, (40, 35, 31), 1.7).copy()
        shadow = Image.new("L", (W, H), 0)
        ImageDraw.Draw(shadow).rectangle((self.lx - 2, self.ly + 6, self.rx + self.rw + 2, self.ly + self.lh + 14), fill=170)
        desk.paste((0, 0, 0), (0, 0), shadow.filter(ImageFilter.GaussianBlur(max(6, W // 60))))
        tone = PAPER_TONE[o["paper"]]
        amt = LEVEL[o["paper"]]
        self.right_paper = painter.paper_tex(self.rw, self.rh, 6, tone, amt)
        desk.paste(painter.paper_tex(self.lw, self.lh, 5, tone, amt), (self.lx, self.ly))
        desk.paste(self.right_paper, (self.rx, self.ry))
        d = ImageDraw.Draw(desk)
        for k in range(4):                                         # stacked page edges
            c = 226 - 12 * k
            d.line((self.lx - k, self.ly + self.lh + k, self.lx - k, self.ly + k), fill=(c, c - 6, c - 18))
            d.line((self.rx + self.rw + k, self.ly + k, self.rx + self.rw + k, self.ly + self.lh + k), fill=(c, c - 6, c - 18))
            d.line((self.lx, self.ly + self.lh + k, self.rx + self.rw, self.ly + self.lh + k), fill=(c - 8, c - 14, c - 26))
        self.book_blank = desk
        g = max(8, int(self.lw * 0.16))
        ramp = np.linspace(0, 1, g) ** 1.8
        sh_l = np.ones((self.lh, self.lw), np.float32); sh_l[:, -g:] = 1 - 0.46 * ramp[None, :]
        sh_r = np.ones((self.rh, self.rw), np.float32); sh_r[:, :g] = 1 - 0.46 * ramp[::-1][None, :]
        self.shade_l = Image.fromarray((sh_l * 255).astype(np.uint8), "L").convert("RGB")
        self.shade_r = Image.fromarray((sh_r * 255).astype(np.uint8), "L").convert("RGB")
        self.grain_p = painter.grain_mult(self.pw, self.ph, 9, LEVEL[o["paper"]])
        # masking-tape corners on the painting
        tape = Image.new("RGBA", (int(self.pw * 0.22), int(self.pw * 0.07)), (225, 212, 170, 150))
        self.tape = tape.rotate(-28, expand=True, resample=Image.BILINEAR)

    def _stroke_mask(self, w, h, seed):
        rng = np.random.RandomState(seed + 100)
        m = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(m)
        xs = np.linspace(0, w, 40)
        ys = h / 2 + np.sin(xs / w * 6 + seed) * h * 0.18
        th = np.sin(np.linspace(0.05, np.pi - 0.05, 40)) ** 0.6 * h * 0.5
        d.polygon(list(zip(xs, ys - th)) + list(zip(xs[::-1], (ys + th)[::-1])), fill=200)
        for _ in range(int(h * 0.7)):                                 # dry-brush bristles
            y = rng.randint(0, h); x0 = rng.randint(0, w // 2)
            d.line((x0, y, x0 + rng.randint(w // 5, w // 2), y), fill=0, width=1)
        return m.filter(ImageFilter.GaussianBlur(1.1))

    def _intro_assets(self):
        W, H, base = self.W, self.H, self.base
        self.dark = painter.paper_tex(W, H, 31, (30, 28, 26), 1.9)
        f1, f2 = load_hand(int(base * 0.15)), load_hand(int(base * 0.052))
        m = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(m)
        fs1 = int(base * 0.15)
        while fs1 > 20 and load_hand(fs1).getlength("HEADPHONES") > W * 0.88:
            fs1 = int(fs1 * 0.93)
        d.text((W / 2, H * 0.57), "USE", font=load_hand(fs1), fill=255, anchor="mm")
        d.text((W / 2, H * 0.57 + fs1 * 1.05), "HEADPHONES", font=load_hand(fs1), fill=255, anchor="mm")
        d.text((W / 2, H * 0.78), "for the full experience", font=f2, fill=255, anchor="mm")
        self.intro_mask = m.filter(ImageFilter.GaussianBlur(0.6))
        self.intro_field = painter.reveal_field(W, H, 11, (0.5, 0.62))
        self.out_field = painter.reveal_field(W, H, 13, (0.5, 0.5))
        fb = load_hand(int(base * 0.20))
        mo = Image.new("L", (self.rw, self.rh), 0)
        d = ImageDraw.Draw(mo)
        brand = (self.o["brand"] or "ARJVX")[:14]
        fsz = int(base * 0.20)
        while fsz > 20 and load_hand(fsz).getlength(brand) > self.rw * 0.86:
            fsz = int(fsz * 0.92)
        d.text((self.rw / 2, self.rh * 0.46), brand, font=load_hand(fsz), fill=255, anchor="mm")
        sub = (self.s.title or "").upper()[:26]
        if sub:
            d.text((self.rw / 2, self.rh * 0.46 + fsz * 0.9), f"- {sub} -", font=load_hand(int(base * 0.045)), fill=255, anchor="mm")
        self.brand_mask = mo.filter(ImageFilter.GaussianBlur(0.6))
        self.brand_field = painter.reveal_field(self.rw, self.rh, 17, (0.5, 0.5))

    # ---------- source frames + painting
    def _src(self, t):
        idx = min(self.nframes, max(1, int(t * 12) + 1))
        im = self.src_cache.get(idx)
        if im is None:
            if len(self.src_cache) > 10:
                self.src_cache.pop(next(iter(self.src_cache)))
            im = self.src_cache[idx] = Image.open(os.path.join(self.frames_dir, f"f{idx:05d}.jpg")).convert("RGB")
        return idx, im

    def _cx(self, shot, src_t):
        if "cx" not in shot:
            shot["cx"] = scenes.focus_x(self.info, shot["src"], 1.5)
            if "cy" not in shot:
                shot["cy"] = 0.5
            try:
                idx = min(self.nframes, max(1, int(shot["src"] * 12) + 1))
                fc = scenes.try_face_x(os.path.join(self.frames_dir, f"f{idx:05d}.jpg"))
                if fc:
                    shot["cx"], shot["cy"] = fc[0], min(0.62, max(0.38, fc[1]))
            except Exception:
                pass
        return shot["cx"] + 0.04 * math.sin((src_t - shot["src"]) * 0.8)

    def _painted(self, si, u):
        shot = self.shots[si]
        src_t = shot["src"] + max(0.0, u)
        idx, im = self._src(src_t)
        key = (si, idx)
        r = self.styled_cache.get(key)
        if r is not None:
            return r
        fw, fh = im.size
        pw, ph = self.pw, self.ph
        if shot["layout"] == "wide":
            hh = min(ph, int(pw * fh / fw))
            crop = im.resize((pw, hh), Image.BILINEAR)
        else:
            cx = self._cx(shot, src_t)
            ch = fh / shot["zoom"]
            cw = min(fw, ch * pw / ph)
            x0 = min(max(cx * fw - cw / 2, 0), fw - cw)
            y0 = min(max(shot.get("cy", 0.5) * fh - ch / 2, 0), fh - ch)
            crop = im.resize((pw, ph), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
        out = painter.stylize(crop, self.o["paint"], KEEP[self.o["portrait"]])
        if len(self.styled_cache) > 18:
            self.styled_cache.pop(next(iter(self.styled_cache)))
        self.styled_cache[key] = out
        return out

    def _right_page(self, ts, song_t, n):
        pw, ph = self.pw, self.ph
        si = max(0, bisect_right(self.shot_starts, ts) - 1)
        shot = self.shots[si]
        u = ts - shot["a"]
        tr = 0.95 if shot["kind"] == "follow" else 0.35
        paper = self.right_paper.crop((self.pad, self.pad, self.pad + pw, self.pad + ph))
        cur = self._painted(si, u)
        full = Image.new("RGB", (pw, ph), (0, 0, 0))
        paper_c = paper
        if shot["layout"] == "wide":
            full = paper.copy(); full.paste(cur, (0, (ph - cur.height) // 2))
        else:
            full = cur
        if u < tr:
            if si > 0:
                pv = self.shots[si - 1]
                prev_i = self._painted(si - 1, pv["b"] - pv["a"] - 0.05)
                pfull = paper.copy() if pv["layout"] == "wide" else prev_i
                if pv["layout"] == "wide":
                    pfull.paste(prev_i, (0, (ph - prev_i.height) // 2))
            else:
                pfull = paper
            field = painter.reveal_field(pw, ph, si % 5 + 1, ORIGINS[si % len(ORIGINS)])
            full = Image.composite(full, pfull, painter.reveal_mask(field, ease(u / tr)))
        full = ImageChops.multiply(full, self.grain_p)
        pal = self.palette[self.an.li[self._cur(song_t)]["section"] % len(self.palette)]
        full = ImageChops.multiply(full, Image.new("RGB", full.size, mix((255, 255, 255), pal, 0.10)))
        # beat-synced brush strokes
        bt = self.beat_times
        k = bisect_right(bt, song_t)
        inten = {"low": 0.14, "med": 0.24, "high": 0.38}[self.o["brush"]]
        for j in range(max(0, k - 3), k):
            age = song_t - bt[j]
            if age > 0.7:
                continue
            a = inten * (1 - age / 0.7) ** 1.5 * min(1.0, self.beat_str[j] * 1.5)
            m = self._strokes[j % 3]
            y = int(((j * 37) % 100) / 100 * (ph - m.height))
            x = int(((j * 53) % 100) / 100 * (pw - m.width))
            full.paste(mix(pal, (30, 30, 36), 0.25), (x, y), m.point(lambda v, a=a: int(v * a)))
        page = self.right_paper.copy()
        mask = painter.deckle(pw, ph, 4, 14)
        dx, dy = ((n // 5) * 7 % 3) - 1, ((n // 5) * 5 % 3) - 1         # hand-drawn "boil"
        page.paste(full, (self.pad + dx, self.pad + dy), mask)
        page.paste(self.tape, (self.pad - 12, self.pad - 18), self.tape)
        page.paste(self.tape.transpose(Image.FLIP_LEFT_RIGHT), (self.pad + pw - self.tape.width + 12, self.pad - 18), self.tape.transpose(Image.FLIP_LEFT_RIGHT))
        return ImageChops.multiply(page, self.shade_r)

    def _cur(self, t):
        return max(0, bisect_right(self.starts, t) - 1)

    # ---------- the open book
    def _book(self, ts, song_t, n):
        book = self.book_blank.copy()
        left = ImageChops.multiply(self.story.raw_frame(song_t, ts), self.shade_l)
        book.paste(left, (self.lx, self.ly))
        book.paste(self._right_page(ts, song_t, n), (self.rx, self.ry))
        return book

    def _post(self, img, n, t, bloom=0.12, vig=0.42):
        img = self.fx.camera(img, 1.012 + 0.012 * math.sin(t * 0.3), math.sin(t * 0.21) * self.base * 0.004,
                             math.cos(t * 0.17) * self.base * 0.004, 0.0, (40, 35, 31))
        return self.fx.post(img, n=n, vig=vig, bloom=bloom)

    # ---------- intro: dark textured paper, ink-spread handwriting, sketched headphones
    def _headphones(self, p):
        W, H, base = self.W, self.H, self.base
        dl = Image.new("L", (2 * W, 2 * H), 0)
        dd = ImageDraw.Draw(dl)
        R = base * 0.2
        cx, cy = W / 2, H * 0.34
        cup = lambda sx: [(sx * 0.8 + dx, -0.05 + dy) for dx, dy in ((-0.14, -0.1), (0.14, -0.1), (0.14, 0.5), (-0.14, 0.5), (-0.14, -0.1))]
        self.story.stroke(dd, [circ(0, 0, 0.8, math.radians(185), math.radians(355), 30)] + [cup(-1), cup(1)],
                          cx * 2, cy * 2, R * 2, p, max(3, int(base * 0.006)) * 2, 2.0)
        return dl.reduce(2)

    def _intro(self, t, n):
        W, H = self.W, self.H
        dur = self.pre_intro
        img = self.dark.copy()
        pt = ease((t - 0.5) / 1.7)
        text = ImageChops.multiply(self.intro_mask, painter.reveal_mask(self.intro_field, pt))
        img.paste((236, 230, 214), (0, 0), text)
        hp = self._headphones(ease(t / 1.6))
        img.paste((226, 218, 200), (0, 0), hp)
        for th in INTRO_THUMPS:                                     # ink drops pulse with the heartbeat
            a = math.exp(-((t - th) / 0.12) ** 2)
            if a > 0.05:
                r = self.base * (0.05 + 0.05 * a)
                ov = Image.new("L", (W, H), 0)
                ImageDraw.Draw(ov).ellipse((W / 2 - r, H * 0.34 - r * 0.2, W / 2 + r, H * 0.34 + r * 0.2 + r), outline=int(120 * a), width=3)
                img.paste((200, 190, 170), (0, 0), ov)
        if t < 0.8:
            img = Image.blend(Image.new("RGB", (W, H), (0, 0, 0)), img, ease(t / 0.8))
        if t > dur - 0.5:
            if self._final is None:
                pass
            first = self._book(0.0, self.t0, n)
            img = Image.blend(img, first, ease((t - (dur - 0.5)) / 0.5))
        return self._post(img, n, t, bloom=0.2, vig=0.6)

    # ---------- outro: the painting dissolves into paper, signature appears
    def _outro(self, t, n):
        W, H = self.W, self.H
        dur = self.outro_len
        if self._final is None:
            self._final = self._book(self.clip_len, self.t0 + self.clip_len - 0.04, n)
        p = ease(t / 1.8)
        blank = self.book_blank.copy()
        img = Image.composite(blank, self._final, painter.reveal_mask(self.out_field, p))
        bp = ease((t - 0.7) / 1.5)
        if bp > 0:
            m = ImageChops.multiply(self.brand_mask, painter.reveal_mask(self.brand_field, bp))
            ink = Image.new("RGB", m.size, (40, 36, 40))
            img.paste(ink, (self.rx, self.ry), m)
        f = ease((t - (dur - 0.9)) / 0.9)
        if f > 0:
            img = Image.blend(img, Image.new("RGB", (W, H), (12, 10, 9)), f)
        return self._post(img, n, t + 40, bloom=0.1, vig=0.5)

    # ---------- render.py interface
    def frame(self, t, n=None):
        n = int(t * self.s.fps) if n is None else n
        if self.outro_len > 0 and t >= self.post_start:
            return self._outro(min(t - self.post_start, self.outro_len), n)
        if t < self.pre_intro:
            return self._intro(t, n)
        ts = t - self.pre_intro
        return self._post(self._book(ts, self.t0 + ts, n), n, t)

    def preview_times(self):
        out = [self.pre_intro * 0.8] if self.pre_intro else []
        out += [self.pre + self.clip_len * f for f in (0.18, 0.5, 0.82)]
        if self.hook_win:
            out.append(self.pre + (self.hook_win[0] - self.t0) + 0.6)
        if self.outro_len:
            out.append(self.post_start + self.outro_len * 0.55)
        return out
