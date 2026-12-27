# Vista weather station

Raspberry Pi Zero 2 W + Waveshare 2.42" OLED (SSD1309, 128x64) + three buttons.
Weather comes from Open-Meteo (free, no account or API key). Settings are changed from a phone.

The Storm Tracker screen maps lightning within 150 miles, with the station in the middle and north
up (always, or only while there is lightning or thunderstorms in the forecast: your choice on the
settings page), and says how far the nearest is and whether it is coming closer. The flashes come from NOAA's
GOES satellites (free, no account, the Americas only), are about a minute old, and are placed to
within about 5 miles, so treat it as a heads-up and not as a safety device. It uses about 50 MB of
data a day when the sky is quiet and up to 90 MB an hour while lightning is within 75 miles.

## 1. Flash the SD card

Raspberry Pi Imager -> **Raspberry Pi OS Lite (64-bit)**. In the settings (gear / "Edit settings"):

- Hostname: `vista` (any name works: wherever this page says `vista.local`, use `<your hostname>.local`;
  the station shows its own address when you hold the middle button for 1 s)
- Username + password
- Your Wi-Fi
- Enable SSH

## 2. Wire it

Pin numbers are the physical header pins. The OLED is used in its default 4-wire SPI mode.

| OLED pin | Pi pin | Pi name |
|---|---|---|
| VCC | 1 | 3.3V |
| GND | 6 | GND |
| DIN | 19 | GPIO10 (MOSI) |
| CLK | 23 | GPIO11 (SCLK) |
| CS | 24 | GPIO8 (CE0) |
| DC | 22 | GPIO25 |
| RST | 13 | GPIO27 |

| Button | Pi pin | Pi name | Other leg |
|---|---|---|---|
| Left | 29 | GPIO5 | GND |
| Middle | 31 | GPIO6 | GND |
| Right | 33 | GPIO13 | GND |
| Shared ground | 39 | GND | - |

No resistors: the Pi's internal pull-ups are used. On a 6x6 tact switch the two legs on the same
long side are the switched pair; if a button reads "always pressed", you used two legs that are
joined inside, so move one wire to the diagonal leg.

Optional speaker (a PC "motherboard" beeper) for button clicks and the alert chime. A GPIO pin
cannot drive a speaker coil directly, so it switches an NPN transistor (2N3904 or 2N2222):

| From | To |
|---|---|
| Pi pin 2 (5V) | 100 ohm resistor, then speaker + |
| Speaker - | transistor collector |
| Transistor emitter | Pi pin 34 (GND) |
| Pi pin 32 (GPIO12) | 1 k resistor, then transistor base |
| Transistor base | 10 k resistor to GND |
| Diode (1N4148 / 1N400x) | directly across the speaker, stripe on the speaker + side |

The 100 ohm resistor is required: it holds the current to about 45 mA (a bare 12 ohm coil would
draw about 400 mA). Use 47 ohm if it is too quiet. A piezo beeper (no reading on a multimeter's
ohms range) needs no transistor: pin 32, a 220 ohm to 1 k resistor, the speaker, pin 34.

Power: USB-C PD trigger board, V+ to pin 4 (5V) and V- to pin 14 (GND).

**Set the trigger board's three switches to 5 V first** (table printed on the board), plug in the
charger and confirm 5.0-5.2 V with a multimeter before connecting the Pi. Any higher setting, or
swapped polarity, destroys the Pi. Tape over the switches afterward.

## 3. Install

Copy this folder to the Pi and run the installer (from the computer, in the folder above this one):

    rsync -a --exclude .git vista-weather-station/ <user>@vista.local:~/vista/
    ssh <user>@vista.local
    cd ~/vista && bash install.sh

It installs the packages with apt, turns on SPI and starts a service that runs at every boot.
Run the same two commands again to update the Pi after changing the code.

The service runs fine with nothing wired: the settings page still works and shows the picture the
OLED would show, so on a breadboard you can add one part at a time.

Check the wiring one part at a time:

    sudo systemctl stop vista
    python3 tools/hardware_test.py            # OLED patterns, then buttons
    python3 tools/hardware_test.py buttons    # buttons only
    python3 tools/hardware_test.py speaker    # clicks, a beep and the alert chime
    python3 tools/hardware_test.py weather    # one live weather fetch
    python3 tools/hardware_test.py wifi       # what NetworkManager sees (changes nothing)
    sudo systemctl start vista

A picture that is upside down for your case: `"flip"` in `~/.config/vista/config.json` turns it
around (it is `true` by default). Restart Vista after changing it, and run `install.sh` again to
turn the power-on animation too.

The Pi cannot tell whether the OLED is connected (SPI is write-only here), so the test always
prints its messages: judge the OLED by the screen itself.

## 4. Use it

- Phone or computer on the same Wi-Fi: **http://vista.local** (or the IP shown on the info screen).
- Left / right buttons: previous / next screen.
- Middle button: tap = hold this screen or resume cycling. Hold 1 s = show Wi-Fi name and address.
  Hold 4 s = start Wi-Fi setup.

### Put it on an iPhone as an app

1. On the same Wi-Fi as the station, open **http://vista.local** in Safari. Use the name, not the
   number address: the icon always opens the address it was added from, and the number can change.
2. Tap **...**, then **Share**, then **Add to Home Screen**. Leave **Open as Web App** on, and tap **Add**.

It then opens full screen from its own icon. Like the page, it works only on the same Wi-Fi as the
station, and there is no offline copy: phones allow that only for HTTPS pages. For the same reason,
Chrome on Android may add a plain shortcut instead of an app.

### Power-on animation

