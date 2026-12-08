import asyncio, io, logging, os, re, secrets, shutil, tempfile, threading, time, uuid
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

import fontlib, history, palettes, sfx, sfx_ui, edit_bot
import align as align_mod
from align import align_lyrics
from analysis import analyze_audio, best_clip, vibe_from
from config import COLORS, RATIOS, THEME_NAMES, build_style, new_cfg, parse_prompt, size_for, summary
from render import Cancelled, Scene, audio_duration, extract_cover, ffmpeg_exe, mmss, render_video, shrink_video

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
for noisy in ("httpx", "aiohttp.access", "httpcore"):
    logging.getLogger(noisy).setLevel(logging.WARNING)      # keeps the token out of logs
log = logging.getLogger("bot")

TOKEN = os.environ.get("BOT_TOKEN")
if not TOKEN:
    raise SystemExit("BOT_TOKEN missing. Put it in the .env file.")
ALLOWED = {int(x) for x in os.getenv("ALLOWED_USERS", "").split(",") if x.strip()}
OWNER = int(os.getenv("OWNER_ID", "0") or 0)
MAX_SECONDS = int(os.getenv("MAX_SECONDS", "240"))
MAX_SONG = int(os.getenv("MAX_SONG_SECONDS", "600"))
DEFAULT_FPS = int(os.getenv("DEFAULT_FPS", "24"))
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".ogg", ".oga", ".flac", ".aac", ".opus"}
WAITING, RUNNING = [], [None]                                # render queue (FIFO)

PICK = [("🔴", "red"), ("🔵", "blue"), ("🟢", "green"), ("🟡", "gold"),
        ("🟣", "purple"), ("🩷", "pink"), ("🟠", "orange"), ("🩵", "cyan")]
HELP = ("🎵 Lyric Reel Bot\n\n"
        "1) Send your song (mp3/m4a/wav)\n2) Send the lyrics (text or .txt)\n"
        "3) Pick style with buttons, or type a prompt, then press ▶️ Start\n\n"
        "Themes: Spotify card · Big bold · Storyline (paper) · Player (wide 60:9)\n\n"
        "Prompt examples:\n• bold blue to gold 30fps\n• storyline\n• player 60:9 red\n• #ff00aa 1:1 hd\n"
        "• clip 0:01-0:50 | clip auto 45\n• title: Full Set | artist: Dhanda | font: Anton\n"
        "• intro off, hook off, outro off, sfx off, no react\n\n"
        "📷 Send a photo to use it as background / cover art.\n"
        "🎨 /edit - AI artistic music video (paper artbook: lyrics page + painted video)\n"
        "📤 /upload - big video upload page (up to 300 MB) for /edit\n"
        "🌈 Themes: Spotify card · Big bold · Storyline · Player 60:9 · 3D Perspective (+ all colours & gradients)\n"
        "Commands: /settings /status /cancel /lyrics /history /queue /reset /diag")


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
    sel = lambda n: tuple(cfg["accent"]) == COLORS[n] and not cfg["accent2"]
    rows = [[Btn(e + (" ✓" if sel(n) else ""), callback_data=f"col:{n}") for e, n in PICK[:4]],
            [Btn(e + (" ✓" if sel(n) else ""), callback_data=f"col:{n}") for e, n in PICK[4:]]]
    rows.append([Btn("🎨 All colors", callback_data="mc"), Btn("🌈 Gradients", callback_data="mgr"),
                 Btn("✨ Motion: " + ["Off", "Low", "High"][cfg.get("mg", 2)], callback_data="mgl")])
    if cfg["theme"] == "wide":
        rows.append([Btn(ck(cfg["wide"] == "60:9") + "60:9 (fixed)", callback_data="wd:60:9"),
                     Btn(ck(cfg["wide"] == "16:9") + "16:9", callback_data="wd:16:9"),
                     Btn(ck(cfg["cover_left"]) + "Cover on left", callback_data="cvl")])
    else:
        rows.append([Btn(ck(cfg["ratio"] == r) + r, callback_data=f"rat:{r}") for r in RATIOS])
    rows += [[Btn(ck(cfg["fps"] == f) + f"{f} fps", callback_data=f"fps:{f}") for f in (15, 24, 30, 60)],
             [Btn(ck(cfg["theme"] == "card") + "Spotify card", callback_data="th:card"),
              Btn(ck(cfg["theme"] == "bold") + "Big bold", callback_data="th:bold")],
             [Btn(ck(cfg["theme"] == "story") + "Storyline", callback_data="th:story"),
              Btn(ck(cfg["theme"] == "wide") + "Player 60:9", callback_data="th:wide")],
             [Btn(ck(cfg["theme"] == "persp") + "3D Perspective (player left, lyrics right)", callback_data="th:persp")],
             [Btn(ck(cfg["hd"]) + "HD", callback_data="hd"), Btn(ck(cfg["hook"]) + "🔥 Hook", callback_data="tg:hook"),
              Btn(ck(cfg["intro"]) + "🎧 Intro", callback_data="tg:intro"), Btn(ck(cfg["outro"]) + "🎬 Outro", callback_data="tg:outro")],
             [Btn(ck(cfg["sfx"]) + "🔊 SFX", callback_data="tg:sfx"), Btn(ck(cfg["reactive"]) + "🎵 Beat", callback_data="tg:reactive")],
             [Btn("🔊 SFX pack (AI suggests)", callback_data="sfxm")],
             [Btn("🔤 Font (AI)", callback_data="font"), Btn("✂️ Clip", callback_data="clip")],
             [Btn("👁 Preview", callback_data="prev"), Btn("▶️ Start", callback_data="go")],
             [Btn("📜 History", callback_data="hist"), Btn("🧾 Queue", callback_data="queue"), Btn("🗑 Reset", callback_data="reset")]]
    return Kb(rows)


