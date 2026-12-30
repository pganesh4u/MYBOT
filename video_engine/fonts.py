"""Font discovery for Latin + Telugu rendering (vector-first with offline fallback)."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from PIL import ImageFont

LOCAL_FONTS_DIR = Path(__file__).resolve().parent / "fonts"

_TELUGU_VECTOR_CANDIDATES = [
    "NotoSansTelugu-Bold.ttf",
    "NotoSansTelugu-Regular.ttf",
    "NotoSerifTelugu-Bold.ttf",
    "NotoSerifTelugu-Regular.ttf",
    "Lohit-Telugu.ttf",
    "Pothana2000.ttf",
]

_LATIN_BOLD_CANDIDATES = [
    LOCAL_FONTS_DIR / "NotoSans-Bold.ttf",
    Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"),
]

_LATIN_REGULAR_CANDIDATES = [
    LOCAL_FONTS_DIR / "NotoSans-Regular.ttf",
    Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("/usr/share/fonts/truetype/freefont/FreeSans.ttf"),
]

_UNIFONT_FALLBACKS = [
    Path("/usr/share/fonts/opentype/unifont/unifont.otf"),
    Path("/usr/share/fonts/truetype/unifont/unifont.ttf"),
]


@dataclass(frozen=True)
class FontInfo:
    latin_regular: Optional[Path]
    latin_bold: Optional[Path]
    telugu: Optional[Path]
    telugu_is_vector: bool

    def summary(self) -> str:
        te_label = str(self.telugu) if self.telugu else "MISSING"
        kind = "vector" if self.telugu_is_vector else "bitmap-fallback"
        return (
            f"latin_bold={self.latin_bold}, "
            f"latin_regular={self.latin_regular}, "
            f"telugu={te_label} ({kind})"
        )


def _fc_list_files(lang: Optional[str] = None) -> List[Path]:
    if not shutil.which("fc-list"):
        return []
    args = ["fc-list"]
    if lang:
        args.append(f":lang={lang}")
    args.extend(["-f", "%{file}\n"])
    try:
        out = subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL)
    except (subprocess.SubprocessError, OSError):
        return []
    seen = set()
    files: List[Path] = []
    for line in out.splitlines():
        p = Path(line.strip())
        if p.exists() and p not in seen:
            seen.add(p)
            files.append(p)
    return files


def _first_existing(paths: List[Path]) -> Optional[Path]:
    for p in paths:
        if p.exists():
            return p
    return None


def _is_unifont(path: Path) -> bool:
    return "unifont" in path.name.lower()


def discover_fonts(
    custom_font: Optional[str | Path] = None,
    custom_telugu_font: Optional[str | Path] = None,
) -> FontInfo:
    """Locate the best available Latin and Telugu fonts on the host."""
    latin_bold = Path(custom_font) if custom_font else _first_existing(_LATIN_BOLD_CANDIDATES)
    latin_regular = Path(custom_font) if custom_font else _first_existing(_LATIN_REGULAR_CANDIDATES)
    if latin_regular is None:
        latin_regular = latin_bold

    telugu: Optional[Path] = None
    telugu_is_vector = False

    if custom_telugu_font:
        p = Path(custom_telugu_font)
        if not p.exists():
            raise FileNotFoundError(f"Custom Telugu font not found: {p}")
        return FontInfo(
            latin_regular=latin_regular,
            latin_bold=latin_bold,
            telugu=p,
            telugu_is_vector=not _is_unifont(p),
        )

    # 1. Local video_engine/fonts/ directory takes priority (for dropped-in TTFs)
    if LOCAL_FONTS_DIR.is_dir():
        for name in _TELUGU_VECTOR_CANDIDATES:
            candidate = LOCAL_FONTS_DIR / name
            if candidate.exists():
                telugu = candidate
                telugu_is_vector = True
                break
        if telugu is None:
            for candidate in sorted(LOCAL_FONTS_DIR.glob("*telug*.[ot]tf")):
                telugu = candidate
                telugu_is_vector = not _is_unifont(candidate)
                break

    # 2. System fonts reported by fontconfig for :lang=te (prefer non-Unifont)
    if telugu is None:
        fc_te = _fc_list_files(lang="te")
        vector_te = [p for p in fc_te if not _is_unifont(p)]
        if vector_te:
            # Prefer Noto Sans Telugu Bold / Noto / Lohit
            vector_te.sort(
                key=lambda p: (
                    0 if "noto" in p.name.lower() else 1,
                    0 if "sans" in p.name.lower() else 1,
                    0 if "bold" in p.name.lower() else 1,
                    p.name.lower(),
                )
            )
            telugu = vector_te[0]
            telugu_is_vector = True
        elif fc_te:
            fc_te.sort(
                key=lambda p: (
                    0 if p.name.lower() in ("unifont.otf", "unifont.ttf") else 1,
                    1 if ("sample" in p.name.lower() or "jp" in p.name.lower()) else 0,
                    p.name.lower(),
                )
            )
            telugu = fc_te[0]
            telugu_is_vector = False

    # 3. Last-resort bitmap fallback
    if telugu is None:
        fallback = _first_existing(_UNIFONT_FALLBACKS)
        if fallback:
            telugu = fallback
            telugu_is_vector = False

    return FontInfo(
        latin_regular=latin_regular,
        latin_bold=latin_bold,
        telugu=telugu,
        telugu_is_vector=telugu_is_vector,
    )


def load_font(path: Optional[Path], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a FreeType font at `size`, falling back to Pillow's default font."""
    if path and path.exists():
        return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()