A small weather scene plays while the Pi boots, and until the first forecast arrives. The screen
stays dark for the first few seconds after power is connected: nothing can draw before Linux itself
is running. `install.sh` sets up the early part (`vista-splash.service`), so a station first
installed before 1.3.0 needs `bash install.sh` run once, after updating. Until then the animation
starts with Vista itself.

### Weather alerts and sound

In the United States the station shows official National Weather Service alerts for its location.
An alert screen joins the front of the cycle while one is active, and a severe or extreme alert
jumps to that screen and sounds the chime once (not during quiet hours unless you allow it).
Alerts, the chime and button clicks each have a switch under SOUND & ALERTS on the settings page.
Outside the US there are no alerts; everything else works the same.

To hear the chime without waiting for a storm, run this on the Pi:

    curl -H 'Content-Type: application/json' -d '{}' http://localhost/api/sound

### Updates

Settings page -> UPDATE -> **CHECK FOR UPDATES** looks at the latest release of
https://github.com/danielhenryryan/vista-weather-station. A newer version is downloaded and tested
first; then the station asks on its screen and installs only when someone presses its middle
button. If the new version will not start, the previous one comes back by itself after a few
seconds. To install without a release, copy the folder over and run `install.sh` (section 3).

To publish an update: raise the number in `VERSION`, commit, push, then

    gh release create v$(cat VERSION) --generate-notes

An update replaces the code only. If a version needs new apt packages or a changed service, copy
the folder to the Pi and run `install.sh` again.

### Automatic security updates

`install.sh` also sets the Pi up to install Debian's security and stable fixes by itself, at night,
with nothing to press. After any update it restarts at 4:30 (the Pi's own clock; see `timedatectl`),
which takes about a minute. If it is unplugged at night it catches up after the next start.

This does not cover Raspberry Pi's own packages, such as the kernel and firmware, or Vista itself
(see Updates above). To bring everything up to date by hand, over SSH:

    sudo apt update && sudo apt full-upgrade -y && sudo reboot

To check on it:

    systemctl list-timers 'apt-daily*'                       # when it runs next
    sudo unattended-upgrade --dry-run --debug                # what it would do now
    cat /var/log/unattended-upgrades/unattended-upgrades.log # what it has done

A station first installed before 1.3.1 needs `bash install.sh` run once, after updating.

### Giving it away (new Wi-Fi)

If it cannot join a known network within about 45 seconds of power-on, it starts its own hotspot
and says so on the screen:

1. Join Wi-Fi **Vista-Setup**, with the password on the station's screen. It is a new random one
   each time setup starts, and stays the same if joining fails and you try again.
2. Open **http://10.42.0.1**.
3. Wi-Fi -> Look for networks -> pick one -> password -> Join. Set the location while you are there.

If the hotspot came up only because the router was slow (after a power cut, say), the station
checks every two minutes and goes back to its saved network by itself once it is in range.

If a phone will not join the hotspot, or the station will not join a network: unplug it, plug it
back in so it returns to its saved network, then run `bash tools/wifi_log.sh` over SSH. While the
hotspot is up the station saves the Wi-Fi log to `wifi-debug.log`, because the system log is kept
in memory and is lost at power-off.

## Files

    vista/app.py       main loop: screen cycling, buttons, night dimming, Wi-Fi setup
    vista/screens.py   one function per screen (128x64, 1-bit)
    vista/transition.py  the slide between screens
    vista/splash.py    the power-on animation
    vista/icons.py     weather icons and small glyphs
    vista/weather.py   Open-Meteo client, moon phase
    vista/display.py   SSD1309 SPI driver
    vista/buttons.py   GPIO buttons
    vista/wifi.py      NetworkManager helpers (hotspot, join)
    vista/web.py       settings page + JSON API  (templates/, static/)
    vista/sensors.py   hook for local sensors later
    vista/alerts.py    US National Weather Service alerts
    vista/sound.py     optional speaker: clicks and chime
    vista/update.py    updates with roll-back (tools/update_guard.sh runs before each start)
    tools/preview.py        draw all screens to a PNG on any computer (needs only Pillow + requests)
    tools/make_icons.py     redraw the Home Screen icons
    tools/hardware_test.py  bench check for the OLED, buttons, weather and Wi-Fi
    tools/boot_splash.py    plays the animation early in the boot (installed by install.sh)
    tools/setup_rtc.sh      optional DS3231 clock setup

Try it without a Pi: `python3 -m vista --demo --port 8080`, then open http://localhost:8080.

## Local sensors later

Fill in `read_indoor()` in `vista/sensors.py` to return `{"temp_c": ..., "humidity": ...}`, then
tick "At Home" on the settings page. I2C (pins 3 and 5) is free for a BME280 or SHT31.

## Real-time clock (optional)

Without one, the Pi only knows the time once it is online. A DS3231 module keeps it through power
cuts. Wire VCC to pin 17 (3.3V, not 5V), GND to pin 9, SDA to pin 3 and SCL to pin 5, then:

    bash tools/setup_rtc.sh
    sudo reboot

and follow the three check commands it prints. Nothing else changes; remove the module and the
station carries on as before.

## Notes

- Settings live in `~/.config/vista/config.json`.
- The OLED is protected from burn-in by cycling screens, a slow 1-pixel drift and night dimming.
- The settings page has no password. Keep it on a home network. Updates come only from this
  project's GitHub releases, and installing one needs a press of the real middle button.
- The page answers only to `<your hostname>.local` (or the bare hostname) and to IP addresses, so
  another web site cannot reach it through a visitor's browser.
- The first start uses a placeholder location (New York). Set yours under LOCATION.
- Fonts: DejaVu Sans (Bitstream Vera license) on the OLED, Silkscreen (SIL OFL) on the web page.