def panel_text(job):
    return ("⚙️ Reel settings\n\n" + summary(job["cfg"]) +
            "\n\nChange with buttons, or just type a prompt (e.g. bold blue to gold 16:9).\n"
            "📷 Send a photo = background / cover art. Then press ▶️ Start.")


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


def queue_text(job=None):
    run = "someone is rendering now" if RUNNING[0] else "free"
    me = ""
    if job is not None and job in WAITING:
        me = f"\nYour position: {WAITING.index(job) + (1 if RUNNING[0] else 0)}"
    return f"🧾 Queue: renderer {run}, {len(WAITING)} waiting.{me}"


# ---------- commands ----------
async def cmd_start(update: Update, ctx):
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
        await update.message.reply_text(f"{job.get('stage_txt', 'Working')}\n{bar(p)} {p}%\n{queue_text(job)}", reply_markup=CANCEL_KB)
    else:
        await update.message.reply_text("No render running. Send a song or use /settings.")


async def cmd_queue(update: Update, ctx):
    await update.message.reply_text(queue_text(get_job(ctx)))


async def cmd_reset(update: Update, ctx):
    job = get_job(ctx)
    if job and job.get("running"):
        job["cancel"].set()
    drop_job(ctx)
    await update.message.reply_text("Cleared. Send a new song anytime 🎵")


async def cmd_diag(update: Update, ctx):
    if not allowed(update): return
    st = await update.message.reply_text("🩺 Checking...")
    import selftest
    deep = "deep" in (update.message.text or "")
    lines = await asyncio.to_thread(selftest.run_checks, deep)
    await st.edit_text("🩺 Diagnostics\n\n" + "\n".join(lines) + ("" if deep else "\n\nSend /diag deep to also test lyrics alignment."))


async def cmd_stats(update: Update, ctx):
    if OWNER and update.effective_user.id == OWNER:
        u, r = history.stats()
        await update.message.reply_text(f"📊 {u} users · {r} reels made · {len(WAITING)} waiting")


async def send_history(bot, chat_id, uid):
    items = history.recent(uid, 8)
    if not items:
        await bot.send_message(chat_id, "📜 No reels yet - make one first!"); return
    lines = []
    for n, e in enumerate(items, 1):
        when = time.strftime("%d %b %H:%M", time.localtime(e["ts"]))
        lines.append(f"{n}. {e.get('title') or 'Untitled'} · {THEME_NAMES.get(e['cfg'].get('theme'), '?')} · {e.get('ratio')} · {e.get('mb', 0):.0f} MB · {when}")
    kb = Kb([[Btn(f"📤 {n}. {(e.get('title') or 'Untitled')[:22]}", callback_data=f"hs:{e['id']}")] for n, e in enumerate(items, 1)])
    await bot.send_message(chat_id, "📜 Your recent reels (tap to get it again instantly):\n\n" + "\n".join(lines), reply_markup=kb)


