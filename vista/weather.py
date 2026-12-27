"""Weather from Open-Meteo (free, no API key) plus a moon-phase calculation."""
import datetime as dt
import math
import threading
import time

import requests

from . import alerts

FORECAST = "https://api.open-meteo.com/v1/forecast"
GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"

# WMO code -> (label, icon)
CODES = {
    0: ("Clear", "clear"), 1: ("Mostly Clear", "clear"), 2: ("Partly Cloudy", "partly"),
    3: ("Cloudy", "cloudy"), 45: ("Fog", "fog"), 48: ("Icy Fog", "fog"),
    51: ("Light Drizzle", "rain"), 53: ("Drizzle", "rain"), 55: ("Heavy Drizzle", "rain"),
    56: ("Icy Drizzle", "mix"), 57: ("Icy Drizzle", "mix"),
    61: ("Light Rain", "rain"), 63: ("Rain", "rain"), 65: ("Heavy Rain", "rain"),
    66: ("Freezing Rain", "mix"), 67: ("Freezing Rain", "mix"),
    71: ("Light Snow", "snow"), 73: ("Snow", "snow"), 75: ("Heavy Snow", "snow"),
    77: ("Snow Grains", "snow"), 80: ("Showers", "rain"), 81: ("Showers", "rain"),
    82: ("Heavy Showers", "rain"), 85: ("Snow Showers", "snow"), 86: ("Snow Showers", "snow"),
    95: ("Thunderstorm", "storm"), 96: ("Storm + Hail", "storm"), 99: ("Storm + Hail", "storm"),
}
COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def describe(code):
    return CODES.get(int(code or 0), ("Unknown", "cloudy"))


