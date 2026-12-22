"""Optional small speaker (PC "motherboard" beeper) on GPIO12 (physical pin 32).

A GPIO pin must stay under about 16 mA, so never wire a speaker straight to it.

Magnetic beeper (a coil: the multimeter reads a few ohms to tens of ohms). Switch it with an NPN
transistor (2N3904 / 2N2222) from the 5 V pin:
    5V (pin 2) -> 100 ohm -> speaker +          speaker - -> collector
    emitter -> GND (pin 34)                     GPIO12 (pin 32) -> 1 k -> base
    10 k from base to GND (keeps it off while the Pi boots)
    a diode (1N4148 / 1N400x) directly across the speaker, stripe on the speaker + side
The 100 ohm resistor is required: a 12 ohm coil alone would draw about 400 mA, more than the
transistor's 200 mA limit. With it the current is about 45 mA. 47 ohm (about 80 mA) is louder
and still within limits.

Piezo beeper (no reading on the ohms range): pin 32 -> 220 ohm to 1 k -> speaker -> GND (pin 34).

The output rests low between sounds, so the transistor is off and nothing gets warm.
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
