"""Phone-friendly settings page and its small JSON API."""
import ipaddress
import logging
import threading
import time

from flask import Flask, Response, jsonify, render_template, request

from . import config, update, weather, wifi


def known_host(host):
    """True for the names this station really has: its host name, with or without .local, or a plain
    IP address. Another web site can point its own name at this address (DNS rebinding) and would
    then count as this page in the browser; its requests still carry its own name, so refuse them."""
    host = host.strip().lower()
    name = host[1:].partition("]")[0] if host.startswith("[") else host.partition(":")[0].rstrip(".")
    local = wifi.hostname().lower()                       # e.g. vista.local
    if name in (local, local[:-len(".local")], "localhost"):
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


def create(app):
    web = Flask(__name__)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    web.config["MAX_CONTENT_LENGTH"] = 64 * 1024          # settings are tiny
    busy = threading.Lock()
    running = update.version()        # an update replaces VERSION a moment before the restart

    @web.before_request
    def check_host():
        if not known_host(request.headers.get("Host", "")):
            return Response("Open this page at http://%s, or at the address on the station's screen "
                            "(hold the middle button for 1 second).\n" % wifi.hostname(), 403, mimetype="text/plain")

    def body():
        # JSON-only bodies: a plain cross-site form cannot post to these routes
        if not request.is_json:
            return None
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else None

    def state():
        d = app.updater.data
        return {
            "config": config.get(),
            "all_screens": [{"id": s, "name": config.SCREEN_NAMES[s]} for s in config.ALL_SCREENS],
            "status": {
                "temp": round(d["temp"]) if d else None,
                "label": d["label"] if d else None,
                "updated_min": int((time.time() - d["fetched"]) / 60) if d else None,
                "error": app.updater.error,
                "wifi": wifi.current(), "ip": wifi.ip(), "setup": app.setup,
                "sensor": app.indoor is not None, "screen": app.display.hw, "paused": app.paused,
                "speaker": app.sound.hw,
                "alert": (app._alerts(config.get(), d) or [{}])[0].get("event"),
                "version": update.version(), "running": running, "update_offer": app.offer[0] if app.offer else None,
                "update_failed": update.failed(),
            },
        }

    @web.get("/")
    def index():
        return render_template("index.html", host=wifi.hostname().lower(), running=running)

    @web.get("/manifest.webmanifest")
    def manifest():
        """What a phone needs to keep this page on its Home Screen as an app."""
        r = jsonify(name=config.NAME, short_name="Vista", id="/", start_url="/", scope="/", display="standalone",
                    background_color="#000000", theme_color="#000000",
                    icons=[{"src": "/static/icon-%d.png" % n, "sizes": "%dx%d" % (n, n), "type": "image/png"}
                           for n in (192, 512)])
        r.mimetype = "application/manifest+json"
        return r

    @web.get("/api/state")
    def get_state():
        return jsonify(state())

    @web.post("/api/config")
    def set_config():
        data = body()
        if data is None:
            return jsonify(error="JSON body expected"), 400
        config.update(data)
        return jsonify(state())

    @web.get("/screen.png")
    def screen():
        r = Response(app.display.png(), mimetype="image/png")
        r.headers["Cache-Control"] = "no-store"
        return r

    @web.post("/api/button")
    def button():
        data = body() or {}
        if data.get("name") not in ("left", "select", "right"):
            return jsonify(error="unknown button"), 400
        app.press(data["name"], float(data.get("held") or 0))
        return jsonify(ok=True)

    @web.get("/api/geocode")
    def geocode():
        q = (request.args.get("q") or "").strip()[:60]
        if len(q) < 2:
            return jsonify(results=[])
        try:
            return jsonify(results=weather.geocode(q))
        except Exception as e:
            return jsonify(results=[], error=str(e)[:100])

    @web.post("/api/refresh")
    def refresh():
        if body() is None:
            return jsonify(error="JSON body expected"), 400
        app.updater.refresh()
        return jsonify(ok=True)

    @web.post("/api/sound")
    def sound_test():
        if body() is None:
            return jsonify(error="JSON body expected"), 400
        app.sound.chime()
        return jsonify(ok=True, speaker=app.sound.hw)

    @web.post("/api/update/check")
    def check_update():
        """Ask GitHub for the latest release; if it is newer, download and test it, then offer it."""
        if body() is None:
            return jsonify(error="JSON body expected"), 400
        if not busy.acquire(blocking=False):
            return jsonify(error="Another update is being checked"), 409
        try:
            found = update.check()
            if not found or not found["newer"]:
                return jsonify(ok=True, newer=False, version=found["version"] if found else None)
            version = update.fetch(found["zip"])
        except update.UpdateError as e:
            return jsonify(error=str(e)), 400
        except Exception as e:
            return jsonify(error=weather._explain(e)[:80]), 502
        finally:
            busy.release()
        app.offer_update(version)
        return jsonify(ok=True, newer=True, version=version)

    @web.get("/api/wifi")
    def wifi_list():
        # scanning is unreliable while the hotspot is up, so reuse the list taken just before it started
        nets = app.networks if app.setup else (wifi.scan() or app.networks)
        return jsonify(networks=nets, current=wifi.current(), setup=app.setup)

    @web.post("/api/wifi")
    def wifi_join():
        data = body() or {}
        ssid, pw = str(data.get("ssid") or "")[:32], str(data.get("password") or "")[:63]
        if not ssid or (pw and len(pw) < 8):
            return jsonify(error="Need a network name, and a password of 8+ characters if it has one"), 400
        if app.joining:
            return jsonify(error="Already joining a network. Watch the screen."), 409
        was_setup = app.setup
        threading.Thread(target=app.join, args=(ssid, pw), daemon=True).start()
        return jsonify(ok=True, setup=was_setup, host=wifi.hostname())

    return web


def serve(app, port):
    web = create(app)
    for p in (port, 8080):
        try:
            web.run(host="0.0.0.0", port=p, threaded=True, use_reloader=False)
            return
        except (PermissionError, OSError) as e:
            print("Web page could not use port %d (%s)" % (p, e))
