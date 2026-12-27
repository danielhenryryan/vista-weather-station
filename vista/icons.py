"""1-bit weather icons drawn with primitives, plus tiny hand-pixelled glyphs."""
import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter


def _cloud_shapes(x, y, w, h):
    """Ellipses + base bar forming a cloud in the box (x, y, w, h). Returns [(kind, box, radius)]."""
    r1, r2, r3 = 0.21 * w, 0.29 * w, 0.19 * w
    base_top = y + h * 0.52
    return [
        ("e", (x + 0.30 * w - r1, y + 0.58 * h - r1, x + 0.30 * w + r1, y + 0.58 * h + r1)),
        ("e", (x + 0.54 * w - r2, y + 0.42 * h - r2 * 0.95, x + 0.54 * w + r2, y + 0.42 * h + r2 * 0.95)),
        ("e", (x + 0.78 * w - r3, y + 0.62 * h - r3, x + 0.78 * w + r3, y + 0.62 * h + r3)),
        ("r", (x, base_top, x + w - 1, y + h - 1)),
    ]


def _cloud(im, x, y, w, h, stroke):
    """Outlined cloud; clears what is behind it so a sun can peek out."""
    mask = Image.new("L", im.size, 0)
    md = ImageDraw.Draw(mask)
    for kind, (x0, y0, x1, y1) in _cloud_shapes(x, y, w, h):
        box = [round(x0), round(y0), round(x1), round(y1)]
        if kind == "e":
            md.ellipse(box, fill=255)
        else:
            md.rounded_rectangle(box, radius=max(1, (box[3] - box[1]) // 2), fill=255)
    bottom = round(y + h - 1)
    md.rectangle([0, bottom + 1, im.width, im.height], fill=0)   # flat underside
    md.rectangle([round(x + h * 0.25), round(y + h * 0.6), round(x + w - 1 - h * 0.25), bottom], fill=255)
    inner = mask.filter(ImageFilter.MinFilter(2 * stroke + 1))
    halo = mask.filter(ImageFilter.MaxFilter(3))
    outline = ImageChops.subtract(mask, inner)
    base = ImageChops.subtract(im.convert("L"), halo)
    im.paste(ImageChops.lighter(base, outline).convert("1"))


def _sun(d, cx, cy, r, stroke, rays=8, ray_len=None):
    ray_len = ray_len or max(2, r * 0.6)
    d.ellipse([round(cx - r), round(cy - r), round(cx + r), round(cy + r)], fill=1)
    ri = r - stroke
    if ri >= 1:
        d.ellipse([round(cx - ri), round(cy - ri), round(cx + ri), round(cy + ri)], fill=0)
    for i in range(rays):
        a = 2 * math.pi * i / rays
        x0, y0 = cx + math.cos(a) * (r + 2), cy + math.sin(a) * (r + 2)
        x1, y1 = cx + math.cos(a) * (r + 2 + ray_len), cy + math.sin(a) * (r + 2 + ray_len)
        d.line([round(x0), round(y0), round(x1), round(y1)], fill=1, width=stroke)


def _moon(d, cx, cy, r):
    d.ellipse([round(cx - r), round(cy - r), round(cx + r), round(cy + r)], fill=1)
    o = r * 0.55
    d.ellipse([round(cx - r + o), round(cy - r - o * 0.5), round(cx + r + o), round(cy + r - o * 0.5)], fill=0)


def _flake(d, cx, cy, r):
    cx, cy = round(cx), round(cy)
    if r < 2:
        d.point((cx, cy), fill=1)
        d.point([(cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)], fill=1)
        return
    d.line([cx - r, cy, cx + r, cy], fill=1)
    d.line([cx, cy - r, cx, cy + r], fill=1)
    k = max(1, r - 1)
    d.line([cx - k, cy - k, cx + k, cy + k], fill=1)
    d.line([cx - k, cy + k, cx + k, cy - k], fill=1)


def weather(kind, size=30, day=True):
    """Return a size x size mode '1' icon: clear, partly, cloudy, rain, storm, snow, mix, fog."""
    s = size / 32.0
    st = 2 if size >= 24 else 1
    im = Image.new("1", (size, size), 0)
    d = ImageDraw.Draw(im)
    if kind == "clear":
        if day:
            _sun(d, size / 2 - 0.5, size / 2 - 0.5, 7 * s, st, ray_len=4 * s)
        else:
            _moon(d, size / 2, size / 2, 10 * s)
    elif kind == "partly":
        if day:
            _sun(d, 13 * s, 11 * s, 6 * s, st, ray_len=3.5 * s)
        else:
            _moon(d, 14 * s, 10 * s, 7 * s)
        _cloud(im, 3 * s, 12 * s, 27 * s, 18 * s, st)
    elif kind == "cloudy":
        _cloud(im, 1 * s, 7 * s, 30 * s, 20 * s, st)
    elif kind == "fog":
        _cloud(im, 3 * s, 2 * s, 26 * s, 17 * s, st)
        for i, y in enumerate((23, 28)):
            off = 2 if i else 0
            d.line([round((2 + off) * s), round(y * s), round((28 + off) * s), round(y * s)], fill=1, width=st)
    else:
        _cloud(im, 2 * s, 1 * s, 28 * s, 18 * s, st)
        xs = (9, 16, 23)
        if kind == "rain":
            for x in xs:
                d.line([round((x + 1) * s), round(22 * s), round((x - 2) * s), round(29 * s)], fill=1, width=st)
        elif kind == "snow":
            for i, x in enumerate(xs):
                _flake(d, x * s, (25 + (3 if i == 1 else 0)) * s, max(1, round(2.5 * s)))
        elif kind == "mix":
            d.line([round(9 * s), round(22 * s), round(6 * s), round(29 * s)], fill=1, width=st)
            _flake(d, 16 * s, 27 * s, max(1, round(2.5 * s)))
            d.line([round(25 * s), round(22 * s), round(22 * s), round(29 * s)], fill=1, width=st)
        elif kind == "storm":
            pts = [(18, 19), (11, 26), (15, 26), (12, 32), (21, 24), (17, 24), (20, 19)]
            d.polygon([(round(x * s), round(y * s)) for x, y in pts], fill=1)
            if size >= 24:
                d.line([round(7 * s), round(22 * s), round(5 * s), round(27 * s)], fill=1, width=st)
                d.line([round(26 * s), round(22 * s), round(24 * s), round(27 * s)], fill=1, width=st)
    return im


# --- tiny glyphs, one string per row, '#' = lit ---
_G = {
    "drop": [
        "...#...",
        "...#...",
        "..###..",
        "..###..",
        ".#####.",
        ".##.##.",
        "###.###",
        "###..##",
        ".#####.",
        "..###..",
    ],
    "wind": [
        "......##....",
        "........#...",
        "........#...",
        "#######.#...",
        "............",
        "###########.",
        "............",
        "########.#..",
        ".........#..",
        ".......##...",
    ],
    "sunrise": [
        "......#......",
        ".....###.....",
        ".#....#....#.",
        "..#.......#..",
        ".....###.....",
        "....#####....",
        "...#######...",
        ".............",
        "#############",
    ],
    "sunset": [
        "......#......",
        ".#....#....#.",
        "..#..###..#..",
        "......#......",
        ".....###.....",
        "....#####....",
        "...#######...",
        ".............",
        "#############",
    ],
    "thermo": [
        "..##..",
        ".#..#.",
        ".#..#.",
        ".#..#.",
        ".#.##.",
        ".#..#.",
        ".#.##.",
        ".####.",
        "#.##.#",
        "#.##.#",
        "#....#",
        ".####.",
    ],
    "gauge": [
        "...#####...",
        "..#.....#..",
        ".#.......#.",
        "#......#..#",
        "#.....#...#",
        "#....#....#",
        "#.........#",
        ".#.......#.",
        "..#.....#..",
        "...#####...",
    ],
    "eye": [
        "...#####...",
        ".##.....##.",
        "#...###...#",
        "#..#####..#",
        "#...###...#",
        ".##.....##.",
        "...#####...",
    ],
    "uv": [
        ".....#.....",
        ".#...#...#.",
        "..#.....#..",
        "....###....",
        "...#...#...",
        "##.#...#.##",
        "...#...#...",
        "....###....",
        "..#.....#..",
        ".#...#...#.",
        ".....#.....",
    ],
}


def bolt(h=13):
    """A small lightning bolt, h pixels tall."""
    w = round(h * 0.62)
    im = Image.new("1", (w, h), 0)
    k = lambda x, y: (round(x * (w - 1)), round(y * (h - 1)))
    ImageDraw.Draw(im).polygon([k(.62, 0), k(.1, .56), k(.46, .56), k(.3, 1), k(.95, .38), k(.56, .38), k(.86, 0)], fill=1)
    return im


def glyph(name):
    rows = _G[name]
    im = Image.new("1", (len(rows[0]), len(rows)), 0)
    im.putdata([1 if c == "#" else 0 for row in rows for c in row])
    return im


def moon_disc(size, age):
    """Moon as seen from the northern hemisphere. age: 0 new, 0.25 first quarter, 0.5 full."""
    im = Image.new("1", (size, size), 0)
    ImageDraw.Draw(im).ellipse([0, 0, size - 1, size - 1], outline=1)
    r = (size - 1) / 2.0
    for y in range(size):
        dy = y - r
        half = math.sqrt(max(0.0, r * r - dy * dy))
        term = math.cos(2 * math.pi * age) * half     # terminator x offset
        for x in range(size):
            dx = x - r
            if abs(dx) > half + 0.3:
                continue
            if (dx >= term) if age <= 0.5 else (dx <= -term):
                im.putpixel((x, y), 1)
    return im


def house(size=28):
    im = Image.new("1", (size, size), 0)
    d = ImageDraw.Draw(im)
    m = size // 2
    d.line([2, m, m, 2, size - 3, m], fill=1, width=2)
    d.rectangle([5, m, size - 6, size - 2], outline=1, width=2)
    d.rectangle([m - 3, size - 10, m + 2, size - 2], outline=1)
    return im


def arrow(size, deg):
    """Navigation arrow pointing toward compass bearing deg (0 = up/north)."""
    im = Image.new("1", (size, size), 0)
    d = ImageDraw.Draw(im)
    c = (size - 1) / 2.0
    a = math.radians(deg)

    def pt(dist, ang):
        return (c + math.sin(a + ang) * dist, c - math.cos(a + ang) * dist)
    r = c
    d.polygon([pt(r, 0), pt(r, math.radians(145)), pt(r * 0.35, math.pi), pt(r, math.radians(-145))], fill=1)
    return im


def skyline(w=128, h=11):
    """Mountain line with pines for the bottom of the main screen."""
    im = Image.new("1", (w, h), 0)
    d = ImageDraw.Draw(im)
    b = h - 1
    ridge = [(14, b - 1), (30, b - 3), (44, b - 5), (56, b - 9), (62, b - 10), (70, b - 7), (78, b - 5),
             (86, b - 7), (92, b - 8), (100, b - 5), (112, b - 2)]
    d.line(ridge, fill=1)
    d.line([(60, b - 7), (63, b - 4), (67, b - 5)], fill=1)       # snow-line hint
    d.line([(90, b - 6), (93, b - 4)], fill=1)
    for x, th in ((3, 7), (9, 9), (15, 6), (113, 7), (119, 10), (125, 7)):
        for i in range(th):
            half = (i * 3) // th if i % 3 != 2 else max(0, (i * 3) // th - 1)
            d.line([x - half, b - th + i, x + half, b - th + i], fill=1)
        d.point((x, b), fill=1)
    d.line([0, b, 17, b], fill=1)
    d.line([110, b, w - 1, b], fill=1)
    return im
