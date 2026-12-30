"""Pure-stdlib + PyAV audio decoding, synthesis, mixing, and AAC muxing helpers."""

from __future__ import annotations

import array
import math
from fractions import Fraction
from pathlib import Path
from typing import List, Optional, Sequence

import av

DEFAULT_SAMPLE_RATE = 44100


def _clamp_s16(val: float) -> int:
    if val >= 32767.0:
        return 32767
    if val <= -32768.0:
        return -32768
    return int(val)


def silence_pcm(duration: float, sample_rate: int = DEFAULT_SAMPLE_RATE) -> array.array:
    """Return mono s16 PCM silence of length `duration` seconds."""
    count = max(0, int(round(duration * sample_rate)))
    return array.array("h", [0]) * count


def decode_audio_pcm(
    path: str | Path,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
) -> array.array:
    """Decode any audio/video file to mono s16 PCM using PyAV."""
    resampler = av.AudioResampler(format="s16", layout="mono", rate=sample_rate)
    out = array.array("h")

    with av.open(str(path)) as container:
        audio_stream = next((s for s in container.streams if s.type == "audio"), None)
        if audio_stream is None:
            raise ValueError(f"No audio stream found in {path}")
        for frame in container.decode(audio_stream):
            for resampled in resampler.resample(frame):
                chunk = array.array("h")
                chunk.frombytes(bytes(resampled.planes[0]))
                expected = resampled.samples
                if len(chunk) > expected:
                    del chunk[expected:]
                out.extend(chunk)
        for resampled in resampler.resample(None):
            chunk = array.array("h")
            chunk.frombytes(bytes(resampled.planes[0]))
            expected = resampled.samples
            if len(chunk) > expected:
                del chunk[expected:]
            out.extend(chunk)

    return out


def synthesize_ambient_bed(
    duration: float,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    volume: float = 0.06,
    chime_times: Optional[Sequence[float]] = None,
) -> array.array:
    """Generate a subtle soft-tech ambient bed with optional intro/transition chimes."""
    total = max(1, int(round(duration * sample_rate)))
    pcm = array.array("h", [0]) * total

    # Warm low pad chord (A2, E3, A3) with slow breathing envelope
    freqs = (110.0, 164.81, 220.0)
    base_amp = 32767.0 * max(0.0, min(volume, 0.4))
    fade_in = min(int(0.8 * sample_rate), total // 4 or 1)
    fade_out = min(int(1.2 * sample_rate), total // 4 or 1)

    two_pi = 2.0 * math.pi
    for i in range(total):
        t = i / sample_rate
        env = 1.0
        if i < fade_in:
            env = i / fade_in
        elif i >= total - fade_out:
            env = (total - i) / fade_out
        lfo = 0.85 + 0.15 * math.sin(two_pi * 0.18 * t)
        val = (
            0.50 * math.sin(two_pi * freqs[0] * t)
            + 0.30 * math.sin(two_pi * freqs[1] * t)
            + 0.20 * math.sin(two_pi * freqs[2] * t)
        )
        pcm[i] = _clamp_s16(val * base_amp * env * lfo)

    if chime_times:
        add_chimes(pcm, chime_times, sample_rate=sample_rate, gain=0.14)

    return pcm


def add_chimes(
    pcm: array.array,
    times: Sequence[float],
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    gain: float = 0.14,
) -> None:
    """Overlay crisp short notification chimes at the given timestamps (seconds)."""
    total = len(pcm)
    chime_len = int(0.45 * sample_rate)
    two_pi = 2.0 * math.pi
    amp = 32767.0 * max(0.0, min(gain, 0.5))

    for t0 in times:
        start = int(round(t0 * sample_rate))
        if start < 0 or start >= total:
            continue
        end = min(total, start + chime_len)
        for i in range(start, end):
            dt = (i - start) / sample_rate
            env = math.exp(-7.5 * dt) * min(1.0, dt / 0.01)
            sig = 0.65 * math.sin(two_pi * 587.33 * dt) + 0.35 * math.sin(two_pi * 880.0 * dt)
            pcm[i] = _clamp_s16(pcm[i] + sig * amp * env)


def fit_pcm(pcm: array.array, target_samples: int, loop: bool = False) -> array.array:
    """Trim or pad/loop `pcm` to exactly `target_samples` length."""
    if len(pcm) >= target_samples:
        return pcm[:target_samples]
    if not loop or len(pcm) == 0:
        out = array.array("h", pcm)
        out.extend([0] * (target_samples - len(pcm)))
        return out
    out = array.array("h")
    while len(out) + len(pcm) <= target_samples:
        out.extend(pcm)
    rem = target_samples - len(out)
    if rem > 0:
        out.extend(pcm[:rem])
    return out


def mix_tracks(
    voice: Optional[array.array],
    bgm: Optional[array.array],
    duration: float,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    voice_gain: float = 1.0,
    bgm_gain: float = 0.18,
    fade_out_sec: float = 1.0,
) -> array.array:
    """Mix voiceover and BGM mono s16 PCM tracks into a single track of `duration`."""
    target = max(1, int(round(duration * sample_rate)))
    v = fit_pcm(voice, target, loop=False) if voice is not None else None
    b = fit_pcm(bgm, target, loop=True) if bgm is not None else None

    if v is None and b is None:
        return silence_pcm(duration, sample_rate)

    out = array.array("h", [0]) * target
    fade_samples = min(int(round(fade_out_sec * sample_rate)), target // 3)

    for i in range(target):
        sample = 0.0
        if v is not None:
            sample += v[i] * voice_gain
        if b is not None:
            duck = 0.55 if (v is not None and abs(v[i]) > 600) else 1.0
            sample += b[i] * bgm_gain * duck
        if fade_samples > 0 and i >= target - fade_samples:
            sample *= (target - i) / fade_samples
        out[i] = _clamp_s16(sample)

    return out


def encode_pcm_to_stream(
    container: av.container.OutputContainer,
    stream: av.audio.stream.AudioStream,
    pcm: array.array,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    chunk_size: int = 1024,
) -> None:
    """Encode mono s16 PCM samples into an open PyAV AAC audio stream."""
    total = len(pcm)
    pts = 0
    tb = Fraction(1, sample_rate)

    for start in range(0, total, chunk_size):
        end = min(total, start + chunk_size)
        n = end - start
        frame = av.AudioFrame(format="s16", layout="mono", samples=n)
        frame.planes[0].update(pcm[start:end].tobytes())
        frame.sample_rate = sample_rate
        frame.pts = pts
        frame.time_base = tb
        pts += n
        for packet in stream.encode(frame):
            container.mux(packet)

    for packet in stream.encode():
        container.mux(packet)
