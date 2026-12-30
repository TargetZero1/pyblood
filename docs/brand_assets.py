"""Generates the PyBlood brand icon for README and GitHub.

    python docs/brand_assets.py

Outputs:
  - docs/logo.png  (512x512 rounded-square icon)
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

DIR = Path(__file__).resolve().parent


def _draw_droplet_points(cx: float, cy: float, width: float, height: float, steps: int = 96):
    """Build a crisp symmetrical teardrop polygon centered vertically near (cx, cy)."""
    pts: list[tuple[float, float]] = []
    top_y = cy - height * 0.52
    bot_y = cy + height * 0.48
    for i in range(steps):
        t = (i / steps) * 2.0 * math.pi
        # Classic smooth teardrop parametric curve.
        x = math.sin(t) * (1.0 - math.cos(t)) * 0.5 * (width * 0.80)
        y = -math.cos(t) * 0.5 * (bot_y - top_y) + (top_y + bot_y) * 0.5
        pts.append((cx + x, y))
    return pts


def _make_background(s: int) -> Image.Image:
    pad = int(s * 0.055)
    rad = int(s * 0.21)

    grad = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    top_col = (28, 16, 26)
    bot_col = (13, 21, 38)
    for y in range(pad, s - pad):
        t = (y - pad) / max(1, (s - 2 * pad))
        r = int(top_col[0] + (bot_col[0] - top_col[0]) * t)
        g = int(top_col[1] + (bot_col[1] - top_col[1]) * t)
        b = int(top_col[2] + (bot_col[2] - top_col[2]) * t)
        gd.line((pad, y, s - pad, y), fill=(r, g, b, 255))

    # Subtle crimson radial glow behind the droplet.
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    glow_d = ImageDraw.Draw(glow)
    cx, cy = s * 0.5, s * 0.50
    for r_frac, alpha in ((0.44, 30), (0.34, 44), (0.24, 58)):
        rr = s * r_frac
        glow_d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=(229, 72, 77, alpha))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=int(s * 0.07)))
    grad = Image.alpha_composite(grad, glow)

    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle((pad, pad, s - pad, s - pad), radius=rad, fill=255)
    tile = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    tile.paste(grad, (0, 0), mask)

    # Crisp 2px outer border at 2x supersampling (~1px final).
    border = ImageDraw.Draw(tile)
    border.rounded_rectangle(
        (pad, pad, s - pad, s - pad),
        radius=rad,
        outline=(255, 255, 255, 34),
        width=max(2, s // 256),
    )
    return tile


def draw_icon(size: int = 512) -> Image.Image:
    s = size * 2
    img = _make_background(s)
    cx = s * 0.5
    cy = s * 0.50

    # Geometric angle brackets framing the Blood droplet with clean spacing.
    brackets = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    bd = ImageDraw.Draw(brackets)
    sw = int(s * 0.052)

    # Left chevron '<' in steel blue (#38bdf8)
    left_pts = [
        (s * 0.285, s * 0.34),
        (s * 0.145, s * 0.50),
        (s * 0.285, s * 0.66),
    ]
    bd.line(left_pts, fill=(56, 189, 248, 255), width=sw, joint="curve")
    for px, py in (left_pts[0], left_pts[2]):
        r = sw * 0.49
        bd.ellipse((px - r, py - r, px + r, py + r), fill=(56, 189, 248, 255))

    # Right chevron '>' in warm Python gold (#facc15)
    right_pts = [
        (s * 0.715, s * 0.34),
        (s * 0.855, s * 0.50),
        (s * 0.715, s * 0.66),
    ]
    bd.line(right_pts, fill=(250, 204, 21, 255), width=sw, joint="curve")
    for px, py in (right_pts[0], right_pts[2]):
        r = sw * 0.49
        bd.ellipse((px - r, py - r, px + r, py + r), fill=(250, 204, 21, 255))

    b_glow = brackets.filter(ImageFilter.GaussianBlur(radius=int(s * 0.015)))
    img = Image.alpha_composite(img, b_glow)
    img = Image.alpha_composite(img, brackets)

    # Soft shadow under droplet.
    drop_pts = _draw_droplet_points(cx, cy, width=s * 0.32, height=s * 0.46)
    shadow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).polygon([(x, y + s * 0.018) for x, y in drop_pts], fill=(0, 0, 0, 125))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=int(s * 0.022)))
    img = Image.alpha_composite(img, shadow)

    # Main crimson Blood droplet with vertical gradient.
    drop_mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(drop_mask).polygon(drop_pts, fill=255)
    drop_grad = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    dd = ImageDraw.Draw(drop_grad)
    y0 = int(min(p[1] for p in drop_pts))
    y1 = int(max(p[1] for p in drop_pts))
    for y in range(y0, y1 + 1):
        t = (y - y0) / max(1, (y1 - y0))
        r = int(248 + (185 - 248) * t)
        g = int(102 + (28 - 102) * t)
        b = int(102 + (44 - 102) * t)
        dd.line((0, y, s, y), fill=(r, g, b, 255))

    img.paste(drop_grad, (0, 0), drop_mask)

    # Sleek curved specular highlight on the lower-left curve of the droplet.
    spec = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sd = ImageDraw.Draw(spec)
    sd.arc(
        (cx - s * 0.115, cy - s * 0.005, cx + s * 0.095, cy + s * 0.185),
        start=118,
        end=178,
        fill=(255, 255, 255, 115),
        width=int(s * 0.022),
    )
    spec = spec.filter(ImageFilter.GaussianBlur(radius=int(s * 0.006)))
    spec_clipped = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    spec_clipped.paste(spec, (0, 0), drop_mask)
    img = Image.alpha_composite(img, spec_clipped)

    return img.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    out_path = DIR / "logo.png"
    icon = draw_icon(512)
    icon.save(out_path, format="PNG", optimize=True)
    print(f"wrote {out_path} ({out_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
