"""UTF-8 SRT subtitle parser supporting Indic scripts (e.g. Telugu)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional

_TS_RE = re.compile(
    r"(?P<h>\d{1,2}):(?P<m>\d{2}):(?P<s>\d{2})[,.](?P<ms>\d{1,3})"
)
_RANGE_RE = re.compile(
    r"^\s*(?P<start>\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})\s*-->\s*(?P<end>\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})"
)


@dataclass(frozen=True)
class SubtitleCue:
    index: int
    start: float
    end: float
    text: str

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    @property
    def lines(self) -> List[str]:
        return [line.strip() for line in self.text.splitlines() if line.strip()]


def parse_timestamp(raw: str) -> float:
    """Convert an SRT timestamp (`HH:MM:SS,mmm`) to seconds."""
    m = _TS_RE.fullmatch(raw.strip())
    if not m:
        raise ValueError(f"Invalid SRT timestamp: {raw!r}")
    hours = int(m.group("h"))
    minutes = int(m.group("m"))
    seconds = int(m.group("s"))
    ms_str = m.group("ms").ljust(3, "0")
    millis = int(ms_str)
    return hours * 3600 + minutes * 60 + seconds + millis / 1000.0


def format_timestamp(seconds: float) -> str:
    """Format seconds as an SRT timestamp (`HH:MM:SS,mmm`)."""
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def parse_srt_text(content: str) -> List[SubtitleCue]:
    """Parse raw SRT text content into ordered `SubtitleCue` entries."""
    cleaned = content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n{2,}", cleaned.strip())
    cues: List[SubtitleCue] = []
    auto_idx = 1

    for block in blocks:
        raw_lines = [line.rstrip() for line in block.split("\n") if line.strip()]
        if not raw_lines:
            continue

        idx = auto_idx
        time_line_pos = 0
        if raw_lines[0].strip().isdigit() and len(raw_lines) >= 2:
            idx = int(raw_lines[0].strip())
            time_line_pos = 1

        match = _RANGE_RE.match(raw_lines[time_line_pos])
        if not match:
            continue

        start = parse_timestamp(match.group("start"))
        end = parse_timestamp(match.group("end"))
        text_lines = raw_lines[time_line_pos + 1 :]
        text = "\n".join(line.strip() for line in text_lines if line.strip())
        if text:
            cues.append(SubtitleCue(index=idx, start=start, end=end, text=text))
            auto_idx = idx + 1

    cues.sort(key=lambda c: (c.start, c.end, c.index))
    return cues


def parse_srt(path: str | Path) -> List[SubtitleCue]:
    """Read and parse a UTF-8 `.srt` subtitle file."""
    return parse_srt_text(Path(path).read_text(encoding="utf-8-sig"))


def cue_at(cues: Iterable[SubtitleCue], t: float) -> Optional[SubtitleCue]:
    """Return the active subtitle cue at timestamp `t` seconds, if any."""
    for cue in cues:
        if cue.start <= t < cue.end:
            return cue
    return None


def contains_telugu(text: str) -> bool:
    """Return True if `text` contains any Unicode Telugu characters."""
    return any("\u0c00" <= ch <= "\u0c7f" for ch in text)
