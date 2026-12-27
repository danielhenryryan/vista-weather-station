"""Main loop: picks the screen, handles buttons, night dimming and Wi-Fi setup."""
import datetime as dt
import os
import signal
import threading
import time
import traceback

from PIL import Image

from . import alerts, buttons, config, lightning, screens, sensors, sound, splash, transition, update, weather, wifi
from .display import Display, H, W

SHIFT = [(0, 0), (1, 0), (1, 1), (0, 1)]     # slow 1-pixel drift to spread OLED wear
BOOT_SECONDS = 45                            # how long the power-on animation may wait for the weather


class App:
    def __init__(self, demo=False):
        self.demo = demo
        cfg = config.get()
        played = splash.take_over()    # seconds the boot animation has been on, None if it is not running
        self.display = Display(flip=cfg["flip"], lit=played is not None)
        self.born = time.monotonic()
        self.boot_from = self.born - (played or 0)      # so the animation carries on where it was
        self.poke = threading.Event()  # something happened: redraw now, and cut a transition short
        self.key = None                # what the last frame was showing; a new key gets a transition
        self.way = transition.NEXT     # which way the next change of screen moves
        self.updater = weather.Updater(config.get, use_demo=demo)
        self.sound = sound.Sound()
        self.lightning = lightning.Tracker(config.get, self._storm_wanted, self._thunder, use_demo=demo)
        self._was_close = 0.0          # when lightning was last close by; 0 = not lately
        self.offer = None              # (version, until): a downloaded update waiting for the middle button
        self.restart = False           # leave the main loop so the service starts the new version
        self._chimed = set()           # urgent alerts already announced
        self._night_now = False
        self.idx = 0
        self.last_switch = time.monotonic()
        self.hold_until = 0.0          # auto-rotate is paused until then
        self.paused = False            # paused with the middle button
        self.overlay = None            # (image, until)
        self.wake_until = 0.0
        self.setup = False             # showing the Wi-Fi setup hotspot
        self.setup_note = ""
        self.networks = []
        self.joining = False
        self.setup_auto = False        # hotspot came up by itself (no network at power-on)
        self.indoor = None
        self._last_cfg = cfg

    # ------------------------------------------------------------ input
    def down(self, name):
        """A real button went down (not a tap on the web page)."""
        if config.get()["sound"]["clicks"]:
            self.sound.click()

    def press_physical(self, name, held=0.0):
        self.press(name, held, physical=True)

    def press(self, name, held=0.0, physical=False):
        now = time.monotonic()
        self.wake_until = now + 30
        if self.offer:                  # an update is waiting: only a real button press decides
            if not physical:
                return
            if name == "select" and now < self.offer[1]:
                self._install()
            else:
                self.offer = None
                update.discard()
                self.flash(screens.message("Update", ["", "Cancelled"]), 3)
            return
        cfg = config.get()
        n = max(1, len(self._names(cfg, self.updater.data)))
        if name in ("left", "right"):
            self.idx = (self.idx + (1 if name == "right" else -1)) % n
            self.way = transition.NEXT if name == "right" else transition.BACK
            self.last_switch = now
            self.hold_until = now + 30
            self.overlay = None
            self.poke.set()
        elif name == "select":
            if held >= 4:
                threading.Thread(target=self.start_setup, daemon=True).start()
            elif held >= 0.8:
                self.flash(self.info_screen(), 8)
            else:
                self.paused = not self.paused
                self.last_switch = now
                self.flash(screens.message(config.NAME, ["", "Holding this screen" if self.paused else "Cycling screens"]), 1.5)

    # ------------------------------------------------------------ alerts
    def _alerts(self, cfg, data):
        """Alerts that are still in force, most severe first."""
        if not data or not cfg["alerts"]:
            return []
        now = weather.local_now(data)
        out = []
        for a in data.get("alerts") or []:
            end = alerts.local(a.get("ends"), data.get("utc_offset", 0))
            if end is None or end > now:
                out.append(a)
        return out

    def _names(self, cfg, data):
        names = (["alert"] if self._alerts(cfg, data) else []) + cfg["screens"]
        if "storm" in names and len(names) > 1 and cfg["storm_when"] == "active":
            s = self.lightning.summary()        # hide the storm screen while there is nothing on it
            if not (s["dots"] or weather.thunder_at(data)):
                names.remove("storm")
        return names

    def _announce(self, cfg, data):
        """Jump to the alert screen, and chime, the first time an urgent alert shows up."""
        urgent = {a["event"] for a in self._alerts(cfg, data) if a["rank"] >= alerts.URGENT}
        new = urgent - self._chimed
        self._chimed = urgent
        if not new:
            return
        mono = time.monotonic()
        self.idx, self.last_switch, self.hold_until = 0, mono, mono + 30
        self.wake_until = mono + 120
        if cfg["sound"]["chime"] and (cfg["sound"]["night"] or not self._night_now):
            self.sound.chime()

    # ------------------------------------------------------------ lightning
    def _storm_wanted(self):
        cfg = config.get()
        return "storm" in cfg["screens"] or cfg["sound"]["lightning"]

    def _thunder(self):
        """The hour thunderstorms are first forecast, within the next six, or None."""
        return weather.thunder_at(self.updater.data)

    def _lightning_near(self, cfg, names):
        """Jump to the storm screen, and chime if asked to, when lightning first comes close."""
        mono = time.monotonic()
        if not self.lightning.summary()["close"]:
            if self._was_close and mono - self._was_close > 1800:      # a new storm can announce itself
                self._was_close = 0.0
            return
        first, self._was_close = not self._was_close, mono
        if not first:
            return
        self.wake_until = mono + 120
        if "storm" in names:
            self.idx, self.last_switch, self.hold_until = names.index("storm"), mono, mono + 30
        if cfg["sound"]["lightning"] and (cfg["sound"]["night"] or not self._night_now):
            self.sound.chime()

    # ------------------------------------------------------------ updates
    def offer_update(self, version):
        self.offer = (version, time.monotonic() + 120)
        self.wake_until = time.monotonic() + 120
        if config.get()["sound"]["clicks"]:
            self.sound.beep()

    def _install(self):
        version = self.offer[0]
        self.offer = None
        try:
            update.install()
        except Exception as e:
            traceback.print_exc()
            self.flash(screens.message("Update", ["Could not install", str(e)[:26]]), 8)
            return
        self.flash(screens.message("Update", ["Installing " + version[:14], "", "Restarting..."]), 30)
        self.restart = True

    def flash(self, image, seconds):
        self.overlay = (image, time.monotonic() + seconds)
        self.poke.set()

    def info_screen(self):
        d = self.updater.data
        age = "%d min ago" % ((time.time() - d["fetched"]) / 60) if d else "no data yet"
        lines = [wifi.current() or "No Wi-Fi", "http://%s" % (wifi.ip() or "?")]
        host = wifi.hostname()
        if screens.fits(host):
            lines += [host, "Updated " + age]
        else:                               # a long name takes two lines; the age is on the web page too
            cut = host.rfind("-", 0, len(host) - 6) + 1 or len(host) // 2
            lines += [host[:cut], host[cut:]]
        return screens.message(config.NAME, lines)

    # ------------------------------------------------------------ wifi
    def start_setup(self, note="", auto=False):
        self.networks = wifi.scan() or self.networks
        ok, out = wifi.hotspot_start(keep_password=bool(note))      # a note means a join just failed
        self.setup, self.setup_note, self.setup_auto = ok, note, auto
        if not ok:
            self.flash(screens.message("Wi-Fi", ["Could not start", "setup hotspot", out[:22]]), 8)
        self._setup_run = run = getattr(self, "_setup_run", 0) + 1
        threading.Thread(target=self._setup_log, args=(run, ok, out), daemon=True).start()

    def _setup_log(self, run, ok, out):
        """Keep a Wi-Fi log on the card while the hotspot is up: nobody can SSH in to look then."""
        path = os.path.join(update.ROOT, "wifi-debug.log")
        if not ok:
            wifi.save_log(path, "hotspot did not start: " + out[:200])
            return
        last = 0
        for at in (5, 30, 60, 120, 240, 480):      # seconds after the hotspot came up
            time.sleep(at - last)
            last = at
            if run != self._setup_run or not self.setup:
                return
            wifi.save_log(path, "hotspot up for %d s" % at)

    def join(self, ssid, password):
        self.joining = True
        log = os.path.join(update.ROOT, "wifi-debug.log")
        try:
            self.flash(screens.message("Wi-Fi", ["Joining", ssid[:22], "", "This takes a minute"]), 240)
            time.sleep(1.5)                 # let the phone receive the reply before the hotspot goes away
            if self.setup:
                wifi.save_log(log, "about to join a network")
            self.setup = False
            try:
                ok, why, out = wifi.join(ssid, password)
            except Exception as e:          # never leave "Joining" on the screen
                traceback.print_exc()
                ok, why, out = False, "Could not join", repr(e)
            wifi.save_log(log, "join %s: %s" % ("worked" if ok else "FAILED (" + why + ")", out))
            if ok:
                self.flash(screens.message("Wi-Fi joined", [ssid[:22], "Settings page:",
                                                            "http://%s" % (wifi.ip() or "?")]), 30)
                self.updater.refresh()
            elif wifi.connected():          # back on the network it already knew
                self.flash(screens.message("Wi-Fi", [why, "Still on", (wifi.current() or "")[:22],
                                                     "http://%s" % (wifi.ip() or "?")]), 30)
            else:
                self.flash(screens.message("Wi-Fi", ["", why, ssid[:22]]), 8)
                self.start_setup(why + " Try again.")
        finally:
            self.joining = False

    def _net_watch(self):
        if self.demo or not wifi.HAVE_NM:
            return
        for _ in range(45):                 # give the saved network time to come up
            if wifi.connected():
                return
            time.sleep(1)
        self.start_setup(auto=True)
        # After a power cut the router can take minutes longer to boot than the Pi. While the
        # hotspot that started by itself is up, keep looking for a network we already know.
        while True:
            time.sleep(120)
            if not (self.setup and self.setup_auto) or self.joining:
                continue
            try:
                if wifi.rejoin_saved():
                    self.setup = False
                    self.updater.refresh()
            except Exception:
                traceback.print_exc()

    # ------------------------------------------------------------ drawing
    def _night(self, cfg, now):
        n = cfg["night"]
        if not n["enabled"]:
            return False
        cur = now.strftime("%H:%M")
        return (n["start"] <= cur < n["end"]) if n["start"] < n["end"] else (cur >= n["start"] or cur < n["end"])

    def frame(self, cfg):
        """The picture for this moment. Also sets self.key, which names what it shows."""
        mono = time.monotonic()
        self.key = "offer"
        if self.offer:
            if mono < self.offer[1]:
                return screens.message("Update", ["Install version " + self.offer[0][:10] + "?", "",
                                                  "Middle button = install", "Left or right = cancel"])
            self.offer = None
            update.discard()
        if self.overlay and mono < self.overlay[1]:
            self.key = "overlay"
            return self.overlay[0]
        self.overlay = None
        self.key = "setup"
        if self.setup:
            lines = ["Join Wi-Fi: " + wifi.AP_SSID, "Password: " + wifi.AP_PASS, "then open on your phone",
                     "http://" + wifi.AP_ADDR]
            if self.setup_note and int(mono / 4) % 2:
                lines = ["", self.setup_note[:26], "", ""]
            return screens.message("Wi-Fi setup", lines)
        data = self.updater.data
        if not data:
            if mono - self.born < BOOT_SECONDS:     # Wi-Fi and the first forecast take a while
                self.key = "boot"
                return splash.draw(mono - self.boot_from)
            self.key = "waiting"
            err = self.updater.error
            return screens.message(config.NAME, ["Getting the weather...", "", (err or "")[:26], (err or "")[26:52]])
        self._announce(cfg, data)
        names = self._names(cfg, data)
        if self._storm_wanted():
            self._lightning_near(cfg, names)
        if cfg["rotate"] and not self.paused and mono >= self.hold_until and \
                mono - self.last_switch >= cfg["rotate_seconds"]:
            self.idx += 1
            self.last_switch = mono
            self.way = transition.NEXT
        self.idx %= len(names)
        self.key = names[self.idx]
        try:
            ctx = {"indoor": self.indoor, "alerts": self._alerts(cfg, data), "tick": mono // 5}
            if names[self.idx] == "storm":
                ctx["lightning"] = self.lightning.summary()
            if self.key == "alert" and ctx["alerts"]:       # it pages through several alerts
                self.key += str(int(ctx["tick"]) % len(ctx["alerts"]))
            return screens.render(names[self.idx], data, cfg, ctx)
        except Exception as e:              # one bad screen must not take the whole station down
            traceback.print_exc()
            return screens.message(config.NAME, ["Screen '%s' failed:" % names[self.idx], str(e)[:26]])

    def _show(self, img, settled=None):
        dx, dy = SHIFT[int(time.time() // 180) % 4]
        if dx or dy:
            moved = Image.new("1", (W, H), 0)
            moved.paste(img, (dx, dy))
            img = moved
        self.display.show(img, settled)

    def _glide(self, old, new, way):
        """Move from one picture to the next. Returns the picture left on the screen: the new one,
        or a halfway one when a button press cut in, for the next transition to start from."""
        began = time.monotonic()
        img = old
        while True:
            now = time.monotonic()
            t = (now - began) / transition.SECONDS
            if t >= 1:
                self._show(new)
                return new
            if self.poke.is_set():
                return img
            img = transition.blend(old, new, t, way)
            self._show(img, settled=new)
            time.sleep(max(0.001, 1 / 60 - (time.monotonic() - now)))

    def run(self):
        def stop(*_):                       # systemctl stop / shutdown: leave through `finally`
            raise SystemExit(0)
        try:
            signal.signal(signal.SIGTERM, stop)
        except ValueError:                  # not on the main thread
            pass
        self.updater.start()
        self.lightning.start()
        self._buttons = buttons.start(self.press_physical, self.down)
        threading.Thread(target=self._net_watch, daemon=True).start()
        last_bytes, last_sensor, started = None, 0.0, time.monotonic()
        shown, shown_key = None, None       # the picture on the screen, and its key
        try:
            while True:
                self.poke.clear()
                cfg = config.get()
                if cfg["location"] != self._last_cfg["location"] or cfg["units"] != self._last_cfg["units"]:
                    self.updater.refresh()
                if cfg["location"] != self._last_cfg["location"] or \
                        ("storm" in cfg["screens"]) != ("storm" in self._last_cfg["screens"]):
                    self.lightning.refresh()
                if self.display.flip != cfg["flip"]:
                    self.display.flip = cfg["flip"]
                    last_bytes = None           # redraw now, not at the next change
                self._last_cfg = cfg
                mono = time.monotonic()
                if mono - last_sensor > 60:
                    last_sensor = mono
                    try:
                        self.indoor = sensors.read_indoor()
                    except Exception:
                        self.indoor = None
                if update.pending() and mono - started > 45:
                    update.confirm()            # the new version has run long enough: keep it
                # the local time is only known once there is weather
                self._night_now = bool(self.updater.data) and self._night(cfg, weather.local_now(self.updater.data))
                night = self._night_now and mono > self.wake_until and not self.setup
                dark = night and cfg["night"]["mode"] == "off"
                self.display.power(not dark)
                self.display.contrast(1 if night else cfg["brightness"])
                img = self.frame(cfg)
                key = self.key
                if shown is not None and key != shown_key and not dark:
                    way = transition.way(shown_key, key, self.way)
                    shown = self._glide(shown, img, way)
                    last_bytes = None           # settle on the exact current picture next time round
                else:
                    b = (img.tobytes(), int(time.time() // 180))
                    if b != last_bytes:
                        last_bytes = b
                        self._show(img)
                    shown = img
                shown_key = key
                if self.poke.is_set():
                    continue
                if self.restart:
                    time.sleep(1.5)             # let "Restarting..." be seen
                    raise SystemExit(0)
                self.poke.wait(1 / splash.FPS if key == "boot" else 0.1)
        finally:
            self.display.close()
