"""Bench check, one part at a time. Stop the service first:  sudo systemctl stop vista

    python3 tools/hardware_test.py            OLED, then buttons (the usual check)
    python3 tools/hardware_test.py oled       OLED test patterns only
    python3 tools/hardware_test.py buttons    buttons only (works with no OLED wired)
    python3 tools/hardware_test.py speaker    three clicks, a beep and the alert chime
    python3 tools/hardware_test.py weather    one live weather fetch (needs internet)
    python3 tools/hardware_test.py wifi       what NetworkManager reports (changes nothing)

Ctrl-C to quit.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def test_oled():
    from PIL import Image, ImageDraw

    from vista import config, screens
    from vista.display import H, W, Display

    if not os.path.exists("/dev/spidev0.0"):
        sys.exit("SPI is off: /dev/spidev0.0 is missing. Run:  sudo raspi-config nonint do_spi 0")
    d = Display(flip=config.get()["flip"])
    if not d.hw:
        sys.exit("The OLED driver could not start (reason printed above).")
    print("The Pi cannot tell whether the OLED is listening, so judge by the screen itself.")

    print("1/3  every pixel on for 3 s   - an evenly lit rectangle, no dark rows or columns")
    d.show(Image.new("1", (W, H), 1))
    time.sleep(3)

    print("2/3  checkerboard for 3 s     - crisp 8-pixel squares, no smearing or shifted bands")
    im = Image.new("1", (W, H), 0)
    dr = ImageDraw.Draw(im)
    for y in range(0, H, 8):
        for x in range(0, W, 8):
            if (x + y) // 8 % 2:
                dr.rectangle([x, y, x + 7, y + 7], fill=1)
    d.show(im)
    time.sleep(3)

    print("3/3  border, a dot in the TOP-LEFT corner and readable text (stays on)")
    im = screens.message("OLED OK", ["top-left dot, full border", "press each button"])
    dr = ImageDraw.Draw(im)
    dr.rectangle([0, 0, W - 1, H - 1], outline=1)
    dr.rectangle([2, 2, 5, 5], fill=1)
    d.show(im)
    print()
    print("Nothing lit at all?  Check VCC (pin 1), GND (pin 6), then CS (24), DC (22), RST (13).")
    print("Lit but garbage?     Check DIN (pin 19) and CLK (pin 23), and shorten the wires.")
    print("Upside down?         Change \"flip\" in ~/.config/vista/config.json, then restart Vista.")
    print("Mirrored text?       Tell Claude - that needs a one-line driver change.")
    return d


def test_buttons():
    from gpiozero import Button

    from vista import buttons

    made = {}
    for name, pin in buttons.PINS.items():
        made[name] = Button(pin, pull_up=True, bounce_time=0.03)
    time.sleep(0.2)
    print()
    for name, b in made.items():
        if b.is_pressed:
            print("WARNING: '%s' (GPIO%d) reads pressed with nothing touched. On a 6x6 tact switch use"
                  " two legs on OPPOSITE corners." % (name, buttons.PINS[name]))
    print("Press left, select and right one at a time. Each press should print exactly one line pair.")
    for name, b in made.items():
        b.when_pressed = lambda n=name: print("  %-6s down" % n)
        b.when_released = lambda n=name: print("  %-6s up" % n)
    return made


def test_speaker():
    from vista import sound

    s = sound.Sound()
    if not s.hw:
        sys.exit("The speaker output could not start (reason printed above).")
    print("Speaker output on GPIO%d (pin 32). The Pi cannot tell whether a speaker is fitted." % sound.PIN)
    print("1/3  three button clicks")
    for _ in range(3):
        s.click()
        s.wait()
        time.sleep(0.4)
    print("2/3  the two-note beep (an update is waiting)")
    s.beep()
    s.wait()
    time.sleep(0.5)
    print("3/3  the alert chime, three times")
    s.chime()
    s.wait()
    print("Silent?  Check the transistor wiring at the top of vista/sound.py. Too quiet? Swap 100 ohm for 47 ohm.")


def test_weather():
    from vista import config, weather

    cfg = config.get()
    print("Fetching weather for %s ..." % cfg["location"]["name"])
    d = weather.fetch(cfg)
    print("OK: %d degrees, %s, wind %d %s, %d hourly and %d daily entries"
          % (round(d["temp"]), d["label"], round(d["wind"]), d["wind_unit"], len(d["hourly"]), len(d["daily"])))
    print("Local time there:", weather.local_now(d).strftime("%Y-%m-%d %H:%M"))


def test_wifi():
    from vista import wifi

    if not wifi.HAVE_NM:
        sys.exit("nmcli not found: this needs Raspberry Pi OS Bookworm or newer (NetworkManager).")
    code, out = wifi._run(["-t", "-f", "RUNNING", "general"], sudo=True)
    print("sudo nmcli without a password:", "OK" if code == 0 else "FAILED (%s) - run install.sh" % out)
    print("Connected:", wifi.connected(), "| network:", wifi.current(), "| address:", wifi.ip())
    print("Saved networks:", ", ".join(wifi.saved()) or "none")
    print("In range:")
    for n in wifi.scan():
        print("  %3d%%  %s%s" % (n["signal"], n["ssid"], "" if n["secure"] else "  (open)"))
    print("The setup hotspot itself is tested from the station: hold the middle button 4 s.")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what not in ("all", "oled", "buttons", "speaker", "weather", "wifi"):
        sys.exit(__doc__)
    if what == "weather":
        test_weather()
        sys.exit(0)
    if what == "speaker":
        test_speaker()
        sys.exit(0)
    if what == "wifi":
        test_wifi()
        sys.exit(0)
    keep = []
    if what in ("all", "oled"):
        keep.append(test_oled())
    if what in ("all", "buttons"):
        keep.append(test_buttons())
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        if what in ("all", "oled"):
            keep[0].close()
