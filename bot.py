import asyncio, io, logging, os, re, shutil, tempfile, threading, time
from pathlib import Path

from aiohttp import web
from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb, InputMediaPhoto, Update
from telegram.error import BadRequest
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)

try:
    from dotenv import load_dotenv; load_dotenv()
except ImportError:
    pass

from align import align_lyrics
from config import COLORS, RATIOS, build_style, new_cfg, parse_prompt, size_for, summary
from render import Cancelled, Scene, audio_duration, extract_cover, ffmpeg_exe, mmss, render_video, shrink_video

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
for noisy in ("httpx", "aiohttp.access", "httpcore"):
    logging.getLogger(noisy).setLevel(logging.WARNING)      # keeps the token out of logs
log = logging.getLogger("bot")

TOKEN = os.environ.get("BOT_TOKEN")
if not TOKEN:
    raise SystemExit("BOT_TOKEN missing. Put it in the .env file.")
ALLOWED = {int(x) for x in os.getenv("ALLOWED_USERS", "").split(",") if x.strip()}
MAX_SECONDS = int(os.getenv("MAX_SECONDS", "240"))          # max rendered length
MAX_SONG = int(os.getenv("MAX_SONG_SECONDS", "600"))
DEFAULT_FPS = int(os.getenv("DEFAULT_FPS", "24"))
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".ogg", ".oga", ".flac", ".aac", ".opus"}
SEM = asyncio.Semaphore(1)

PICK = [("🔴", "red"), ("🔵", "blue"), ("🟢", "green"), ("🟡", "gold"),
        ("🟣", "purple"), ("🩷", "pink"), ("🟠", "orange"), ("🩵", "cyan")]
HELP = ("🎵 Lyric Reel Bot\n\n"
        "1) Send your song (mp3/m4a/wav)\n2) Send the lyrics (text or .txt)\n"
        "3) Pick style with buttons, or type a prompt, then press ▶️ Start\n\n"
        "Prompt examples:\n• blue to gold 16:9 pop 30fps\n• #ff00aa 1:1 hd\n"
        "• clip 0:30-1:00 title: Full Set | artist: Dhanda\n• intro off, no react\n\n"
        "📷 Send a photo to use it as background.\n"
        "Commands: /settings /status /cancel /lyrics /reset")


# ---------- helpers ----------
def allowed(update):
    return not ALLOWED or (update.effective_user and update.effective_user.id in ALLOWED)


def bar(p, n=18):
    k = int(n * p / 100)
    return "▓" * k + "░" * (n - k)


async def safe_edit(msg, text, kb=None):
    try:
        await msg.edit_text(text, reply_markup=kb)
    except BadRequest as e:
        if "not modified" not in str(e).lower():
            log.warning("edit failed: %s", e)
    except Exception as e:
        log.warning("edit failed: %s", e)


def ck(on): return "✅ " if on else ""


def panel_kb(cfg):
    rows = [[Btn(e + (" ✓" if tuple(cfg["accent"]) == COLORS[n] and not cfg["accent2"] else ""), callback_data=f"col:{n}")
             for e, n in PICK[:4]],
            [Btn(e + (" ✓" if tuple(cfg["accent"]) == COLORS[n] and not cfg["accent2"] else ""), callback_data=f"col:{n}")
             for e, n in PICK[4:]],
            [Btn(ck(cfg["ratio"] == r) + r, callback_data=f"rat:{r}") for r in RATIOS],
            [Btn(ck(cfg["fps"] == f) + f"{f} fps", callback_data=f"fps:{f}") for f in (15, 24, 30)],
            [Btn(ck(cfg["theme"] == "card") + "Spotify card", callback_data="th:card"),
             Btn(ck(cfg["theme"] == "bold") + "Big bold", callback_data="th:bold"),
             Btn(ck(cfg["theme"] == "story") + "Storyline", callback_data="th:story")],
            [Btn(ck(cfg["hd"]) + "HD", callback_data="hd"),
             Btn(ck(cfg["hook"]) + "🔥 Hook", callback_data="tg:hook"),
             Btn(ck(cfg["intro"]) + "🎧 Intro", callback_data="tg:intro"),
             Btn(ck(cfg["sfx"]) + "🔊 SFX", callback_data="tg:sfx")],
            [Btn(ck(cfg["reactive"]) + "🎵 Beat-reactive", callback_data="tg:reactive")],
            [Btn("👁 Preview", callback_data="prev"), Btn("▶️ Start", callback_data="go")],
            [Btn("🗑 Reset", callback_data="reset")]]
    return Kb(rows)


