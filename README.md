# Lyric Reel Telegram Bot v4

Song + lyrics -> word-synced lyric reel (MP4) on Telegram.

## Run
- Windows: install Python 3.12, copy `.env.example` to `.env`, paste BOT_TOKEN, double-click `run_windows.bat`.
- Codespaces / Docker: `pip install torch` then `pip install -r requirements.txt`, then `python bot.py`.

## Themes
- **Spotify card** - 3D-tilt card + auto cut-scene inserts on hook lines.
- **Big bold** - 10 auto-directed shot types (slam, stack, tunnel, split, marquee, wave, slit, orbit, mirror, scatter),
  a different cut transition every time (flash, glitch, whip-pan, zoom, invert, burst), scene-aware colours and neon icons
  (fire, moon, heart, car, money...), shockwave rings, equalizer, shake, bloom, grain.
- **Storyline** - hand-written lyrics on notebook paper with a pen, red-pen circles/underlines, word-matched doodles, page turns.
- **Player 60:9** - fixed ultra-wide (or 16:9): a 1:1 Spotify-style player in the centre (cover art top-right, title + artist,
  fading lyric lines, progress bar, controls), blurred colour-graded cover art behind it, slow title lines, bokeh, light sweeps,
  spectrum wings.

## Song-aware editing
Listens to loudness, beats, spectrum, repeated chorus lines and sections; picks the hook; plans shots and colours per line.
Structure: hook teaser -> cinematic headphone intro -> song -> outro end card with reverb tail.
Sound design (all synthesised): hook hit + tape-stop, drone + heartbeat + riser + bass impact, outro sub-drop + reverb.

## Fonts
Bundled (SIL OFL) + your system fonts (Impact, Ink Free...) + anything you drop in `fonts/`.
Button **Font (AI)** analyses the song (tempo, energy, brightness, lyric keywords) and suggests fonts with a preview.
Type `font: Anton` to pick directly.

## Clip
`clip 0:01-0:50`, `clip auto 45` (AI picks the best part) or the Clip button.

## Queue + history
Renders run one at a time in FIFO order with a live queue position. `/history` lists your reels; tap to get a reel
back instantly (Telegram file id) or remake it with the same settings. History is stored in `data/history.json`.

## Prompt examples
`player 60:9 blue to gold` / `bold font: Archivo Black 30fps` / `storyline` / `#ff00aa 21:9 hd` /
`clip auto 45 title: Full Set | artist: Dhanda` / `hook off, outro off, sfx off`

## Speed (v4.1)
- Rendering is split into 5-second chunks rendered in parallel on all CPU cores (Linux / Codespaces).
  A 4-core machine is ~2x faster than a 2-core one and costs the same core-hours per reel.
  Set RENDER_WORKERS=2 to limit. Windows renders on one core.
- Faster post-processing (camera crop, bloom, vignette, grain) and cached light rays.
- FPS up to 60 (renders twice as many frames - takes about twice as long).

## Keep it running
`nohup bash start_bot.sh > bot.log 2>&1 &` - auto-restarts the bot if it crashes.
In Codespaces set Settings -> Codespaces -> Default idle timeout to 240 min (applies to codespaces created or restarted after the change).

## v5 - what is new
- **Auto-sync fix**: the bot decodes the audio itself and hands it to Whisper (no system ffmpeg needed). If sync still fails,
  the caption shows the real reason. `/diag` (or `python selftest.py`) checks everything; `/diag deep` tests alignment.
- **SFX packs** (button "SFX pack"): Cinematic, Street/Hip-hop, Paper & Ink, Glitch, Epic, Lo-fi, Minimal, None.
  AI suggests the best pack for the song's vibe; 🔈 plays a preview.
- **60 fps** everywhere (15/24/30/60).
- **/edit - AI artistic music video** (paper artbook, 9:16): left page = hand-written lyrics, right page = your video
  painted stroke by stroke (watercolor / pencil / charcoal / ink / oil / mixed). USE HEADPHONES intro, beat-cut hook
  montage, ink-bleed transitions, brand outro (ARJVX). Typography presets or your own .ttf, portrait/paper/brush
  intensity, 720p/1080p, 30/60 fps, SFX pack, clip, hook choice, lyric-timing nudge, re-roll shots.
  Source: upload a video (<=20 MB) or a link (yt-dlp) - only for videos you own or may reuse.
- Optional: `pip install yt-dlp opencv-python-headless` (links + face-centred crops).

## Video source (v5.1)
YouTube blocks downloads from cloud servers (Codespaces) - links often fail with "Sign in to confirm you're not a bot".
Reliable way: put your own video in the `inbox/` folder (drag & drop in Codespaces, no size limit) and send its name in /edit.

## v6
- **All colours**: 170+ named colours (every CSS colour + premium ones like ruby, emerald, rosegold) - type any name or #hex,
  or use "All colors" (families with swatches).
- **58 gradients**: white/black/purple/blue/red/gold/... combos in both directions (White to Black, Black to Purple,
  Purple to Black ...) and royal ones (Royal Purple, Gold Luxe, Imperial, Emerald Night, Ruby Velvet, Midnight ...).
  Type `royal purple`, `black to purple`, `gold luxe` or any `colourA to colourB`.
- **3D Perspective theme**: player on the left, lyrics on the right, both tilted in perspective, moving 3D floor grid,
  reflections, light sweeps, beat sparks, orbit rings.
- **Motion graphics level** (Off / Low / High) for every theme except Storyline and /edit: aurora blobs, light sweeps,
  beat sparks, orbit rings, floaters, corner brackets. `motion off|low|high` in a prompt.
- **/upload**: browser upload page up to 300 MB (Telegram's own bot limit is 20 MB and cannot be raised) for /edit videos.
  In Codespaces open the PORTS tab and set the port to Public if the link does not open.
