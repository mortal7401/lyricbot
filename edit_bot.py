"""/edit - AI artistic music-video editor (paper artbook) : Telegram flow."""
import asyncio, io, logging, os, re, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path

from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb, InputMediaPhoto, Update
from telegram.error import BadRequest
from telegram.ext import (ApplicationHandlerStop, CallbackQueryHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)

import fontlib, history, sfx, sfx_ui
from align import align_lyrics
import align as align_mod
from analysis import analyze_audio, best_clip, vibe_from
from common import Cancelled, Line, Style, mmss
from render import render_video, shrink_video
from artbook import painter, scenes
from artbook.editor import TYPOGRAPHY, ArtScene

log = logging.getLogger("edit")
H = {}                                                       # helpers injected by bot.py
HERE = os.path.dirname(os.path.abspath(__file__))
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
LV = ["low", "med", "high"]
PS_NAMES = {"watercolor": "Watercolor", "pencil": "Pencil", "charcoal": "Charcoal", "ink": "Ink", "oil": "Oil", "mixed": "Mixed"}
TY_NAMES = {"handwritten": "Handwritten", "vintage": "Vintage", "editorial": "Editorial", "minimal": "Minimal",
            "calligraphy": "Calligraphy", "typewriter": "Typewriter", "serif": "Serif", "cinematic": "Cinematic"}
ED_CANCEL = Kb([[Btn("❌ Cancel", callback_data="ed:cancel")]])
ED_RESUME = Kb([[Btn("▶️ Resume", callback_data="ed:go"), Btn("⚙️ Settings", callback_data="ed:panel")]])
INBOX = os.path.join(HERE, "inbox")
INTRO = ("🎨 AI ARTISTIC VIDEO EDITOR\n\n"
         "I turn your music video into a hand-painted paper artbook:\n"
         "📖 left page = hand-written lyrics · right page = the video painted stroke by stroke\n\n"
         "Step 1 - give me your VIDEO. Best ways (big files OK):\n"
         "  • send /upload - I give you a page to upload up to 300 MB from your browser\n"
         "  • or drag the file into the `inbox` folder in Codespaces, then send me its name (or send: inbox)\n"
         "  • or send the file here (Telegram limit: 20 MB)\n"
         "  • or paste a link (YouTube often blocks cloud servers, so the file way is more reliable)\n"
         "Only use videos you own or have permission to edit and reuse.")


def inbox_files():
    if not os.path.isdir(INBOX):
        return []
    return sorted(f for f in os.listdir(INBOX) if Path(f).suffix.lower() in VIDEO_EXT)


def find_inbox(name):
    name = (name or "").strip().strip("\"'")
    for f in inbox_files():
        if f.lower() == name.lower() or Path(f).stem.lower() == name.lower():
            return f
    return None


def new_ecfg():
    return dict(paint="watercolor", typo="handwritten", custom_font=None, portrait="med", paper="med", brush="med",
                res="720", fps=60, intro=True, outro=True, sfx=True, sfx_pack="auto", clip=None, clip_auto=None,
                brand="ARJVX", hook_idx=0, shot_seed=0, offset=0.0, fscale=1.0, lscale=1.0, ink=1.0, anim=1.0,
                hl=None, title="", artist="")


def ck(on): return "✅ " if on else ""


def _t(x): return f"{int(x // 60)}:{int(x % 60):02d}"


