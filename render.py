"""Lyric reel engine v2: card / pop themes, headphone intro, beat-reactive,
chunked rendering (cancel + resume), cover art, clip, previews."""
import glob, hashlib, json, math, os, random, re, shutil, subprocess
from bisect import bisect_right
from dataclasses import dataclass, asdict
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

INTRO_SECONDS = 3.2
CHUNK_SECONDS = 5


class Cancelled(Exception):
    pass


@dataclass
class Line:
    words: list            # [(word, start, end)]

    @property
    def start(self): return self.words[0][1]
    @property
    def end(self): return self.words[-1][2]


@dataclass
class Style:
    accent: tuple = (255, 40, 60)
    accent2: tuple = None
    size: tuple = (720, 1280)
    fps: int = 24
    theme: str = "card"          # card | pop
    intro: bool = True
    reactive: bool = True
    clip: tuple = None           # (start_sec, end_sec) of the song
    title: str = ""
    artist: str = ""
    bg_image: str = None
    crf: int = 23


# ---------------- ffmpeg / audio ----------------
def ffmpeg_exe():
    p = shutil.which("ffmpeg")
    if p:
        return p
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def audio_duration(path):
    r = subprocess.run([ffmpeg_exe(), "-i", path], capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", r.stderr)
    if not m:
        raise RuntimeError("Could not read audio duration")
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def extract_cover(audio_path, out_path):
    """Embedded album art -> out_path (jpg). Returns True on success."""
    try:
        r = subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", audio_path,
                            "-an", "-frames:v", "1", out_path], capture_output=True)
        return r.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 1000
    except Exception:
        return False


def load_energy(audio_path):
    """100 Hz loudness envelope + 'kick' (sudden rises) for beat-reactive visuals."""
    r = subprocess.run([ffmpeg_exe(), "-v", "error", "-i", audio_path, "-f", "s16le",
                        "-ac", "1", "-ar", "8000", "-"], capture_output=True)
    x = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    hop = 80
    n = len(x) // hop
    if n < 20:
        return np.zeros(20, np.float32), np.zeros(20, np.float32)
    rms = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(axis=1))
    e = np.clip(rms / (np.percentile(rms, 95) + 1e-6), 0, 1.2)
    env = np.zeros_like(e)
    v = 0.0
    for i in range(n):
        v += (e[i] - v) * (0.5 if e[i] > v else 0.06)
        env[i] = v
    ma = np.convolve(env, np.ones(50) / 50, mode="same")
    kick = np.clip((env - ma) * 4.0, 0, 1)
    return np.clip(env, 0, 1), kick


# ---------------- fonts / helpers ----------------
def find_font():
    env = os.getenv("FONT_PATH")
    if env and os.path.exists(env):
        return env
    for p in ["fonts/*.ttf", "/usr/share/fonts/**/NotoSansDevanagari-Bold.ttf",
              "/usr/share/fonts/**/NotoSans-Bold.ttf", "C:/Windows/Fonts/NirmalaB.ttf",
              "C:/Windows/Fonts/mangalb.ttf", "C:/Windows/Fonts/arialbd.ttf",
              "/usr/share/fonts/**/DejaVuSans-Bold.ttf"]:
        hits = glob.glob(p, recursive=True)
        if hits:
            return hits[0]
    return None


@lru_cache(maxsize=64)
def load_font(size):
    p = find_font()
    try:
        return ImageFont.truetype(p, size) if p else ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default()


def fit_font(text, maxw, size, minsize=10):
    while size > minsize:
        f = load_font(size)
        if f.getlength(text) <= maxw:
            return f
        size = int(size * 0.92)
    return load_font(minsize)


def mix(a, b, t):
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def ease(p):
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


def mmss(s):
    s = max(0, int(s))
    return f"{s // 60}:{s % 60:02d}"