async def cmd_history(update: Update, ctx):
    if allowed(update):
        await send_history(ctx.bot, update.effective_chat.id, update.effective_user.id)


# ---------- input ----------
async def on_audio(update: Update, ctx):
    if not allowed(update): return
    edit_bot.drop(ctx)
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
    cfg = new_cfg(); cfg["fps"] = max(15, min(60, DEFAULT_FPS))
    pend = ctx.user_data.pop("pending_cfg", None)
    if pend:
        pend.pop("bg", None)
        cfg.update(pend)
    cfg["title"] = cfg["title"] or (getattr(f, "title", None) or Path(name).stem)[:60]
    cfg["artist"] = cfg["artist"] or (getattr(f, "performer", None) or "")[:60]
    cover = os.path.join(d, "cover.jpg")
    if await asyncio.to_thread(extract_cover, path, cover):
        cfg["bg"] = cover
    if m.caption:
        parse_prompt(cfg, m.caption)
    ctx.user_data["job"] = dict(dir=d, audio=path, dur=dur, cfg=cfg, stage="lyrics", lyrics=None, lines=None,
                                running=False, feats=None)
    cov = "\n🌄 Album art found - used as background / cover." if cfg["bg"] else ""
    await status.edit_text(f"✅ Song received ({mmss(dur)}).{cov}\nNow send the lyrics (text message or .txt file).")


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
    await update.message.reply_text("🌄 Background / cover art set.")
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
    if job["stage"] == "clip":
        m = re.search(r"(\d+(?::\d+)?)\s*(?:-|to)\s*(\d+(?::\d+)?)", text)
        if not m:
            await update.message.reply_text("Send like 0:01-0:50"); return
        from config import parse_time
        a, b = parse_time(m.group(1)), parse_time(m.group(2))
        if b <= a:
            await update.message.reply_text("End must be after start."); return
        job["cfg"]["clip"], job["cfg"]["clip_auto"], job["stage"] = (a, min(b, job["dur"])), None, "ready"
        return await show_panel(ctx.bot, update.effective_chat.id, job)
    parse_prompt(job["cfg"], text)
    await show_panel(ctx.bot, update.effective_chat.id, job)


# ---------- font menu ----------
async def send_font_menu(bot, chat_id, job):
    st = await bot.send_message(chat_id, "🔤 Listening to the song to pick fonts...")
    if job.get("feats") is None:
        job["feats"] = await asyncio.to_thread(analyze_audio, job["audio"], True)
    vb = await asyncio.to_thread(vibe_from, job["feats"], job["lyrics"])
    sug = fontlib.suggest(vb["vibes"], 3)
    names = [n for n, _, _ in sug]
    job["font_list"] = names
    top = ", ".join(k for k, _ in sorted(vb["vibes"].items(), key=lambda kv: -kv[1])[:3])
    cfg = job["cfg"]
    im = await asyncio.to_thread(fontlib.preview, names, cfg["title"] or "Full Set",
                                 (job["lyrics"].splitlines() or ["lyrics"])[0][:34], 900, tuple(cfg["accent"]))
    b = io.BytesIO(); im.save(b, "JPEG", quality=90); b.seek(0)
    cap = (f"🔤 AI font picks - {vb['bpm']} BPM, vibe: {top}\n" +
           "\n".join(f"{k + 1}. {n} - {r}" for k, (n, _, r) in enumerate(sug)) +
           ("\n\nNote: Hindi (Devanagari) words use the Hindi font automatically." if vb["devanagari"] else ""))
    kb = Kb([[Btn(ck(cfg["font"] == n) + n, callback_data=f"fs:{k}")] for k, n in enumerate(names)] +
            [[Btn(ck(cfg["font"] == "auto") + "✨ Auto (AI picks)", callback_data="fauto"), Btn("📚 All fonts", callback_data="fall:0")],
             [Btn("⬅️ Back", callback_data="panel")]])
    await st.delete()
    await bot.send_photo(chat_id, b, caption=cap, reply_markup=kb)


