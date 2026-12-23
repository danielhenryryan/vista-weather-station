#!/usr/bin/python3
"""Plays the power-on animation while the Pi itself is still booting.

install.sh copies this to /usr/local/lib/vista/ and starts it from vista-splash.service, one of the
first things systemd runs: long before the network, and before the card is even writable. So it uses
nothing but the Python standard library, talks to the kernel's SPI and GPIO devices directly, and
only sends pictures that were drawn in advance (vista/splash.py, saved as boot_splash.bin).

It stops when Vista is ready to draw: Vista connects to the socket below, this lets go of the
display, says how far the animation had got, and closes the connection.

    boot_splash.py            play
    boot_splash.py --stop     ask a playing one to stop, and turn the display off
"""
import fcntl
import os
import select
import socket
import struct
import sys
import time

SOCKET = "\0vista-splash"                  # keep in step with vista/splash.py
FRAMES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "boot_splash.bin")
PIN_DC, PIN_RST = 25, 27                   # keep in step with vista/display.py
GIVE_UP = 180                              # seconds; then the display goes off
FRAME = 1024

# from <linux/spi/spidev.h> and <linux/gpio.h>
SPI_MODE, SPI_BITS, SPI_SPEED = 0x40016B01, 0x40016B03, 0x40046B04
GPIO_GET_LINE, GPIO_SET_VALUES = 0xC250B407, 0xC010B40F
GPIO_OUTPUT = 1 << 3


def line_request(pins, high):
    """struct gpio_v2_line_request: these pins as outputs, those in `high` starting high."""
    offsets = struct.pack("=64I", *(list(pins) + [0] * (64 - len(pins))))
    bits = sum(1 << i for i, p in enumerate(pins) if p in high)
    first = struct.pack("=IIQQ", 2, 0, bits, (1 << len(pins)) - 1)      # attribute 2: output values
    config = struct.pack("=QI20x", GPIO_OUTPUT, 1) + first + bytes(24 * 9)
    return offsets + b"vista-splash".ljust(32, b"\0") + config + struct.pack("=II20xi", len(pins), 0, 0)


class Oled:
    def __init__(self):
        self.spi = os.open("/dev/spidev0.0", os.O_RDWR)
        fcntl.ioctl(self.spi, SPI_MODE, struct.pack("=B", 0))
        fcntl.ioctl(self.spi, SPI_BITS, struct.pack("=B", 8))
        fcntl.ioctl(self.spi, SPI_SPEED, struct.pack("=I", 2000000))
        chip = os.open("/dev/gpiochip0", os.O_RDWR)
        try:
            got = fcntl.ioctl(chip, GPIO_GET_LINE, line_request((PIN_DC, PIN_RST), (PIN_RST,)))
        finally:
            os.close(chip)
        self.pins = struct.unpack("=i", got[-4:])[0]
        self.sent = [None] * 8

    def _pin(self, index, on):
        fcntl.ioctl(self.pins, GPIO_SET_VALUES, struct.pack("=QQ", on << index, 1 << index))

    def cmd(self, data):
        self._pin(0, 0)
        os.write(self.spi, data)

    def start(self, init, frame):
        for on, wait in ((1, 0.01), (0, 0.01), (1, 0.05)):
            self._pin(1, on)
            time.sleep(wait)
        self.cmd(b"\xAE" + init)
        self.show(frame)                   # fill the memory first: it holds noise after power-on
        self.cmd(b"\xAF")

    def show(self, frame):
        for p in range(8):
            page = frame[p * 128:(p + 1) * 128]
            if page != self.sent[p]:
                self.cmd(bytes((0xB0 | p, 0x00, 0x10)))
                self._pin(0, 1)
                os.write(self.spi, page)
                self.sent[p] = page

    def close(self):
        os.close(self.pins)
        os.close(self.spi)


def load(path):
    with open(path, "rb") as f:
        name, fps, init = f.readline().split()
        data = f.read()
    if name != b"VISTA-SPLASH" or not data or len(data) % FRAME:
        raise ValueError("not an animation file: " + path)
    return int(fps), bytes.fromhex(init.decode()), [data[i:i + FRAME] for i in range(0, len(data), FRAME)]


def open_oled():
    """The SPI driver can take a moment to appear this early."""
    for _ in range(200):
        try:
            return Oled()
        except FileNotFoundError:
            time.sleep(0.05)
    return Oled()


def play():
    fps, init, frames = load(FRAMES)
    ear = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    ear.bind(SOCKET)
    ear.listen(1)
    oled = open_oled()                     # fails with "busy" if Vista already has the display: fine
    oled.start(init, frames[0])
    began = time.monotonic()
    n = 0
    while True:
        t = time.monotonic() - began
        n = max(n + 1, int(t * fps))       # skip frames when the Pi is busy, never run slow
        wait = max(0.0, n / fps - t)
        if select.select([ear], [], [], wait)[0]:
            caller, _ = ear.accept()
            ear.close()
            oled.close()
            try:
                caller.sendall(b"%.3f" % (time.monotonic() - began))
            finally:
                caller.close()
            return
        if t > GIVE_UP:                    # Vista never came: do not burn a picture into the OLED
            oled.cmd(b"\xAE")
            oled.close()
            return
        oled.show(frames[n % len(frames)])


def stop():
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(3)
        try:
            s.connect(SOCKET)
        except OSError:
            return                         # not playing
        while s.recv(64):
            pass
    oled = Oled()
    oled.cmd(b"\xAE")
    oled.close()


if __name__ == "__main__":
    stop() if "--stop" in sys.argv[1:] else play()
