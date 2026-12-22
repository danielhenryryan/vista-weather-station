"""Three push buttons, each wired from a GPIO pin to ground (internal pull-ups)."""
import time

PINS = {"left": 5, "select": 6, "right": 13}      # BCM numbers


def start(on_press, on_down=None):
    """on_press(name, held_seconds) is called when a button is released,
    on_down(name) the moment it goes down."""
    try:
        from gpiozero import Button
    except Exception as e:
        print("Buttons not available (%s)" % e)
        return []
    made = []
    for name, pin in PINS.items():
        try:
            b = Button(pin, pull_up=True, bounce_time=0.03)
        except Exception as e:
            print("Button %s not available (%s)" % (name, e))
            continue
        down = {"t": 0.0}

        def pressed(n=name, d=down):
            d["t"] = time.monotonic()
            if on_down:
                on_down(n)

        def released(n=name, d=down):
            held = time.monotonic() - d["t"] if d["t"] else 0.0
            d["t"] = 0.0      # a release with no press before it must not look like a long hold
            on_press(n, held)

        b.when_pressed, b.when_released = pressed, released
        made.append(b)
    return made