def all_fonts_kb(job, page):
    names = list(fontlib.library().keys())
    job["font_all"] = names
    per = 10
    chunk = names[page * per:(page + 1) * per]
    rows = [[Btn(ck(job["cfg"]["font"] == n) + n, callback_data=f"fa:{page * per + k}")] for k, n in enumerate(chunk)]
    nav = []
    if page > 0: nav.append(Btn("◀️", callback_data=f"fall:{page - 1}"))
    if (page + 1) * per < len(names): nav.append(Btn("▶️", callback_data=f"fall:{page + 1}"))
    rows.append(nav + [Btn("⬅️ Back", callback_data="panel")])
    return Kb(rows)


CLIP_KB = Kb([[Btn("Full song", callback_data="cl:full"), Btn("✂️ Best 30s", callback_data="cl:30")],
              [Btn("✂️ Best 45s", callback_data="cl:45"), Btn("✂️ Best 60s", callback_data="cl:60")],
              [Btn("✍️ Custom (type 0:01-0:50)", callback_data="cl:custom")], [Btn("⬅️ Back", callback_data="panel")]])


# ---------- buttons ----------
async def on_cb(update: Update, ctx):
    q = update.callback_query
    if q.data.startswith("ed:"):
        return                                              # handled by /edit
    if not allowed(update):
        await q.answer(); return
    job = get_job(ctx)
    data = q.data
    uid, chat = q.from_user.id, q.message.chat_id
    if data == "cancel":
        if job and job.get("running"):
            job["cancel"].set(); await q.answer("Cancelling...")
        else:
            await q.answer("Nothing running")
        return
    if data == "queue":
        await q.answer(queue_text(job), show_alert=True); return
    if data == "hist":
        await q.answer(); await send_history(ctx.bot, chat, uid); return
    if data.startswith("hs:"):
        e = history.get(uid, data[3:])
        await q.answer()
        if not e:
            await q.message.reply_text("That reel is not in history any more."); return
        await ctx.bot.send_video(chat, e["file_id"], caption=f"📤 {e.get('title') or 'Reel'}", supports_streaming=True,
                                 reply_markup=Kb([[Btn("🔁 Remake with these settings", callback_data=f"hr:{e['id']}")]]))
        return
    if data.startswith("hr:"):
        e = history.get(uid, data[3:])
        await q.answer()
        if not e:
            return
        if e["cfg"].get("theme") == "artbook":
            await q.message.reply_text("That one was made with /edit - send /edit to make it again."); return
        cfg = dict(e["cfg"]); cfg["bg"] = None
        for k in ("accent", "accent2", "clip"):
            if cfg.get(k):
                cfg[k] = tuple(cfg[k])
        if job and not job.get("running"):
            keep_bg = job["cfg"].get("bg"); job["cfg"].update(cfg); job["cfg"]["bg"] = keep_bg
            await show_panel(ctx.bot, chat, job)
        else:
            ctx.user_data["pending_cfg"] = cfg
            await q.message.reply_text("Settings loaded 👍 Now send the song and I'll use the same style.")
        return
    if not job:
        await q.answer("Session expired. Send the song again.", show_alert=True); return
    if data == "panel":
        await q.answer(); await show_panel(ctx.bot, chat, job); return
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
        ctx.application.create_task(run_job(ctx.application, chat, uid, job, preview=(data == "prev")))
        return
    if data == "mc":
        await q.answer()
        cats = list(palettes.CATEGORIES)
        await q.message.reply_text("🎨 Pick a colour family (140+ colours - you can also type any colour name or #hex):",
                                   reply_markup=Kb([[Btn(c, callback_data=f"cc:{c}:0") for c in cats[i:i + 2]] for i in range(0, len(cats), 2)] +
                                                   [[Btn("⬅️ Back", callback_data="panel")]]))
        return
    if data.startswith("cc:"):
        _, cat, pg = data.split(":")
        allc = palettes.all_colors()
        names = [n for n in dict.fromkeys(palettes.CATEGORIES[cat].split()) if n in allc]
        pg = int(pg); chunk = names[pg * 12:(pg + 1) * 12]
        await q.answer()
        im = await asyncio.to_thread(palettes.color_sheet, chunk)
        b = io.BytesIO(); im.save(b, "JPEG", quality=90); b.seek(0)
        rows = [[Btn(n, callback_data=f"cp:{n}") for n in chunk[i:i + 3]] for i in range(0, len(chunk), 3)]
        nav = ([Btn("◀️", callback_data=f"cc:{cat}:{pg - 1}")] if pg > 0 else []) + ([Btn("▶️", callback_data=f"cc:{cat}:{pg + 1}")] if (pg + 1) * 12 < len(names) else [])
        await ctx.bot.send_photo(chat, b, caption=f"{cat} - tap a colour", reply_markup=Kb(rows + [nav + [Btn("🎨 Families", callback_data="mc"), Btn("⬅️ Back", callback_data="panel")]]))
        return
    if data.startswith("cp:"):
        rgb = palettes.all_colors().get(data[3:])
        if rgb:
            cfg["accent"], cfg["accent2"], cfg["grad"] = rgb, None, None
        await q.answer(data[3:]); await show_panel(ctx.bot, chat, job); return
    if data == "mgr" or data.startswith("gr:"):
        pg = 0 if data == "mgr" else int(data[3:])
        keys = list(palettes.GRADIENTS)
        chunk = keys[pg * 8:(pg + 1) * 8]
        await q.answer()
        im = await asyncio.to_thread(palettes.gradient_sheet, chunk)
        b = io.BytesIO(); im.save(b, "JPEG", quality=90); b.seek(0)
        rows = [[Btn(f"{i + 1}. {palettes.GRADIENTS[k][0]}", callback_data=f"gp:{k}")] for i, k in enumerate(chunk)]
        nav = ([Btn("◀️", callback_data=f"gr:{pg - 1}")] if pg > 0 else []) + ([Btn("▶️", callback_data=f"gr:{pg + 1}")] if (pg + 1) * 8 < len(keys) else [])
        await ctx.bot.send_photo(chat, b, caption=f"🌈 Gradients ({len(keys)}) - page {pg + 1}/{(len(keys) + 7) // 8}. You can also type e.g. 'royal purple' or 'black to purple'.",
                                 reply_markup=Kb(rows + [nav + [Btn("🚫 No gradient", callback_data="gp:none"), Btn("⬅️ Back", callback_data="panel")]]))
        return
    if data.startswith("gp:"):
        k = data[3:]
        cfg["grad"] = k if k in palettes.GRADIENTS else None
        if cfg["grad"]:
            cfg["accent2"] = None
        await q.answer("Gradient set" if cfg["grad"] else "Gradient cleared"); await show_panel(ctx.bot, chat, job); return
    if data == "sfxm":
        if not job.get("lyrics"):
            await q.answer("Send the lyrics first.", show_alert=True); return
        await q.answer()
        job["running"] = True
        try:
            if job.get("feats") is None:
                job["feats"] = await asyncio.to_thread(analyze_audio, job["audio"], True)
            vb = (await asyncio.to_thread(vibe_from, job["feats"], job["lyrics"]))["vibes"]
            txt, kb = sfx_ui.menu(cfg, vb, "sp", "panel")
            await q.message.reply_text(txt, reply_markup=kb)
        finally:
            job["running"] = False
        return
    if data.startswith("spp:"):
        await q.answer("Making preview...")
        await sfx_ui.send_demo(ctx.bot, chat, data[4:]); return
    if data.startswith("sp:"):
        cfg["sfx_pack"] = data[3:]; cfg["sfx"] = data[3:] != "none"
        await q.answer("SFX pack set"); await show_panel(ctx.bot, chat, job); return
    if data == "font":
        if not job.get("lyrics"):
            await q.answer("Send the lyrics first.", show_alert=True); return
        job["running"] = True
        await q.answer()
        try:
            await send_font_menu(ctx.bot, chat, job)
        finally:
            job["running"] = False
        return
    if data == "clip":
        await q.answer()
        await q.message.reply_text("✂️ Which part of the song?\nBest N s = AI picks the most energetic chorus-heavy part.", reply_markup=CLIP_KB)
        return
    if data.startswith("cl:"):
        v = data[3:]
        await q.answer()
        if v == "custom":
            job["stage"] = "clip"
            await q.message.reply_text("Send start-end, like 0:01-0:50"); return
        cfg["clip"] = None
        cfg["clip_auto"] = None if v == "full" else int(v)
        await show_panel(ctx.bot, chat, job); return
    if data == "fauto":
        cfg["font"] = "auto"; await q.answer("AI will pick the font")
        await show_panel(ctx.bot, chat, job); return
    if data.startswith("fall:"):
        await q.answer()
        await q.message.reply_text("📚 All fonts (bundled + your system + fonts/ folder):", reply_markup=all_fonts_kb(job, int(data[5:])))
        return
    if data.startswith(("fs:", "fa:")):
        lst = job.get("font_list" if data.startswith("fs:") else "font_all") or []
        k = int(data[3:])
        if k < len(lst):
            cfg["font"] = lst[k]; await q.answer(f"Font: {lst[k]}")
            await show_panel(ctx.bot, chat, job)
        else:
            await q.answer("Menu expired")
        return
    kind, _, val = data.partition(":")
    if kind == "col": cfg["accent"], cfg["accent2"] = COLORS[val], None
    elif kind == "rat": cfg["ratio"] = val
    elif kind == "wd": cfg["wide"] = val
    elif kind == "cvl": cfg["cover_left"] = not cfg["cover_left"]
    elif kind == "fps": cfg["fps"] = int(val)
    elif kind == "th":
        cfg["theme"] = val
        if val == "persp" and cfg["ratio"] == "9:16":
            cfg["ratio"] = "16:9"
    elif kind == "mgl": cfg["mg"] = (cfg.get("mg", 2) + 1) % 3
    elif kind == "hd": cfg["hd"] = not cfg["hd"]
    elif kind == "tg": cfg[val] = not cfg[val]
    await q.answer()
    try:
        await q.message.edit_text(panel_text(job), reply_markup=panel_kb(cfg))
    except BadRequest:
        pass


