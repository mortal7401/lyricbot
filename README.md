# Lyric Reel Telegram Bot v2

Song + lyrics -> Spotify-style, word-synced lyric reel (MP4) on Telegram.

## Run on Windows
1. Install Python 3.12 (tick "Add python.exe to PATH").
2. Copy `.env.example` to `.env`, paste BOT_TOKEN.
3. Double-click `run_windows.bat`.

## Docker / hosting
Deploy the folder as a Docker service, set BOT_TOKEN and WHISPER_MODEL. Needs >= 1 GB RAM.

## Features
- Buttons: colors, ratio (9:16, 16:9, 1:1, 4:5), 15/24/30 fps, Spotify-card or Big-pop theme, HD
- Typed prompt: `blue to gold 16:9 pop 30fps clip 0:30-1:00 title: Name | artist: X | intro off | #ff00aa 21:9`
- Live percent progress, ETA, Cancel button; Resume continues from the last saved 5 s chunk
- Lyrics sync is saved, so changing style and pressing Start again skips the AI step
- Headphone intro (3 s), beat-reactive particles/pulse, album art or your photo as background
- Preview = 3 still frames before the full render
