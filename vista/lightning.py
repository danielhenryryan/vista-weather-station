"""Lightning near the station, from the lightning mappers on NOAA's GOES weather satellites.

The satellites see lightning flashes (in cloud and to ground) over the Americas, day and night.
NOAA publishes a small file of them every 20 seconds, free and with no account, about half a
minute behind the sky. A flash is placed to within about 5 miles, so distances are rounded.

Those files are netCDF-4 (HDF5). Reading them properly takes a library the station does not have,
and an update cannot add one, so read_flashes() below knows just enough of the format to pull out
two lists of numbers. If NOAA ever changes the layout it raises, and the screen says there is no
lightning data rather than showing something wrong.

To keep the download small the sky is only sampled: one file every 10 minutes when all is quiet
(about 50 MB a day), every 2 minutes when thunderstorms are in the forecast, every minute once
lightning is in range, and every file (up to 90 MB an hour) while it is within 75 miles.
"""
import datetime as dt
import math
import re
import struct
import threading
import time
import zlib

import requests

RANGE_KM = 240.0            # 150 miles: what is kept and drawn
NEAR_KM = 24.0              # 15 miles: close enough to bring the screen up
KEEP = 30 * 60              # seconds a flash is remembered
RECENT = 10 * 60            # "nearest" and the count look this far back
FULL_KM = 120.0             # 75 miles: inside this every file is read
WAITS = {"idle": 600, "watch": 120, "far": 60, "near": 30}
HOST = "https://noaa-goes%d.s3.amazonaws.com/"
PRODUCT = "GLM-L2-LCFA"
AGENT = {"User-Agent": "vista-weather-station (home weather display)"}
MAX_FILE = 8 * 1024 * 1024
_KEY = re.compile(r"<Key>(%s/[^<]*_s(\d{13})\d_[^<]*\.nc)</Key>" % PRODUCT)
_NONE = 0xFFFFFFFFFFFFFFFF


def satellite(lat, lon):
    """Which GOES satellite to ask (19 east, 18 west), or None where neither sees."""
    if not (-55 <= lat <= 55 and -170 <= lon <= -30):
        return None
    return 18 if lon < -105 else 19


# ---------------------------------------------------------------- reading the file
def _messages(b, addr):
    """Header messages of the object at addr, as {type: body}. Version 2 object headers only."""
    if b[addr:addr + 4] != b"OHDR" or b[addr + 4] != 2:
        raise ValueError("unexpected object header")
    flags = b[addr + 5]
    p = addr + 6 + (16 if flags & 0x20 else 0) + (4 if flags & 0x10 else 0)
    n = 1 << (flags & 3)
    size = int.from_bytes(b[p:p + n], "little")
    blocks, out, extra = [(p + n, p + n + size)], {}, 2 if flags & 0x04 else 0
    while blocks:
        p, end = blocks.pop(0)
        while p + 4 + extra <= end:
            kind, length = b[p], struct.unpack_from("<H", b, p + 1)[0]
            body = b[p + 4 + extra:p + 4 + extra + length]
            p += 4 + extra + length
            if kind == 0x10:                                    # the header continues elsewhere
                at, ln = struct.unpack_from("<QQ", body)
                if b[at:at + 4] != b"OCHK" or len(blocks) > 64:
                    raise ValueError("bad header continuation")
                blocks.append((at + 4, at + ln - 4))
            elif kind:
                out.setdefault(kind, body)
    return out


def _filters(m):
    """[(filter id, first parameter)] from a filter pipeline message."""
    out, p = [], 8 if m[0] == 1 else 2
    for _ in range(m[1]):
        fid = struct.unpack_from("<H", m, p)[0]
        p += 2
        named = m[0] == 1 or fid >= 256
        nlen = struct.unpack_from("<H", m, p)[0] if named else 0
        p += 2 if named else 0
        ncd = struct.unpack_from("<HH", m, p)[1]
        p += 4 + (nlen + 7) // 8 * 8 if m[0] == 1 else 4 + nlen
        out.append((fid, struct.unpack_from("<I", m, p)[0] if ncd else 0))
        p += 4 * ncd + (4 if m[0] == 1 and ncd % 2 else 0)
    return out