# ---------- queue ----------
def release():
    RUNNING[0] = None


async def wait_turn(job, status, kb=None):
    kb = kb or CANCEL_KB
    WAITING.append(job)
    try:
        last = None
        while not (WAITING[0] is job and RUNNING[0] is None):
            if job["cancel"].is_set():
                raise Cancelled()
            pos = WAITING.index(job) + (1 if RUNNING[0] else 0)
            if pos != last:
                last = pos
                await safe_edit(status, f"🧾 In queue - position {pos}\nI'll start automatically when it's your turn.", kb)
            await asyncio.sleep(1.5)
        RUNNING[0] = job
    finally:
        if job in WAITING:
            WAITING.remove(job)


# ---------- the job ----------
async def run_job(app, chat_id, user_id, job, preview=False):
    bot = app.bot
    cancel = threading.Event()
    job.update(cancel=cancel, pct=0, stage_txt="Starting...")
    cfg = job["cfg"]
    status = await bot.send_message(chat_id, "⏳ Starting...", reply_markup=CANCEL_KB)
    out = os.path.join(job["dir"], "reel.mp4")
    got_turn = False
    try:
        await wait_turn(job, status)
        got_turn = True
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
        await safe_edit(status, "🎧 Listening to the song & planning shots...", CANCEL_KB)
        if job.get("feats") is None and cfg["reactive"]:
            job["feats"] = await asyncio.to_thread(analyze_audio, job["audio"], True)
        if cfg.get("clip_auto"):
            a, b = best_clip(job["feats"] or await asyncio.to_thread(analyze_audio, job["audio"], True),
                             lines, cfg["clip_auto"], job["dur"])
            style.clip = (a, b)
            await safe_edit(status, f"✂️ Best part: {mmss(a)} - {mmss(b)}\n🎧 Planning shots...", CANCEL_KB)
        elif style.clip:
            style.clip = (style.clip[0], min(style.clip[1], job["dur"]))
        scene = await asyncio.to_thread(Scene, lines, job["audio"], style, job["feats"] if cfg["reactive"] else None)
        if scene.total > MAX_SECONDS and not preview:
            await safe_edit(status, f"Reel would be {int(scene.total)}s (hook + intro + outro included); limit is {MAX_SECONDS}s.\n"
                                    "Use ✂️ Clip (e.g. Best 45s) and press Start again.", None)
            return

        # 2a) preview = still frames
        if preview:
            imgs = []
            for pt in scene.preview_times():
                im = await asyncio.to_thread(scene.frame, pt)
                if im.width > 1400:
                    im = im.resize((1400, int(im.height * 1400 / im.width)))
                b = io.BytesIO(); im.save(b, "JPEG", quality=88); b.seek(0); imgs.append(b)
            for k in range(0, len(imgs), 10):
                await bot.send_media_group(chat_id, [InputMediaPhoto(i) for i in imgs[k:k + 10]])
            note = "" if job.get("mode") == "aligned" else "\n⚠️ Auto-sync failed - lines are spread evenly. Try a vocals-only file."
            await safe_edit(status, f"👁 Preview ready (font: {scene.font_choice}). Press ▶️ Start to render the full reel." + note, None)
            await show_panel(bot, chat_id, job)
            return

        # 2b) render with live % progress
        t_start = time.time()
        job["stage_txt"] = "🎬 Rendering reel"

        def prog(done, total, skipped):
            job["pct"] = int(done * 100 / total)
            job["done"], job["total"], job["skipped"] = done, total, skipped

        rfut = asyncio.ensure_future(asyncio.to_thread(render_video, scene, job["audio"], out, job["dir"], prog, cancel))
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
                    f"{resumed}\n\n{summary(cfg).splitlines()[1]} · {cfg['fps']}fps · {THEME_NAMES[cfg['theme']]} · {scene.font_choice}",
                    CANCEL_KB)
            await asyncio.wait({rfut}, timeout=1.2)
        await rfut

        # 3) send + save to history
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
        cap = "✅ Word-synced" if job.get("mode") == "aligned" else f"⚠️ Auto-sync failed: {(align_mod.LAST_ERROR or 'unknown')[:150]} - lines spread evenly"
        w, h = style.size
        with open(out, "rb") as fh:
            msg = await bot.send_video(chat_id, fh, caption=cap, width=w, height=h, supports_streaming=True,
                                       read_timeout=300, write_timeout=300)
        try:
            hcfg = {k: (list(v) if isinstance(v, tuple) else v) for k, v in cfg.items() if k != "bg"}
            history.add(user_id, dict(title=cfg["title"], cfg=hcfg, ratio=("60:9" if cfg["theme"] == "wide" and cfg["wide"] == "60:9" else
                                                                       cfg["wide"] if cfg["theme"] == "wide" else cfg["ratio"]),
                                      mb=mb, dur=round(scene.total), font=scene.font_choice, file_id=msg.video.file_id))
        except Exception:
            log.exception("history save failed")
        try: await status.delete()
        except Exception: pass
        await bot.send_message(chat_id, "Want another version? Change the settings below and press ▶️ Start - "
                                        "no need to send the song again (lyrics sync is saved). /history has all your reels.")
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
        if got_turn:
            RUNNING[0] = None
        job["running"] = False