def panel_text(job):
    return ("⚙️ Reel settings\n\n" + summary(job["cfg"]) +
            "\n\nChange with buttons, or just type a prompt (e.g. blue to gold 16:9 pop).\n"
            "📷 Send a photo = background. Then press ▶️ Start.")


CANCEL_KB = Kb([[Btn("❌ Cancel", callback_data="cancel")]])
RESUME_KB = Kb([[Btn("▶️ Resume", callback_data="go"), Btn("⚙️ Settings", callback_data="panel")]])


async def show_panel(bot, chat_id, job):
    await bot.send_message(chat_id, panel_text(job), reply_markup=panel_kb(job["cfg"]))


def get_job(ctx):
    return ctx.user_data.get("job")


def drop_job(ctx):
    job = ctx.user_data.pop("job", None)
    if job:
        shutil.rmtree(job.get("dir", ""), ignore_errors=True)


async def download(tg_file, path):
    await (await tg_file.get_file()).download_to_drive(path)


# ---------- commands ----------
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if allowed(update):
        await update.message.reply_text(HELP)


async def cmd_settings(update: Update, ctx):
    job = get_job(ctx)
    if not allowed(update): return
    if not job:
        await update.message.reply_text("Send a song first 🎵"); return
    await show_panel(ctx.bot, update.effective_chat.id, job)


async def cmd_lyrics(update: Update, ctx):
    job = get_job(ctx)
    if not allowed(update): return
    if not job:
        await update.message.reply_text("Send a song first 🎵"); return
    job["stage"] = "lyrics"
    await update.message.reply_text("Send the new lyrics (text or .txt).")


async def cmd_cancel(update: Update, ctx):
    job = get_job(ctx)
    if job and job.get("running"):
        job["cancel"].set()
        await update.message.reply_text("⏹ Cancelling... progress is saved, press ▶️ Resume later.")
    else:
        await update.message.reply_text("Nothing is running.")


async def cmd_status(update: Update, ctx):
    job = get_job(ctx)
    if job and job.get("running"):
        p = job.get("pct", 0)
        await update.message.reply_text(f"{job.get('stage_txt', 'Working')}\n{bar(p)} {p}%", reply_markup=CANCEL_KB)
    else:
        await update.message.reply_text("No render running. Send a song or use /settings.")


async def cmd_reset(update: Update, ctx):
    job = get_job(ctx)
    if job and job.get("running"):
        job["cancel"].set()
    drop_job(ctx)
    await update.message.reply_text("Cleared. Send a new song anytime 🎵")


