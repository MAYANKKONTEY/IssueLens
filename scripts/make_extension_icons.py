"""Draw the extension's PNG icons (16/32/48/128 px). Run: python scripts/make_extension_icons.py"""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "extension" / "icons"
BG, RING, CHECK = (15, 23, 42, 255), (59, 130, 246, 255), (34, 197, 94, 255)


def draw(size: int) -> Image.Image:
    s = 8  # supersample, then shrink for smooth edges
    big = size * s
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, big - 1, big - 1], radius=big * 0.22, fill=BG)
    c, r, w = big * 0.44, big * 0.25, max(s * 2, int(big * 0.09))
    d.ellipse([c - r, c - r, c + r, c + r], outline=RING, width=w)
    d.line([c + r * 0.72, c + r * 0.72, big * 0.84, big * 0.84], fill=RING, width=int(w * 1.25))
    # a small check mark inside the lens: "grounded / verified"
    d.line([c - r * 0.45, c + r * 0.02, c - r * 0.1, c + r * 0.36, c + r * 0.5, c - r * 0.32], fill=CHECK,
           width=max(s, int(w * 0.75)), joint="curve")
    return im.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for size in (16, 32, 48, 128):
        draw(size).save(OUT / f"icon{size}.png", optimize=True)
    print(f"wrote icons to {OUT}")
