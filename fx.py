"""Post-processing: camera punch, RGB split, glitch, flash, grain, vignette."""
import math
import numpy as np
from PIL import Image, ImageFilter, ImageOps


class Fx:
    def __init__(self, W, H):
        self.W, self.H = W, H
        rng = np.random.RandomState(5)
        self.grain = [(rng.randn(H, W, 1) * 3.2).astype(np.int16) for _ in range(6)]
        yy, xx = np.mgrid[0:H, 0:W]
        r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / 1.414
        self.vq = {}
        self._r = np.clip(r, 0, 1).astype(np.float32)

    def _vig(self, strength):
        k = round(strength, 2)
        if k not in self.vq:
            v = 1 - k * self._r ** 2.2
            self.vq[k] = (v * 256).astype(np.uint16)[:, :, None]
        return self.vq[k]

    def camera(self, img, zoom=1.0, dx=0.0, dy=0.0, rot=0.0, fill=(0, 0, 0)):
        if abs(zoom - 1) < 1e-3 and abs(dx) < 0.5 and abs(dy) < 0.5 and abs(rot) < 1e-4:
            return img
        W, H = img.size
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

    def _bloom(self, arr, strength):
        H, W = arr.shape[:2]
        sm = Image.fromarray(arr).resize((max(8, W // 4), max(8, H // 4)), Image.BILINEAR)
        a = np.asarray(sm).astype(np.int16)
        a = np.clip((a - 150) * 2, 0, 255).astype(np.uint8)
        b = Image.fromarray(a).filter(ImageFilter.GaussianBlur(5)).resize((W, H), Image.BILINEAR)
        return np.clip(arr.astype(np.int16) + (np.asarray(b).astype(np.float32) * strength).astype(np.int16), 0, 255).astype(np.uint8)

    def post(self, img, n=0, rgb=0, glitch=0.0, flash=0.0, flash_col=(255, 255, 255),
             grain=True, vig=0.5, scan=False, seed=0, bloom=0.0, invert=False):
        if invert:
            img = ImageOps.invert(img)
        arr = np.asarray(img)
        H, W = arr.shape[:2]
        if rgb >= 1:
            k = int(rgb)
            out = arr.copy()
            out[:, k:, 0] = arr[:, :-k, 0]
            out[:, :-k, 2] = arr[:, k:, 2]
            arr = out
        if glitch > 0.05:
            rng = np.random.RandomState(seed % 100000)
            arr = arr.copy()
            for _ in range(int(3 + glitch * 6)):
                y0 = rng.randint(0, H - 4); h = rng.randint(4, max(6, int(H * 0.06 * glitch) + 5))
                sh = rng.randint(-int(W * 0.07 * glitch) - 2, int(W * 0.07 * glitch) + 3)
                arr[y0:y0 + h] = np.roll(arr[y0:y0 + h], sh, axis=1)
            if scan:
                arr[::3] = (arr[::3].astype(np.uint16) * 215 >> 8).astype(np.uint8)
        if bloom > 0:
            arr = self._bloom(np.ascontiguousarray(arr), bloom)
        if vig > 0:
            arr = ((arr.astype(np.uint16) * self._vig(vig)) >> 8).astype(np.uint8)
        if grain:
            arr = np.clip(arr.astype(np.int16) + self.grain[n % 6], 0, 255).astype(np.uint8)
        if flash > 0.01:
            f = min(1.0, flash)
            arr = (arr.astype(np.float32) * (1 - f) + np.array(flash_col, np.float32) * f).astype(np.uint8)
        return Image.fromarray(arr, "RGB")
