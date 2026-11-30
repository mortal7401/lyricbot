# Lyric Reel Telegram Bot v3

Song + lyrics -> word-synced lyric reel (MP4) on Telegram.

## Run on Windows
1. Install Python 3.12 (tick "Add python.exe to PATH").
2. Copy `.env.example` to `.env`, paste BOT_TOKEN.
3. Double-click `run_windows.bat`.

## Themes
- **Spotify card** - 3D-tilt lyric card + auto cut-scene inserts on hook lines, beat rings, equalizer, glitch cuts.
- **Big bold** - every line gets its own auto-directed shot: word slam, stacked highlight, zoom tunnel,
  split words, marquee, equalizer. Color-block / light / dark / black styles, rays, shockwave rings,
  RGB split, glitch, screen shake, camera punch, grain, vignette.
- **Storyline** - hand-written lyrics on notebook paper with a pen, red-pen underline/circle on key words,
  doodles that match words (heart, moon, car, money, crown...), page turns, light motion only.

## Song-aware
Bot listens to the song (loudness, beats, spectrum), finds repeated chorus lines, sections and the loudest hook,
then plans shots. Hook teaser (best 4-7 s) -> headphone intro (whoosh + bass impact) -> full song.

## Prompt examples
`bold blue to gold 30fps` / `storyline` / `#ff00aa 21:9 hd` / `clip 0:30-1:00 title: Full Set | artist: Dhanda` / `hook off, sfx off`

## Fonts
`fonts/` has Anton (bold display) and Comic Relief (handwriting fallback), both SIL OFL.
For a nicer handwriting look drop a font named `hand_something.ttf` (e.g. Caveat, Kalam) into `fonts/`.
Windows "Ink Free" is used automatically if present.
