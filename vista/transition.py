"""The short slide between two screens. On a 1-bit display motion looks smooth where a fade would
turn into speckle, so the pictures move a few pixels at a time, starting and stopping gently."""
import math

from PIL import Image

W, H = 128, 64
SECONDS = 0.45
GAP = 12                                  # dark space between the two pictures

NEXT, BACK, UP, DOWN = (1, 0), (-1, 0), (0, 1), (0, -1)     # the side the new picture comes from
_NOTES = ("overlay", "offer")             # short messages


def way(old, new, sideways):
    """Screens move sideways; messages rise from below and drop away again."""
    if new in _NOTES:
        return UP
    return DOWN if old in _NOTES else sideways


def blend(old, new, t, way):
    """The picture at t (0 to 1) on the way from old to new."""
    p = 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, t)))
    im = Image.new("1", (W, H), 0)
    spanx, spany = way[0] * (W + GAP), way[1] * (H + GAP)
    x, y = round(spanx * p), round(spany * p)
    im.paste(old, (-x, -y))
    im.paste(new, (spanx - x, spany - y))
    return im