# ---------- input ----------
async def on_audio(update: Update, ctx):
    if not allowed(update): return
    m = update.message
    f = m.audio or m.voice or m.document
    name = getattr(f, "file_name", None) or "song.ogg"
    old = get_job(ctx)
    if old and old.get("running"):
        await m.reply_text("A render is running. Press ❌ Cancel or /cancel first."); return
    if f.file_size and f.file_size > 20 * 1024 * 1024:
        await m.reply_text("Telegram bots can download only up to 20 MB. Send a smaller mp3."); return
    drop_job(ctx)
    d = tempfile.mkdtemp(prefix="lyric_")
    path = os.path.join(d, "song" + (Path(name).suffix or ".ogg"))
    status = await m.reply_text("⬇️ Downloading song...")
    await download(f, path)
    try:
        dur = await asyncio.to_thread(audio_duration, path)
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        await status.edit_text("Could not read that audio file. Try mp3 or m4a."); return
    if dur > MAX_SONG:
        shutil.rmtree(d, ignore_errors=True)
        await status.edit_text(f"Song is {int(dur)}s; max is {MAX_SONG}s."); return
    cfg = new_cfg(); cfg["fps"] = max(15, min(30, DEFAULT_FPS))
    cfg["title"] = (getattr(f, "title", None) or Path(name).stem)[:60]
    cfg["artist"] = (getattr(f, "performer", None) or "")[:60]
    cover = os.path.join(d, "cover.jpg")
    if await asyncio.to_thread(extract_cover, path, cover):
        cfg["bg"] = cover
    if m.caption:
        parse_prompt(cfg, m.caption)
    ctx.user_data["job"] = dict(dir=d, audio=path, dur=dur, cfg=cfg, stage="lyrics", lyrics=None,
                                lines=None, running=False)
    cov = "\n🌄 Album art found - used as background." if cfg["bg"] else ""
    await status.edit_text(f"✅ Song received ({mmss(dur)}).{cov}\nNow send the lyrics (text or .txt file).")


async def on_document(update: Update, ctx):
    if not allowed(update): return
    name = (update.message.document.file_name or "").lower()
    ext = Path(name).suffix
    if ext in AUDIO_EXT:
        return await on_audio(update, ctx)
    job = get_job(ctx)
    if ext == ".txt" and job:
        raw = await (await update.message.document.get_file()).download_as_bytearray()
        return await set_lyrics(update, ctx, job, raw.decode("utf-8", errors="ignore"))
    if ext in {".jpg", ".jpeg", ".png", ".webp"} and job:
        return await set_bg(update, ctx, job, update.message.document)
    await update.message.reply_text("Send an audio file, a .txt lyrics file, or a photo.")


async def set_lyrics(update, ctx, job, text):
    if job.get("running"):
        await update.message.reply_text("Render running. /cancel first."); return
    if len([l for l in text.splitlines() if l.strip()]) < 2:
        await update.message.reply_text("Send at least 2 lines of lyrics."); return
    job.update(lyrics=text, lines=None, stage="ready")
    await show_panel(ctx.bot, update.effective_chat.id, job)


async def set_bg(update, ctx, job, tg_file):
    path = os.path.join(job["dir"], f"bg_{int(time.time())}.jpg")
    await download(tg_file, path)
    job["cfg"]["bg"] = path
    await update.message.reply_text("🌄 Background set.")
    await show_panel(ctx.bot, update.effective_chat.id, job)


async def on_photo(update: Update, ctx):
    if not allowed(update): return
    job = get_job(ctx)
    if not job:
        await update.message.reply_text("Send a song first 🎵"); return
    await set_bg(update, ctx, job, update.message.photo[-1])


async def on_text(update: Update, ctx):
    if not allowed(update): return
    job = get_job(ctx)
    text = update.message.text
    if not job:
        await update.message.reply_text("Send a song first 🎵  (/start for help)"); return
    if job.get("running"):
        await update.message.reply_text("Render running. Use /status or /cancel."); return
    if job["stage"] == "lyrics":
        return await set_lyrics(update, ctx, job, text)
    parse_prompt(job["cfg"], text)
    await show_panel(ctx.bot, update.effective_chat.id, job)


