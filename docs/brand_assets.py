"""Generates the PyBlood GitHub / Reddit social banner from docs/logo.png.

    python docs/brand_assets.py

Outputs:
  - docs/social.png  (1280x640 social preview & Reddit launch banner)
"""

from __future__ import annotations

import io
from pathlib import Path

import resvg_py
from PIL import Image, ImageDraw, ImageFont

DIR = Path(__file__).resolve().parent
LOGO_PATH = DIR / "logo.png"
OUT_SOCIAL = DIR / "social.png"

WIDTH, HEIGHT = 1280, 640


def _load_font(candidates: tuple[str, ...], size: int) -> ImageFont.ImageFont:
    for base in (
        Path("C:/Windows/Fonts"),
        Path("/usr/share/fonts/truetype/dejavu"),
        Path("/usr/share/fonts/truetype/liberation"),
        Path("/System/Library/Fonts/Supplemental"),
    ):
        for name in candidates:
            path = base / name
            if path.is_file():
                return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def _bg_svg() -> str:
    """Atmospheric obsidian-navy background echoing Paperbat's social.png."""
    dots: list[str] = []
    for gx in range(88, WIDTH - 60, 44):
        for gy in range(44, HEIGHT - 90, 44):
            # Keep dot grid faint and subtle near the center.
            dist_c = ((gx - WIDTH * 0.5) / 560.0) ** 2 + ((gy - HEIGHT * 0.45) / 300.0) ** 2
            op = max(0.03, min(0.14, 0.13 - dist_c * 0.04))
            dots.append(f'<circle cx="{gx}" cy="{gy}" r="1.4" fill="#cbd5e1" fill-opacity="{op:.2f}"/>')
    dots_markup = "\n    ".join(dots)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}">
  <defs>
    <linearGradient id="baseBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0b0e18"/>
      <stop offset="52%" stop-color="#080b12"/>
      <stop offset="100%" stop-color="#0a0e1b"/>
    </linearGradient>
    <radialGradient id="crimsonGlow" cx="0.06" cy="0.06" r="0.52">
      <stop offset="0%" stop-color="#e5484d" stop-opacity="0.56"/>
      <stop offset="45%" stop-color="#9f1239" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#080b12" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="iconHalo" cx="0.22" cy="0.33" r="0.26">
      <stop offset="0%" stop-color="#f43f5e" stop-opacity="0.28"/>
      <stop offset="55%" stop-color="#6d28d9" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="#080b12" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="violetGlow" cx="0.96" cy="0.94" r="0.52">
      <stop offset="0%" stop-color="#6d28d9" stop-opacity="0.55"/>
      <stop offset="48%" stop-color="#2563eb" stop-opacity="0.20"/>
      <stop offset="100%" stop-color="#080b12" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="topArc" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#ff6b6b" stop-opacity="0.55"/>
      <stop offset="50%" stop-color="#e11d48" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="#e11d48" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="botArc" x1="1" y1="1" x2="0" y2="0">
      <stop offset="0%" stop-color="#8b5cf6" stop-opacity="0.58"/>
      <stop offset="50%" stop-color="#3b82f6" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#3b82f6" stop-opacity="0"/>
    </linearGradient>
    <filter id="blurSoft" x="-20%" y="-20%" width="140%" height="140%">
      <feGaussianBlur stdDeviation="22"/>
    </filter>
  </defs>
  <rect width="{WIDTH}" height="{HEIGHT}" fill="url(#baseBg)"/>
  <rect width="{WIDTH}" height="{HEIGHT}" fill="url(#crimsonGlow)"/>
  <rect width="{WIDTH}" height="{HEIGHT}" fill="url(#violetGlow)"/>
  <rect width="{WIDTH}" height="{HEIGHT}" fill="url(#iconHalo)"/>
  <!-- Sweeping translucent glass light ribbons -->
  <path d="M -60 -10 C 120 120, 290 125, 430 -40" fill="none" stroke="url(#topArc)" stroke-width="46" opacity="0.45" filter="url(#blurSoft)"/>
  <path d="M -30 -20 C 100 100, 275 108, 410 -50" fill="none" stroke="#fda4af" stroke-opacity="0.22" stroke-width="2"/>
  <path d="M 860 690 C 980 510, 1140 460, 1340 500" fill="none" stroke="url(#botArc)" stroke-width="58" opacity="0.55" filter="url(#blurSoft)"/>
  <path d="M 885 680 C 1000 520, 1150 475, 1330 512" fill="none" stroke="#a78bfa" stroke-opacity="0.28" stroke-width="2"/>
  <g>
    {dots_markup}
  </g>
