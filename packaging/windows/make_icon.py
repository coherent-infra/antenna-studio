"""Draw the app icon: an inset-fed patch radiating, in the desktop app's blue.

Writes packaging/windows/icon.ico (the installer and program icon) and
src/antenna_studio/assets/icons/app.png (the window icon). Run it again after changing the design.
"""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
BLUE, WHITE = (29, 92, 140, 255), (255, 255, 255, 255)


def draw(size: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([40, 40, size - 40, size - 40], radius=200, fill=BLUE)
    x0, y0, x1, y1 = 210, 300, 640, 680  # the patch
    d.rectangle([x0, y0, x1, y1], fill=WHITE)
    fx, half_feed, gap, inset = (x0 + x1) // 2, 30, 26, 150
    d.rectangle([fx - half_feed - gap, y1 - inset, fx + half_feed + gap, y1], fill=BLUE)  # inset gaps
    d.rectangle([fx - half_feed, y1 - inset, fx + half_feed, 870], fill=WHITE)  # feed line
    cx, cy = x1 - 30, (y0 + y1) // 2
    for r in (190, 310):  # radiation
        d.arc([cx - r, cy - r, cx + r, cy + r], start=-48, end=48, fill=WHITE, width=48)
    return img.resize((256, 256), Image.LANCZOS)


if __name__ == "__main__":
    icon = draw()
    icon.save(ROOT / "packaging/windows/icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    icon.save(ROOT / "src/antenna_studio/assets/icons/app.png")
