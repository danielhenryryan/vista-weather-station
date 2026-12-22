"""Settings: one JSON file, merged over defaults."""
import copy
import json
import os
import threading

PATH = os.environ.get("VISTA_CONFIG", os.path.expanduser("~/.config/vista/config.json"))

ALL_SCREENS = ["current", "details", "hourly", "daily", "sun_moon", "precip", "wind", "clock", "indoor"]
SCREEN_NAMES = {
    "current": "Current", "details": "Details", "hourly": "Hourly", "daily": "Daily",
    "sun_moon": "Sun & Moon", "precip": "Precip", "wind": "Wind", "clock": "Clock",
    "indoor": "At Home",
}

DEFAULTS = {
    "location": {"name": "New York, New York", "lat": 40.7128, "lon": -74.006},   # set yours on the settings page
    "units": "imperial",              # imperial | metric
    "clock24": False,
    "screens": ["current", "details", "hourly", "daily", "sun_moon", "precip", "wind"],
    "rotate": True,
    "rotate_seconds": 10,
    "brightness": 200,                # 0-255
    "night": {"enabled": True, "start": "22:00", "end": "07:00", "mode": "dim"},  # dim | off
    "landscape": True,                # mountain skyline on the main screen
    "flip": False,                    # rotate picture 180 deg
    "refresh_minutes": 10,
    "alerts": True,                   # official weather alerts (United States only)
    "sound": {"clicks": True, "chime": True, "night": False},   # night: chime during quiet hours too
}

_lock = threading.Lock()
_cfg = None


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if k not in base:
            continue
        if isinstance(base[k], dict) and isinstance(v, dict):
            out[k] = _merge(base[k], v)
        elif type(v) is type(base[k]) or (isinstance(base[k], float) and isinstance(v, int)):
            out[k] = v
    return out


def _clean(c):
    c["units"] = c["units"] if c["units"] in ("imperial", "metric") else "imperial"
    seen = []
    for s in c["screens"]:
        if s in ALL_SCREENS and s not in seen:
            seen.append(s)
    c["screens"] = seen or ["current"]
    c["rotate_seconds"] = max(3, min(300, int(c["rotate_seconds"])))
    c["brightness"] = max(1, min(255, int(c["brightness"])))
    c["refresh_minutes"] = max(5, min(120, int(c["refresh_minutes"])))
    c["night"]["mode"] = c["night"]["mode"] if c["night"]["mode"] in ("dim", "off") else "dim"
    for k in ("start", "end"):
        try:
            h, m = c["night"][k].split(":")
            c["night"][k] = "%02d:%02d" % (int(h) % 24, int(m) % 60)
        except Exception:
            c["night"][k] = DEFAULTS["night"][k]
    loc = c["location"]
    loc["lat"] = max(-90.0, min(90.0, float(loc["lat"])))
    loc["lon"] = max(-180.0, min(180.0, float(loc["lon"])))
    loc["name"] = str(loc["name"])[:60]
    return c


def get():
    global _cfg
    with _lock:
        if _cfg is None:
            try:
                with open(PATH) as f:
                    _cfg = _clean(_merge(DEFAULTS, json.load(f)))
            except Exception:
                _cfg = copy.deepcopy(DEFAULTS)
        return copy.deepcopy(_cfg)


def update(changes):
    """Merge a partial dict into the settings and save. Returns the new settings."""
    global _cfg
    cur = get()
    with _lock:
        _cfg = _clean(_merge(DEFAULTS, _merge(cur, changes)))
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        tmp = PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(_cfg, f, indent=2)
        os.replace(tmp, PATH)
        return copy.deepcopy(_cfg)
