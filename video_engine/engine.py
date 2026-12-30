"""Core offline YouTube Shorts rendering pipeline built on PyAV + Pillow."""

from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import av
from PIL import Image

from .audio import (
    DEFAULT_SAMPLE_RATE,
    decode_audio_pcm,
    encode_pcm_to_stream,
    mix_tracks,
    synthesize_ambient_bed,
)
from .fonts import FontInfo, discover_fonts
from .scenes import (
    cover_crop,
    draw_badge_pill,
    draw_progress_bar,
    draw_subtitle_overlay,
    make_scene_html_card,
    render_html_to_png,
    solid_gradient_background,
)
from .srt import SubtitleCue, cue_at, parse_srt


@dataclass
class SceneSpec:
    start: float
    end: float
    image: Optional[str] = None
    html: Optional[str] = None
    title: Optional[str] = None
    subtitle: Optional[str] = None
    badge: Optional[str] = None
    zoom_start: float = 1.0
    zoom_end: float = 1.06
    pan_x: float = 0.5
    pan_y: float = 0.5

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass
class ShortsConfig:
    output: str
    width: int = 1080
    height: int = 1920
    fps: int = 30
    duration: Optional[float] = None
    crf: int = 22
    preset: str = "veryfast"
    accent_color: str = "#00e5ff"
    badge_text: Optional[str] = None
    show_progress_bar: bool = True
    srt_path: Optional[str] = None
    voice_path: Optional[str] = None
    bgm_path: Optional[str] = None
    ambient_bgm: bool = True
    ambient_chimes: bool = True
    voice_gain: float = 1.0
    bgm_gain: float = 0.16
    subtitle_font_size: int = 44
    subtitle_bottom_margin: int = 240
    custom_font: Optional[str] = None
    custom_telugu_font: Optional[str] = None
    scenes: List[SceneSpec] = field(default_factory=list)

    @classmethod
    def from_manifest(cls, manifest_path: str | Path) -> "ShortsConfig":
        """Load a `ShortsConfig` from a JSON manifest (paths resolved relative to it)."""
        mp = Path(manifest_path).resolve()
        data: Dict[str, Any] = json.loads(mp.read_text(encoding="utf-8"))
        base = mp.parent

        def resolve_opt(val: Optional[str]) -> Optional[str]:
            if not val:
                return None
            p = Path(val)
            return str(p if p.is_absolute() else (base / p).resolve())

        scenes: List[SceneSpec] = []
        for raw in data.get("scenes", []):
            scenes.append(
                SceneSpec(
                    start=float(raw["start"]),
                    end=float(raw["end"]),
                    image=resolve_opt(raw.get("image")),
                    html=raw.get("html"),
                    title=raw.get("title"),
                    subtitle=raw.get("subtitle"),
                    badge=raw.get("badge"),
                    zoom_start=float(raw.get("zoom_start", 1.0)),
                    zoom_end=float(raw.get("zoom_end", 1.06)),
                    pan_x=float(raw.get("pan_x", 0.5)),
                    pan_y=float(raw.get("pan_y", 0.5)),
                )
            )

        output_raw = data.get("output", "output_short.mp4")
        output_path = str(
            Path(output_raw) if Path(output_raw).is_absolute() else (base / output_raw).resolve()
        )

        return cls(
            output=output_path,
            width=int(data.get("width", 1080)),
            height=int(data.get("height", 1920)),
            fps=int(data.get("fps", 30)),
            duration=float(data["duration"]) if data.get("duration") is not None else None,
            crf=int(data.get("crf", 22)),
            preset=str(data.get("preset", "veryfast")),
            accent_color=str(data.get("accent_color", "#00e5ff")),
            badge_text=data.get("badge_text"),
            show_progress_bar=bool(data.get("show_progress_bar", True)),
            srt_path=resolve_opt(data.get("srt_path")),
            voice_path=resolve_opt(data.get("voice_path")),
            bgm_path=resolve_opt(data.get("bgm_path")),
            ambient_bgm=bool(data.get("ambient_bgm", True)),
            ambient_chimes=bool(data.get("ambient_chimes", True)),
            voice_gain=float(data.get("voice_gain", 1.0)),
            bgm_gain=float(data.get("bgm_gain", 0.16)),
            subtitle_font_size=int(data.get("subtitle_font_size", 44)),
            subtitle_bottom_margin=int(data.get("subtitle_bottom_margin", 240)),
            custom_font=resolve_opt(data.get("custom_font")),
            custom_telugu_font=resolve_opt(data.get("custom_telugu_font")),
            scenes=scenes,
        )


