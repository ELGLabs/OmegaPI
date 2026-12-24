"""Operate on serial stdin/stdout inherited from the existing GNU Screen window."""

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
    def __init__(self, log):
        if not (
            os.isatty(0)
            and os.isatty(1)
            and os.ttyname(0) == os.ttyname(1)
            and PORT.fullmatch(os.ttyname(0))
        ):
            raise RuntimeError(
                "Run through the Screen serial window on a supported macOS USB UART."
            )
        self.orig = termios.tcgetattr(0)
        if self.orig[4:6] != [115200, 115200]:
            raise RuntimeError("Initial speed must be 115200")
        self.log = log
        self.buf = b""

    def __enter__(self):
        self.raw()
        return self

    def __exit__(self, *_):
        termios.tcsetattr(0, termios.TCSANOW, self.orig)

    def raw(self, baud=115200):
        termios.tcsetattr(0, termios.TCSANOW, self.orig)
        tty.setraw(0, termios.TCSANOW)
        attr = termios.tcgetattr(0)
        attr[2] |= termios.CLOCAL | termios.CREAD
        attr[2] &= ~(getattr(termios, "CRTSCTS", 0) | termios.HUPCL)
        attr[4] = attr[5] = 115200
        termios.tcsetattr(0, termios.TCSANOW, attr)
        if baud != 115200:
            fcntl.ioctl(0, 0x80085402, struct.pack("Q", baud))

    def send(self, data):
        end = time.monotonic() + max(5, len(data) / 3000)
        while data:
            if time.monotonic() > end:
                raise TimeoutError("TX")
            if select.select([], [1], [], 0.2)[1]:
                try:
                    n = os.write(1, data[:1024])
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
            if select.select([0], [], [], min(0.5, t))[0]:
                try:
                    part = os.read(0, 4096)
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
