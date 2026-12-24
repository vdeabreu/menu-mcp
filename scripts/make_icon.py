"""Draw the menu-mcp app icon: a plate between a fork and a knife, on the page's terracotta accent.

Dev-only (needs Pillow): python scripts/make_icon.py src/menu_mcp/static
"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

N = 1024  # drawn large, then downsampled for smooth edges
TOP, BOTTOM = (214, 104, 58), (178, 74, 34)  # terracotta gradient (page accent #c4572a)
CREAM = (255, 246, 236)
PLATE_RIM = (255, 241, 226)
PLATE_IN = (246, 222, 204)


def draw() -> Image.Image:
    img = Image.new("RGB", (N, N))
    d = ImageDraw.Draw(img)
    for y in range(N):  # vertical gradient
        t = y / (N - 1)
        d.line([(0, y), (N, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(TOP, BOTTOM, strict=True)))

    # Plate: soft shadow, rim, inner well.
    cx, cy, r = N // 2, N // 2 + 8, 262
    shadow = Image.new("L", (N, N), 0)
    ImageDraw.Draw(shadow).ellipse([cx - r + 14, cy - r + 26, cx + r + 14, cy + r + 26], fill=70)
    img.paste((120, 45, 15), mask=shadow.filter(ImageFilter.GaussianBlur(22)))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=PLATE_RIM)
    ri = 180
    d.ellipse([cx - ri, cy - ri, cx + ri, cy + ri], fill=PLATE_IN)
    d.ellipse([cx - ri, cy - ri, cx + ri, cy + ri], outline=(236, 204, 182), width=10)

    # Fork, left.
    fx, top, bottom = 205, 285, 760
    tine_w, gap = 19, 17
    for i in range(4):
        x = fx - (2 * tine_w + 1.5 * gap) + i * (tine_w + gap)
        d.rounded_rectangle([x, top, x + tine_w, top + 175], radius=10, fill=CREAM)
    d.rounded_rectangle([fx - 70, top + 148, fx + 68, top + 218], radius=35, fill=CREAM)
    d.rounded_rectangle([fx - 21, top + 190, fx + 19, bottom], radius=20, fill=CREAM)

    # Knife, right: rounded blade on top, handle below.
    kx = N - 205
    # Blade: rounded tip, straight sides, a touch wider than the handle.
    d.rounded_rectangle([kx - 40, top, kx + 40, top + 300], radius=40, corners=(True, True, False, False),
                        fill=CREAM)
    d.rounded_rectangle([kx - 21, top + 280, kx + 19, bottom], radius=20, fill=CREAM)
    return img


def main(out_dir: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    big = draw()
    for name, size in (("apple-touch-icon.png", 180), ("icon-512.png", 512), ("favicon.png", 48)):
        big.resize((size, size), Image.LANCZOS).save(out / name, optimize=True)


if __name__ == "__main__":
    main(sys.argv[1])