# ---------- app ----------
UP_TOK, UP_FILES, UP_STATE = {}, {}, {}
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "300"))
UP_HTML = """<!doctype html><html><head><meta name=viewport content="width=device-width,initial-scale=1"><title>Upload</title>
<style>body{font-family:sans-serif;background:#111;color:#eee;padding:24px;max-width:560px;margin:auto}
button,input{font-size:18px;margin:10px 0}progress{width:100%;height:22px}</style></head><body>
<h2>📤 Upload your video</h2><p>Up to __MB__ MB. When it finishes the bot messages you on Telegram.</p>
<input type=file id=f accept="video/*"><br><button onclick="up()">Upload</button><br>
<progress id=p value=0 max=100></progress><div id=s></div>
<script>function up(){var f=document.getElementById('f').files[0];if(!f)return;var x=new XMLHttpRequest();
x.open('POST','/upload?t=__T__&name='+encodeURIComponent(f.name));
x.upload.onprogress=function(e){p.value=e.loaded/e.total*100;s.innerText=Math.round(e.loaded/1048576)+' / '+Math.round(e.total/1048576)+' MB'};
x.onload=function(){s.innerText=x.status==200?'✅ Done - go back to Telegram':'❌ '+x.responseText};x.send(f)}</script></body></html>"""


