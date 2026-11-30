"""Lyric reel engine v3 - Scene (card / bold / story), hook teaser, headphone intro,
chunked rendering (cancel + resume)."""
import glob, hashlib, json, math, os, random, shutil, subprocess
from bisect import bisect_right
from dataclasses import asdict

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from analysis import NB, analyze
from common import (Cancelled, Line, Style, audio_duration, ease, extract_cover, ffmpeg_exe,  # noqa: F401
                    fit_font, glow_sprite, load_font, mix, mmss, perspective_coeffs, wrap_line)
from fx import Fx
from shots import Bold
from sfx import build_preroll
from story import Story

CODE_VERSION = "v3"
CHUNK_SECONDS = 5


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
        self.theme = s.theme if s.theme in ("card", "bold", "story") else "card"
        self.fx = Fx(W, H)
        self.an = analyze(audio_path, lines, (a, b), s.reactive)
        self.env, self.kick = self.an.env, self.an.kick
        self.beat_times, self.beat_str = self.an.beat_times, self.an.beat_str

        self.hook = self.an.hook if (s.hook and self.theme != "story") else None
        self.pre_hook = (self.hook[1] - self.hook[0]) if self.hook else 0.0
        self.pre_intro = (3.2 if self.theme == "story" else 2.6) if s.intro else 0.0
        self.pre = self.pre_hook + self.pre_intro
        self.total = self.pre + self.clip_len

        self.acc = s.accent
        self.acc2 = s.accent2 or s.accent
        self.acc_light = mix(self.acc, (255, 255, 255), 0.45)
        white = self.white = (255, 255, 255)

        # card layout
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
        mid = mix(card_a, card_b, 0.5)
        self.dim_future = mix(mid, (0, 0, 0), 0.45)
        self.dim_past = mix(white, mid, 0.55)
        g = np.linspace(0, 1, self.chh)[:, None, None]
        arr = np.repeat(np.array(card_a) * (1 - g) + np.array(card_b) * g, self.cw, axis=1).astype(np.uint8)
        self.card_base = Image.fromarray(arr, "RGB").convert("RGBA")
        self.card_mask = Image.new("L", (self.cw, self.chh), 0)
        ImageDraw.Draw(self.card_mask).rounded_rectangle((0, 0, self.cw - 1, self.chh - 1), int(base * 0.045), fill=255)

        self.thumb = None
        self.bg = self._make_bg(s.bg_image)
        rnd = random.Random(7)
        c1, c2 = mix(self.acc, white, 0.25), mix(self.acc2 if s.accent2 else self.acc, white, 0.5)
        self.sprites = {(r, ci, lv): glow_sprite(r, col, sc_)
                        for r in (4, 9, 18) for ci, col in enumerate((c1, c2)) for lv, sc_ in enumerate((0.45, 0.75, 1.0))}
        self.parts = [dict(x=rnd.random() * W, y=rnd.random() * H, sp=rnd.uniform(18, 70), r=rnd.choice((4, 4, 9, 9, 18)),
                           ph=rnd.random() * 6.28, amp=rnd.uniform(10, 40), fr=rnd.uniform(0.3, 1.1),
                           c=rnd.randint(0, 1), b=rnd.random() * 0.9) for _ in range(70)]
        self.bold = Bold(self) if self.theme in ("card", "bold") else None
        self.story = Story(self) if self.theme == "story" else None

    # ---------- helpers
    def _make_bg(self, img_path):
        W, H = self.W, self.H
        if img_path and os.path.exists(img_path):
            try:
                im = Image.open(img_path).convert("RGB")
                sz = int(self.base * 0.085)
                self.thumb = ImageOps.fit(im, (sz, sz))
                bgi = ImageOps.fit(im, (W, H))
                bgi = bgi.resize((max(8, W // 4), max(8, H // 4))).filter(ImageFilter.GaussianBlur(7)).resize((W, H), Image.BILINEAR)
                bgi = Image.blend(bgi, Image.new("RGB", (W, H), (0, 0, 0)), 0.6)
                return Image.blend(bgi, Image.new("RGB", (W, H), mix((0, 0, 0), self.acc, 0.5)), 0.18)
            except Exception:
                self.thumb = None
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
            r = self._rowcache[key] = wrap_line([w for w, _, _ in line.words], font, maxw)
        return r

    def _particles(self, img, t, ev):
        W, H = self.W, self.H
        for p in self.parts:
            y = (p["y"] - p["sp"] * t) % (H + 40) - 20
            x = p["x"] + math.sin(t * p["fr"] + p["ph"]) * p["amp"]
            sp = self.sprites[(p["r"], p["c"], min(2, int(ev * 2.2 + p["b"])))]
            img.paste(sp, (int(x) - p["r"], int(y) - p["r"]), sp)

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

    # ---------- headphone intro (card / bold)
    def _intro(self, img, t, ev, kick):
        W, H, base = self.W, self.H, self.base
        dur = self.pre_intro
        a = ease(t / 0.5)
        if t > dur - 0.4:
            a *= 1 - ease((t - (dur - 0.4)) / 0.4)
        A = int(255 * a)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        R = base * 0.17
        cx, cy = W / 2, H * (0.38 if H >= W else 0.36) + math.sin(t * 3) * R * 0.03
        lw = max(4, int(R * 0.17))
        for k in range(3):
            p = (t * 0.9 + k / 3) % 1
            rr = R * (0.9 + 0.95 * p)
            d.ellipse((cx - rr, cy - rr + R * 0.25, cx + rr, cy + rr + R * 0.25),
                      outline=self.acc + (int(150 * (1 - p) * a),), width=max(2, lw // 3))
        Rr = R * (1 + 0.05 * kick)
        d.arc((cx - Rr, cy - Rr, cx + Rr, cy + Rr), 180, 360, fill=(255, 255, 255, A), width=lw)
        cwid, chh = Rr * 0.52, Rr * 1.0
        for sx in (-1, 1):
            x = cx + sx * Rr
            d.rounded_rectangle((x - cwid / 2, cy - chh * 0.1, x + cwid / 2, cy + chh * 0.9), radius=cwid * 0.35,
                                fill=self.acc + (A,), outline=(255, 255, 255, A), width=max(3, lw // 2))
        f1 = fit_font("USE HEADPHONES", W * 0.88, int(base * 0.085))
        d.text((W / 2, cy + R * 1.75), "USE HEADPHONES", font=f1, fill=(255, 255, 255, A), anchor="mm")
        d.text((W / 2, cy + R * 1.75 + f1.size * 1.15), "for the best experience", font=self.sfont,
               fill=(200, 200, 210, int(A * 0.9)), anchor="mm")
        if self.s.title:
            ft = fit_font(self.s.title, W * 0.86, int(base * 0.05))
            d.text((W / 2, cy + R * 1.75 + f1.size * 1.15 + self.sfont.size * 2.4), self.s.title,
                   font=ft, fill=self.acc_light + (int(A * 0.95),), anchor="mm")
        img.paste(layer, (0, 0), layer)

    def _intro_frame(self, t, n):
        dur = self.pre_intro
        if self.theme == "story":
            return self.story.intro(t, dur)
        ev = 0.3 + 0.5 * ease(t / dur)
        kick = max(0.0, math.sin(t * 6.5)) ** 10 * 0.8
        img = self._base_with(t + self.pre_hook, ev)
        self._intro(img, t, ev, kick)
        glitch = 0.8 if t < 0.22 else (0.5 * kick)
        flash = ease((t - (dur - 0.12)) / 0.12) * 0.85 if t > dur - 0.12 else 0.0
        return self.fx.post(img, n=n, rgb=int(round(self.base * 0.004 * (1 + 2 * kick))) if glitch else 0,
                            glitch=glitch, flash=flash, vig=0.5, scan=glitch > 0.3, seed=n)

    def _base_with(self, t, ev):
        img = self.bg.copy()
        self._particles(img, t, ev)
        return img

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
                    d.text((self.pad + x, y), w, font=self.font, fill=col + (255,))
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
                            glitch=glitch, flash=flash, vig=0.45, seed=n)

    # ---------- public
    def frame(self, t, n=None):
        n = int(t * self.s.fps) if n is None else n
        if t < self.pre_hook:
            ts = (self.hook[0] - self.t0) + t
            img = self.bold.frame(self.hook[0] + t, ts, 1.5, n)
            r = self.pre_hook - 0.12
            if t > r:
                img = Image.blend(img, Image.new("RGB", img.size, (255, 255, 255)), min(1.0, (t - r) / 0.12))
            return img
        t2 = t - self.pre_hook
        if t2 < self.pre_intro:
            return self._intro_frame(t2, n)
        ts = t2 - self.pre_intro
        song_t = self.t0 + ts
        if self.theme == "story":
            return self.story.frame(song_t, ts, n)
        if self.theme == "bold":
            return self.bold.frame(song_t, ts, 1.0, n)
        return self._card_frame(song_t, ts, n)

    def preview_times(self):
        out = [self.pre_hook * 0.55] if self.pre_hook else []
        if self.pre_intro:
            out.append(self.pre_hook + self.pre_intro * 0.62)
        return out + [self.pre + self.clip_len * f for f in (0.2, 0.5, 0.8)]


# ---------------- video ----------------
def _signature(scene):
    data = json.dumps([CODE_VERSION, asdict(scene.s), [l.words for l in scene.lines], scene.total], default=str)
    return hashlib.md5(data.encode()).hexdigest()


def render_video(scene, audio_path, out_path, workdir, progress=None, cancel=None):
    """Chunked render: finished 5 s chunks are kept so Resume continues after a cancel."""
    s = scene.s
    W, H, fps = scene.W, scene.H, s.fps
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

    done = skipped = 0
    for ci in range(n_chunks):
        f0, f1 = ci * cf, min(total, (ci + 1) * cf)
        final = os.path.join(cdir, f"c{ci:04d}.mp4")
        if os.path.exists(final):
            done += f1 - f0; skipped += f1 - f0
            if progress:
                progress(done, total, skipped)
            continue
        part = os.path.join(cdir, f"c{ci:04d}.part.mp4")
        cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
               "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(s.crf),
               "-pix_fmt", "yuv420p", "-r", str(fps), part]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        try:
            for n in range(f0, f1):
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                proc.stdin.write(scene.frame(n / fps, n).tobytes())
                done += 1
                if progress:
                    progress(done, total, skipped)
            proc.stdin.close()
            proc.wait()
            if proc.returncode != 0:
                raise RuntimeError("ffmpeg failed while encoding")
            os.replace(part, final)
        except BaseException:
            try: proc.kill()
            except Exception: pass
            try: os.remove(part)
            except Exception: pass
            raise

    lst = os.path.join(cdir, "list.txt")
    with open(lst, "w") as fh:
        for ci in range(n_chunks):
            fh.write("file '" + os.path.join(cdir, f"c{ci:04d}.mp4").replace("\\", "/") + "'\n")
    fade = f"afade=t=out:st={max(0, scene.total - 1.2):.2f}:d=1.2"
    base_cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst]
    if scene.pre > 0:
        wav = os.path.join(workdir, "pre.wav")
        _, first = build_preroll(audio_path, wav, scene.hook, scene.pre_intro, scene.t0, scene.clip_len, s.sfx)
        fmt = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
        cmd = base_cmd + ["-i", wav, "-ss", f"{scene.t0 + first:.3f}", "-t", f"{max(0.1, scene.clip_len - first):.3f}",
                          "-i", audio_path, "-filter_complex",
                          f"[1:a]{fmt}[a0];[2:a]{fmt}[a1];[a0][a1]concat=n=2:v=0:a=1,{fade}[a]",
                          "-map", "0:v", "-map", "[a]"]
    else:
        cmd = base_cmd + ["-ss", f"{scene.t0:.3f}", "-t", f"{scene.clip_len:.3f}", "-i", audio_path,
                          "-map", "0:v", "-map", "1:a", "-af", fade]
    cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{scene.total:.3f}", "-movflags", "+faststart", out_path]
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
