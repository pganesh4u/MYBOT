"""9:16 scene composition, Ken Burns motion, HTML card rendering, and subtitle overlays."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from .fonts import FontInfo, load_font
from .srt import contains_telugu

CHROME_CANDIDATES = (
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
)


def find_system_chrome() -> Optional[str]:
    """Return path to an installed Chrome/Chromium binary, if available."""
    for candidate in CHROME_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    for name in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


def parse_hex_color(value: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    """Parse `#RRGGBB` or `#RRGGBBAA` into an RGBA tuple."""
    s = value.strip().lstrip("#")
    if len(s) == 6:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), alpha)
    if len(s) == 8:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), int(s[6:8], 16))
    raise ValueError(f"Invalid hex color: {value!r}")


def render_html_to_png(
    html: str,
    output_path: str | Path,
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Render raw HTML/CSS/SVG to a PNG image via Playwright + system Chrome."""
    from playwright.sync_api import sync_playwright

    chrome = find_system_chrome()
    if chrome is None:
        raise RuntimeError("No system Chrome/Chromium found for HTML scene rendering.")

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=chrome,
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        try:
            page = browser.new_page(viewport={"width": width, "height": height})
            page.set_content(html, wait_until="load")
            page.screenshot(path=str(out))
        finally:
            browser.close()
    return out


def cover_crop(
    image: Image.Image,
    width: int,
    height: int,
    zoom: float = 1.0,
    pan_x: float = 0.5,
    pan_y: float = 0.5,
) -> Image.Image:
    """Aspect-fill crop `image` to `(width, height)` with optional Ken Burns zoom & pan."""
    src_w, src_h = image.size
    target_ratio = width / height
    src_ratio = src_w / src_h

    if src_ratio > target_ratio:
        base_h = src_h
        base_w = src_h * target_ratio
    else:
        base_w = src_w
        base_h = src_w / target_ratio

    z = max(1.0, zoom)
    crop_w = base_w / z
    crop_h = base_h / z

    px = max(0.0, min(1.0, pan_x))
    py = max(0.0, min(1.0, pan_y))

    left = (src_w - crop_w) * px
    top = (src_h - crop_h) * py
    box = (left, top, left + crop_w, top + crop_h)

    return image.transform(
        (width, height),
        Image.Transform.EXTENT,
        box,
        resample=Image.Resampling.BICUBIC,
    )


def solid_gradient_background(
    width: int,
    height: int,
    top_color: str = "#070d18",
    bottom_color: str = "#102138",
) -> Image.Image:
    """Create a sleek vertical gradient RGBA background."""
    r1, g1, b1, _ = parse_hex_color(top_color)
    r2, g2, b2, _ = parse_hex_color(bottom_color)
    strip = Image.new("RGB", (1, height))
    pixels = []
    denom = max(1, height - 1)
    for y in range(height):
        t = y / denom
        pixels.append(
            (
                int(r1 + (r2 - r1) * t),
                int(g1 + (g2 - g1) * t),
                int(b1 + (b2 - b1) * t),
            )
        )
    strip.putdata(pixels)
    return strip.resize((width, height), resample=Image.Resampling.NEAREST).convert("RGBA")


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> List[str]:
    wrapped: List[str] = []
    for paragraph in text.splitlines():
        words = paragraph.split()
        if not words:
            continue
        current = words[0]
        for word in words[1:]:
            candidate = f"{current} {word}"
            bbox = draw.textbbox((0, 0), candidate, font=font)
            if (bbox[2] - bbox[0]) <= max_width:
                current = candidate
            else:
                wrapped.append(current)
                current = word
        wrapped.append(current)
    return wrapped


