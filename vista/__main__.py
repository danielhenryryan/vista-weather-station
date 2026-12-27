import argparse
import os
import threading

from .app import App
from . import web


def main():
    ap = argparse.ArgumentParser(description="Vista Weather Station")
    ap.add_argument("--demo", action="store_true", help="use built-in sample weather (no internet needed)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("VISTA_PORT", "80")))
    ap.add_argument("--version", action="store_true", help="print the version and exit")
    ap.add_argument("--selfcheck", action="store_true",
                    help="load everything and draw every screen without touching hardware, then exit")
    a = ap.parse_args()
    if a.version:
        from . import update
        print(update.version())
        return
    if a.selfcheck:
        return selfcheck()
    app = App(demo=a.demo)
    threading.Thread(target=web.serve, args=(app, a.port), daemon=True).start()
    app.run()


def selfcheck():
    """Used on a new version before it replaces the running one. Any exception fails the update."""
    from . import alerts, config, display, lightning, screens, sound, splash, transition, update, weather, wifi  # noqa: F401
    data = weather.demo()
    data["alerts"] = alerts.demo()
    for name in screens.SCREENS:
        im = screens.render(name, data, config.DEFAULTS, {"lightning": lightning.demo()})
        assert im.size == (display.W, display.H) and im.mode == "1", name
    assert display._selftest()
    for t in range(int(splash.LOOP)):
        assert splash.draw(t).size == (display.W, display.H)
    assert transition.blend(im, im, 0.5, transition.NEXT).size == (display.W, display.H)

    class Stub:
        pass
    web.create(Stub())
    print("selfcheck ok", update.version())


if __name__ == "__main__":
    main()