def ed_text(ed):
    c = ed["cfg"]
    clip = f"AI best {c['clip_auto']}s" if c["clip_auto"] else (f"{_t(c['clip'][0])}-{_t(c['clip'][1])}" if c["clip"] else "full song")
    typo = c["custom_font"] if c["custom_font"] else TY_NAMES[c["typo"]]
    return ("📖 Artbook settings\n\n"
            f"🖌 Style: {PS_NAMES[c['paint']]}   ✍️ Typography: {typo}\n"
            f"🧑‍🎨 Portrait: {c['portrait']}   📄 Paper: {c['paper']}   🎨 Brush: {c['brush']}\n"
            f"📐 {'1080x1920' if c['res'] == '1080' else '720x1280'} · {c['fps']} fps   ✂️ {clip}\n"
            f"🎧 Intro {'on' if c['intro'] else 'off'} · 🎬 Outro {'on' if c['outro'] else 'off'} · "
            f"🔊 SFX {('AI picks' if c['sfx_pack'] == 'auto' else sfx.PACKS[c['sfx_pack']][0]) if c['sfx'] else 'off'}\n"
            f"🎯 Hook: {'auto' if c['hook_idx'] == 0 else '#' + str(c['hook_idx'] + 1)} · ⏱ Lyric timing {c['offset']:+.1f}s · 🏷 Brand: {c['brand']}\n\n"
            "Type to tweak: brand: NAME · title: X | artist: Y · size 1.2 · spacing 1.3 · opacity 0.8 · "
            "highlight red · speed 1.5 · clip 0:01-0:50\n📎 Send a .ttf file to use your own font.")


def ed_kb(c):
    P = lambda k: Btn(ck(c["paint"] == k) + PS_NAMES[k], callback_data=f"ed:ps:{k}")
    T = lambda k: Btn(ck(c["typo"] == k and not c["custom_font"]) + TY_NAMES[k][:9], callback_data=f"ed:ty:{k}")
    Cy = lambda lab, key: Btn(f"{lab}: {c[key]}", callback_data=f"ed:cy:{key}")
    rows = [[P("watercolor"), P("pencil"), P("charcoal")], [P("ink"), P("oil"), P("mixed")],
            [T("handwritten"), T("vintage"), T("editorial"), T("minimal")],
            [T("calligraphy"), T("typewriter"), T("serif"), T("cinematic")],
            [Cy("🧑‍🎨 Portrait", "portrait"), Cy("📄 Paper", "paper"), Cy("🎨 Brush", "brush")],
            [Btn(ck(c["res"] == "720") + "720p", callback_data="ed:res:720"), Btn(ck(c["res"] == "1080") + "1080p", callback_data="ed:res:1080"),
             Btn(ck(c["fps"] == 30) + "30 fps", callback_data="ed:fps:30"), Btn(ck(c["fps"] == 60) + "60 fps", callback_data="ed:fps:60")],
            [Btn(ck(c["intro"]) + "🎧 Intro", callback_data="ed:tg:intro"), Btn(ck(c["outro"]) + "🎬 Outro", callback_data="ed:tg:outro"),
             Btn(ck(c["sfx"]) + "🔊 SFX", callback_data="ed:tg:sfx")],
            [Btn("🔊 SFX pack (AI)", callback_data="ed:sfxm"), Btn("✂️ Clip", callback_data="ed:clip")],
            [Btn("🎯 Hook: " + ("auto" if c["hook_idx"] == 0 else f"#{c['hook_idx'] + 1}"), callback_data="ed:hook"),
             Btn("🔄 Re-roll shots", callback_data="ed:reroll")],
            [Btn("⏪ Lyrics -0.2s", callback_data="ed:off:-0.2"), Btn("⏩ Lyrics +0.2s", callback_data="ed:off:0.2")],
            [Btn("👁 Preview", callback_data="ed:prev"), Btn("▶️ Start", callback_data="ed:go")],
            [Btn("📜 History", callback_data="ed:hist"), Btn("🗑 Reset", callback_data="ed:reset")]]
    return Kb(rows)


async def show_panel(bot, chat_id, ed):
    await bot.send_message(chat_id, ed_text(ed), reply_markup=ed_kb(ed["cfg"]))


def drop(ctx):
    ed = ctx.user_data.pop("edit", None)
    if ed:
        shutil.rmtree(ed.get("dir", ""), ignore_errors=True)


def reset_source(ed):
    for k in ("info", "audio", "feats", "lines", "dur", "frames_h"):
        ed[k] = None


