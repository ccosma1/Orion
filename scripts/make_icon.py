"""Generate assets/app.ico — Orion constellation mark for desktop shortcut."""
from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "app.ico"
# Also write a versioned copy so Windows icon cache cannot stick to an old hash path
OUT_V = ROOT / "assets" / "orion.ico"


def _star(d, cx: float, cy: float, r: float, fill: tuple, glow: tuple | None = None) -> None:
    if glow:
        for i, alpha in ((r * 3.4, 45), (r * 2.3, 80), (r * 1.5, 120)):
            d.ellipse(
                (cx - i, cy - i, cx + i, cy + i),
                fill=(glow[0], glow[1], glow[2], alpha),
            )
    pts = []
    for i in range(8):
        ang = math.radians(i * 45 - 90)
        rad = r if i % 2 == 0 else r * 0.36
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    d.polygon(pts, fill=fill)
    cr = max(1.8, r * 0.3)
    d.ellipse((cx - cr, cy - cr, cx + cr, cy + cr), fill=(255, 255, 255, 240))


def main() -> int:
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "pillow"])
        from PIL import Image, ImageDraw, ImageFilter

    OUT.parent.mkdir(parents=True, exist_ok=True)
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    pad = 6
    # Deep space rounded badge
    d.rounded_rectangle(
        (pad, pad, size - pad, size - pad),
        radius=52,
        fill=(6, 10, 26, 255),
    )
    # Outer cyan rim so it reads on Desktop light/dark themes
    d.rounded_rectangle(
        (pad, pad, size - pad, size - pad),
        radius=52,
        outline=(56, 189, 248, 220),
        width=5,
    )
    # Soft nebula glow
    for r, a, col in (
        (118, 40, (56, 120, 255)),
        (90, 55, (34, 197, 94)),
        (58, 45, (56, 189, 248)),
    ):
        d.ellipse(
            (128 - r, 128 - r, 128 + r, 128 + r),
            fill=(col[0], col[1], col[2], a),
        )

    # Orion constellation nodes (classic hunter shape)
    nodes = {
        "betelgeuse": (70, 54),
        "bellatrix": (186, 58),
        "mintaka": (96, 116),
        "alnilam": (128, 128),
        "alnitak": (160, 140),
        "saiph": (82, 200),
        "rigel": (190, 194),
    }
    lines = [
        ("betelgeuse", "mintaka"),
        ("bellatrix", "alnitak"),
        ("mintaka", "alnilam"),
        ("alnilam", "alnitak"),
        ("mintaka", "saiph"),
        ("alnitak", "rigel"),
        ("betelgeuse", "bellatrix"),
        ("saiph", "rigel"),
    ]
    for a, b in lines:
        x1, y1 = nodes[a]
        x2, y2 = nodes[b]
        d.line([(x1, y1), (x2, y2)], fill=(56, 189, 248, 170), width=4)

    white = (241, 245, 249, 255)
    cyan = (110, 231, 255, 255)
    mint = (52, 211, 153, 255)

    _star(d, *nodes["betelgeuse"], 13, (255, 150, 80, 255), (255, 110, 50))
    _star(d, *nodes["bellatrix"], 10, white, (148, 163, 255))
    _star(d, *nodes["mintaka"], 9, cyan, (56, 189, 248))
    _star(d, *nodes["alnilam"], 14, mint, (52, 211, 153))  # hero / belt center
    _star(d, *nodes["alnitak"], 9, cyan, (56, 189, 248))
    _star(d, *nodes["saiph"], 9, white, (148, 163, 255))
    _star(d, *nodes["rigel"], 15, (180, 210, 255, 255), (100, 160, 255))

    try:
        img = img.filter(ImageFilter.SMOOTH)
    except Exception:
        pass

    sizes = [(256, 256), (64, 64), (48, 48), (32, 32), (16, 16)]
    img.save(OUT, format="ICO", sizes=sizes)
    img.save(OUT_V, format="ICO", sizes=sizes)
    print(OUT)
    print(OUT_V)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
