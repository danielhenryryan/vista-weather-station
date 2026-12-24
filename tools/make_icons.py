"""Draw the app icons for the settings page:  python3 tools/make_icons.py
Run it only after changing the picture; the results are kept in vista/static/."""
import os

from PIL import Image

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "vista", "static")
GRID = 36                                   # big pixels across the icon, margin included
# The cloud, row by row (start, length).
CLOUD = [(13, 5), (11, 9), (10, 11), (9, 13), (9, 14), (6, 19), (4, 22), (3, 24), (3, 24), (3, 24), (4, 22), (5, 20)]


def picture():
    im = Image.new("1", (GRID, GRID), 0)
    cx, cy = 13, 15                         # the sun: a disc 10 across, with the rays the cloud leaves free
    for y in range(-5, 5):
        half = (2, 4, 4, 5, 5, 5, 5, 4, 4, 2)[y + 5]
        im.paste(1, (cx - half, cy + y, cx + half, cy + y + 1))
    for box in ((-1, -9, 1, -6), (-9, -1, -6, 1), (6, -1, 9, 1)):
        im.paste(1, tuple(v + c for v, c in zip(box, (cx, cy, cx, cy))))
    for sx, sy in ((-1, -1), (1, -1)):
        for i in (5, 6):
            x, y = cx + sx * i - (sx < 0), cy + sy * i - (sy < 0)
            im.paste(1, (min(x, x + sx), min(y, y + sy), min(x, x + sx) + 2, min(y, y + sy) + 2))
    top, left = 18, 4
    for grow, ink in ((2, 0), (0, 1)):      # clear an edge around the cloud first, then fill it
        for i, (start, length) in enumerate(CLOUD):
            im.paste(ink, (left + start - grow, top + i - grow, left + start + length + grow, top + i + 1 + grow))
    return im


if __name__ == "__main__":
    small = picture()
    for size in (180, 192, 512):            # 180 is the iPhone's; the others are for the manifest
        k = size // GRID                    # whole-number scaling keeps the pixels square
        icon = Image.new("1", (size, size), 0)
        icon.paste(small.resize((GRID * k, GRID * k), Image.NEAREST), ((size - GRID * k) // 2,) * 2)
        icon.save(os.path.join(STATIC, "icon-%d.png" % size))
