"""No SD attachment, actual UART protocol over a local QEMU pipe, no external network."""

import os
import re
import select
import subprocess
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "scripts"))
from uart_root import send_root
from guest_login import login


class Sim:
    def __init__(self, proc):
        self.p = proc
        self.buf = b""

    def raw(self, baud=115200):
        pass

    def send(self, data):
        for offset in range(0, len(data), 512):
            self.p.stdin.write(data[offset : offset + 512])
            self.p.stdin.flush()
            time.sleep(0.001)

    def read_to(self, regex, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            m = re.search(regex, self.buf)
            if m:
                b, self.buf = self.buf[: m.end()], self.buf[m.end() :]
                return b
            if select.select([self.p.stdout], [], [], 0.3)[0]:
                part = os.read(self.p.stdout.fileno(), 8192)
                if not part:
                    raise EOFError("QEMU closed")
                self.buf += part
        print("Timeout", regex, repr(self.buf[-160:]), flush=True)
        raise TimeoutError(repr(self.buf[-160:]))


p = subprocess.Popen(
    [
        "qemu-system-mipsel",
        "-M",
        "malta",
        "-cpu",
        "24KEc",
        "-m",
        "128M",
        "-smp",
        "1",
        "-no-reboot",
        "-vga",
        "none",
        "-nographic",
        "-monitor",
        "none",
        "-nic",
        "none",
        "-kernel",
        "build/test-vmlinux-7.4-malta",
        "-append",
        "console=ttyS0,115200n8 panic=5 rdinit=/init",
    ],
    cwd=root,
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
)
try:
    link = Sim(p)
    line = link.read_to(rb"OMEGAPI-UART-RX [0-9]+ [0-9]+ 500000\r?\n", 40)
    print(line[-1000:].decode(errors="replace"), flush=True)
    for attempt in range(5):
        send_root(link, line, lambda msg: print(msg, flush=True))
        line = link.read_to(
            rb"OMEGAPI-UART-RX [0-9]+ [0-9]+ 500000\r?\n|OMEGAPI-IMAGE CRC and length OK|OMEGAPI-ERROR.*?\n",
            60,
        )
        print("Receiver:", line[-260:], flush=True)
        if b"OMEGAPI-IMAGE CRC" in line:
            break
        if b"OMEGAPI-ERROR" in line:
            raise RuntimeError(line[-180:])
    ready = link.read_to(rb"OMEGAPI-CHECK-END", 130)
    print(ready[-1500:].decode(errors="replace"), flush=True)
    assert (
        b"Carrier UART tmpfs" in ready and b"PID 1 executable /usr/sbin/init" in ready
    )
    if b"OMEGAPI-LOGIN" in ready:
        login(lambda marker: link.read_to(re.escape(marker), 100),
              lambda line: link.send(line + b"\r"))
    else:
        link.read_to(rb"root@omegapi:[^\r\n]*# ", 95)
    link.send(
        b"cat /etc/debian_version; uname -r; readlink /proc/1/exe; cat /sys/block/loop0/ro; /sbin/reboot\r"
    )
    result = link.read_to(b"reboot: Restarting system", 40)
    print(result[-1100:].decode(errors="replace"), flush=True)
    assert p.wait(timeout=12) == 0
    print("QEMU-UART-ROOT-PASS")
finally:
    if p.poll() is None:
        p.terminate()
        p.wait(timeout=10)