# ---------- buttons ----------
async def on_cb(update: Update, ctx):
    q = update.callback_query
    if not allowed(update):
        await q.answer(); return
    job = get_job(ctx)
    data = q.data
    if data == "cancel":
        if job and job.get("running"):
            job["cancel"].set(); await q.answer("Cancelling...")
        else:
            await q.answer("Nothing running")
        return
    if not job:
        await q.answer("Session expired. Send the song again.", show_alert=True); return
    if data == "panel":
        await q.answer(); await show_panel(ctx.bot, q.message.chat_id, job); return
    if data == "reset":
        if job.get("running"): job["cancel"].set()
        drop_job(ctx); await q.answer("Cleared")
        await q.message.reply_text("Cleared. Send a new song anytime 🎵"); return
    if job.get("running"):
        await q.answer("Render is running - cancel first to change settings.", show_alert=True); return
    cfg = job["cfg"]
    if data in ("go", "prev"):
        if not job.get("lyrics"):
            await q.answer("Send the lyrics first.", show_alert=True); return
        job["running"] = True
        await q.answer()
        ctx.application.create_task(run_job(ctx.application, q.message.chat_id, job, preview=(data == "prev")))
        return
    kind, _, val = data.partition(":")
    if kind == "col": cfg["accent"], cfg["accent2"] = COLORS[val], None
    elif kind == "rat": cfg["ratio"] = val
    elif kind == "fps": cfg["fps"] = int(val)
    elif kind == "th": cfg["theme"] = val
    elif kind == "hd": cfg["hd"] = not cfg["hd"]
    elif kind == "tg": cfg[val] = not cfg[val]
    await q.answer()
    try:
        await q.message.edit_text(panel_text(job), reply_markup=panel_kb(cfg))
    except BadRequest:
        pass