def public_url():
    name, port = os.getenv("CODESPACE_NAME"), os.getenv("PORT", "8080")
    dom = os.getenv("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN", "app.github.dev")
    return f"https://{name}-{port}.{dom}" if name else f"http://localhost:{port}"


async def up_page(request):
    t = request.query.get("t", "")
    if t not in UP_TOK or UP_TOK[t]["exp"] < time.time():
        return web.Response(text="Link expired - send /upload to the bot again.", status=403)
    return web.Response(text=UP_HTML.replace("__T__", t).replace("__MB__", str(MAX_UPLOAD_MB)), content_type="text/html")


async def up_post(request):
    t = request.query.get("t", "")
    info = UP_TOK.get(t)
    if not info or info["exp"] < time.time():
        return web.Response(text="expired", status=403)
    name = re.sub(r"[^\w.\- ()]", "_", os.path.basename(request.query.get("name", "video.mp4")))[:120] or "video.mp4"
    if Path(name).suffix.lower() not in edit_bot.VIDEO_EXT:
        return web.Response(text="only video files (mp4, mov, mkv, webm, avi)", status=400)
    os.makedirs(edit_bot.INBOX, exist_ok=True)
    dest = os.path.join(edit_bot.INBOX, name)
    if os.path.exists(dest):
        dest = os.path.join(edit_bot.INBOX, f"{Path(name).stem}_{uuid.uuid4().hex[:4]}{Path(name).suffix}")
    limit, size = MAX_UPLOAD_MB * 1024 * 1024, 0
    with open(dest, "wb") as f:
        async for chunk in request.content.iter_chunked(1 << 20):
            size += len(chunk)
            if size > limit:
                f.close(); os.remove(dest)
                return web.Response(text=f"too big (max {MAX_UPLOAD_MB} MB)", status=413)
            f.write(chunk)
    fid = uuid.uuid4().hex[:8]
    UP_FILES[fid] = os.path.basename(dest)
    bot = UP_STATE.get("bot")
    if bot:
        asyncio.create_task(bot.send_message(info["chat"], f"✅ Uploaded {os.path.basename(dest)} ({size / 1e6:.0f} MB)",
                                             reply_markup=Kb([[Btn("🎨 Use in /edit", callback_data=f"ed:use:{fid}")]])))
    return web.json_response({"ok": True, "mb": round(size / 1e6, 1)})


