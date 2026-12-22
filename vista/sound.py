"""Optional small speaker (PC "motherboard" beeper) on GPIO12 (physical pin 32), ground on pin 34.

Wire it through a 1 k resistor:  pin 32 -> 1 k -> speaker -> pin 34. That keeps the pin near 3 mA
with either kind of beeper (a GPIO pin must stay under about 16 mA). A piezo one (no reading on a
multimeter's ohms range) is loud enough like this, and may use 220 ohm for a little more volume.
If the meter reads tens of ohms it is the magnetic kind and will be quiet;
for full volume switch it with a transistor instead:
    GPIO12 -> 1 k resistor -> base of an NPN (2N2222 / 2N3904), emitter -> GND,
    collector -> speaker -, speaker + -> 5V (pin 2), a diode across the speaker (stripe to 5V).
Everything works with no speaker fitted.
"""
import queue
import threading
import time

PIN = 12                                   # BCM number
CLICK = [(2000, 0.010)]
CHIME = [(1568, 0.16), (2093, 0.16), (2637, 0.30), (0, 0.25)] * 3     # small beepers are loudest at 2-4 kHz
BEEP = [(2093, 0.12), (0, 0.06), (2637, 0.18)]


class Sound:
    def __init__(self):
        self.hw = False
        self._q = queue.Queue(maxsize=4)
        try:
            from gpiozero import PWMOutputDevice
            self._out = PWMOutputDevice(PIN, initial_value=0, frequency=1000)
            self.hw = True
            threading.Thread(target=self._run, daemon=True).start()
        except Exception as e:
            print("Speaker not available (%s)" % e)

    def play(self, notes):
        """notes: list of (frequency in Hz, seconds); frequency 0 is a pause. Never blocks."""
        if self.hw:
            try:
                self._q.put_nowait(list(notes))
            except queue.Full:
                pass

    def click(self):
        self.play(CLICK)

    def chime(self):
        self.play(CHIME)

    def beep(self):
        self.play(BEEP)

    def wait(self):
        """Block until everything queued has been played (for the bench test)."""
        if self.hw:
            self._q.join()

    def _run(self):
        while True:
            notes = self._q.get()
            try:
                for freq, secs in notes:
                    if freq:
                        self._out.frequency = freq
                        self._out.value = 0.5
                    else:
                        self._out.value = 0
                    time.sleep(secs)
            except Exception as e:
                print("Speaker error (%s)" % e)
            finally:
                try:
                    self._out.value = 0        # never leave the speaker powered
                except Exception:
                    pass
                self._q.task_done()
