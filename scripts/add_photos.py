"""Install product photos as square card images: static/images/vials/<slug>.png

Usage:
  .venv/bin/python scripts/add_photos.py PHOTO=SLUG [PHOTO=SLUG ...]
  e.g. .venv/bin/python scripts/add_photos.py ~/Downloads/bpc.png=bpc-157

The studio backdrop is flat-fielded to the card panel grey (see
import_photos.match_backdrop). The photo is then cropped vertically around the
vial and padded sideways to a square, keeping its full width so the backdrop
edges already match the padding. A short feather hides any remaining step.
"""
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import import_photos as ip  # noqa: E402

PANEL = np.array(ip.PANEL, dtype=np.float32)
SIZE = 760
FEATHER = 60


def square_photo(path: str) -> Image.Image:
    im = ip.match_backdrop(Image.open(path).convert("RGB"))
    a = np.asarray(im).astype(np.float32)
    h, w, _ = a.shape

    # rows containing the product: strong deviation from the panel in the middle band
    diff = np.abs(a[:, w // 6: -w // 6] - PANEL).max(axis=2)
    rows = np.where((diff > 25).sum(axis=1) > 3)[0]
    y0, y1 = (rows.min(), rows.max()) if len(rows) else (0, h - 1)

    side = max(int((y1 - y0) * 1.16), w)
    cy = (y0 + y1) // 2
    top = max(0, min(h - side, cy - side // 2)) if side <= h else 0
    crop = im.crop((0, top, w, min(h, top + side)))

    canvas = Image.new("RGB", (side, side), ip.PANEL)
    canvas.paste(crop, ((side - crop.width) // 2, (side - crop.height) // 2))

    # feather the left/right joins (only when sideways padding was added)
    if side > w:
        c = np.asarray(canvas).astype(np.float32)
        x0 = (side - w) // 2
        x1 = x0 + w
        for i in range(FEATHER):
            t = i / FEATHER
            for x in (x0 + i, x1 - 1 - i):
                c[:, x] = c[:, x] * t + PANEL * (1 - t)
        canvas = Image.fromarray(np.clip(c, 0, 255).astype(np.uint8))

    canvas.thumbnail((SIZE, SIZE), Image.LANCZOS)
    return canvas


def main(pairs):
    if not pairs:
        sys.exit(__doc__)
    for pair in pairs:
        path, slug = pair.rsplit("=", 1)
        img = square_photo(os.path.expanduser(path))
        dest = os.path.join(ip.OUT, f"{slug}.png")
        img.save(dest)
        print(f"{slug:22} <- {os.path.basename(path)}  {img.size}")


if __name__ == "__main__":
    main(sys.argv[1:])