def compass(deg):
    return COMPASS[int((float(deg) + 22.5) // 45) % 8]


def moon(when=None):
    """Return (name, illuminated 0..1, age 0..1 where 0 = new, 0.5 = full)."""
    when = when or dt.datetime.now(dt.timezone.utc)
    ref = dt.datetime(2000, 1, 6, 18, 14, tzinfo=dt.timezone.utc)  # a known new moon
    age = ((when - ref).total_seconds() / 86400.0 / 29.530588853) % 1.0
    illum = (1 - math.cos(2 * math.pi * age)) / 2
    names = ["New Moon", "Waxing Crescent", "First Quarter", "Waxing Gibbous",
             "Full Moon", "Waning Gibbous", "Last Quarter", "Waning Crescent"]
    return names[int((age * 8) + 0.5) % 8], illum, age


def geocode(query):
    r = requests.get(GEOCODE, params={"name": query, "count": 6, "language": "en", "format": "json"}, timeout=10)
    r.raise_for_status()
    out = []
    for g in r.json().get("results", []) or []:
        parts = [g.get("name"), g.get("admin1"), g.get("country_code")]
        out.append({"name": ", ".join(p for p in parts if p), "lat": g["latitude"], "lon": g["longitude"]})
    return out


def _t(s):
    return dt.datetime.fromisoformat(s)


def fetch(cfg):
    """Return a plain dict the screens draw from. Raises on network errors."""
    imp = cfg["units"] == "imperial"
    loc = cfg["location"]
    params = {
        "latitude": loc["lat"], "longitude": loc["lon"], "timezone": "auto", "forecast_days": 5,
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,weather_code,"
                   "pressure_msl,wind_speed_10m,wind_direction_10m,wind_gusts_10m",
        "hourly": "temperature_2m,weather_code,precipitation_probability,is_day,uv_index,visibility",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,"
                 "precipitation_probability_max",
        "temperature_unit": "fahrenheit" if imp else "celsius",
        "wind_speed_unit": "mph" if imp else "kmh",
    }
    r = requests.get(FORECAST, params=params, timeout=15)
    r.raise_for_status()
    j = r.json()
    cur, hr, dy = j["current"], j["hourly"], j["daily"]
    offset = int(j.get("utc_offset_seconds", 0))
    now = _t(cur["time"])

    # first hourly slot at or after the current hour
    times = [_t(t) for t in hr["time"]]
    start = next((i for i, t in enumerate(times) if t >= now.replace(minute=0)), 0)

    def h(key, i, default=0):
        v = hr.get(key, [None] * (i + 1))[i] if i < len(times) else None
        return default if v is None else v

    hourly = [{"time": times[i], "temp": h("temperature_2m", i), "code": h("weather_code", i),
               "pop": h("precipitation_probability", i), "day": bool(h("is_day", i, 1))}
              for i in range(start + 1, min(start + 7, len(times)))]
    vis_m = h("visibility", start, 0)
    daily = [{"date": dt.date.fromisoformat(dy["time"][i]), "code": dy["weather_code"][i],
              "hi": dy["temperature_2m_max"][i], "lo": dy["temperature_2m_min"][i],
              "pop": (dy.get("precipitation_probability_max") or [0] * 9)[i] or 0}
             for i in range(len(dy["time"]))]
    label, icon = describe(cur["weather_code"])
    hpa = cur.get("pressure_msl") or 0
    return {
        "ok": True, "fetched": time.time(), "utc_offset": offset, "place": loc["name"],
        "temp": cur["temperature_2m"], "feels": cur["apparent_temperature"],
        "humidity": cur["relative_humidity_2m"], "code": cur["weather_code"],
        "label": label, "icon": icon, "day": bool(cur.get("is_day", 1)),
        "wind": cur["wind_speed_10m"], "wind_dir": cur["wind_direction_10m"],
        "gust": cur.get("wind_gusts_10m") or 0,
        "wind_unit": "mph" if imp else "km/h",
        "pressure": ("%.2f in" % (hpa * 0.02953)) if imp else ("%d hPa" % round(hpa)),
        "uv": h("uv_index", start, 0),
        "visibility": ("%d mi" % round(vis_m / 1609.34)) if imp else ("%d km" % round(vis_m / 1000)),
        "hi": dy["temperature_2m_max"][0], "lo": dy["temperature_2m_min"][0],
        "sunrise": _t(dy["sunrise"][0]), "sunset": _t(dy["sunset"][0]),
        "hourly": hourly, "daily": daily,
    }


def thunder_at(data):
    """When thunderstorms are first in the forecast: "now", a time within the next six hours, or None."""
    if not data:
        return None
    if int(data.get("code") or 0) >= 95:
        return "now"
    for h in data.get("hourly") or []:
        if int(h.get("code") or 0) >= 95:
            return h["time"]
    return None


def demo():
    """Fixed sample data, so screens can be drawn with no network."""
    base = dt.datetime.now().replace(hour=9, minute=41, second=0, microsecond=0)
    temps, codes = [52, 54, 56, 57, 58, 58], [2, 2, 2, 3, 3, 3]
    return {
        "ok": True, "fetched": time.time(), "utc_offset": -18000, "place": "Demo",
        "temp": 52, "feels": 50, "humidity": 68, "code": 2, "label": "Partly Cloudy", "icon": "partly",
        "day": True, "wind": 6, "wind_dir": 45, "gust": 14, "wind_unit": "mph",
        "pressure": "29.92 in", "uv": 3, "visibility": "10 mi", "hi": 58, "lo": 45,
        "sunrise": base.replace(hour=7, minute=18), "sunset": base.replace(hour=17, minute=23),
        "hourly": [{"time": base.replace(hour=10 + i, minute=0), "temp": temps[i], "code": codes[i],
                    "pop": [10, 15, 20, 35, 55, 70][i], "day": True} for i in range(6)],
        "daily": [{"date": base.date() + dt.timedelta(days=i), "code": c, "hi": hi, "lo": lo, "pop": 30}
                  for i, (c, hi, lo) in enumerate([(2, 58, 45), (0, 60, 42), (61, 56, 44), (3, 57, 43), (71, 40, 28)])],
    }


def _explain(e):
    """Short text for the screen instead of a long library error."""
    if isinstance(e, requests.exceptions.Timeout):
        return "Weather service timed out"
    if isinstance(e, requests.exceptions.ConnectionError):
        return "No internet connection"
    if isinstance(e, requests.exceptions.HTTPError):
        return "Weather service error %s" % getattr(e.response, "status_code", "")
    return str(e)[:120]


class Updater(threading.Thread):
    """Keeps .data fresh in the background; .error holds the last failure text."""

    def __init__(self, get_cfg, use_demo=False):
        super().__init__(daemon=True)
        self.get_cfg, self.use_demo = get_cfg, use_demo
        self.data, self.error = None, None
        self._alerts = []
        self._kick = threading.Event()

    def refresh(self):
        self._kick.set()

    def run(self):
        while True:
            cfg = self.get_cfg()
            try:
                data = demo() if self.use_demo else fetch(cfg)
                data["alerts"] = self._get_alerts(cfg)
                self.data = data
                self.error = None
                wait = cfg["refresh_minutes"] * 60
            except Exception as e:  # keep showing the last good data
                self.error = _explain(e)
                wait = 60 if self.data else 10     # at power-on the network is often a few seconds behind
            self._kick.wait(wait)
            self._kick.clear()

    def _get_alerts(self, cfg):
        if not cfg.get("alerts") or self.use_demo:
            self._alerts = []
        else:
            try:
                self._alerts = alerts.fetch(cfg["location"]["lat"], cfg["location"]["lon"])
            except Exception as e:      # keep the last list: an alert must not vanish on one bad fetch
                print("Alerts not updated (%s)" % _explain(e))
        return self._alerts


def local_now(data):
    """Current time at the forecast location (does not depend on the Pi's time zone)."""
    off = data["utc_offset"] if data else 0
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(seconds=off)
