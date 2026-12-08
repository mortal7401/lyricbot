"""Run:  python selftest.py   - checks everything the bot needs and prints what is wrong."""
import importlib, os, shutil, subprocess, sys, tempfile, time


def run_checks(deep=True):
    out = []
    ok = lambda m: out.append("✅ " + m)
    bad = lambda m: out.append("❌ " + m)
    ok(f"Python {sys.version.split()[0]}")
    import common
    ff = shutil.which("ffmpeg")
    ok(f"ffmpeg on PATH: {ff}") if ff else bad("no ffmpeg on PATH (bot adds its own copy automatically)")
    try:
        r = subprocess.run([common.ffmpeg_exe(), "-version"], capture_output=True, text=True)
        ok("bot ffmpeg: " + r.stdout.splitlines()[0][:60])
    except Exception as e:
        bad(f"ffmpeg not runnable: {e}")
    for mod in ("numpy", "PIL", "aiohttp", "telegram", "imageio_ffmpeg", "torch", "stable_whisper"):
        try:
            m = importlib.import_module(mod)
            ok(f"{mod} {getattr(m, '__version__', '')}")
        except Exception as e:
            bad(f"{mod}: {type(e).__name__}: {str(e)[:120]}")
    for mod in ("yt_dlp", "cv2"):
        try:
            importlib.import_module(mod); ok(f"{mod} (optional) installed")
        except Exception:
            out.append(f"➖ {mod} (optional) not installed")
    import fontlib
    ok(f"{len(fontlib.library())} fonts found")
    out.append(f"ℹ️ CPU cores: {os.cpu_count()}")
    if deep:
        try:
            import align, analysis
            d = tempfile.mkdtemp()
            wav = os.path.join(d, "t.wav")
            subprocess.run([common.ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=220:d=4", wav])
            t = time.time()
            lines, mode = align.align_lyrics(wav, "hello world\nsecond line", 4.0)
            if mode == "aligned":
                ok(f"lyrics alignment works ({time.time() - t:.0f}s)")
            else:
                bad("lyrics alignment: " + (align.LAST_ERROR or "unknown"))
        except Exception as e:
            bad(f"alignment test crashed: {type(e).__name__}: {e}")
    return out


if __name__ == "__main__":
    print("\n".join(run_checks()))
