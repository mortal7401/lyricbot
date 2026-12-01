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
