"""Settings: one JSON file, merged over defaults."""
import copy
import json
import os
import threading

PATH = os.environ.get("VISTA_CONFIG", os.path.expanduser("~/.config/vista/config.json"))

NAME = "Vista Weather Station"      # as people see it, on the OLED and the settings page

ALL_SCREENS = ["current", "details", "hourly", "daily", "sun_moon", "precip", "wind", "storm", "clock", "indoor"]
SCREEN_NAMES = {
    "current": "Current", "details": "Details", "hourly": "Hourly", "daily": "Daily",
    "sun_moon": "Sun & Moon", "precip": "Precip", "wind": "Wind", "clock": "Clock",
    "indoor": "At Home", "storm": "Storm Tracker",
}

DEFAULTS = {
    "schema": 3,                      # see _upgrade
    "location": {"name": "New York, New York", "lat": 40.7128, "lon": -74.006},   # set yours on the settings page
    "units": "imperial",              # imperial | metric
    "clock24": False,
    "screens": ["current", "details", "hourly", "daily", "sun_moon", "precip", "wind", "storm"],
    "storm_when": "active",           # Storm Tracker screen: always | active (only with lightning or thunder about)
    "rotate": True,
    "rotate_seconds": 15,
    "brightness": 200,                # 0-255
    "night": {"enabled": True, "start": "22:00", "end": "07:00", "mode": "dim"},  # dim | off
    "landscape": True,                # mountain skyline on the main screen
    "flip": True,                     # rotate picture 180 deg (right for the case; not on the settings page)
    "refresh_minutes": 10,
    "alerts": True,                   # official weather alerts (United States only)
    # night: chime during quiet hours too. lightning: chime when lightning first comes within 15 miles
    "sound": {"clicks": True, "chime": True, "night": False, "lightning": False},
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


def _upgrade(saved):
    """Settings are saved in full, so a new default never reaches a station that has saved any.
    Where one should, apply it here, once. Returns True if anything changed."""
    was = saved.get("schema", 1)
    if was < 2:
        saved.update(flip=DEFAULTS["flip"], rotate_seconds=DEFAULTS["rotate_seconds"])            # 1.3.0
    if was < 3 and isinstance(saved.get("screens"), list) and "storm" not in saved["screens"]:
        saved["screens"].append("storm")                                                          # 1.5.0
    saved["schema"] = DEFAULTS["schema"]
    return was < DEFAULTS["schema"]


def _save():
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(_cfg, f, indent=2)
    os.replace(tmp, PATH)


def _clean(c):
    c["units"] = c["units"] if c["units"] in ("imperial", "metric") else "imperial"
    seen = []
    for s in c["screens"]:
        if s in ALL_SCREENS and s not in seen:
            seen.append(s)
    c["screens"] = seen or ["current"]
    c["storm_when"] = c["storm_when"] if c["storm_when"] in ("always", "active") else "active"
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
                    saved = json.load(f)
                upgraded = _upgrade(saved)
                _cfg = _clean(_merge(DEFAULTS, saved))
            except Exception:
                _cfg, upgraded = copy.deepcopy(DEFAULTS), False
            if upgraded:
                try:
                    _save()
                except OSError as e:        # it is applied anyway, and tried again next time
                    print("Settings not saved (%s)" % e)
        return copy.deepcopy(_cfg)


def update(changes):
    """Merge a partial dict into the settings and save. Returns the new settings."""
    global _cfg
    cur = get()
    with _lock:
        _cfg = _clean(_merge(DEFAULTS, _merge(cur, changes)))
        _save()
        return copy.deepcopy(_cfg)