async def download(tg_file, path):
    await (await tg_file.get_file()).download_to_drive(path)


def download_url(url, outdir):
    """Download a video the user owns / may reuse, via yt-dlp. No cookies, no restriction bypass."""
    out = os.path.join(outdir, "source.%(ext)s")
    r = subprocess.run([sys.executable, "-m", "yt_dlp", "--no-playlist", "--no-warnings", "-f",
                        "bv*[height<=720]+ba/b[height<=720]/b", "--merge-output-format", "mp4", "-o", out, url],
                       capture_output=True, text=True, timeout=1200)
    if r.returncode != 0:
        err = (r.stderr or "").strip()
        if "No module named" in err:
            raise RuntimeError("yt-dlp is not installed. In the terminal run:  pip install yt-dlp")
        raise RuntimeError((err.splitlines() or ["download failed"])[-1][:220])
    for f in os.listdir(outdir):
        if f.startswith("source."):
            return os.path.join(outdir, f)
    raise RuntimeError("download finished but no file was found")


# ---------- commands + inputs ----------
def new_session():
    ed = dict(dir=tempfile.mkdtemp(prefix="edit_"), stage="source", cfg=new_ecfg(), running=False, video=None, lyrics=None, url=None)
    reset_source(ed)
    return ed


async def cmd_edit(update: Update, ctx):
    if not H["allowed"](update):
        return
    drop(ctx)
    ed = new_session()
    ctx.user_data["edit"] = ed
    await update.message.reply_text(INTRO)


def parse_tweaks(cfg, text):
    low = text.lower()
    for key in ("title", "artist", "brand"):
        m = re.search(key + r"\s*[:=]\s*([^|\n]+)", text, re.I)
        if m:
            cfg[key] = m.group(1).strip()[:40]; low = low.replace(m.group(0).lower(), " ")
    num = lambda pat, lo, hi, key: cfg.__setitem__(key, max(lo, min(hi, float(re.search(pat, low).group(1))))) if re.search(pat, low) else None
    num(r"\bsize\s*(\d+(?:\.\d+)?)", 0.6, 2.0, "fscale"); num(r"\bspacing\s*(\d+(?:\.\d+)?)", 0.8, 2.0, "lscale")
    num(r"\bopacity\s*(\d+(?:\.\d+)?)", 0.3, 1.0, "ink"); num(r"\bspeed\s*(\d+(?:\.\d+)?)", 0.5, 2.5, "anim")
    m = re.search(r"highlight\s*(#[0-9a-f]{6}|[a-z]+)", low)
    if m:
        from config import COLORS
        tok = m.group(1)
        if tok.startswith("#"):
            cfg["hl"] = tuple(int(tok[i:i + 2], 16) for i in (1, 3, 5))
        elif tok in COLORS:
            cfg["hl"] = COLORS[tok]
    m = re.search(r"clip\s*auto\s*(\d+)?", low)
    if m:
        cfg["clip_auto"] = max(10, min(120, int(m.group(1) or 45))); cfg["clip"] = None
    m = re.search(r"clip\s*(\d+(?::\d+)?)\s*(?:-|to)\s*(\d+(?::\d+)?)", low)
    if m:
        from config import parse_time
        a, b = parse_time(m.group(1)), parse_time(m.group(2))
        if b > a:
            cfg["clip"], cfg["clip_auto"] = (a, b), None