# ---------- the job ----------
async def run_job(app, chat_id, job, preview=False):
    bot = app.bot
    cancel = threading.Event()
    job.update(cancel=cancel, pct=0, stage_txt="Starting...")
    cfg = job["cfg"]
    status = await bot.send_message(chat_id, "⏳ Queued..." if SEM.locked() else "⏳ Starting...", reply_markup=CANCEL_KB)
    out = os.path.join(job["dir"], "reel.mp4")
    try:
        async with SEM:
            # 1) sync lyrics (cached after first time)
            if not job.get("lines"):
                t0 = time.time()
                fut = asyncio.ensure_future(asyncio.to_thread(align_lyrics, job["audio"], job["lyrics"], job["dur"]))
                while not fut.done():
                    if cancel.is_set():
                        def keep(f, job=job):
                            if not f.cancelled() and f.exception() is None:
                                job["lines"], job["mode"] = f.result()
                        fut.add_done_callback(keep)          # sync result is saved even if cancelled
                        raise Cancelled()
                    job["stage_txt"] = "🔎 Syncing lyrics to vocals"
                    await safe_edit(status, f"🔎 Syncing lyrics to vocals...  ⏱ {mmss(time.time() - t0)}\n"
                                            "(AI is listening to the song - first time takes longer)", CANCEL_KB)
                    await asyncio.wait({fut}, timeout=2.0)
                job["lines"], job["mode"] = await fut
            lines = job["lines"]

            style = build_style(cfg)
            if style.clip:
                style.clip = (style.clip[0], min(style.clip[1], job["dur"]))
            await safe_edit(status, "🎧 Listening to the song & planning shots...", CANCEL_KB)
            scene = await asyncio.to_thread(Scene, lines, job["audio"], style)
            if scene.total > MAX_SECONDS and not preview:
                await safe_edit(status, f"Reel would be {int(scene.total)}s (with hook + intro); limit is {MAX_SECONDS}s.\n"
                                        "Set a clip, e.g. type: clip 0:30-1:30", None)
                return

            # 2a) preview = 3 still frames
            if preview:
                imgs = []
                for pt in scene.preview_times():
                    im = await asyncio.to_thread(scene.frame, pt)
                    b = io.BytesIO(); im.save(b, "JPEG", quality=88); b.seek(0); imgs.append(b)
                await bot.send_media_group(chat_id, [InputMediaPhoto(i) for i in imgs])
                note = "" if job.get("mode") == "aligned" else "\n⚠️ Auto-sync failed - lines are spread evenly. Try a vocals-only file."
                await safe_edit(status, "👁 Preview ready. Press ▶️ Start to render the full reel." + note, None)
                await show_panel(bot, chat_id, job)
                return

            # 2b) render with live % progress
            t_start = time.time()
            job["stage_txt"] = "🎬 Rendering reel"

            def prog(done, total, skipped):
                job["pct"] = int(done * 100 / total)
                job["done"], job["total"], job["skipped"] = done, total, skipped

            rfut = asyncio.ensure_future(asyncio.to_thread(render_video, scene, job["audio"], out,
                                                           job["dir"], prog, cancel))
            last = -1
            while not rfut.done():
                p = job["pct"]
                if p != last:
                    last = p
                    d, tot, sk = job.get("done", 0), job.get("total", 1), job.get("skipped", 0)
                    el = time.time() - t_start
                    eta = el / max(1, d - sk) * (tot - d) if d > sk else 0
                    resumed = f"\n↩️ Resumed (skipped {int(sk * 100 / tot)}% already done)" if sk else ""
                    await safe_edit(status,
                        f"🎬 Rendering reel\n{bar(p)} {p}%\nFrame {d:,}/{tot:,}   ⏱ {mmss(el)}   ETA ~{mmss(eta)}"
                        f"{resumed}\n\n{summary(cfg).splitlines()[1]} · {cfg['fps']}fps · {cfg['theme']}", CANCEL_KB)
                await asyncio.wait({rfut}, timeout=1.2)
            await rfut

        # 3) send
        mb = os.path.getsize(out) / 1e6
        if mb >= 48:
            await safe_edit(status, "📦 Compressing for Telegram (50 MB limit)...", None)
            await asyncio.to_thread(shrink_video, out)
            mb = os.path.getsize(out) / 1e6
        if mb >= 49:
            await safe_edit(status, f"Video is {mb:.0f} MB - above Telegram's 50 MB bot limit.\n"
                                    "Pick SD / 24fps or set a shorter clip, then Start again.", None)
            await show_panel(bot, chat_id, job); return
        await safe_edit(status, "📤 Uploading...", None)
        cap = "✅ Word-synced" if job.get("mode") == "aligned" else "⚠️ Auto-sync failed, lines spread evenly (try vocals-only audio)"
        w, h = size_for(cfg["ratio"], cfg["hd"])
        with open(out, "rb") as fh:
            await bot.send_video(chat_id, fh, caption=cap, width=w, height=h, supports_streaming=True,
                                 read_timeout=300, write_timeout=300)
        try: await status.delete()
        except Exception: pass
        await bot.send_message(chat_id, "Want another version? Change the settings below and press ▶️ Start - "
                                        "no need to send the song again (lyrics sync is saved).")
        await show_panel(bot, chat_id, job)
    except Cancelled:
        p = job.get("pct", 0)
        txt = (f"⏹ Cancelled at {p}%.\nProgress is saved - ▶️ Resume continues from there "
               "(if you change settings it starts fresh).") if p else "⏹ Cancelled."
        await safe_edit(status, txt, RESUME_KB)
    except Exception as e:
        log.exception("job failed")
        await safe_edit(status, f"❌ Failed: {e}\nPress ▶️ Resume to try again.", RESUME_KB)
    finally:
        job["running"] = False


# ---------- app ----------
async def health(_):
    return web.Response(text="ok")


async def post_init(app):
    log.info("ffmpeg: %s", ffmpeg_exe())
    web_app = web.Application(); web_app.router.add_get("/", health)
    runner = web.AppRunner(web_app); await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", "8080"))).start()


def main():
    app = (Application.builder().token(TOKEN).post_init(post_init)
           .read_timeout(60).write_timeout(300).connect_timeout(30).build())
    for name, fn in (("start", cmd_start), ("help", cmd_start), ("settings", cmd_settings),
                     ("lyrics", cmd_lyrics), ("cancel", cmd_cancel), ("status", cmd_status),
                     ("reset", cmd_reset)):
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(CallbackQueryHandler(on_cb))
    app.add_handler(MessageHandler(filters.AUDIO | filters.VOICE, on_audio))
    app.add_handler(MessageHandler(filters.Document.ALL, on_document))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
