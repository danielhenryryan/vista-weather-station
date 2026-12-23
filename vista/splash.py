"""The power-on animation: sun, a cloud drifting in, rain, snow, and the sun again.

draw(t) is the picture t seconds into an endless loop. It is used twice:

  * tools/boot_splash.py plays it from early in the Pi's own boot. Pillow is too slow to load that
    early, so install.sh saves the whole loop as ready-made display bytes:
        python3 -m vista.splash boot_splash.bin
  * vista/app.py takes over at the same point of the loop once Vista itself is running, and keeps
    it going until the first weather arrives.

After changing the animation, run install.sh again to update the copy played during boot.
"""
import functools
import math
import random
import socket
import sys

from PIL import Image, ImageDraw

from . import config, icons, screens
from .display import H, INIT, W, pack

FPS = 25
LOOP = 12.0                        # seconds; draw(0) and draw(LOOP) are the same picture
SOCKET = "\0vista-splash"          # keep in step with tools/boot_splash.py

SUN = (64, 31)
CLOUD_W, CLOUD_H = 46, 26
CLOUD_Y = 15
EDGE = 5                           # room around the cloud: its top bulges out of its box
UNDER = CLOUD_Y + CLOUD_H + 1      # rain and snow start here
GROUND = 56


@functools.lru_cache(maxsize=None)
def _cloud():
    """(picture, mask): the mask also clears a thin edge around the cloud so it reads against the sun."""
    size = (CLOUD_W + 2 * EDGE, CLOUD_H + 2 * EDGE)
    pic = Image.new("1", size, 0)
    icons._cloud(pic, EDGE, EDGE, CLOUD_W, CLOUD_H, 2)
    white = Image.new("1", size, 1)          # whatever the cloud blacks out, plus its own outline
    icons._cloud(white, EDGE, EDGE, CLOUD_W, CLOUD_H, 2)
    hidden = white.convert("L").point(lambda v: 255 - v)
    hidden.paste(255, mask=pic)
    return pic, hidden.convert("1")


@functools.lru_cache(maxsize=None)
def _ground():
    im = Image.new("1", (W, H), 0)
    im.paste(icons.skyline(), (0, H - 11))
    screens._text(ImageDraw.Draw(im), W // 2, 2, config.NAME, anchor="m")
    return im


def _ease(x):
    x = max(0.0, min(1.0, x))
    return 0.5 - 0.5 * math.cos(math.pi * x)


def _drops(seed, start, end, every, fall):
    """Things that fall from the cloud: a fixed, evenly spread list of (x, start time, fall time)."""
    rnd = random.Random(seed)
    out, t, i = [], start, 0
    slots = [3, 0, 5, 2, 7, 4, 1, 6]
    while t + fall <= end:
        x = SUN[0] - CLOUD_W / 2 + 6 + slots[i % 8] * (CLOUD_W - 12) / 7.0 + rnd.uniform(-1, 1)
        out.append((x, t, fall))
        t += every
        i += 1
    return out


RAIN = _drops(1, 3.3, 6.5, 0.05, 0.4)
SNOW = _drops(2, 6.0, 10.0, 0.17, 1.7)


def draw(t):
    t %= LOOP
    im = Image.new("1", (W, H), 0)
    d = ImageDraw.Draw(im)

    arrive, leave = _ease((t - 1.2) / 2.2), _ease((t - 9.6) / 2.2)

    # the sun: two sets of rays that take turns reaching out, all drawn in while the cloud covers it
    open_ = 1 - arrive if t < 6 else leave
    cx, cy = SUN
    d.ellipse([cx - 8, cy - 8, cx + 8, cy + 8], fill=1)
    d.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=0)
    for i in range(8):
        a = math.pi * i / 4
        reach = 11 + (3.5 + 2 * math.sin(2 * math.pi * t / 1.5 + (math.pi if i % 2 else 0))) * min(1, open_ * 1.6)
        if reach < 12:
            continue
        d.line([round(cx + math.cos(a) * 11), round(cy + math.sin(a) * 11),
                round(cx + math.cos(a) * reach), round(cy + math.sin(a) * reach)], fill=1, width=2)

    for x, t0, fall in RAIN:
        p = (t - t0) / fall
        if 0 <= p < 1:
            y = UNDER - 4 + p * (GROUND - UNDER + 4)
            d.line([round(x - p * 4), round(y), round(x - p * 4 - 1), round(y + 3)], fill=1)
    for i, (x, t0, fall) in enumerate(SNOW):
        p = (t - t0) / fall
        if 0 <= p < 1:
            x += 1.6 * math.sin(p * 5 + i)
            y = UNDER - 3 + p * (GROUND - UNDER + 2)
            icons._flake(d, x, y, 1)

    # the cloud comes in from the right, stops in front of the sun, and leaves to the left
    if 1.2 < t < 11.8:
        centre = SUN[0] - CLOUD_W / 2
        x = centre + (W - centre + 2) * (1 - arrive) - (centre + CLOUD_W + 4) * leave
        pic, mask = _cloud()
        im.paste(pic, (round(x) - EDGE, CLOUD_Y - EDGE), mask)

    ground = _ground()
    im.paste(1, mask=ground)
    return im


def take_over():
    """Ask the boot animation to stop and let go of the display.

    Returns how many seconds it had been playing, or None when it is not running."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(3)
            s.connect(SOCKET)
            data = b""
            while True:                      # it closes the connection once the pins are free
                chunk = s.recv(64)
                if not chunk:
                    return float(data or 0)
                data += chunk
    except (OSError, ValueError, AttributeError):
        return None


def save(path):
    """Write the loop for tools/boot_splash.py: one text line, then 1024 bytes for each frame."""
    cfg = config.get()
    init = INIT + bytes([0x81, cfg["brightness"]])
    with open(path, "wb") as f:
        f.write(b"VISTA-SPLASH %d %s\n" % (FPS, init.hex().encode()))
        for i in range(int(LOOP * FPS)):
            f.write(b"".join(pack(draw(i / FPS), cfg["flip"])))


if __name__ == "__main__":
    save(sys.argv[1])