async def ed_input(update: Update, ctx):
    ed = ctx.user_data.get("edit")
    m = update.message
    if not ed or m is None or not H["allowed"](update):
        return
    chat = update.effective_chat.id
    doc = m.document
    ext = Path(doc.file_name or "").suffix.lower() if doc else ""
    is_video = bool(m.video) or (doc and (ext in VIDEO_EXT or (doc.mime_type or "").startswith("video/")))
    if ed["running"]:
        if is_video or m.text:
            await m.reply_text("A render is running. Use the ❌ Cancel button first."); raise ApplicationHandlerStop
        return
    if is_video:
        f = m.video or doc
        if f.file_size and f.file_size > 20 * 1024 * 1024:
            await m.reply_text("Telegram bots can download only up to 20 MB. Send a smaller file, or paste a link instead.")
            raise ApplicationHandlerStop
        st = await m.reply_text("⬇️ Downloading video...")
        path = os.path.join(ed["dir"], "source" + (Path(getattr(f, "file_name", "") or "v.mp4").suffix or ".mp4"))
        await download(f, path)
        ed["video"] = path; reset_source(ed)
        ed["stage"] = "ready" if ed["lyrics"] else "lyrics"
        await st.edit_text("✅ Video received." + ("" if ed["lyrics"] else "\n\nStep 2 - send the song LYRICS (text or .txt). I never invent lyrics."))
        if ed["lyrics"]:
            await show_panel(ctx.bot, chat, ed)
        raise ApplicationHandlerStop
    if doc and ext in (".ttf", ".otf"):
        dest = os.path.join(HERE, "fonts", Path(doc.file_name).name)
        await download(doc, dest)
        lib = fontlib.library(refresh=True)
        name = Path(doc.file_name).stem.replace("-", " ").replace("_", " ")
        ed["cfg"]["custom_font"] = name if name in lib else None
        await m.reply_text(f"🔤 Font added: {name}")
        if ed["stage"] in ("ready", "lyrics"):
            await show_panel(ctx.bot, chat, ed)
        raise ApplicationHandlerStop
    text = None
    if doc and ext == ".txt" and ed["stage"] in ("lyrics", "ready"):
        text = (await (await doc.get_file()).download_as_bytearray()).decode("utf-8", errors="ignore")
    elif m.text and not doc:
        text = m.text
    if text is None:
        return
    if text and not doc and ed["stage"] in ("source", "ready", "lyrics"):
        hit = find_inbox(text)
        if text.strip().lower() in ("inbox", "list", "files"):
            fl = inbox_files()
            await m.reply_text("📂 Files in the inbox folder:\n" + "\n".join(f"• {f}" for f in fl) + "\n\nSend a name to use it." if fl else
                               "📂 The inbox folder is empty. Drag your video into the `inbox` folder in Codespaces first.")
            raise ApplicationHandlerStop
        if hit:
            ext2 = Path(hit).suffix
            dest = os.path.join(ed["dir"], "source" + ext2)
            await asyncio.to_thread(shutil.copyfile, os.path.join(INBOX, hit), dest)
            ed["video"] = dest; reset_source(ed)
            ed["stage"] = "ready" if ed["lyrics"] else "lyrics"
            await m.reply_text(f"✅ Using {hit}" + ("" if ed["lyrics"] else "\n\nStep 2 - send the song LYRICS (text or .txt). I never invent lyrics."))
            if ed["lyrics"]:
                await show_panel(ctx.bot, chat, ed)
            raise ApplicationHandlerStop
    if ed["stage"] == "source":
        mu = re.search(r"https?://\S+", text)
        if mu:
            ed["url"] = mu.group(0)
            await m.reply_text("🔗 Link received.\n\nI can only download videos that YOU own or have permission to edit and reuse. "
                               "I don't bypass any restrictions.",
                               reply_markup=Kb([[Btn("✅ I own it / I have permission", callback_data="ed:ok")], [Btn("❌ Cancel", callback_data="ed:reset")]]))
        else:
            fl = inbox_files()
            await m.reply_text("Send a video file (≤20 MB), a link, or the name of a file in the `inbox` folder." +
                               (("\n\n📂 inbox: " + ", ".join(fl)) if fl else ""))
        raise ApplicationHandlerStop
    if ed["stage"] == "lyrics" or (doc and ed["stage"] in ("lyrics", "ready")):
        if len([l for l in text.splitlines() if l.strip()]) < 2:
            await m.reply_text("Send at least 2 lines of lyrics.")
        else:
            ed["lyrics"], ed["lines"], ed["stage"] = text, None, "ready"
            await show_panel(ctx.bot, chat, ed)
        raise ApplicationHandlerStop
    if ed["stage"] == "clip":
        parse_tweaks(ed["cfg"], "clip " + text)
        ed["stage"] = "ready"
        await show_panel(ctx.bot, chat, ed)
        raise ApplicationHandlerStop
    parse_tweaks(ed["cfg"], text)
    await show_panel(ctx.bot, chat, ed)
    raise ApplicationHandlerStop