@dataclass(frozen=True)
class RenderResult:
    output: Path
    width: int
    height: int
    fps: float
    duration: float
    video_codec: str
    audio_codec: str
    audio_sample_rate: int
    file_size_bytes: int
    cues_count: int
    scenes_count: int
    warnings: List[str]


def verify_video(path: str | Path) -> Dict[str, Any]:
    """Inspect a rendered MP4 using PyAV and return stream metadata."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Rendered file not found: {p}")
    with av.open(str(p)) as container:
        vs = next((s for s in container.streams if s.type == "video"), None)
        aus = next((s for s in container.streams if s.type == "audio"), None)
        if vs is None:
            raise ValueError(f"No video stream in {p}")
        return {
            "file_size_bytes": p.stat().st_size,
            "duration": (container.duration or 0) / 1_000_000.0,
            "width": vs.width,
            "height": vs.height,
            "fps": float(vs.average_rate) if vs.average_rate else 0.0,
            "video_codec": vs.codec_context.name,
            "audio_codec": aus.codec_context.name if aus else "none",
            "audio_sample_rate": int(aus.rate) if aus else 0,
        }


def _scene_at(scenes: List[SceneSpec], t: float) -> Optional[SceneSpec]:
    for s in scenes:
        if s.start <= t < s.end:
            return s
    return scenes[-1] if scenes else None


def _load_scene_images(
    scenes: List[SceneSpec],
    width: int,
    height: int,
    accent_color: str,
    tmpdir: Path,
) -> Dict[int, Image.Image]:
    loaded: Dict[int, Image.Image] = {}
    for idx, scene in enumerate(scenes):
        if scene.image:
            loaded[idx] = Image.open(scene.image).convert("RGBA")
        elif scene.html or scene.title:
            html_content = scene.html or make_scene_html_card(
                title=scene.title or "",
                subtitle=scene.subtitle or "",
                badge=scene.badge or "TECH SHORT",
                accent_color=accent_color,
            )
            png_path = tmpdir / f"scene_{idx:03d}.png"
            render_html_to_png(html_content, png_path, width=width, height=height)
            loaded[idx] = Image.open(png_path).convert("RGBA")
        else:
            loaded[idx] = solid_gradient_background(width, height)
    return loaded


def render_short(
    config: ShortsConfig,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> RenderResult:
    """Render a vertical YouTube Short MP4 from `config`."""
    warnings: List[str] = []
    fonts: FontInfo = discover_fonts(config.custom_font, config.custom_telugu_font)

    cues: List[SubtitleCue] = parse_srt(config.srt_path) if config.srt_path else []
    if cues and any(any("\u0c00" <= ch <= "\u0c7f" for ch in c.text) for c in cues):
        if not fonts.telugu_is_vector:
            warnings.append(
                "Using Unifont bitmap fallback for Telugu subtitles (lacks OpenType GSUB/GPOS "
                "shaping tables, so conjuncts/vowel signs render disconnected). "
                "Drop NotoSansTelugu-Bold.ttf into video_engine/fonts/ for proper Telugu rendering."
            )

    voice_pcm = decode_audio_pcm(config.voice_path) if config.voice_path else None
    voice_dur = len(voice_pcm) / DEFAULT_SAMPLE_RATE if voice_pcm is not None else 0.0

    inferred_duration = config.duration
    if inferred_duration is None:
        candidates = [0.0]
        if cues:
            candidates.append(cues[-1].end + 0.4)
        if config.scenes:
            candidates.append(max(s.end for s in config.scenes))
        if voice_dur > 0:
            candidates.append(voice_dur)
        inferred_duration = max(candidates)
    if inferred_duration <= 0:
        raise ValueError("Duration must be positive (specify --duration, scenes, SRT, or voice).")

    duration = float(inferred_duration)
    scenes = list(config.scenes) or [SceneSpec(start=0.0, end=duration)]

    # Prepare audio track
    chime_times = [s.start for s in scenes] if config.ambient_chimes else None
    if config.bgm_path:
        bgm_pcm = decode_audio_pcm(config.bgm_path)
    elif config.ambient_bgm:
        bgm_pcm = synthesize_ambient_bed(
            duration=duration,
            volume=0.07,
            chime_times=chime_times,
        )
    else:
        bgm_pcm = None

    mixed_pcm = mix_tracks(
        voice=voice_pcm,
        bgm=bgm_pcm,
        duration=duration,
        voice_gain=config.voice_gain,
        bgm_gain=1.0 if (config.ambient_bgm and not config.bgm_path and voice_pcm is None) else config.bgm_gain,
    )

    out_path = Path(config.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    total_frames = max(1, int(round(duration * config.fps)))
    fps_tb = Fraction(1, config.fps)

    with tempfile.TemporaryDirectory(prefix="video_engine_") as td:
        scene_images = _load_scene_images(
            scenes, config.width, config.height, config.accent_color, Path(td)
        )

        # Pre-cache static subtitle overlay PNGs keyed by cue index for fast rendering
        badge_overlay: Optional[Image.Image] = None
        if config.badge_text:
            badge_overlay = Image.new("RGBA", (config.width, config.height), (0, 0, 0, 0))
            draw_badge_pill(badge_overlay, config.badge_text, fonts)

        cue_overlays: Dict[int, Image.Image] = {}
        for cue in cues:
            ov = Image.new("RGBA", (config.width, config.height), (0, 0, 0, 0))
            draw_subtitle_overlay(
                ov,
                cue.text,
                fonts,
                accent_color=config.accent_color,
                bottom_margin=config.subtitle_bottom_margin,
                font_size=config.subtitle_font_size,
            )
            cue_overlays[cue.index] = ov

        container = av.open(
            str(out_path),
            mode="w",
            options={"movflags": "+faststart"},
        )
        try:
            vstream = container.add_stream("libx264", rate=config.fps)
            vstream.width = config.width
            vstream.height = config.height
            vstream.pix_fmt = "yuv420p"
            vstream.options = {"preset": config.preset, "crf": str(config.crf)}

            astream = container.add_stream("aac", rate=DEFAULT_SAMPLE_RATE)
            astream.layout = "mono"
            astream.bit_rate = 128000

            for frame_idx in range(total_frames):
                t = frame_idx / config.fps
                scene = _scene_at(scenes, t)
                scene_idx = scenes.index(scene) if scene is not None else 0
                base_img = scene_images[scene_idx]

                local_p = 0.0
                if scene and scene.duration > 0:
                    local_p = max(0.0, min(1.0, (t - scene.start) / scene.duration))

                zoom = (
                    scene.zoom_start + (scene.zoom_end - scene.zoom_start) * local_p
                    if scene
                    else 1.0
                )
                px = scene.pan_x if scene else 0.5
                py = scene.pan_y if scene else 0.5

                # Fast path when no Ken Burns zoom is active and image matches exact size
                if zoom <= 1.0001 and base_img.size == (config.width, config.height):
                    frame_img = base_img.copy()
                else:
                    frame_img = cover_crop(
                        base_img, config.width, config.height, zoom=zoom, pan_x=px, pan_y=py
                    )

                if badge_overlay is not None:
                    frame_img.alpha_composite(badge_overlay)

                active_cue = cue_at(cues, t)
                if active_cue is not None and active_cue.index in cue_overlays:
                    frame_img.alpha_composite(cue_overlays[active_cue.index])

                if config.show_progress_bar:
                    draw_progress_bar(
                        frame_img,
                        progress=(frame_idx + 1) / total_frames,
                        accent_color=config.accent_color,
                    )

                vframe = av.VideoFrame.from_image(frame_img.convert("RGB"))
                vframe.pts = frame_idx
                vframe.time_base = fps_tb
                for pkt in vstream.encode(vframe):
                    container.mux(pkt)

                if on_progress and (frame_idx % max(1, config.fps) == 0 or frame_idx + 1 == total_frames):
                    on_progress(frame_idx + 1, total_frames)

            for pkt in vstream.encode():
                container.mux(pkt)

            encode_pcm_to_stream(container, astream, mixed_pcm, sample_rate=DEFAULT_SAMPLE_RATE)
        finally:
            container.close()

    meta = verify_video(out_path)
    return RenderResult(
        output=out_path,
        width=meta["width"],
        height=meta["height"],
        fps=meta["fps"],
        duration=meta["duration"],
        video_codec=meta["video_codec"],
        audio_codec=meta["audio_codec"],
        audio_sample_rate=meta["audio_sample_rate"],
        file_size_bytes=meta["file_size_bytes"],
        cues_count=len(cues),
        scenes_count=len(scenes),
        warnings=warnings,
    )