</svg>"""


def _draw_stat_card(
    canvas: Image.Image,
    rect: tuple[int, int, int, int],
    accent_hex: str,
    accent_end_hex: str,
    big_text: str,
    sub_text: str,
    big_font: ImageFont.ImageFont,
    sub_font: ImageFont.ImageFont,
) -> None:
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    card_svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">
  <defs>
    <linearGradient id="cb" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#141a2b" stop-opacity="0.92"/>
      <stop offset="100%" stop-color="#0b0f1b" stop-opacity="0.96"/>
    </linearGradient>
    <linearGradient id="rim" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{accent_hex}" stop-opacity="0.95"/>
      <stop offset="65%" stop-color="{accent_end_hex}" stop-opacity="0.80"/>
      <stop offset="100%" stop-color="{accent_end_hex}" stop-opacity="0.18"/>
    </linearGradient>
    <clipPath id="cc">
      <rect x="0" y="0" width="{w}" height="{h}" rx="18" ry="18"/>
    </clipPath>
  </defs>
  <g clip-path="url(#cc)">
    <rect x="0" y="0" width="{w}" height="{h}" fill="url(#cb)"/>
    <rect x="0" y="0" width="{w}" height="4" fill="url(#rim)"/>
    <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="17" ry="17" fill="none" stroke="#ffffff" stroke-opacity="0.12" stroke-width="1.5"/>
  </g>
</svg>"""
    png = resvg_py.svg_to_bytes(svg_string=card_svg, width=w, height=h, shape_rendering="geometric_precision")
    card_im = Image.open(io.BytesIO(png)).convert("RGBA")
    canvas.alpha_composite(card_im, (x0, y0))

    draw = ImageDraw.Draw(canvas)
    draw.text((x0 + 26, y0 + 24), big_text, fill=(248, 250, 252, 255), font=big_font)
    draw.text((x0 + 26, y0 + 78), sub_text, fill=(148, 163, 184, 255), font=sub_font)


def build_social_banner() -> Image.Image:
    if not LOGO_PATH.is_file():
        raise FileNotFoundError(f"missing {LOGO_PATH}")

    bg_bytes = resvg_py.svg_to_bytes(
        svg_string=_bg_svg(), width=WIDTH, height=HEIGHT, shape_rendering="geometric_precision"
    )
    canvas = Image.open(io.BytesIO(bg_bytes)).convert("RGBA")

    # Hero logo on left
    logo = Image.open(LOGO_PATH).convert("RGBA").resize((206, 206), Image.Resampling.LANCZOS)
    canvas.alpha_composite(logo, (108, 114))

    # Hero title + crimson square period + subtitle
    title_font = _load_font(("segoeuib.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"), 102)
    sub_font = _load_font(("segoeui.ttf", "DejaVuSans.ttf", "arial.ttf"), 29)
    card_big_font = _load_font(("segoeuib.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"), 37)
    card_sub_font = _load_font(("segoeui.ttf", "DejaVuSans.ttf", "arial.ttf"), 19)
    mono_font = _load_font(("consola.ttf", "DejaVuSansMono.ttf", "cour.ttf"), 19)

    draw = ImageDraw.Draw(canvas)
    title_x, title_y = 356, 122
    title_text = "PyBlood"
    draw.text((title_x, title_y), title_text, fill=(255, 255, 255, 255), font=title_font)

    bbox = draw.textbbox((title_x, title_y), title_text, font=title_font)
    # Align the crimson square period with the baseline of flat-bottom letters (not the 'y' descender).
    baseline_y = draw.textbbox((title_x, title_y), "Blood", font=title_font)[3]
    dot_size = 20
    dot_x = bbox[2] + 10
    dot_y = baseline_y - dot_size
    draw.rectangle((dot_x, dot_y, dot_x + dot_size, dot_y + dot_size), fill=(229, 72, 77, 255))

    draw.text(
        (title_x + 4, title_y + 134),
        "Compile Blood functions into native Python abi3 wheels.",
        fill=(203, 213, 225, 255),
        font=sub_font,
    )

    # 4 stat cards matching Paperbat's layout
    card_y0, card_y1 = 368, 496
    card_w, gap = 258, 22
    start_x = (WIDTH - (4 * card_w + 3 * gap)) // 2
    cards = [
        ("#ef4444", "#fb7185", "37.4 KB", "Pure-Python Wheel"),
        ("#06b6d4", "#38bdf8", "cp310 / 311", "Automatic abi3"),
        ("#10b981", "#34d399", "Zero-Copy", "Py_buffer & Slices"),
        ("#8b5cf6", "#a78bfa", "Trap Safe", "BloodTrapError"),
    ]
    for idx, (c1, c2, big, sub) in enumerate(cards):
        cx0 = start_x + idx * (card_w + gap)
        _draw_stat_card(canvas, (cx0, card_y0, cx0 + card_w, card_y1), c1, c2, big, sub, card_big_font, card_sub_font)

    # Hairline footer divider + metadata row (alpha-composited so opacity applies)
    div_y = 556
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.line((start_x, div_y, start_x + 4 * card_w + 3 * gap, div_y), fill=(255, 255, 255, 38), width=1)
    canvas.alpha_composite(overlay)
    draw.text(
        (start_x, div_y + 22),
        "Two-Stage C11 abi3  \u00b7  PEP 517/660  \u00b7  Auto .pyi  \u00b7  MIT",
        fill=(148, 163, 184, 255),
        font=mono_font,
    )
    repo_label = "github.com/TargetZero1/pyblood"
    rb = draw.textbbox((0, 0), repo_label, font=mono_font)
    rw = rb[2] - rb[0]
    draw.text(
        (start_x + 4 * card_w + 3 * gap - rw, div_y + 22),
        repo_label,
        fill=(244, 63, 94, 255),
        font=mono_font,
    )

    return canvas


def main() -> None:
    banner = build_social_banner()
    banner.save(OUT_SOCIAL, format="PNG", optimize=True)
    print(f"wrote {OUT_SOCIAL} ({OUT_SOCIAL.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