def _chunks(b, addr, rank, out, depth=0):
    """Walk a version 1 chunk B-tree, collecting (offset, filter mask, address, size)."""
    if addr == _NONE:
        return
    if b[addr:addr + 4] != b"TREE" or b[addr + 4] != 1 or depth > 8:
        raise ValueError("unexpected chunk index")
    level, used = b[addr + 5], struct.unpack_from("<H", b, addr + 6)[0]
    p = addr + 24
    for _ in range(used):
        size, mask = struct.unpack_from("<II", b, p)
        first = struct.unpack_from("<Q", b, p + 8)[0]
        child = struct.unpack_from("<Q", b, p + 8 + 8 * rank)[0]
        p += 16 + 8 * rank
        if level:
            _chunks(b, child, rank, out, depth + 1)
        else:
            out.append((first, mask, child, size))


def _floats(b, name):
    """The one-dimensional float variable called name."""
    tag, found = bytes([len(name)]) + name.encode(), None
    at = b.find(tag)
    while at >= 0:                      # the link to a variable: its name, then where its header is
        addr = struct.unpack_from("<Q", b, at + len(tag))[0] if at + len(tag) + 8 <= len(b) else _NONE
        if addr < len(b) - 8 and b[addr:addr + 4] == b"OHDR":
            found = addr
            break
        at = b.find(tag, at + 1)
    if found is None:
        raise ValueError("no %s in the file" % name)
    m = _messages(b, found)
    space, kind, layout = m[0x01], m[0x03], m[0x08]
    if space[1] != 1 or kind[0] & 0x0F != 1 or layout[0] != 3:
        raise ValueError("unexpected kind of data for %s" % name)
    count = struct.unpack_from("<Q", space, 8 if space[0] == 1 else 4)[0]
    width = struct.unpack_from("<I", kind, 4)[0]
    if count > 200000 or width not in (4, 8):
        raise ValueError("unexpected size for %s" % name)
    if count == 0:
        return []
    if layout[1] == 1:                                          # one plain block
        at = struct.unpack_from("<Q", layout, 2)[0]
        raw = b[at:at + count * width]
    elif layout[1] == 2:                                        # chunks, perhaps compressed
        rank = layout[2] - 1
        per = struct.unpack_from("<I", layout, 11)[0] * width
        pipeline = _filters(m[0x0B]) if 0x0B in m else []
        parts = []
        _chunks(b, struct.unpack_from("<Q", layout, 3)[0], rank + 1, parts)
        raw = bytearray(count * width)
        for first, mask, at, size in parts:
            data = b[at:at + size]
            for i in reversed(range(len(pipeline))):
                fid = pipeline[i][0]
                if mask >> i & 1:
                    continue
                if fid == 1:
                    data = zlib.decompressobj().decompress(data, per + 64)
                elif fid == 2:                                  # bytes were grouped by position
                    n = len(data) // width
                    data = bytes(data[j * n + k] for k in range(n) for j in range(width))
                elif fid == 3:
                    data = data[:-4]
                else:
                    raise ValueError("unknown compression %d" % fid)
            lo = first * width
            raw[lo:lo + per] = data[:max(0, min(per, len(raw) - lo))]
    else:
        raise ValueError("unexpected layout for %s" % name)
    if len(raw) != count * width:
        raise ValueError("short data for %s" % name)
    return list(struct.unpack("%s%d%s" % (">" if kind[1] & 1 else "<", count, "f" if width == 4 else "d"), raw))


