"""Every screen is a function(data, cfg, ctx) -> 128x64 mode '1' image."""
import datetime as dt
import math
import os

from PIL import Image, ImageDraw, ImageFont

from . import alerts, icons, lightning, weather

W, H = 128, 64
_F = os.path.join(os.path.dirname(__file__), "fonts")
SMALL = ImageFont.truetype(os.path.join(_F, "DejaVuSans.ttf"), 10)        # 7 px caps
MED = ImageFont.truetype(os.path.join(_F, "DejaVuSans-Bold.ttf"), 11)     # 8 px caps
BIG = ImageFont.truetype(os.path.join(_F, "DejaVuSans-Bold.ttf"), 26)     # 19 px caps


def _new():
    im = Image.new("1", (W, H), 0)
    d = ImageDraw.Draw(im)
    d.fontmode = "1"
    return im, d


def _text(d, x, y, s, font=SMALL, anchor="l"):
    """Draw text with its cap-top at y. anchor: l, m or r. Returns the text width."""
    s = str(s)
    w = int(d.textlength(s, font=font))
    top = font.getbbox("H")[1]
    x0 = x if anchor == "l" else (x - w if anchor == "r" else x - w // 2)
    d.text((x0, y - top), s, font=font, fill=1)
    return w


def _deg(d, x, y, big=False):
    """Degree ring with its top-left at (x, y). Returns its width."""
    if big:
        d.ellipse([x, y, x + 5, y + 5], outline=1, width=2)
        return 7
    d.rectangle([x, y, x + 2, y + 2], outline=1)
    return 4


def _temp(d, x, y, value, font=MED, anchor="l"):
    """A temperature with a drawn degree ring. Returns total width."""
    s = "%d" % round(value)
    big = font is BIG
    w = int(d.textlength(s, font=font)) + 1 + (7 if big else 4)
    x0 = x if anchor == "l" else (x - w if anchor == "r" else x - w // 2)
    tw = _text(d, x0, y, s, font)
    _deg(d, x0 + tw + 1, y, big)
    return w


def _clock(t, cfg, short=True):
    if cfg.get("clock24"):
        return t.strftime("%H:%M")
    h = t.hour % 12 or 12
    return "%d:%02d%s" % (h, t.minute, ("a" if t.hour < 12 else "p") if short else "")


def _hour(t, cfg):
    if cfg.get("clock24"):
        return "%02d" % t.hour
    return "%d%s" % (t.hour % 12 or 12, "a" if t.hour < 12 else "p")


def _fit(d, x, y, options, maxw):
    """Draw the first of options (a string or list of strings) that fits maxw, bold if possible."""
    options = [options] if isinstance(options, str) else options
    for text in options:
        for f in (MED, SMALL):
            if d.textlength(text, font=f) <= maxw:
                return _text(d, x, y, text, f)
    return _text(d, x, y, options[-1], SMALL)


def _dashes(d, y, x0=2, x1=W - 3):
    d.line([x0, y, x1, y], fill=1)


def _glyph(im, name, x, y):
    g = icons.glyph(name)
    im.paste(g, (x, y))
    return g.width


def _wind_text(data):
    return "%d %s %s" % (round(data["wind"]), data["wind_unit"], weather.compass(data["wind_dir"]))


# ---------------------------------------------------------------- weather screens
def current(data, cfg, ctx):
    im, d = _new()
    sky = cfg.get("landscape", True)
    im.paste(icons.weather(data["icon"], 30, data["day"]), (2, 2))
    tw = _temp(d, 37, 2, data["temp"], BIG)
    dx = max(86, 37 + tw + 3)
    d.line([dx, 2, dx, 21], fill=1)
    for y, tag, v in ((2, "H", data["hi"]), (13, "L", data["lo"])):
        _text(d, dx + 4, y + 1, tag)
        wide = d.textlength("%d" % round(v), font=MED) + 5 > 126 - (dx + 13)
        _temp(d, 126, y + (1 if wide else 0), v, SMALL if wide else MED, "r")
    _text(d, 37, 25, data["label"][:16])
    _dashes(d, 36)
    y = 40 if sky else 47
    hum = "%d%%" % round(data["humidity"])
    sr = _clock(data["sunrise"], cfg)
    wt = _wind_text(data)
    lw = 7 + 3 + int(d.textlength(hum, font=SMALL))
    rw = 13 + 3 + int(d.textlength(sr, font=SMALL))
    room = W - 4 - lw - rw - 6
    for alt in ("%d %s" % (round(data["wind"]), weather.compass(data["wind_dir"])), "%d" % round(data["wind"])):
        if 12 + 3 + d.textlength(wt, font=SMALL) > room:  # drop the unit, then the direction, if tight
            wt = alt
    ww = 12 + 3 + int(d.textlength(wt, font=SMALL))
    _glyph(im, "drop", 2, y - 1)
    _text(d, 12, y, hum)
    wx = 2 + lw + (W - 4 - lw - rw - ww) // 2
    _glyph(im, "wind", wx, y - 1)
    _text(d, wx + 15, y, wt)
    _glyph(im, "sunrise", W - 2 - rw, y - 1)
    _text(d, W - 2, y, sr, anchor="r")
    if sky:
        im.paste(icons.skyline(), (0, H - 12))
    return im


def details(data, cfg, ctx):
    im, d = _new()
    d.line([65, 4, 65, 59], fill=1)
    rows = (5, 26, 47)
    _glyph(im, "thermo", 4, rows[0] - 2)
    w = _text(d, 15, rows[0], "Feels ") if -10 < data["feels"] < 100 else 0
    _temp(d, 15 + w, rows[0], data["feels"], SMALL)
    _glyph(im, "drop", 4, rows[1] - 1)
    _fit(d, 15, rows[1], "%d%%" % round(data["humidity"]), 48)
    _glyph(im, "gauge", 2, rows[2] - 1)
    _fit(d, 15, rows[2], data["pressure"], 48)
    _glyph(im, "wind", 69, rows[0] - 1)
    _fit(d, 84, rows[0], ["%d %s" % (round(data["wind"]), data["wind_unit"]), "%d" % round(data["wind"])], 43)
    _glyph(im, "uv", 70, rows[1] - 2)
    _fit(d, 84, rows[1], "UV %d" % round(data["uv"]), 43)
    _glyph(im, "eye", 70, rows[2] + 1)
    _fit(d, 84, rows[2], data["visibility"], 43)
    return im


def hourly(data, cfg, ctx):
    im, d = _new()
    hrs = data["hourly"][:6]
    _text(d, 64, 1, "Next %d Hours" % len(hrs), anchor="m")
    _dashes(d, 11)
    col = W / 6.0
    for i, h in enumerate(hrs):
        cx = int(col * i + col / 2)
        t = h["time"]
        label = _hour(t, cfg) if (i == 0 or t.hour in (0, 12) or cfg.get("clock24")) else str(t.hour % 12)
        _text(d, cx, 15, label, anchor="m")
        im.paste(icons.weather(weather.describe(h["code"])[1], 16, h["day"]), (cx - 8, 26))
        if -10 < round(h["temp"]) < 100:
            _temp(d, cx + 1, 50, h["temp"], SMALL, "m")
        else:
            _text(d, cx, 50, "%d" % round(h["temp"]), anchor="m")
    return im


def daily(data, cfg, ctx):
    im, d = _new()
    for i, day in enumerate(data["daily"][:4]):
        y = i * 16
        name = "Today" if i == 0 else day["date"].strftime("%a")
        _text(d, 3, y + 4, name, MED)
        im.paste(icons.weather(weather.describe(day["code"])[1], 16), (41, y))
        w = _temp(d, 126, y + 4, day["lo"], MED, "r")
        _text(d, 126 - w - 2, y + 4, "/", MED, "r")
        _temp(d, 126 - w - 8, y + 4, day["hi"], MED, "r")
    return im


def sun_moon(data, cfg, ctx):
    im, d = _new()
    _glyph(im, "sunrise", 5, 5)
    _text(d, 22, 5, _clock(data["sunrise"], cfg), MED)
    d.line([64, 3, 64, 18], fill=1)
    _glyph(im, "sunset", 70, 5)
    _text(d, 87, 5, _clock(data["sunset"], cfg), MED)
    _dashes(d, 23)
    name, illum, age = weather.moon()
    im.paste(icons.moon_disc(27, age), (12, 31))
    _text(d, 48, 33, name, MED if len(name) <= 11 else SMALL)
    _text(d, 48, 48, "%d%% lit" % round(illum * 100))
    return im


def precip(data, cfg, ctx):
    im, d = _new()
    hrs = data["hourly"][:6]
    pops = [h["pop"] for h in hrs] or [0]
    snowy = any(weather.describe(h["code"])[1] == "snow" for h in hrs)
    im.paste(icons.weather("snow" if snowy else "rain", 30), (3, 4))
    w = _text(d, 40, 3, "%d" % round(max(pops)), BIG)
    _text(d, 40 + w + 2, 12, "%", MED)
    _text(d, 3, 40, "%s chance" % ("Snow" if snowy else "Rain"))
    _text(d, 3, 52, "Next %d Hours" % len(hrs))
    bw, x0, base = 6, 80, 61
    d.line([x0 - 2, base + 1, x0 + 6 * (bw + 2) - 1, base + 1], fill=1)
    for i, p in enumerate(pops):
        hgt = max(1, round(p / 100.0 * 34))
        d.rectangle([x0 + i * (bw + 2), base - hgt + 1, x0 + i * (bw + 2) + bw - 1, base], fill=1)
    return im


def wind(data, cfg, ctx):
    im, d = _new()
    num = "%d" % round(data["wind"])
    x = 4
    if len(num) < 3:
        im.paste(icons.glyph("wind").resize((24, 20), Image.NEAREST), (4, 8))
        x = 34
    w = _text(d, x, 6, num, BIG)
    _fit(d, x + w + 3, 15, data["wind_unit"], 96 - (x + w + 3))
    _text(d, 4, 44, "Gusts %d %s" % (round(data["gust"]), data["wind_unit"]))
    d.line([98, 4, 98, 59], fill=1)
    # wind is named for where it comes from: the arrow points that way too, with north up
    _text(d, 114, 4, "From", SMALL, "m")
    _text(d, 114, 16, weather.compass(data["wind_dir"]), MED, "m")
    im.paste(icons.arrow(25, data["wind_dir"] % 360), (102, 33))
    return im


def clock(data, cfg, ctx):
    im, d = _new()
    now = weather.local_now(data)
    w = _text(d, 0, -40, _clock(now, cfg, short=False), BIG)   # measure only
    x = (W - w) // 2 - (6 if not cfg.get("clock24") else 0)
    _text(d, x, 6, _clock(now, cfg, short=False), BIG)
    if not cfg.get("clock24"):
        _text(d, x + w + 3, 15, "AM" if now.hour < 12 else "PM", MED)
    _dashes(d, 34)
    _text(d, 3, 44, now.strftime("%a %b ") + str(now.day), MED)
    im.paste(icons.weather(data["icon"], 16, data["day"]), (80, 40))
    _temp(d, 126, 44, data["temp"], MED, "r")
    return im


def indoor(data, cfg, ctx):
    im, d = _new()
    s = ctx.get("indoor")
    im.paste(icons.house(28), (10, 18))
    d.line([56, 8, 56, 55], fill=1)
    if not s:
        _text(d, 92, 22, "No sensor", anchor="m")
        _text(d, 92, 34, "fitted yet", anchor="m")
        return im
    t = s["temp_c"] * 9 / 5 + 32 if cfg["units"] == "imperial" else s["temp_c"]
    _glyph(im, "thermo", 64, 8)
    _temp(d, 76, 6, t, BIG)
    _glyph(im, "drop", 64, 42)
    _text(d, 76, 42, "%d%%" % round(s["humidity"]), MED)
    return im


def _first(d, x, y, options, maxw):
    """Draw the first of options that fits maxw in the small font."""
    for text in options[:-1]:
        if d.textlength(text, font=SMALL) <= maxw:
            return _text(d, x, y, text)
    return _text(d, x, y, options[-1])


def storm(data, cfg, ctx):
    """Lightning on a map with the station in the middle and north up, and what it is doing."""
    im, d = _new()
    s = ctx.get("lightning") or {"ok": False, "covered": True, "dots": [], "count": 0}
    imp = cfg["units"] == "imperial"
    unit, per = ("mi", 1.609344) if imp else ("km", 1.0)
    full = lightning.RANGE_KM
    # zoom in once the nearest lightning is well inside the inner ring
    zoom = full / 3 if s.get("nearest") is not None and s["nearest"] <= full / 4 else full
    cx, cy, r = 27, 32, 26
    for i in range(72):                             # dotted rings: the edge of the map, and halfway
        a = math.radians(i * 5)
        d.point((round(cx + r * math.sin(a)), round(cy - r * math.cos(a))), fill=1)
        if i % 2 == 0:
            d.point((round(cx + r / 2 * math.sin(a)), round(cy - r / 2 * math.cos(a))), fill=1)
    for km, brg, age in sorted(s["dots"], key=lambda q: -q[2]):
        if km > zoom:
            continue
        a = math.radians(brg)
        x, y = round(cx + km / zoom * r * math.sin(a)), round(cy - km / zoom * r * math.cos(a))
        if age <= 300:                              # the last five minutes stand out
            d.rectangle([x, y, x + 1, y + 1], fill=1)
        elif (x + y) % 2 == 0:
            d.point((x, y), fill=1)
    d.rectangle([cx - 2, cy - 2, cx + 2, cy + 2], fill=0)
    d.line([cx - 2, cy, cx + 2, cy], fill=1)        # the station
    d.line([cx, cy - 2, cx, cy + 2], fill=1)
    d.rectangle([cx - 2, cy - r - 1, cx + 3, cy - r + 6], fill=0)
    _text(d, cx + 1, cy - r, "N", SMALL, "m")
    x0, room = 58, W - 58 - 1
    rng = "%d %s" % (round(zoom / per / 10.0) * 10, unit)

    def dist(km):
        v = km / per
        return "Under 5 %s" % unit if v < 5 else "%d %s" % (round(v / 5.0) * 5 if v >= 20 else round(v), unit)

    if not s.get("ok"):
        im.paste(icons.bolt(13), (x0, 3))
        _text(d, x0 + 12, 5, "Lightning", SMALL)
        _dashes(d, 20, x0, W - 3)
        for i, line in enumerate(("Not covered", "here") if not s.get("covered", True) else ("No data", "right now")):
            _text(d, x0, 26 + i * 12, line)
        return im
    if s.get("nearest") is None:
        im.paste(icons.bolt(13), (x0, 3))
        _text(d, x0 + 12, 5, "All clear", SMALL)
        _dashes(d, 20, x0, W - 3)
        _text(d, x0, 25, "No lightning")
        _first(d, x0, 36, ["within " + rng, "in " + rng], room)
        when = weather.thunder_at(data)
        if when:
            _text(d, x0, 51, "Storms now" if when == "now" else "Storms ~" + _hour(when, cfg))
        return im
    im.paste(icons.bolt(13), (x0, 2))
    _fit(d, x0 + 11, 2, [dist(s["nearest"]), dist(s["nearest"]).replace("Under ", "<")], room - 11)
    _text(d, x0 + 11, 13, "to the " + weather.compass(s["bearing"]))
    _dashes(d, 25, x0, W - 3)
    _text(d, x0, 29, "%d %s" % (s["count"], "flash" if s["count"] == 1 else "flashes"))
    _text(d, x0, 40, {"closer": "Approaching", "away": "Moving away", "steady": "Staying put"}.get(s.get("trend"), "in 10 min"))
    if s.get("eta_min"):
        _first(d, x0, 52, ["About %d min" % s["eta_min"], "~%d min" % s["eta_min"]], room)
    else:
        _text(d, x0, 52, "Map: " + rng)
    return im


def _wrap(d, text, font, maxw, max_lines=2):
    lines, cur = [], ""
    for word in str(text).split():
        trial = (cur + " " + word).strip()
        if cur and d.textlength(trial, font=font) > maxw:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    lines.append(cur)
    return lines[:max_lines]


def alert(data, cfg, ctx):
    """Shown in front of the other screens while an official alert is active."""
    im, d = _new()
    items = ctx.get("alerts") or data.get("alerts") or []
    if not items:
        return message("Weather alert", ["", "No active alerts"])
    a = items[int(ctx.get("tick", 0)) % len(items)]
    d.rectangle([0, 0, W - 1, 13], fill=1)                      # inverted title bar
    title = "WEATHER ALERT" if len(items) == 1 else "ALERT %d OF %d" % (items.index(a) + 1, len(items))
    tw = int(d.textlength(title, font=MED))
    d.text(((W - tw) // 2, 3 - MED.getbbox("H")[1]), title, font=MED, fill=0)
    font = MED if len(_wrap(d, a["event"], MED, W - 6, 9)) <= 2 else SMALL
    lines = _wrap(d, a["event"], font, W - 6)
    y = 20 if len(lines) == 2 else 26
    for line in lines:
        _text(d, 64, y, line, font, "m")
        y += 12
    end = alerts.local(a.get("ends"), data.get("utc_offset", 0))
    if end:
        _dashes(d, 47)
        _text(d, 64, 52, "until %s %s" % (end.strftime("%a"), _clock(end, cfg)), anchor="m")
    return im


SCREENS = {"alert": alert, "current": current, "details": details, "hourly": hourly, "daily": daily,
           "sun_moon": sun_moon, "precip": precip, "wind": wind, "clock": clock, "indoor": indoor,
           "storm": storm}


# ---------------------------------------------------------------- system screens
def fits(s, font=SMALL):
    """True when s can be drawn on one line of a message screen, allowing for the 1-pixel drift."""
    box = font.getbbox(str(s))
    return box[2] - box[0] <= W - 1 and font.getlength(str(s)) <= W


def message(title, lines):
    im, d = _new()
    _text(d, 64, 3, title, MED if d.textlength(title, font=MED) <= W - 2 else SMALL, "m")
    _dashes(d, 16)
    for i, line in enumerate(lines[:4]):
        _text(d, 64, 21 + i * 11, line, anchor="m")
    return im


def render(name, data, cfg, ctx):
    try:
        return SCREENS[name](data, cfg, ctx)
    except Exception as e:      # one bad field should never blank the device
        return message("Screen error", [name, str(e)[:24]])
