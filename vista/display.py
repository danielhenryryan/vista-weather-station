"""SSD1309 128x64 OLED over 4-wire SPI. Falls back to an in-memory screen off the Pi."""
import io
import threading
import time

from PIL import Image

W, H = 128, 64
PIN_DC, PIN_RST = 25, 27          # BCM numbers; CS is CE0 (GPIO8)


class Display:
    def __init__(self, flip=False):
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
        self._cmd(0xD5, 0x80)        # clock divide
        self._cmd(0xA8, 0x3F)        # multiplex 64
        self._cmd(0xD3, 0x00)        # no display offset
        self._cmd(0x40)              # start line 0
        self._cmd(0x20, 0x02)        # page addressing mode
        self._cmd(0xA1)              # segment remap (column 127 = SEG0)
        self._cmd(0xC8)              # COM scan direction remapped
        self._cmd(0xDA, 0x12)        # COM pins
        self._cmd(0x81, 0xC8)        # contrast
        self._cmd(0xD9, 0x22)        # pre-charge
        self._cmd(0xDB, 0x34)        # VCOMH deselect
        self._cmd(0xA4)              # follow RAM
        self._cmd(0xA6)              # normal (not inverted)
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

    def show(self, image):
        """Send a 128x64 mode '1' image. Only changed pages are written."""
        self.frame = image
        if not self.hw:
            return
        img = image.rotate(180) if self.flip else image
        # pack to pages: 8 rows per page, bit 0 = top row
        px = img.transpose(Image.Transpose.ROTATE_270).tobytes()  # each source column becomes a row
        # after ROTATE_270 (clockwise 90): new width = 64, height = 128; row = old column x,
        # bits run from old bottom row (MSB of byte 0) to old top row -> byte p is page 7-p, MSB = lowest row
        pages = [bytearray(W) for _ in range(8)]
        for x in range(W):
            row = px[x * 8:(x + 1) * 8]
            for p in range(8):
                pages[7 - p][x] = row[p]
        with self._lock:
            for p in range(8):
                data = bytes(pages[p])
                if self._sent is not None and self._sent[p] == data:
                    continue
                self._cmd(0xB0 | p, 0x00, 0x10)   # page, column 0
                self._dc.on()
                self._spi.writebytes2(data)
            self._sent = [bytes(p) for p in pages]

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
    px = img.transpose(Image.Transpose.ROTATE_270).tobytes()
    for x in range(W):
        row = px[x * 8:(x + 1) * 8]
        for p in range(8):
            want = sum((1 << b) for b in range(8) if img.getpixel((x, p * 8 + b)))
            assert row[7 - p] == want, (x, p)
    return True
