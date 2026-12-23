"""SSD1309 128x64 OLED over 4-wire SPI. Falls back to an in-memory screen off the Pi."""
import io
import threading
import time

from PIL import Image

W, H = 128, 64
PIN_DC, PIN_RST = 25, 27          # BCM numbers; CS is CE0 (GPIO8)

INIT = bytes([
    0xD5, 0x80,        # clock divide
    0xA8, 0x3F,        # multiplex 64
    0xD3, 0x00,        # no display offset
    0x40,              # start line 0
    0x20, 0x02,        # page addressing mode
    0xA1,              # segment remap (column 127 = SEG0)
    0xC8,              # COM scan direction remapped
    0xDA, 0x12,        # COM pins
    0xD9, 0x22,        # pre-charge
    0xDB, 0x34,        # VCOMH deselect
    0xA4,              # follow RAM
    0xA6,              # normal (not inverted)
])


def pack(image, flip=False):
    """The 8 pages of display memory for a 128x64 mode '1' image: 8 rows per page, bit 0 = top row."""
    if flip:
        image = image.rotate(180)
    # after ROTATE_270 (clockwise 90) each column is one 8-byte row, running from the old bottom
    # (MSB of byte 0) to the old top, so byte p of every row belongs to page 7-p
    px = image.transpose(Image.Transpose.ROTATE_270).tobytes()
    return [px[7 - p::8] for p in range(8)]


class Display:
    def __init__(self, flip=False, lit=False):
        """lit: the boot animation is already on the screen, so carry on without a blank moment."""
        self.flip = flip
        self.frame = Image.new("1", (W, H), 0)   # last picture shown (also served to the web page)
        self._sent = None
        self._contrast = None
        self._on = True
        self._lock = threading.Lock()
        self.hw = False
        try:
            import spidev
            from gpiozero import OutputDevice
            self._dc = OutputDevice(PIN_DC)
            self._rst = OutputDevice(PIN_RST, initial_value=True)
            self._spi = spidev.SpiDev()
            self._spi.open(0, 0)
            self._spi.max_speed_hz = 2_000_000    # plenty for 1 KB frames, and tolerant of long jumper wires
            self._spi.mode = 0
            if lit:
                self._cmd(*INIT)
                self._cmd(0xAF)
            else:
                self._init()
            self.hw = True
        except Exception as e:
            print("OLED not available (%s) - running without a screen" % e)

    # --- low level ---
    def _cmd(self, *b):
        self._dc.off()
        self._spi.writebytes(list(b))

    def _init(self):
        self._rst.on(); time.sleep(0.05)
        self._rst.off(); time.sleep(0.05)
        self._rst.on(); time.sleep(0.1)
        self._cmd(0xAE)              # display off
        self._cmd(*INIT)
        self._cmd(0x81, 0xC8)        # contrast
        for p in range(8):           # the RAM holds noise after power-on: blank it before lighting up
            self._cmd(0xB0 | p, 0x00, 0x10)
            self._dc.on()
            self._spi.writebytes2(bytes(W))
        self._sent = [bytes(W)] * 8
        self._cmd(0xAF)              # display on

    # --- public ---
    def contrast(self, value):
        value = max(0, min(255, int(value)))
        if value != self._contrast:
            self._contrast = value
            if self.hw:
                with self._lock:
                    self._cmd(0x81, value)

    def power(self, on):
        if on != self._on:
            self._on = on
            if self.hw:
                with self._lock:
                    self._cmd(0xAF if on else 0xAE)

    def show(self, image, settled=None):
        """Send a 128x64 mode '1' image. Only changed pages are written.
        In the middle of a transition, settled is the picture it leads to: the web page shows that."""
        self.frame = settled or image
        if not self.hw:
            return
        pages = pack(image, self.flip)
        with self._lock:
            for p in range(8):
                if self._sent is not None and self._sent[p] == pages[p]:
                    continue
                self._cmd(0xB0 | p, 0x00, 0x10)   # page, column 0
                self._dc.on()
                self._spi.writebytes2(pages[p])
            self._sent = pages

    def png(self, scale=1):
        img = self.frame.convert("L")
        if scale > 1:
            img = img.resize((W * scale, H * scale), Image.NEAREST)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return buf.getvalue()

    def close(self):
        if self.hw:
            self.hw = False
            try:
                with self._lock:
                    self._cmd(0xAE)
                    self._spi.close()
            except Exception:
                pass


def _selftest():
    """Check the page packing against a slow, obvious version."""
    import random
    img = Image.new("1", (W, H), 0)
    for _ in range(900):
        img.putpixel((random.randrange(W), random.randrange(H)), 1)
    pages = pack(img)
    flipped = pack(img, flip=True)
    for x in range(W):
        for p in range(8):
            want = sum((1 << b) for b in range(8) if img.getpixel((x, p * 8 + b)))
            assert pages[p][x] == want, (x, p)
            assert flipped[7 - p][W - 1 - x] == int("{:08b}".format(want)[::-1], 2), (x, p)
    return True
