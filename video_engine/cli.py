"""Command-line interface for the offline Python YouTube Shorts Video Engine."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

import av
from PIL import features

from .engine import SceneSpec, ShortsConfig, render_short
from .fonts import discover_fonts
from .scenes import find_system_chrome, make_scene_html_card, render_html_to_png
from .srt import parse_srt


def cmd_check(_args: argparse.Namespace) -> int:
    """Verify that all required offline video engine components are ready."""
    codecs = {c for c in ("libx264", "aac", "mp3", "pcm_s16le") if c in av.codecs_available}
    raqm_ok = bool(features.check("raqm"))
    chrome = find_system_chrome()
    fonts = discover_fonts()

    report = {
        "pyav_version": av.__version__,
        "mp4_muxer": "mp4" in av.formats_available,
        "codecs": sorted(codecs),
        "pillow_raqm": raqm_ok,
        "system_chrome": chrome,
        "fonts": {
            "latin_bold": str(fonts.latin_bold) if fonts.latin_bold else None,
            "latin_regular": str(fonts.latin_regular) if fonts.latin_regular else None,
            "telugu": str(fonts.telugu) if fonts.telugu else None,
            "telugu_is_vector": fonts.telugu_is_vector,
        },
        "ready": ("mp4" in av.formats_available and "libx264" in codecs and "aac" in codecs),
    }
    print(json.dumps(report, indent=2))
    if not fonts.telugu_is_vector:
        print(
            "\nNOTE: Only bitmap fallback found for Telugu. "
            "Add NotoSansTelugu-Bold.ttf to video_engine/fonts/ for crisp vector subtitles.",
            file=sys.stderr,
        )
    return 0 if report["ready"] else 1


def cmd_render(args: argparse.Namespace) -> int:
    """Render a vertical YouTube Short MP4 from a manifest or CLI flags."""
    if args.manifest:
        cfg = ShortsConfig.from_manifest(args.manifest)
        if args.output:
            cfg.output = args.output
        if args.duration is not None:
            cfg.duration = args.duration
    else:
        if not args.output:
            print("error: --output is required when not using --manifest", file=sys.stderr)
            return 2
        scenes: List[SceneSpec] = []
        if args.image:
            dur = args.duration
            if dur is None and args.srt:
                cues = parse_srt(args.srt)
                dur = cues[-1].end + 0.4 if cues else 5.0
            scenes.append(
                SceneSpec(
                    start=0.0,
                    end=dur or 5.0,
                    image=args.image,
                    zoom_start=1.0,
                    zoom_end=1.05 if args.ken_burns else 1.0,
                )
            )
        cfg = ShortsConfig(
            output=args.output,
            duration=args.duration,
            fps=args.fps,
            crf=args.crf,
            accent_color=args.accent,
            badge_text=args.badge,
            srt_path=args.srt,
            voice_path=args.audio,
            bgm_path=args.bgm,
            ambient_bgm=not args.no_ambient,
            ambient_chimes=not args.no_ambient,
            subtitle_bottom_margin=args.subtitle_margin,
            custom_telugu_font=args.telugu_font,
            scenes=scenes,
        )

    def progress(done: int, total: int) -> None:
        pct = int(done * 100 / total)
        print(f"Rendering: {done}/{total} frames ({pct}%)", flush=True)

    result = render_short(cfg, on_progress=progress if not args.quiet else None)
    print(f"Rendered: {result.output}")
    print(
        f"  {result.video_codec} {result.width}x{result.height} @ {result.fps:.1f}fps | "
        f"{result.audio_codec} {result.audio_sample_rate}Hz | "
        f"{result.duration:.2f}s | {result.file_size_bytes:,} bytes"
    )
    print(f"  Scenes: {result.scenes_count} | Subtitles: {result.cues_count}")
    for w in result.warnings:
        print(f"  WARNING: {w}", file=sys.stderr)
    return 0


def cmd_init_manifest(args: argparse.Namespace) -> int:
    """Create a starter JSON manifest file (optionally populated from an SRT file)."""
    duration = args.duration
    if duration is None and args.srt:
        cues = parse_srt(args.srt)
        duration = round(cues[-1].end + 0.4, 2) if cues else 10.0
    duration = duration or 10.0

    manifest = {
        "output": args.output_video,
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "duration": duration,
        "accent_color": "#00e5ff",
        "badge_text": args.badge,
        "show_progress_bar": True,
        "srt_path": args.srt,
        "voice_path": args.audio,
        "ambient_bgm": True,
        "scenes": [
            {
                "start": 0.0,
                "end": duration,
                "image": args.image,
                "zoom_start": 1.0,
                "zoom_end": 1.06,
                "pan_x": 0.5,
                "pan_y": 0.5,
            }
        ],
    }
    out = Path(args.manifest)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote manifest: {out}")
    return 0


def cmd_html_card(args: argparse.Namespace) -> int:
    """Render a 9:16 HTML/CSS scene card PNG via Playwright + system Chrome."""
    html = make_scene_html_card(
        title=args.title,
        subtitle=args.subtitle,
        badge=args.badge,
        accent_color=args.accent,
    )
    out = render_html_to_png(html, args.output, width=args.width, height=args.height)
    print(f"Rendered card: {out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="video_engine",
        description="Offline Python YouTube Shorts Video Engine (PyAV + Pillow + Playwright)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Run environment health check")
    p_check.set_defaults(func=cmd_check)

    p_render = sub.add_parser("render", help="Render a 9:16 YouTube Short MP4")
    p_render.add_argument("-m", "--manifest", help="Path to JSON manifest file")
    p_render.add_argument("-i", "--image", help="Background image path")
    p_render.add_argument("-s", "--srt", help="UTF-8 SRT subtitle file path")
    p_render.add_argument("-a", "--audio", help="Voiceover audio file path (mp3/wav/m4a/aac)")
    p_render.add_argument("--bgm", help="Optional background music audio file path")
    p_render.add_argument("-o", "--output", help="Output MP4 file path")
    p_render.add_argument("-d", "--duration", type=float, help="Override video duration (seconds)")
    p_render.add_argument("--fps", type=int, default=30, help="Frames per second (default: 30)")
    p_render.add_argument("--crf", type=int, default=22, help="H.264 CRF quality (default: 22)")
    p_render.add_argument("--accent", default="#00e5ff", help="Accent hex color")
    p_render.add_argument("--badge", help="Optional top-left badge pill text")
    p_render.add_argument(
        "--subtitle-margin",
        type=int,
        default=240,
        help="Subtitle distance from bottom edge in pixels (default: 240)",
    )
    p_render.add_argument("--telugu-font", help="Path to custom Telugu .ttf/.otf font")
    p_render.add_argument("--ken-burns", action="store_true", help="Enable subtle slow zoom")
    p_render.add_argument("--no-ambient", action="store_true", help="Disable synthesized ambient bed")
    p_render.add_argument("-q", "--quiet", action="store_true", help="Suppress frame progress output")
    p_render.set_defaults(func=cmd_render)

    p_init = sub.add_parser("init-manifest", help="Generate a starter JSON manifest")
    p_init.add_argument("manifest", help="Destination manifest JSON path")
    p_init.add_argument("--output-video", default="short_output.mp4", help="Output MP4 path in manifest")
    p_init.add_argument("--image", help="Background image path")
    p_init.add_argument("--srt", help="SRT subtitle path")
    p_init.add_argument("--audio", help="Voiceover audio path")
    p_init.add_argument("--badge", default="TELUGU TECH SHORT", help="Header badge text")
    p_init.add_argument("--duration", type=float, help="Explicit duration in seconds")
    p_init.set_defaults(func=cmd_init_manifest)

    p_card = sub.add_parser("html-card", help="Render a 9:16 scene card PNG via Chrome")
    p_card.add_argument("--title", required=True, help="Card headline text")
    p_card.add_argument("--subtitle", default="", help="Card subtitle text")
    p_card.add_argument("--badge", default="TELUGU TECH SHORT", help="Top badge text")
    p_card.add_argument("--accent", default="#00e5ff", help="Accent hex color")
    p_card.add_argument("--width", type=int, default=1080)
    p_card.add_argument("--height", type=int, default=1920)
    p_card.add_argument("-o", "--output", required=True, help="Output PNG path")
    p_card.set_defaults(func=cmd_html_card)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
