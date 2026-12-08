"""Source-video analysis: probe, frame extraction, scene detection, motion / saliency, shot planning."""
import os, re, subprocess

import numpy as np

from common import ffmpeg_exe


def _run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, **kw)


def probe(path):
    r = _run([ffmpeg_exe(), "-i", path], text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", r.stderr)
    if not m:
        raise RuntimeError("could not read that video")
    dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    v = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})", r.stderr)
    return dict(duration=dur, w=int(v.group(1)) if v else 1280, h=int(v.group(2)) if v else 720, has_video=bool(v))


def extract_audio(video, out_wav):
    r = _run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", video, "-vn", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", out_wav])
    if r.returncode != 0 or not os.path.exists(out_wav):
        raise RuntimeError("could not extract audio from the video")
    return out_wav


def extract_frames(video, outdir, fps=12, height=720):
    os.makedirs(outdir, exist_ok=True)
    r = _run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", video, "-an", "-vf", f"fps={fps},scale=-2:{height}",
              "-q:v", "3", os.path.join(outdir, "f%05d.jpg")])
    n = len([f for f in os.listdir(outdir) if f.endswith(".jpg")])
    if r.returncode != 0 or n == 0:
        raise RuntimeError("could not read frames from the video")
    return n


def thumbs(video, fps=4):
    r = _run([ffmpeg_exe(), "-v", "error", "-i", video, "-an", "-vf", f"fps={fps},scale=64:36,format=gray", "-f", "rawvideo", "-"])
    a = np.frombuffer(r.stdout, np.uint8)
    n = len(a) // (64 * 36)
    return a[:n * 64 * 36].reshape(n, 36, 64).astype(np.float32)


def detect_cuts(video, thr=0.28):
    r = _run([ffmpeg_exe(), "-i", video, "-an", "-vf", f"select='gt(scene,{thr})',showinfo", "-f", "null", "-"], text=True)
    return sorted(float(x) for x in re.findall(r"pts_time:(\d+\.?\d*)", r.stderr))


def analyze_video(video):
    """Motion, brightness and horizontal 'interest' profile of the source (4 samples / second)."""
    info = probe(video)
    th = thumbs(video, 4)
    mot = np.zeros(len(th), np.float32)
    mot[1:] = np.abs(th[1:] - th[:-1]).mean(axis=(1, 2)) / 255
    gx = np.abs(np.diff(th, axis=2)).mean(axis=1)                # (n, 63) horizontal edge energy per column
    gx = np.pad(gx, ((0, 0), (0, 1)))
    k = np.ones(9) / 9
    sal = np.stack([np.convolve(r, k, mode="same") for r in gx]) if len(gx) else np.zeros((1, 64))
    info.update(motion=mot, bright=th.mean(axis=(1, 2)) / 255 if len(th) else np.zeros(1), sal=sal, cuts=detect_cuts(video), sps=4)
    return info


def focus_x(info, t, span=1.0):
    """Where (0..1) the interesting part of the frame is around time t."""
    s = info["sal"]
    if len(s) == 0:
        return 0.5
    i0, i1 = int(max(0, t) * 4), int((t + span) * 4) + 1
    prof = s[min(i0, len(s) - 1):max(i1, i0 + 1)].mean(axis=0)
    c = float((prof * np.arange(64)).sum() / (prof.sum() + 1e-6)) / 63
    return min(1.0, max(0.0, 0.5 + (c - 0.5) * 1.4))


_FACE = [None]


def try_face_x(frame_path):
    """Optional: OpenCV face detection (only if opencv + its cascade file exist). (cx, cy) in 0..1 or None."""
    try:
        import cv2
        if _FACE[0] is None:
            path = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
            det = cv2.CascadeClassifier(path) if os.path.exists(path) else None
            _FACE[0] = det if (det is not None and not det.empty()) else False
        if not _FACE[0]:
            return None
        img = cv2.imread(frame_path)
        if img is None:
            return None
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        f = _FACE[0].detectMultiScale(g, 1.2, 5, minSize=(40, 40))
        if len(f):
            x, y, w, h = max(f, key=lambda r: r[2] * r[3])
            return (x + w / 2) / g.shape[1], (y + h / 2) / g.shape[0]
    except Exception:
        pass
    return None


def plan_shots(info, an, clip, hook, beats, vibes, seed=0, fps_src=12):
    """Build the visual story: follow the original footage cut by cut, and turn the hook into a
    beat-cut montage of the most energetic scenes. Returns shots relative to the clip start."""
    rng = np.random.RandomState(seed)
    t0, t1 = clip
    L = t1 - t0
    dur = info["duration"]
    cuts = [0.0] + [c for c in info["cuts"] if 0 < c < dur] + [dur]
    scenes = []
    for a, b in zip(cuts, cuts[1:]):
        if b - a < 0.4:
            continue
        i0, i1 = int(a * 4), max(int(b * 4), int(a * 4) + 1)
        mo = float(info["motion"][i0:i1].mean()) if len(info["motion"]) > i0 else 0.0
        br = float(info["bright"][min(i0, len(info["bright"]) - 1):max(i1, i0 + 1)].mean())
        scenes.append(dict(a=a, b=b, motion=mo, bright=br))
    if not scenes:
        scenes = [dict(a=0.0, b=dur, motion=0.1, bright=0.5)]
    energetic = sorted(scenes, key=lambda s: -(s["motion"] * (0.6 + 0.4 * min(1, s["bright"] * 2))))[:max(3, len(scenes) // 3)]
    bt = [b - t0 for b in beats if t0 <= b <= t1]
    shots = []

    def add(oa, ob, src, kind, idx):
        wide = (kind == "follow" and idx % 4 == 0) or (kind == "hook" and idx % 5 == 3)
        zoom = [1.0, 1.25, 1.55][int(rng.randint(0, 3))] if not wide else 1.0
        shots.append(dict(a=oa, b=ob, src=min(max(0.0, src), max(0.0, dur - 0.1)), kind=kind,
                          layout="wide" if wide else "tall", zoom=zoom))

    ha, hb = (hook[0] - t0, hook[1] - t0) if hook else (None, None)
    t, idx = 0.0, 0
    while t < L - 1e-3:
        if hook and ha is not None and abs(t - ha) < 0.05 and hb - ha > 1.5:           # hook montage on the beats
            cut_pts = [b for b in bt if ha < b < hb] or list(np.arange(ha + 0.5, hb, 0.5))
            pts = [ha] + cut_pts[::2 if len(cut_pts) > 8 else 1] + [hb]
            for k, (x, y) in enumerate(zip(pts, pts[1:])):
                if y - x < 0.3:
                    continue
                sc = energetic[(k + int(rng.randint(0, 3))) % len(energetic)]
                add(x, y, sc["a"] + (sc["b"] - sc["a"]) * rng.uniform(0.1, 0.6), "hook", k)
            t, idx = hb, idx + 1
            continue
        src_t = t0 + t
        nxt = min([c - t0 for c in cuts if c - t0 > t + 0.8] + [L])
        if ha is not None and t < ha:
            nxt = min(nxt, ha)
        nxt = min(nxt, t + 6.0)
        near = [b for b in bt if t + 1.2 < b < nxt]
        if nxt - t > 4.5 and near:
            nxt = near[len(near) // 2]
        add(t, nxt, src_t, "follow", idx)
        t, idx = nxt, idx + 1
    return shots