async def cmd_upload(update: Update, ctx):
    if not allowed(update): return
    tok = secrets.token_urlsafe(9)
    UP_TOK[tok] = dict(chat=update.effective_chat.id, uid=update.effective_user.id, exp=time.time() + 3 * 3600)
    await update.message.reply_text(
        f"📤 Upload page (up to {MAX_UPLOAD_MB} MB, valid 3 hours):\n{public_url()}/upload?t={tok}\n\n"
        f"In Codespaces: if the page does not open, go to the PORTS tab, find port {os.getenv('PORT', '8080')} and set Visibility to Public.\n"
        "When the upload finishes I will message you with a 'Use in /edit' button.")


async def health(_):
    return web.Response(text="ok")


async def post_init(app):
    log.info("ffmpeg: %s | fonts: %d", ffmpeg_exe(), len(fontlib.library()))
    UP_STATE["bot"] = app.bot
    web_app = web.Application(); web_app.router.add_get("/", health)
    web_app.router.add_get("/upload", up_page); web_app.router.add_post("/upload", up_post)
    runner = web.AppRunner(web_app); await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", "8080"))).start()


def main():
    app = (Application.builder().token(TOKEN).post_init(post_init)
           .read_timeout(60).write_timeout(300).connect_timeout(30).build())
    for name, fn in (("start", cmd_start), ("help", cmd_start), ("settings", cmd_settings), ("lyrics", cmd_lyrics),
                     ("cancel", cmd_cancel), ("status", cmd_status), ("reset", cmd_reset), ("history", cmd_history),
                     ("queue", cmd_queue), ("stats", cmd_stats), ("diag", cmd_diag), ("upload", cmd_upload)):
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(CallbackQueryHandler(on_cb))
    app.add_handler(MessageHandler(filters.AUDIO | filters.VOICE, on_audio))
    app.add_handler(MessageHandler(filters.Document.ALL, on_document))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    edit_bot.register(app, dict(allowed=allowed, safe_edit=safe_edit, bar=bar, wait_turn=wait_turn, release=release,
                                MAX_SECONDS=MAX_SECONDS, send_history=send_history, UP_FILES=UP_FILES))
    asyncio.set_event_loop(asyncio.new_event_loop())        # Python 3.12+/3.14: run_polling needs a current loop
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