def glow_sprite(r, color, scale):
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    a = np.clip(1 - np.sqrt(xx ** 2 + yy ** 2) / r, 0, 1) ** 2 * scale
    arr = np.zeros((2 * r + 1, 2 * r + 1, 4), np.uint8)
    arr[..., :3] = color
    arr[..., 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def wrap_line(line, font, maxw):
    space = font.getlength(" ")
    rows, cur, x = [], [], 0.0
    for i, (w, _, _) in enumerate(line.words):
        wl = font.getlength(w)
        if cur and x + wl > maxw:
            rows.append(cur); cur, x = [], 0.0
        cur.append((i, x, wl)); x += wl + space
    if cur:
        rows.append(cur)
    out = []
    for row in rows:
        total = row[-1][1] + row[-1][2]
        off = (maxw - total) / 2
        out.append([(i, x + off) for i, x, _ in row])
    return out


def perspective_coeffs(W, H, g, s):
    """Tilt (g) + scale (s) about the image centre, as PIL PERSPECTIVE coeffs."""
    cx, cy = W / 2, H / 2
    D0 = s * (1 - g * cx)
    k = s * (1 - g * cx) - 1
    return ((1 + cx * s * g) / D0, 0, cx * k / D0,
            cy * s * g / D0, 1 / D0, cy * k / D0,
            g / (1 - g * cx), 0)


# ---------------- scene ----------------
class Scene:
    def __init__(self, lines, audio_path, style):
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
        self.intro = INTRO_SECONDS if s.intro else 0.0
        self.total = self.intro + self.clip_len

        self.acc = s.accent
        self.acc2 = s.accent2 or s.accent
        self.acc_light = mix(self.acc, (255, 255, 255), 0.45)
        white = self.white = (255, 255, 255)

        self.env, self.kick = load_energy(audio_path) if s.reactive else (None, None)

        # fonts / layout
        portrait = H >= W
        self.fs = int(base * (0.075 if portrait else 0.08))
        self.font = load_font(self.fs)
        self.small = load_font(max(12, int(base * 0.034)))
        self.lh = int(self.fs * 1.38)
        self.gap = int(self.fs * 0.55)
        self.margin = int(W * 0.055)
        self.cw = W - 2 * self.margin
        self.chh = int(H * (0.62 if portrait else 0.66))
        self.ctop = int(H * (0.17 if portrait else 0.16))
        self.pad = int(self.cw * 0.07)
        self.inner_w = self.cw - 2 * self.pad
        self.pfont = load_font(int(base * 0.105))
        self.sfont = load_font(max(12, int(base * 0.045)))
        self.plh = int(self.pfont.size * 1.3)
        self.pop_w = W * 0.86
        self.pop_pad = int(self.pfont.size * 0.25)
        self._rowcache, self._maskcache = {}, {}

        # colours
        card_a, card_b = mix(self.acc, (0, 0, 0), 0.30), mix(self.acc2, (0, 0, 0), 0.38)
        mid = mix(card_a, card_b, 0.5)
        self.dim_future = mix(mid, (0, 0, 0), 0.45)
        self.dim_past = mix(white, mid, 0.55)
        g = np.linspace(0, 1, self.chh)[:, None, None]
        arr = (np.array(card_a) * (1 - g) + np.array(card_b) * g)
        arr = np.repeat(arr, self.cw, axis=1).astype(np.uint8)
        self.card_base = Image.fromarray(arr, "RGB").convert("RGBA")
        self.card_mask = Image.new("L", (self.cw, self.chh), 0)
        ImageDraw.Draw(self.card_mask).rounded_rectangle(
            (0, 0, self.cw - 1, self.chh - 1), int(base * 0.045), fill=255)

        # background
        self.thumb = None
        self.bg = self._make_bg(s.bg_image)

        # particles
        rnd = random.Random(7)
        c1, c2 = mix(self.acc, white, 0.25), mix(self.acc2 if s.accent2 else self.acc, white, 0.5)
        self.sprites = {}
        for r in (4, 9, 18):
            for ci, col in enumerate((c1, c2)):
                for lv, sc in enumerate((0.45, 0.75, 1.0)):
                    self.sprites[(r, ci, lv)] = glow_sprite(r, col, sc)
        self.parts = [dict(x=rnd.random() * W, y=rnd.random() * H, sp=rnd.uniform(18, 70),
                           r=rnd.choice((4, 4, 9, 9, 18)), ph=rnd.random() * 6.28,
                           amp=rnd.uniform(10, 40), fr=rnd.uniform(0.3, 1.1),
                           c=rnd.randint(0, 1), b=rnd.random() * 0.9) for _ in range(70)]

    # ---- helpers
    def _make_bg(self, img_path):
        W, H = self.W, self.H
        if img_path and os.path.exists(img_path):
            try:
                im = Image.open(img_path).convert("RGB")
                sz = int(self.base * 0.085)
                self.thumb = ImageOps.fit(im, (sz, sz))
                bgi = ImageOps.fit(im, (W, H))
                small = bgi.resize((max(8, W // 4), max(8, H // 4)))
                bgi = small.filter(ImageFilter.GaussianBlur(7)).resize((W, H), Image.BILINEAR)
                bgi = Image.blend(bgi, Image.new("RGB", (W, H), (0, 0, 0)), 0.6)
                return Image.blend(bgi, Image.new("RGB", (W, H), mix((0, 0, 0), self.acc, 0.5)), 0.18)
            except Exception:
                self.thumb = None
        top_c, bot_c = (10, 10, 12), mix((10, 10, 12), self.acc2, 0.35)
        g = np.linspace(0, 1, H)[:, None, None]
        arr = np.array(top_c) * (1 - g) + np.array(bot_c) * g
        return Image.fromarray(np.repeat(arr, W, axis=1).astype(np.uint8), "RGB")

    def _e(self, song_t):
        if self.env is None:
            return 0.3, 0.0
        i = min(max(int(song_t * 100), 0), len(self.env) - 1)
        return float(self.env[i]), float(self.kick[i])

    def _cur(self, t):
        return max(0, bisect_right(self.starts, t) - 1)

    def _rows(self, line, font, maxw):
        key = (id(line), font.size, int(maxw))
        r = self._rowcache.get(key)
        if r is None:
            r = self._rowcache[key] = wrap_line(line, font, maxw)
        return r

    def _mask(self, w):
        m = self._maskcache.get(w)
        if m is None:
            wl = int(self.pfont.getlength(w))
            m = Image.new("L", (wl + 2 * self.pop_pad, self.plh), 0)
            ImageDraw.Draw(m).text((self.pop_pad, self.plh / 2), w, font=self.pfont, fill=255, anchor="lm")
            self._maskcache[w] = m
        return m

    # ---- layers
    def _base(self, t, ev):
        img = self.bg.copy()
        W, H = self.W, self.H
        for p in self.parts:
            y = (p["y"] - p["sp"] * t) % (H + 40) - 20
            x = p["x"] + math.sin(t * p["fr"] + p["ph"]) * p["amp"]
            lv = min(2, int(ev * 2.2 + p["b"]))
            sp = self.sprites[(p["r"], p["c"], lv)]
            img.paste(sp, (int(x) - p["r"], int(y) - p["r"]), sp)
        return img

    def _intro(self, img, t, ev, kick):
        W, H, base = self.W, self.H, self.base
        a = ease(t / 0.6)
        if t > self.intro - 0.5:
            a *= 1 - ease((t - (self.intro - 0.5)) / 0.5)
        A = int(255 * a)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        R = base * 0.17
        cx, cy = W / 2, H * (0.38 if H >= W else 0.36) + math.sin(t * 3) * R * 0.03
        lw = max(4, int(R * 0.17))
        for k in range(3):
            p = (t * 0.7 + k / 3) % 1
            rr = R * (0.9 + 0.95 * p)
            d.ellipse((cx - rr, cy - rr + R * 0.25, cx + rr, cy + rr + R * 0.25),
                      outline=self.acc + (int(130 * (1 - p) * a),), width=max(2, lw // 3))
        sc = 1 + 0.05 * kick
        Rr = R * sc
        d.arc((cx - Rr, cy - Rr, cx + Rr, cy + Rr), 180, 360, fill=(255, 255, 255, A), width=lw)
        cwid, chh = Rr * 0.52, Rr * 1.0
        for sx in (-1, 1):
            x = cx + sx * Rr
            d.rounded_rectangle((x - cwid / 2, cy - chh * 0.1, x + cwid / 2, cy + chh * 0.9),
                                radius=cwid * 0.35, fill=self.acc + (A,),
                                outline=(255, 255, 255, A), width=max(3, lw // 2))
        f1 = fit_font("USE HEADPHONES", W * 0.88, int(base * 0.085))
        d.text((W / 2, cy + R * 1.75), "USE HEADPHONES", font=f1, fill=(255, 255, 255, A), anchor="mm")
        d.text((W / 2, cy + R * 1.75 + f1.size * 1.15), "for the best experience",
               font=self.sfont, fill=(200, 200, 210, int(A * 0.9)), anchor="mm")
        if self.s.title:
            ft = fit_font(self.s.title, W * 0.86, int(base * 0.05))
            d.text((W / 2, cy + R * 1.75 + f1.size * 1.15 + self.sfont.size * 2.4), self.s.title,
                   font=ft, fill=self.acc_light + (int(A * 0.95),), anchor="mm")
        img.paste(layer, (0, 0), layer)

    def _chrome(self, img, ts, song_t, bar_y):
        W, H, base = self.W, self.H, self.base
        dd = ImageDraw.Draw(img)
        x = self.margin
        y = int(H * 0.04)
        if self.thumb is not None:
            img.paste(self.thumb, (x, y))
            x += self.thumb.width + int(base * 0.02)
        title = self.s.title or "LYRICS"
        sub = self.s.artist or ("LYRICS" if self.s.title else "")
        dd.text((x, y), title[:40], font=self.small, fill=(255, 255, 255))
        if sub:
            dd.text((x, y + int(base * 0.045)), sub[:40], font=self.small, fill=(170, 170, 178))
        bw = self.cw
        dd.rounded_rectangle((self.margin, bar_y, self.margin + bw, bar_y + 6), 3, fill=(70, 70, 75))
        frac = min(1, max(0, ts / self.clip_len))
        dd.rounded_rectangle((self.margin, bar_y, self.margin + max(6, int(bw * frac)), bar_y + 6), 3,
                             fill=(255, 255, 255))
        dd.text((self.margin, bar_y + 16), mmss(song_t), font=self.small, fill=(170, 170, 178))
        end = mmss(self.t0 + self.clip_len)
        dd.text((self.margin + bw - self.small.getlength(end), bar_y + 16), end,
                font=self.small, fill=(170, 170, 178))

    def _card(self, img, song_t, ev, kick):
        W, H = self.W, self.H
        i = self._cur(song_t)
        heights = None
        n = len(self.lines)
        hs = lambda j: len(self._rows(self.lines[j], self.font, self.inner_w)) * self.lh
        since = song_t - self.lines[i].start
        shift = (hs(i - 1) + self.gap) * (1 - ease(since / 0.35)) if i > 0 else 0
        anchor = self.chh * 0.36 + shift
        card = self.card_base.copy()
        d = ImageDraw.Draw(card)
        for j in range(max(0, i - 2), min(n, i + 4)):
            off = -sum(hs(k) + self.gap for k in range(j, i)) if j < i else \
                sum(hs(k) + self.gap for k in range(i, j))
            y0 = anchor + off
            if y0 > self.chh or y0 + hs(j) < 0:
                continue
            ln = self.lines[j]
            for r, row in enumerate(self._rows(ln, self.font, self.inner_w)):
                y = y0 + r * self.lh
                for wi, x in row:
                    w, s_, _ = ln.words[wi]
                    if j < i:
                        col = self.dim_past
                    elif j > i:
                        col = self.dim_future
                    else:
                        col = mix(self.dim_future, self.white, max(0, min(1, (song_t - s_) / 0.15)))
                    d.text((self.pad + x, y), w, font=self.font, fill=col + (255,))
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        layer.paste(card, (self.margin, self.ctop), self.card_mask)
        tilt = 0.00010 * math.sin(song_t * 0.55)
        layer = layer.transform((W, H), Image.PERSPECTIVE,
                                perspective_coeffs(W, H, tilt, 1 + 0.018 * kick), Image.BILINEAR)
        img.paste(layer, (0, 0), layer)

    def _pop(self, img, song_t, ev, kick):
        W, H, base = self.W, self.H, self.base
        i = self._cur(song_t)
        ln = self.lines[i]
        rows = self._rows(ln, self.pfont, self.pop_w)
        bh = len(rows) * self.plh
        y0 = H * 0.47 - bh / 2 - kick * base * 0.008
        left = (W - self.pop_w) / 2
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        glow = Image.new("L", (W, H), 0)
        for r, row in enumerate(rows):
            cy = y0 + r * self.plh + self.plh / 2
            for wi, x in row:
                w, s_, _ = ln.words[wi]
                m = self._mask(w)
                wl = m.width - 2 * self.pop_pad
                if song_t >= s_:
                    age = song_t - s_
                    sc = 1 + 0.30 * math.exp(-age / 0.12)
                    col = mix(self.white, self.acc_light, math.exp(-age / 0.25) * 0.9)
                else:
                    sc, col = 1.0, (105, 105, 118)
                mm_ = m if sc < 1.01 else m.resize((int(m.width * sc), int(m.height * sc)), Image.BILINEAR)
                px, py = int(left + x + wl / 2 - mm_.width / 2), int(cy - mm_.height / 2)
                box = (px, py, px + mm_.width, py + mm_.height)
                layer.paste(col + (255,), box, mm_)
                if song_t >= s_:
                    glow.paste(255, box, mm_)
        gt, gb = max(0, int(y0 - self.plh)), min(H, int(y0 + bh + self.plh))
        if gb > gt:
            g = glow.crop((0, gt, W, gb)).filter(ImageFilter.GaussianBlur(base * 0.016 * (1 + ev)))
            g = g.point(lambda v: int(v * 0.85))
            img.paste(self.acc, (0, gt, W, gb), g)
        img.paste(layer, (0, 0), layer)
        if i + 1 < len(self.lines):
            nxt = " ".join(w for w, _, _ in self.lines[i + 1].words)
            while self.sfont.getlength(nxt) > W * 0.88 and len(nxt) > 8:
                nxt = nxt[:-4].rstrip() + "…"
            ImageDraw.Draw(img).text((W / 2, y0 + bh + self.plh * 0.6), nxt, font=self.sfont,
                                     fill=(120, 120, 132), anchor="mm")

    # ---- public
    def frame(self, t):
        ts = t - self.intro
        song_t = self.t0 + max(ts, 0)
        ev, kick = self._e(song_t)
        img = self._base(t, ev)
        if ts < 0:
            self._intro(img, t, ev, kick)
            return img
        if self.s.theme == "pop":
            self._pop(img, song_t, ev, kick)
            bar_y = int(self.H * 0.90)
        else:
            self._card(img, song_t, ev, kick)
            bar_y = self.ctop + self.chh + int(self.H * 0.04)
        self._chrome(img, ts, song_t, bar_y)
        return img

    def still(self, ts):
        return self.frame(self.intro + ts)


# ---------------- video ----------------
def _signature(scene, lines):
    data = json.dumps([asdict(scene.s), [l.words for l in lines], scene.total], default=str)
    return hashlib.md5(data.encode()).hexdigest()


def render_video(scene, audio_path, out_path, workdir, progress=None, cancel=None):
    """Chunked render. Finished 5s chunks are kept, so after a cancel (or crash)
    pressing Start again resumes from the last finished chunk."""
    s = scene.s
    W, H, fps = scene.W, scene.H, s.fps
    total = int(scene.total * fps)
    cf = fps * CHUNK_SECONDS
    n_chunks = math.ceil(total / cf)
    cdir = os.path.join(workdir, "chunks")
    os.makedirs(cdir, exist_ok=True)
    sig, sigf = _signature(scene, scene.lines), os.path.join(cdir, "sig.txt")
    if not (os.path.exists(sigf) and open(sigf).read() == sig):
        for f in glob.glob(os.path.join(cdir, "*")):
            os.remove(f)
        open(sigf, "w").write(sig)

    done = skipped = 0
    for ci in range(n_chunks):
        f0, f1 = ci * cf, min(total, (ci + 1) * cf)
        final = os.path.join(cdir, f"c{ci:04d}.mp4")
        if os.path.exists(final):
            done += f1 - f0
            skipped += f1 - f0
            if progress:
                progress(done, total, skipped)
            continue
        part = os.path.join(cdir, f"c{ci:04d}.part.mp4")
        cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
               "-crf", str(s.crf), "-pix_fmt", "yuv420p", "-r", str(fps), part]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        try:
            for n in range(f0, f1):
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                proc.stdin.write(scene.frame(n / fps).tobytes())
                done += 1
                if progress:
                    progress(done, total, skipped)
            proc.stdin.close()
            proc.wait()
            if proc.returncode != 0:
                raise RuntimeError("ffmpeg failed while encoding")
            os.replace(part, final)
        except BaseException:
            try:
                proc.kill()
            except Exception:
                pass
            try:
                os.remove(part)
            except Exception:
                pass
            raise

    lst = os.path.join(cdir, "list.txt")
    with open(lst, "w") as fh:
        for ci in range(n_chunks):
            fh.write("file '" + os.path.join(cdir, f"c{ci:04d}.mp4").replace("\\", "/") + "'\n")
    af = []
    if scene.intro > 0:
        ms = int(scene.intro * 1000)
        af.append(f"adelay={ms}|{ms}")
    af.append(f"afade=t=out:st={max(0, scene.total - 1.2):.2f}:d=1.2")
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
           "-ss", f"{scene.t0:.3f}", "-t", f"{scene.clip_len:.3f}", "-i", audio_path,
           "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-af", ",".join(af),
           "-c:a", "aac", "-b:a", "192k", "-t", f"{scene.total:.3f}",
           "-movflags", "+faststart", out_path]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg mux failed: " + r.stderr[-300:])
    shutil.rmtree(cdir, ignore_errors=True)
    return out_path
