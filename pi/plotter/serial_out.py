"""Serial output to the plotter (FSD F11, F12).

Writes only while the kernel buffer has room, so a plotter that is offline or full
(XOFF) never blocks us and a stop request is noticed within ~50 ms.
"""
import time


class PlotterPort:
    def __init__(self, port='/dev/ttyUSB0', baud=9600, chunk=64, high_water=128):
        import serial  # imported late so tests run without pyserial hardware
        self._ser = serial.Serial(port, baud, bytesize=8, parity='N', stopbits=1,
                                  xonxoff=True, rtscts=False, timeout=0)
        self.chunk, self.high_water = chunk, high_water

    def send(self, hpgl: str, should_stop=lambda: False, on_progress=lambda f: None) -> bool:
        """Send HPGL. Returns True if all data was handed over, False if stopped."""
        data = hpgl.encode('ascii')
        sent = 0
        while sent < len(data):
            if should_stop():
                self.abort()
                return False
            if self._ser.out_waiting < self.high_water:
                n = self._ser.write(data[sent:sent + self.chunk])
                sent += n or 0
                on_progress(sent / len(data))
            else:
                time.sleep(0.05)
        while self._ser.out_waiting:          # drain the kernel buffer
            if should_stop():
                self.abort()
                return False
            time.sleep(0.05)
        return True

    def abort(self):
        """Drop unsent data and lift the blade. The plotter still finishes what it holds."""
        self._ser.reset_output_buffer()
        self._ser.write(b';PU;')   # ';' ends a command cut off half way
        self._ser.flush()

    def close(self):
        self._ser.close()


class DryRunPort:
    """Writes HPGL to a file instead of the plotter."""
    def __init__(self, path):
        self.path = path

    def send(self, hpgl, should_stop=lambda: False, on_progress=lambda f: None):
        with open(self.path, 'w') as f:
            f.write(hpgl)
        on_progress(1.0)
        return True

    def abort(self): pass
    def close(self): pass