def read_flashes(b):
    """[(lat, lon)] of every flash in one GLM file. Raises ValueError if the file is not as expected."""
    if b[:8] != b"\x89HDF\r\n\x1a\n":
        raise ValueError("not a lightning file")
    try:
        lats, lons = _floats(b, "flash_lat"), _floats(b, "flash_lon")
    except (KeyError, IndexError, struct.error, zlib.error) as e:
        raise ValueError("could not read the lightning file (%r)" % e)
    if len(lats) != len(lons):
        raise ValueError("lightning file is inconsistent")
    return [(la, lo) for la, lo in zip(lats, lons) if -90 <= la <= 90 and -180 <= lo <= 180]


# ---------------------------------------------------------------- geometry
def offset(lat, lon, lat2, lon2):
    """(km, compass bearing in degrees) from the first point to the second."""
    p1, p2, dl = math.radians(lat), math.radians(lat2), math.radians(lon2 - lon)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    km = 6371.0 * 2 * math.asin(min(1.0, math.sqrt(a)))
    brg = math.degrees(math.atan2(math.sin(dl) * math.cos(p2),
                                  math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)))
    return km, brg % 360


def _turn(a, b):
    return abs((a - b + 180) % 360 - 180)


def summarize(strikes, now):
    """What the screen shows. strikes: [(unix time, km, bearing)]."""
    dots = [(km, brg, now - t) for t, km, brg in strikes if now - t <= KEEP]
    recent = sorted(s for s in dots if s[2] <= RECENT)
    out = {"dots": dots, "count": len(recent), "nearest": None, "bearing": None, "close": False,
           "trend": None, "eta_min": None}
    if not recent:
        return out
    km, brg, _ = recent[0]
    out.update(nearest=km, bearing=brg, close=len([s for s in recent if s[0] <= NEAR_KM]) >= 2)
    # Is the storm that the nearest flash belongs to coming or going? Follow its near edge in
    # two-minute steps and fit a line. Only a clear, steady movement is called; storms that
    # grow and fade in place are "staying put".
    edge = {}
    for d, b, age in dots:
        if age <= 24 * 60 and _turn(b, brg) <= 60:
            edge.setdefault(int(age // 120), []).append(d)
    pts = [(-2 * m, sorted(v)[len(v) // 10]) for m, v in edge.items() if len(v) >= 3]
    if len(pts) >= 6 and max(p[0] for p in pts) - min(p[0] for p in pts) >= 12:
        mx, my = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        sxx = sum((x - mx) ** 2 for x, _ in pts)
        sxy = sum((x - mx) * (y - my) for x, y in pts)
        syy = sum((y - my) ** 2 for _, y in pts)
        kmh = -sxy / sxx * 60                               # how fast the edge closes in
        steady = syy == 0 or sxy * sxy / (sxx * syy) >= 0.5
        if kmh >= 15 and steady:
            out["trend"] = "closer"
            if km > NEAR_KM / 2 and km / kmh <= 1.5:
                out["eta_min"] = max(5, int(round(km / kmh * 60 / 5.0)) * 5)
        elif kmh <= -15 and steady:
            out["trend"] = "away"
        else:
            out["trend"] = "steady"
    return out


def demo(now=None):
    """A made-up storm to the south-west, moving in. Returns a summary."""
    import random
    now = now or time.time()
    rnd, strikes = random.Random(7), []
    for i in range(260):
        age = rnd.uniform(0, 25 * 60)
        d = 30 + age / 60 * 0.8 + abs(rnd.gauss(0, 14))
        strikes.append((now - age, d, 228 + rnd.gauss(0, 13)))
    for i in range(25):
        strikes.append((now - rnd.uniform(0, 25 * 60), rnd.uniform(170, 235), 70 + rnd.gauss(0, 8)))
    return dict(summarize(strikes, now), ok=True, checked=now)


# ---------------------------------------------------------------- keeping watch
class Tracker(threading.Thread):
    """Keeps .strikes fresh in the background. wanted(): is anyone looking? thunder(): is it forecast?"""

    def __init__(self, get_cfg, wanted, thunder, use_demo=False):
        super().__init__(daemon=True)
        self.get_cfg, self.wanted, self.thunder, self.use_demo = get_cfg, wanted, thunder, use_demo
        self.strikes = []           # (unix time, km, bearing), within RANGE_KM
        self.checked = 0.0          # when a file was last read
        self.error = None
        self.covered = True
        self._last = None           # newest file read
        self._where = None
        self._http = requests.Session()
        self._kick = threading.Event()
        self._summary = (0.0, None)

    def refresh(self):
        self._kick.set()

    def summary(self):
        now = time.time()
        if now - self._summary[0] > 5:          # asked for many times a second; a big storm is thousands of flashes
            self._summary = (now, demo(now) if self.use_demo else
                             dict(summarize(self.strikes, now), covered=self.covered,
                                  ok=self.covered and now - self.checked < 1500, checked=self.checked))
        return self._summary[1]

    def state(self):
        """near / far (lightning in range in the last 20 minutes), watch (thunder forecast) or idle."""
        now = time.time()
        late = [km for t, km, _ in self.strikes if now - t <= 20 * 60]
        if late:
            return "near" if min(late) <= FULL_KM else "far"
        return "watch" if self.thunder() else "idle"

    def run(self):
        while True:
            wait = WAITS["idle"]
            try:
                if self.wanted() and not self.use_demo:
                    self.poll()
                    self.error = None
                    wait = WAITS[self.state()]
            except Exception as e:
                self.error = str(e)[:120]
                print("Lightning not updated (%s)" % self.error)
                wait = 120
            self._kick.wait(wait)
            self._kick.clear()

    def _list(self, sat, hour, after=None):
        params = {"list-type": "2", "prefix": hour.strftime(PRODUCT + "/%Y/%j/%H/")}
        if after:
            params["start-after"] = after
        r = self._http.get(HOST % sat, params=params, headers=AGENT, timeout=15)
        r.raise_for_status()
        return sorted((k, s) for k, s in _KEY.findall(r.text))

    def poll(self):
        loc = self.get_cfg()["location"]
        where = (round(loc["lat"], 3), round(loc["lon"], 3))
        if where != self._where:                # moved: what we hold is measured from the old place
            self._where, self._last, self.strikes, self.checked = where, None, [], 0.0
            self._summary = (0.0, None)
        sat = satellite(*where)
        self.covered = sat is not None
        if sat is None:
            return
        now = dt.datetime.now(dt.timezone.utc)
        keys = []
        for hour in (now - dt.timedelta(hours=1), now):
            prefix = hour.strftime(PRODUCT + "/%Y/%j/%H/")
            if self._last and self._last[0] > prefix and not self._last[0].startswith(prefix):
                continue                        # already past that hour
            if not self._last and hour is not now and now.minute >= 2:
                continue
            keys += self._list(sat, hour, self._last[0] if self._last and self._last[0].startswith(prefix) else None)
        if not keys:
            return
        # every file while lightning is close (at most the last 3 minutes' worth), else just the newest
        keys = keys[-9:] if self._last and self.state() == "near" else keys[-1:]
        fresh = []
        for key, stamp in keys:
            r = self._http.get(HOST % sat + key, headers=AGENT, timeout=30)
            r.raise_for_status()
            if len(r.content) > MAX_FILE:
                raise ValueError("lightning file is too large")
            when = dt.datetime.strptime(stamp, "%Y%j%H%M%S").replace(tzinfo=dt.timezone.utc).timestamp() + 10
            for la, lo in read_flashes(r.content):
                if abs(la - where[0]) < 3.5:    # cheap first cut: 3.5 degrees is more than the range
                    km, brg = offset(where[0], where[1], la, lo)
                    if km <= RANGE_KM:
                        fresh.append((when, km, brg))
            self._last = (key, stamp)
        if where != self._where:
            return
        cut = time.time() - KEEP
        self.strikes = [s for s in self.strikes + fresh if s[0] >= cut]
        self.checked = time.time()
