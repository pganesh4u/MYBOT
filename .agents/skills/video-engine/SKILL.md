---
name: video-engine
description: Check, render, and test 9:16 Telugu/English YouTube Shorts using the offline Python Shorts Video Engine (`python3 -m video_engine`).
---
# Video Engine Workflow

This repository includes a zero-external-dependency offline YouTube Shorts Video Engine at `video_engine/` (powered by preinstalled `av`/PyAV, `Pillow` with `libraqm`/HarfBuzz, and `Playwright` + system Google Chrome).

## Health Check
```bash
python3 -m video_engine check
```

## Render a Short
Quick render from image + SRT (+ optional voiceover audio):
```bash
python3 -m video_engine render \
  --image thumbnail.png \
  --srt subtitles.srt \
  --audio voiceover.mp3 \
  --output short.mp4 \
  --ken-burns
```

Multi-scene render via JSON manifest:
```bash
python3 -m video_engine init-manifest short.json --image bg.png --srt subtitles.srt --output-video short.mp4
python3 -m video_engine render --manifest short.json
```

HTML/CSS/SVG scene card via system Chrome:
```bash
python3 -m video_engine html-card --title "Title" --subtitle "Subtitle" --output card.png
```

## Tests
```bash
python3 -m unittest discover -s tests -v
```

## Telugu Font Note
If `python3 -m video_engine check` reports `telugu_is_vector: false` (Unifont bitmap fallback), install `fonts-noto-core` / `fonts-lohit-telu` when online or place `NotoSansTelugu-Bold.ttf` in `video_engine/fonts/`.
