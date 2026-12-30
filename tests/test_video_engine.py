"""Unit and integration tests for the offline Python Shorts Video Engine."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from video_engine.audio import (
    DEFAULT_SAMPLE_RATE,
    decode_audio_pcm,
    mix_tracks,
    synthesize_ambient_bed,
)
from video_engine.engine import SceneSpec, ShortsConfig, render_short, verify_video
from video_engine.fonts import discover_fonts
from video_engine.srt import (
    contains_telugu,
    cue_at,
    format_timestamp,
    parse_srt_text,
    parse_timestamp,
)


SAMPLE_TELUGU_SRT = """\ufeff1
00:00:00,200 --> 00:00:02,000
LAN కేబుల్ క్రింపింగ్ ఇంట్లోనే
ఈజీగా ఎలా చేయాలో తెలుసుకుందాం!

2
00:00:02,100 --> 00:00:04,000
T568B కలర్ కోడ్: వైట్-ఆరెంజ్, ఆరెంజ్
"""


class TestSRT(unittest.TestCase):
    def test_timestamp_roundtrip(self) -> None:
        sec = parse_timestamp("00:01:02,345")
        self.assertAlmostEqual(sec, 62.345, places=3)
        self.assertEqual(format_timestamp(sec), "00:01:02,345")

    def test_parse_telugu_srt_and_lookup(self) -> None:
        cues = parse_srt_text(SAMPLE_TELUGU_SRT)
        self.assertEqual(len(cues), 2)
        self.assertTrue(contains_telugu(cues[0].text))
        self.assertIsNone(cue_at(cues, 0.1))
        self.assertEqual(cue_at(cues, 1.0).index, 1)
        self.assertEqual(cue_at(cues, 3.0).index, 2)
        self.assertIsNone(cue_at(cues, 5.0))


class TestFonts(unittest.TestCase):
    def test_discover_fonts(self) -> None:
        info = discover_fonts()
        self.assertIsNotNone(info.latin_bold)
        self.assertIsNotNone(info.telugu)


class TestAudio(unittest.TestCase):
    def test_ambient_synthesis_and_mix(self) -> None:
        bed = synthesize_ambient_bed(duration=1.0, volume=0.08, chime_times=[0.0, 0.5])
        self.assertEqual(len(bed), DEFAULT_SAMPLE_RATE)
        mixed = mix_tracks(voice=None, bgm=bed, duration=1.5, bgm_gain=0.5)
        self.assertEqual(len(mixed), int(1.5 * DEFAULT_SAMPLE_RATE))


class TestRenderPipeline(unittest.TestCase):
    def test_render_end_to_end_with_srt_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            img_path = tmp / "bg.png"
            srt_path = tmp / "subs.srt"
            out_path = tmp / "short.mp4"
            manifest_path = tmp / "short.json"

            Image.new("RGB", (720, 1280), (14, 28, 48)).save(img_path)
            srt_path.write_text(SAMPLE_TELUGU_SRT, encoding="utf-8")

            manifest = {
                "output": "short.mp4",
                "width": 540,
                "height": 960,
                "fps": 15,
                "duration": 2.0,
                "badge_text": "TECH SHORT",
                "srt_path": "subs.srt",
                "ambient_bgm": True,
                "scenes": [
                    {
                        "start": 0.0,
                        "end": 2.0,
                        "image": "bg.png",
                        "zoom_start": 1.0,
                        "zoom_end": 1.08,
                    }
                ],
            }
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            cfg = ShortsConfig.from_manifest(manifest_path)
            result = render_short(cfg)

            self.assertTrue(out_path.exists())
            self.assertEqual(result.width, 540)
            self.assertEqual(result.height, 960)
            self.assertEqual(result.video_codec, "h264")
            self.assertEqual(result.audio_codec, "aac")
            self.assertEqual(result.cues_count, 2)
            self.assertGreater(result.file_size_bytes, 10_000)
            self.assertAlmostEqual(result.duration, 2.0, delta=0.25)

            # Verify decoded audio round-trips cleanly via PyAV
            pcm = decode_audio_pcm(out_path)
            self.assertGreater(len(pcm), DEFAULT_SAMPLE_RATE)

            meta = verify_video(out_path)
            self.assertEqual(meta["video_codec"], "h264")

    def test_cli_check_and_html_card(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "video_engine", "check"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ready"])
        self.assertTrue(data["pillow_raqm"])

        with tempfile.TemporaryDirectory() as td:
            card_path = Path(td) / "card.png"
            proc_card = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "video_engine",
                    "html-card",
                    "--title",
                    "LAN Crimping",
                    "--subtitle",
                    "T568B Telugu Guide",
                    "--width",
                    "540",
                    "--height",
                    "960",
                    "-o",
                    str(card_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_card.returncode, 0, msg=proc_card.stderr + proc_card.stdout)
            self.assertTrue(card_path.exists())
            with Image.open(card_path) as im:
                self.assertEqual(im.size, (540, 960))

    def test_render_with_html_scene_spec(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_path = Path(td) / "html_scene.mp4"
            cfg = ShortsConfig(
                output=str(out_path),
                width=540,
                height=960,
                fps=15,
                duration=1.0,
                scenes=[
                    SceneSpec(
                        start=0.0,
                        end=1.0,
                        title="Step 1: Strip",
                        subtitle="Remove 1 inch jacket",
                        badge="STEP 1",
                    )
                ],
            )
            result = render_short(cfg)
            self.assertTrue(out_path.exists())
            self.assertEqual(result.scenes_count, 1)


if __name__ == "__main__":
    unittest.main()
