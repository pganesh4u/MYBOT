# Offline Python Shorts Video Engine

Zero-external-dependency YouTube Shorts renderer (9:16 `1080×1920`, H.264 + AAC `+faststart`) designed for Telugu and English tech shorts.

## Stack (Preinstalled — Zero Extra PyPI Deps)
- **PyAV (`av`)**: Bundled FFmpeg libraries for `libx264` video encoding, `aac` audio encoding, and decoding/resampling any audio track (`.mp3`, `.wav`, `.m4a`, `.aac`, `.flac`, `.ogg`).
- **Pillow (`PIL`) with `libraqm`**: HarfBuzz + FriBidi complex-script shaping for Telugu subtitles, rounded cards, badges, progress bars, and Ken Burns motion.
- **Playwright + system Google Chrome**: Optional HTML/CSS/SVG scene card rendering (`html-card` or `"html"`/`"title"` scenes in manifests).

## Quick Commands

```bash
# 1. Verify codecs, raqm shaping, Chrome, and fonts
python3 -m video_engine check

# 2. Render directly from image + SRT (+ optional voiceover audio)
python3 -m video_engine render \
  --image thumbnail.png \
  --srt subtitles.srt \
  --audio voiceover.mp3 \
  --output short.mp4 \
  --ken-burns

# 3. Generate a starter JSON manifest for multi-scene Shorts
python3 -m video_engine init-manifest my_short.json \
  --image thumbnail.png \
  --srt subtitles.srt \
  --output-video my_short.mp4

# 4. Render from a manifest
python3 -m video_engine render --manifest my_short.json

# 5. Render a 9:16 HTML/CSS title card via Chrome
python3 -m video_engine html-card \
  --title "LAN Cable Crimping" \
  --subtitle "T568B Color Code in 60s" \
  --output card.png
```

## Manifest Schema

```json
{
  "output": "short_output.mp4",
  "width": 1080,
  "height": 1920,
  "fps": 30,
  "duration": 49.2,
  "accent_color": "#00e5ff",
  "badge_text": "TELUGU TECH SHORT",
  "show_progress_bar": true,
  "srt_path": "subtitles.srt",
  "voice_path": "voiceover.mp3",
  "bgm_path": null,
  "ambient_bgm": true,
  "scenes": [
    {
      "start": 0.0,
      "end": 5.0,
      "title": "LAN Cable Crimping",
      "subtitle": "1 Minute Easy Tutorial",
      "badge": "HOOK"
    },
    {
      "start": 5.0,
      "end": 49.2,
      "image": "thumbnail.png",
      "zoom_start": 1.0,
      "zoom_end": 1.06,
      "pan_x": 0.5,
      "pan_y": 0.5
    }
  ]
}
```

## Crisp Telugu Vector Fonts
When offline without `fonts-noto-core` / `fonts-lohit-telu`, the engine falls back to `Unifont` (bitmap glyphs). To upgrade to crisp vector Telugu subtitles automatically, drop **`NotoSansTelugu-Bold.ttf`** (or `Lohit-Telugu.ttf`) into `video_engine/fonts/` — or pass `--telugu-font /path/to/font.ttf`.

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
