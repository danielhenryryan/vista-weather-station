"""Official weather alerts from the US National Weather Service (free, no key, United States only).

Open-Meteo, which supplies the forecast, has no alerts. Outside the US this returns an empty list.
"""
import datetime as dt

import requests

URL = "https://api.weather.gov/alerts/active"
AGENT = "vista-weather-station (home weather display)"      # the service asks for a User-Agent
RANK = {"Extreme": 4, "Severe": 3, "Moderate": 2, "Minor": 1}
URGENT = 3                                                  # Severe and Extreme sound the chime


def _time(s):
    try:
        return dt.datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def fetch(lat, lon):
    """Active alerts for a point, most severe first. Raises on network errors."""
    r = requests.get(URL, params={"point": "%.4f,%.4f" % (lat, lon)},
                     headers={"User-Agent": AGENT, "Accept": "application/geo+json"}, timeout=15)
    if r.status_code in (400, 404):       # a point outside the United States
        return []
    r.raise_for_status()
    out = []
    for f in r.json().get("features") or []:
        p = f.get("properties") or {}
        if p.get("status") != "Actual" or p.get("messageType") == "Cancel" or not p.get("event"):
            continue
        out.append({"event": str(p["event"]), "severity": p.get("severity") or "Unknown",
                    "rank": RANK.get(p.get("severity"), 0),
                    "ends": _time(p.get("ends")) or _time(p.get("expires"))})
    out.sort(key=lambda a: -a["rank"])
    return out[:6]


def local(t, utc_offset):
    """An alert time as a plain local time at the forecast location."""
    if t is None:
        return None
    if t.tzinfo is not None:
        t = t.astimezone(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(seconds=utc_offset)
    return t


def demo():
    end = dt.datetime.now().replace(hour=12, minute=0, second=0, microsecond=0) + dt.timedelta(days=1)
    return [{"event": "Winter Storm Warning", "severity": "Severe", "rank": 3, "ends": end}]
