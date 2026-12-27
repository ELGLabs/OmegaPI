"""Use Screen's serial descriptors or one explicitly opened macOS USB UART."""

import fcntl
import os
import re
import select
import struct
import termios
import time
import tty
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = re.compile(r"^/dev/cu\.(?:usbserial|wchusbserial|usbmodem)[A-Za-z0-9._-]*$")


class Link:
    def __init__(self, log, fd=None):
        self.rx, self.tx = (0, 1) if fd is None else (fd, fd)
        if not (
            os.isatty(self.rx)
            and os.isatty(self.tx)
            and os.ttyname(self.rx) == os.ttyname(self.tx)
            and PORT.fullmatch(os.ttyname(self.rx))
        ):
            raise RuntimeError(
                "Run through the Screen serial window on a supported macOS USB UART."
            )
        self.orig = termios.tcgetattr(self.rx)
        if fd is None and self.orig[4:6] != [115200, 115200]:
            raise RuntimeError("Initial speed must be 115200")
        self.log = log
        self.buf = b""

    def __enter__(self):
        try:
            self.raw()
        except BaseException:
            termios.tcsetattr(self.rx, termios.TCSANOW, self.orig)
            raise
        return self

    def __exit__(self, *_):
        termios.tcsetattr(self.rx, termios.TCSANOW, self.orig)

    def raw(self, baud=115200):
        termios.tcsetattr(self.rx, termios.TCSANOW, self.orig)
        tty.setraw(self.rx, termios.TCSANOW)
        attr = termios.tcgetattr(self.rx)
        attr[2] |= termios.CLOCAL | termios.CREAD
        attr[2] &= ~(getattr(termios, "CRTSCTS", 0) | termios.HUPCL)
        attr[4] = attr[5] = termios.B115200
        termios.tcsetattr(self.rx, termios.TCSANOW, attr)
        if baud != 115200:
            fcntl.ioctl(self.rx, 0x80085402, struct.pack("Q", baud))

    def send(self, data):
        end = time.monotonic() + max(5, len(data) / 3000)
        while data:
            if time.monotonic() > end:
                raise TimeoutError("TX")
            if select.select([], [self.tx], [], 0.2)[1]:
                try:
                    n = os.write(self.tx, data[:1024])
                    if n <= 0:
                        raise EOFError("serial port closed")
                except BlockingIOError:
                    continue
                data = data[n:]

    def read_to(self, regex, timeout=5, limit=150000):
        pat = re.compile(regex)
        end = time.monotonic() + timeout
        while True:
            m = pat.search(self.buf)
            if m:
                data = self.buf[: m.end()]
                self.buf = self.buf[m.end() :]
                return data
            t = end - time.monotonic()
            if t <= 0 or len(self.buf) > limit:
                raise TimeoutError("RX timeout " + repr(self.buf[-100:]))
            if select.select([self.rx], [], [], min(0.5, t))[0]:
                try:
                    part = os.read(self.rx, 4096)
                except BlockingIOError:
                    continue
                if not part:
                    raise EOFError("serial port closed")
                self.buf += part

    def shell(self, line, timeout=6):
        if len(line) > 480 or "\n" in line or "\r" in line:
            raise ValueError("single short command only")
        self.send(line.encode("ascii") + b"\r")
        return self.read_to(rb"(?:^|[\r\n])root@Omega-[0-9A-Fa-f]{4}:/# ", timeout)