def draw_badge_pill(
    canvas: Image.Image,
    text: str,
    fonts: FontInfo,
    bg_color: str = "#f5b700",
    text_color: str = "#0a0f19",
    top_y: int = 84,
    left_x: int = 64,
    font_size: int = 34,
) -> None:
    """Draw a bold rounded header badge pill (safe inside YouTube Shorts top margin)."""
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font_path = fonts.telugu if contains_telugu(text) and fonts.telugu else fonts.latin_bold
    font = load_font(font_path, font_size)

    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad_x, pad_y = 32, 16
    rect = (left_x, top_y, left_x + tw + pad_x * 2, top_y + th + pad_y * 2)
    draw.rounded_rectangle(rect, radius=(th + pad_y * 2) // 2, fill=parse_hex_color(bg_color))
    draw.text(
        (left_x + pad_x - bbox[0], top_y + pad_y - bbox[1]),
        text,
        font=font,
        fill=parse_hex_color(text_color),
    )
    canvas.alpha_composite(overlay)


def draw_subtitle_overlay(
    canvas: Image.Image,
    text: str,
    fonts: FontInfo,
    accent_color: str = "#00e5ff",
    bg_alpha: int = 238,
    bottom_margin: int = 240,
    font_size: int = 44,
) -> None:
    """Draw a crisp Shorts-safe subtitle card with automatic Telugu font selection."""
    if not text.strip():
        return
    w, h = canvas.size
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    has_te = contains_telugu(text)
    font_path = fonts.telugu if (has_te and fonts.telugu) else fonts.latin_bold
    actual_size = font_size if (not has_te or fonts.telugu_is_vector) else max(32, font_size - 4)
    font = load_font(font_path, actual_size)

    max_text_width = w - 180
    lines = _wrap_text(draw, text, font, max_text_width)
    if not lines:
        return

    line_metrics = []
    max_lw = 0
    total_lh = 0
    line_gap = 14
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        lw = bbox[2] - bbox[0]
        lh = bbox[3] - bbox[1]
        line_metrics.append((line, bbox, lw, lh))
        max_lw = max(max_lw, lw)
        total_lh += lh
    total_lh += line_gap * (len(lines) - 1)

    pad_x, pad_y = 42, 28
    box_w = min(w - 88, max_lw + pad_x * 2)
    box_h = total_lh + pad_y * 2
    box_x1 = (w - box_w) // 2
    box_y2 = h - bottom_margin
    box_y1 = box_y2 - box_h
    box_x2 = box_x1 + box_w

    draw.rounded_rectangle(
        (box_x1, box_y1, box_x2, box_y2),
        radius=28,
        fill=(9, 14, 26, bg_alpha),
        outline=parse_hex_color(accent_color, alpha=210),
        width=3,
    )

    cur_y = box_y1 + pad_y
    for line, bbox, lw, lh in line_metrics:
        tx = (w - lw) // 2 - bbox[0]
        ty = cur_y - bbox[1]
        # Subtle shadow for mobile readability
        draw.text((tx + 2, ty + 2), line, font=font, fill=(0, 0, 0, 200))
        draw.text((tx, ty), line, font=font, fill=(255, 255, 255, 255))
        cur_y += lh + line_gap

    canvas.alpha_composite(overlay)


def draw_progress_bar(
    canvas: Image.Image,
    progress: float,
    accent_color: str = "#00e5ff",
    bar_height: int = 10,
) -> None:
    """Draw a thin animated progress bar across the top edge."""
    p = max(0.0, min(1.0, progress))
    w, _ = canvas.size
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, w, bar_height), fill=(255, 255, 255, 45))
    fill_w = int(round(w * p))
    if fill_w > 0:
        draw.rectangle((0, 0, fill_w, bar_height), fill=parse_hex_color(accent_color))


def make_scene_html_card(
    title: str,
    subtitle: str = "",
    badge: str = "TELUGU TECH SHORT",
    accent_color: str = "#00e5ff",
    bg_color: str = "#070d18",
) -> str:
    """Build a crisp 9:16 HTML/CSS scene card template for Playwright rendering."""
    import html as html_lib

    esc_title = html_lib.escape(title)
    esc_sub = html_lib.escape(subtitle)
    esc_badge = html_lib.escape(badge)
    esc_accent = html_lib.escape(accent_color)
    esc_bg = html_lib.escape(bg_color)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1080px;
    height: 1920px;
    background: radial-gradient(circle at 20% 20%, #16324f 0%, {esc_bg} 62%);
    color: #f8fafc;
    font-family: "Noto Sans Telugu", "Lohit Telugu", "Noto Sans", "DejaVu Sans", sans-serif;
    display: flex;
    flex-direction: column;
    justify-content: center;
    padding: 96px;
    position: relative;
    overflow: hidden;
  }}
  .badge {{
    display: inline-block;
    align-self: flex-start;
    background: #f5b700;
    color: #0a0f19;
    font-weight: 800;
    font-size: 32px;
    letter-spacing: 0.06em;
    padding: 16px 34px;
    border-radius: 999px;
    margin-bottom: 54px;
  }}
  h1 {{
    font-size: 92px;
    line-height: 1.12;
    font-weight: 900;
    margin-bottom: 36px;
    color: #ffffff;
    text-shadow: 0 10px 40px rgba(0, 0, 0, 0.45);
  }}
  .accent-bar {{
    width: 180px;
    height: 10px;
    border-radius: 99px;
    background: {esc_accent};
    margin-bottom: 40px;
  }}
  p {{
    font-size: 46px;
    line-height: 1.45;
    color: #cbd5e1;
    max-width: 860px;
  }}
</style>
</head>
<body>
  <div class="badge">{esc_badge}</div>
  <h1>{esc_title}</h1>
  <div class="accent-bar"></div>
  <p>{esc_sub}</p>
</body>
</html>"""