# ---------- preparing the source ----------
def prepare(ed, height):
    if ed.get("info") is None:
        ed["info"] = scenes.analyze_video(ed["video"])
        if not ed["info"]["has_video"]:
            raise RuntimeError("that file has no video stream")
        ed["audio"] = scenes.extract_audio(ed["video"], os.path.join(ed["dir"], "audio.wav"))
        ed["dur"] = ed["info"]["duration"]
        ed["feats"] = analyze_audio(ed["audio"])
    if ed.get("frames_h") != height:
        fd = os.path.join(ed["dir"], "frames")
        shutil.rmtree(fd, ignore_errors=True)
        scenes.extract_frames(ed["video"], fd, 12, height)
        ed["frames_h"] = height


# ---------- buttons ----------
async def on_ed_cb(update: Update, ctx):
    q = update.callback_query
    ed = ctx.user_data.get("edit")
    data = q.data
    chat, uid = q.message.chat_id, q.from_user.id
    try:
        if not H["allowed"](update):
            await q.answer(); return
        if data.startswith("ed:use:"):
            name = H["UP_FILES"].get(data[7:])
            src = os.path.join(INBOX, name) if name else None
            if not src or not os.path.exists(src):
                await q.answer("File not found - upload again.", show_alert=True); return
            if not ed:
                ed = new_session(); ctx.user_data["edit"] = ed
            if ed.get("running"):
                await q.answer("Render running.", show_alert=True); return
            await q.answer("Using it")
            dest = os.path.join(ed["dir"], "source" + Path(name).suffix)
            await asyncio.to_thread(shutil.copyfile, src, dest)
            ed["video"] = dest; reset_source(ed)
            ed["stage"] = "ready" if ed["lyrics"] else "lyrics"
            await q.message.reply_text(f"✅ Using {name}" + ("" if ed["lyrics"] else "\n\nStep 2 - send the song LYRICS (text or .txt). I never invent lyrics."))
            if ed["lyrics"]:
                await show_panel(ctx.bot, chat, ed)
            return
        if data == "ed:cancel":
            if ed and ed.get("running"):
                ed["cancel"].set(); await q.answer("Cancelling...")
            else:
                await q.answer("Nothing running")
            return
        if data == "ed:hist":
            await q.answer(); await H["send_history"](ctx.bot, chat, uid); return
        if not ed:
            await q.answer("Session expired - send /edit again.", show_alert=True); return
        if data == "ed:reset":
            if ed.get("running"): ed["cancel"].set()
            drop(ctx); await q.answer("Cleared"); await q.message.reply_text("Cleared. Send /edit to start again."); return
        if data == "ed:panel":
            await q.answer(); await show_panel(ctx.bot, chat, ed); return
        if ed.get("running"):
            await q.answer("Render running - cancel first to change settings.", show_alert=True); return
        c = ed["cfg"]
        if data == "ed:ok":
            await q.answer()
            st = await ctx.bot.send_message(chat, "⬇️ Downloading... (needs yt-dlp)")
            ed["running"] = True
            try:
                path = await asyncio.to_thread(download_url, ed["url"], ed["dir"])
                ed["video"] = path; reset_source(ed)
                ed["stage"] = "ready" if ed["lyrics"] else "lyrics"
                await H["safe_edit"](st, "✅ Video downloaded." + ("" if ed["lyrics"] else "\n\nStep 2 - send the song LYRICS (text or .txt)."))
                if ed["lyrics"]:
                    await show_panel(ctx.bot, chat, ed)
            except Exception as e:
                msg = str(e)
                if "Sign in" in msg or "bot" in msg.lower() or "403" in msg:
                    msg = ("YouTube blocked the download - it blocks cloud servers like Codespaces.\n\n"
                           "Use your own file instead: YouTube Studio -> Content -> ⋮ -> Download, then drag it into "
                           "the `inbox` folder in Codespaces and send me its name.")
                await H["safe_edit"](st, f"❌ {msg}")
            finally:
                ed["running"] = False
            return
        if data == "ed:sfxm":
            await q.answer()
            if not ed.get("video"):
                await q.message.reply_text("Send the video first."); return
            ed["running"] = True
            try:
                if ed.get("info") is None:
                    await asyncio.to_thread(prepare, ed, 720)
                vb = (await asyncio.to_thread(vibe_from, ed["feats"], ed["lyrics"] or ""))["vibes"]
                txt, kb = sfx_ui.menu(c, vb, "ed:sp", "ed:panel")
                await q.message.reply_text(txt, reply_markup=kb)
            except Exception as e:
                await q.message.reply_text(f"❌ {e}")
            finally:
                ed["running"] = False
            return
        if data.startswith("ed:spp:"):
            await q.answer("Making preview...")
            await sfx_ui.send_demo(ctx.bot, chat, data[7:]); return
        if data.startswith("ed:sp:"):
            c["sfx_pack"] = data[6:]; c["sfx"] = data[6:] != "none"
            await q.answer("SFX pack set"); await show_panel(ctx.bot, chat, ed); return
        if data == "ed:clip":
            await q.answer()
            await q.message.reply_text("✂️ Which part of the song?", reply_markup=Kb(
                [[Btn("Full song", callback_data="ed:cl:full"), Btn("✂️ Best 30s", callback_data="ed:cl:30")],
                 [Btn("✂️ Best 45s", callback_data="ed:cl:45"), Btn("✂️ Best 60s", callback_data="ed:cl:60")],
                 [Btn("✍️ Custom (type 0:01-0:50)", callback_data="ed:cl:custom")], [Btn("⬅️ Back", callback_data="ed:panel")]]))
            return
        if data.startswith("ed:cl:"):
            v = data[6:]
            await q.answer()
            if v == "custom":
                ed["stage"] = "clip"; await q.message.reply_text("Send start-end, like 0:01-0:50"); return
            c["clip"], c["clip_auto"] = None, (None if v == "full" else int(v))
            await show_panel(ctx.bot, chat, ed); return
        if data in ("ed:go", "ed:prev"):
            if not (ed.get("video") and ed.get("lyrics")):
                await q.answer("Send the video and the lyrics first.", show_alert=True); return
            ed["running"] = True
            await q.answer()
            ctx.application.create_task(run_edit(ctx.application, chat, uid, ed, preview=(data == "ed:prev")))
            return
        kind, _, val = data[3:].partition(":")
        if kind == "ps": c["paint"] = val
        elif kind == "ty": c["typo"], c["custom_font"] = val, None
        elif kind == "cy": c[val] = LV[(LV.index(c[val]) + 1) % 3]
        elif kind == "res": c["res"] = val
        elif kind == "fps": c["fps"] = int(val)
        elif kind == "tg": c[val] = not c[val]
        elif kind == "hook": c["hook_idx"] = (c["hook_idx"] + 1) % 3
        elif kind == "reroll": c["shot_seed"] += 1
        elif kind == "off": c["offset"] = round(max(-3, min(3, c["offset"] + float(val))), 1)
        await q.answer()
        try:
            await q.message.edit_text(ed_text(ed), reply_markup=ed_kb(c))
        except BadRequest:
            pass
    finally:
        raise ApplicationHandlerStop


