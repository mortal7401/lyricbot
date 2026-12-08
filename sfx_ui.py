"""Shared SFX-pack menu (reel flow uses prefix 'sp', /edit uses 'ed:sp')."""
import os, subprocess, tempfile

from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb

import sfx
from common import ffmpeg_exe


def menu(cfg, vibes, prefix, back):
    """Returns (text, keyboard). cfg['sfx_pack'] is 'auto' or a pack key."""
    sug = sfx.suggest_pack(vibes, 3) if vibes else []
    cur = cfg.get("sfx_pack", "auto")
    lines = ["🔊 SFX packs - tap to choose, 🔈 to hear a preview"]
    if sug:
        lines.append("\n✨ AI picks for this song:")
        for i, (k, _, why) in enumerate(sug, 1):
            lines.append(f"{i}. {sfx.PACKS[k][0]} - {why}")
    lines.append(f"\nSelected: {'AI picks automatically' if cur == 'auto' else sfx.PACKS[cur][0]}")
    rows = [[Btn(("✅ " if cur == "auto" else "") + "✨ Auto (AI picks)", callback_data=f"{prefix}:auto")]]
    for k, (title, desc, _, rec) in sfx.PACKS.items():
        rows.append([Btn(("✅ " if cur == k else "") + title, callback_data=f"{prefix}:{k}"),
                     Btn("🔈", callback_data=f"{prefix}p:{k}")])
    rows.append([Btn("⬅️ Back", callback_data=back)])
    return "\n".join(lines), Kb(rows)


async def send_demo(bot, chat_id, key):
    import asyncio

    def make():
        d = tempfile.mkdtemp()
        wav, m4a = os.path.join(d, "demo.wav"), os.path.join(d, f"{key}.m4a")
        sfx.demo(key, wav)
        subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", wav, "-c:a", "aac", "-b:a", "128k", m4a], check=True)
        return m4a
    path = await asyncio.to_thread(make)
    with open(path, "rb") as fh:
        await bot.send_audio(chat_id, fh, title=f"SFX: {sfx.PACKS[key][0]}", performer="preview")
