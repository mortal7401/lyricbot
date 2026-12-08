"""Post-processing: camera punch, RGB split, glitch, flash, grain, vignette."""
import math
import numpy as np
from PIL import Image, ImageChops, ImageFilter, ImageOps


class Fx:
    def __init__(self, W, H):
        self.W, self.H = W, H
        rng = np.random.RandomState(5)
        self.grain = []
        for _ in range(6):
            g = np.clip(128 + rng.randn(H, W) * 3.2, 0, 255).astype(np.uint8)
            self.grain.append(Image.fromarray(g, "L").convert("RGB"))
        yy, xx = np.mgrid[0:H, 0:W]
        r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / 1.414
        self._r = np.clip(r, 0, 1).astype(np.float32)
        self.vq = {}

    def _vig(self, strength):
        k = round(strength, 2)
        if k not in self.vq:
            v = (1 - k * self._r ** 2.2) * 255
            self.vq[k] = Image.fromarray(v.astype(np.uint8), "L").convert("RGB")
        return self.vq[k]

    def camera(self, img, zoom=1.0, dx=0.0, dy=0.0, rot=0.0, fill=(0, 0, 0)):
        if abs(zoom - 1) < 1e-3 and abs(dx) < 0.5 and abs(dy) < 0.5 and abs(rot) < 1e-4:
            return img
        W, H = img.size
        if abs(rot) < 1e-4 and zoom >= 1.0:                   # fast path: crop + resize (3x faster than affine)
            bw, bh = W / zoom, H / zoom
            x0 = min(max((W - bw) / 2 - dx, 0.0), W - bw)
            y0 = min(max((H - bh) / 2 - dy, 0.0), H - bh)
            return img.resize((W, H), Image.BILINEAR, box=(x0, y0, x0 + bw, y0 + bh))
        cx, cy = W / 2, H / 2
        c, s = math.cos(rot), math.sin(rot)
        coeffs = (c / zoom, -s / zoom, cx - (c * cx - s * cy) / zoom - dx,
                  s / zoom, c / zoom, cy - (s * cx + c * cy) / zoom - dy)
        return img.transform((W, H), Image.AFFINE, coeffs, Image.BILINEAR, fillcolor=tuple(fill))

    def whip(self, img, px):
        """Horizontal motion blur (whip-pan)."""
        px = int(px)
        if px < 2:
            return img
        arr = np.asarray(img).astype(np.uint16)
        acc = arr.copy()
        k = 6
        for i in range(1, k):
            acc += np.roll(arr, int(px * i / k), axis=1)
            acc += np.roll(arr, -int(px * i / k), axis=1)
        return Image.fromarray((acc // (2 * k - 1)).astype(np.uint8), "RGB")

    def _bloom(self, img, strength):
        W, H = img.size
        k = max(4, int(round(W / 480)))
        lut = [min(255, max(0, (v - 150) * 2)) for v in range(256)] * 3
        b = img.reduce(k).point(lut).filter(ImageFilter.GaussianBlur(max(2.0, 20.0 / k)))
        b = b.point([int(v * strength) for v in range(256)] * 3).resize((W, H), Image.BILINEAR)
        return ImageChops.add(img, b)

    def post(self, img, n=0, rgb=0, glitch=0.0, flash=0.0, flash_col=(255, 255, 255),
             grain=True, vig=0.5, scan=False, seed=0, bloom=0.0, invert=False):
        if invert:
            img = ImageOps.invert(img)
        if rgb >= 1 or glitch > 0.05:
            arr = np.array(img)
            H, W = arr.shape[:2]
            if rgb >= 1:
                k = int(rgb)
                out = arr.copy()
                out[:, k:, 0] = arr[:, :-k, 0]
                out[:, :-k, 2] = arr[:, k:, 2]
                arr = out
            if glitch > 0.05:
                rng = np.random.RandomState(seed % 100000)
                for _ in range(int(3 + glitch * 6)):
                    y0 = rng.randint(0, H - 4); h = rng.randint(4, max(6, int(H * 0.06 * glitch) + 5))
                    sh = rng.randint(-int(W * 0.07 * glitch) - 2, int(W * 0.07 * glitch) + 3)
                    arr[y0:y0 + h] = np.roll(arr[y0:y0 + h], sh, axis=1)
                if scan:
                    arr[::3] = (arr[::3].astype(np.uint16) * 215 >> 8).astype(np.uint8)
            img = Image.fromarray(arr, "RGB")
        if bloom > 0:
            img = self._bloom(img, bloom)
        if vig > 0:
            img = ImageChops.multiply(img, self._vig(vig))
        if grain:
            img = ImageChops.add(img, self.grain[n % 6], 1.0, -128)
        if flash > 0.01:
            img = Image.blend(img, Image.new("RGB", img.size, tuple(flash_col)), min(1.0, flash))
        return img