# ---------- the job ----------
async def run_edit(app, chat_id, user_id, ed, preview=False):
    bot, safe_edit, bar = app.bot, H["safe_edit"], H["bar"]
    cancel = threading.Event()
    ed.update(cancel=cancel, pct=0)
    c = ed["cfg"]
    status = await bot.send_message(chat_id, "⏳ Starting...", reply_markup=ED_CANCEL)
    out = os.path.join(ed["dir"], "artbook.mp4")
    got = False
    try:
        await H["wait_turn"](ed, status, ED_CANCEL)
        got = True
        size = (1080, 1920) if c["res"] == "1080" else (720, 1280)
        await safe_edit(status, "🎵 Analyzing music & scenes...", ED_CANCEL)
        await asyncio.to_thread(prepare, ed, 900 if c["res"] == "1080" else 720)
        if not ed.get("lines"):                                       # 📝 synchronise lyrics
            t0 = time.time()
            fut = asyncio.ensure_future(asyncio.to_thread(align_lyrics, ed["audio"], ed["lyrics"], ed["dur"]))
            while not fut.done():
                if cancel.is_set():
                    fut.add_done_callback(lambda f: f.exception() is None and ed.update(lines=f.result()[0], mode=f.result()[1]))
                    raise Cancelled()
                await safe_edit(status, f"📝 Synchronizing lyrics...  ⏱ {mmss(time.time() - t0)}\n(first time is slow - the AI model downloads)", ED_CANCEL)
                await asyncio.wait({fut}, timeout=2.0)
            ed["lines"], ed["mode"] = await fut
        off = c["offset"]
        lines = [Line([(w, s + off, e + off) for w, s, e in l.words]) for l in ed["lines"]]
        clip = c["clip"]
        if c["clip_auto"]:
            clip = best_clip(ed["feats"], lines, c["clip_auto"], ed["dur"])
            await safe_edit(status, f"✂️ Best part: {mmss(clip[0])}-{mmss(clip[1])}\n🎨 Creating artwork...", ED_CANCEL)
        elif clip:
            clip = (clip[0], min(clip[1], ed["dur"]))
        style = Style(theme="artbook", size=size, fps=c["fps"], intro=c["intro"], outro=c["outro"], sfx=c["sfx"],
                      sfx_pack=c["sfx_pack"], clip=clip, title=c["title"] or Path(ed["video"]).stem[:30],
                      artist=c["artist"], accent=tuple(c["hl"] or (255, 60, 70)), crf=20)
        await safe_edit(status, "🎨 Creating artwork & planning scenes...", ED_CANCEL)
        opts = dict(paint=c["paint"], typo=c["typo"], custom_font=c["custom_font"], portrait=c["portrait"], paper=c["paper"],
                    brush=c["brush"], shot_seed=c["shot_seed"], brand=c["brand"], hook_idx=c["hook_idx"], fscale=c["fscale"],
                    lscale=c["lscale"], ink=c["ink"], anim=c["anim"], hl=c["hl"])
        scene = await asyncio.to_thread(ArtScene, lines, ed["audio"], style, ed["feats"], ed["info"],
                                        os.path.join(ed["dir"], "frames"), opts)
        if scene.total > H["MAX_SECONDS"] and not preview:
            await safe_edit(status, f"Video would be {int(scene.total)}s; limit is {H['MAX_SECONDS']}s.\nUse ✂️ Clip (e.g. Best 45s).", None)
            return
        if preview:
            imgs = []
            for pt in scene.preview_times():
                im = await asyncio.to_thread(scene.frame, pt)
                b = io.BytesIO(); im.save(b, "JPEG", quality=88); b.seek(0); imgs.append(b)
            await bot.send_media_group(chat_id, [InputMediaPhoto(i) for i in imgs[:10]])
            note = "" if ed.get("mode") == "aligned" else f"\n⚠️ Auto-sync failed: {align_mod.LAST_ERROR or 'unknown'} - lines are spread evenly."
            await safe_edit(status, f"👁 Preview ready (font: {scene.font_choice}, SFX: {sfx.PACKS[scene.sfx_pack][0]}). Press ▶️ Start." + note, None)
            await show_panel(bot, chat_id, ed)
            return

        t_start = time.time()

        def prog(done, total, skipped):
            ed["pct"], ed["done"], ed["total"], ed["skipped"] = int(done * 100 / total), done, total, skipped

        rfut = asyncio.ensure_future(asyncio.to_thread(render_video, scene, ed["audio"], out, ed["dir"], prog, cancel))
        last = -1
        while not rfut.done():
            p = ed.get("pct", 0)
            if p != last:
                last = p
                d, tot, sk = ed.get("done", 0), ed.get("total", 1), ed.get("skipped", 0)
                el = time.time() - t_start
                eta = el / max(1, d - sk) * (tot - d) if d > sk else 0
                stage = "🎬 Rendering final video" if p > 3 else "🎨 Painting the scenes"
                await safe_edit(status, f"{stage}\n{bar(p)} {p}%\nFrame {d:,}/{tot:,}   ⏱ {mmss(el)}   ETA ~{mmss(eta)}"
                                        f"{chr(10) + '↩️ Resumed' if sk else ''}\n\n{PS_NAMES[c['paint']]} · {scene.font_choice} · {size[0]}x{size[1]} · {c['fps']}fps",
                                ED_CANCEL)
            await asyncio.wait({rfut}, timeout=1.2)
        await rfut

        mb = os.path.getsize(out) / 1e6
        if mb >= 48:
            await safe_edit(status, "📦 Compressing for Telegram (50 MB limit)...", None)
            await asyncio.to_thread(shrink_video, out)
            mb = os.path.getsize(out) / 1e6
        if mb >= 49:
            await safe_edit(status, f"Video is {mb:.0f} MB - above Telegram's 50 MB bot limit.\nTry 720p / 30 fps or a shorter clip.", None)
            await show_panel(bot, chat_id, ed); return
        await safe_edit(status, "📤 Uploading...", None)
        cap = "✅ Word-synced" if ed.get("mode") == "aligned" else f"⚠️ Auto-sync failed ({align_mod.LAST_ERROR[:90] or 'unknown'}) - lines spread evenly"
        with open(out, "rb") as fh:
            msg = await bot.send_video(chat_id, fh, caption=cap, width=size[0], height=size[1], supports_streaming=True,
                                       read_timeout=300, write_timeout=300)
        try:
            hc = {k: (list(v) if isinstance(v, tuple) else v) for k, v in c.items()}
            hc["theme"] = "artbook"
            history.add(user_id, dict(title=style.title, cfg=hc, ratio=f"9:16 {c['fps']}fps", mb=mb, dur=round(scene.total),
                                      font=scene.font_choice, file_id=msg.video.file_id))
        except Exception:
            log.exception("history save failed")
        try: await status.delete()
        except Exception: pass
        await bot.send_message(chat_id, "Want another version? Change the settings and press ▶️ Start - everything analysed is cached.")
        await show_panel(bot, chat_id, ed)
    except Cancelled:
        p = ed.get("pct", 0)
        await safe_edit(status, f"⏹ Cancelled at {p}%.\nProgress is saved - ▶️ Resume continues." if p else "⏹ Cancelled.", ED_RESUME)
    except Exception as e:
        log.exception("edit job failed")
        await safe_edit(status, f"❌ Failed: {e}\nPress ▶️ Resume to try again.", ED_RESUME)
    finally:
        if got:
            H["release"]()
        ed["running"] = False


def register(app, helpers):
    H.update(helpers)
    os.makedirs(INBOX, exist_ok=True)
    app.add_handler(CommandHandler("edit", cmd_edit))
    app.add_handler(CallbackQueryHandler(on_ed_cb, pattern=r"^ed:"), group=-1)
    app.add_handler(MessageHandler(filters.VIDEO | filters.Document.ALL | (filters.TEXT & ~filters.COMMAND), ed_input), group=-1)
