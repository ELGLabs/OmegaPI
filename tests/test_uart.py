import base64
import binascii
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ram_uart


class FakeUart:
    def __init__(self, wrong_crc=False):
        self.target = bytearray()
        self.next = b""
        self.calls = []
        self.wrong_crc = wrong_crc
        self.drop_once = True
        self.payload = bytes(range(256)) * 13 + b"z"

    def send(self, line):
        self.calls.append(line)
        if line == b"go a1000000\r":
            self.next = f"~R{len(self.payload):08x}\n".encode()
        elif line.startswith(b"@"):
            self.current = base64.b64decode(line[1:-1] + b"===")
            crc = binascii.crc32(self.current)
            if self.drop_once:
                crc ^= 1
            self.drop_once = False
            self.next = f"~C{crc:08x}\n".encode()
        elif line in (b"Y", b"N"):
            if line == b"Y":
                self.target.extend(self.current)
            self.next = f"~P{len(self.target):08x}\n".encode()
            if self.target == self.payload:
                self.next += b"## Application terminated, rc = 0x0\n\rOmega2 # "
        elif line.startswith(b"crc32 "):
            addr, size = (int(a, 16) for a in line.split()[1:])
            crc = binascii.crc32(self.target) ^ int(self.wrong_crc)
            self.next = f"CRC32 for {addr:08x} ... {addr + size - 1:08x} ==> {crc:08x}\n\rOmega2 # ".encode()
        else:
            raise ValueError("Unexpected command")

    def read_to(self, rx, timeout):
        m = re.search(rx, self.next)
        if not m:
            raise AssertionError((rx, self.next))
        result, self.next = self.next[: m.end()], self.next[m.end() :]
        return result


class TrialTest(unittest.TestCase):
    @patch.object(ram_uart, "install")
    def test_retry_and_verify(self, install):
        link = FakeUart()
        ram_uart.receive(link, lambda _: None, link.payload)
        self.assertEqual(link.target, link.payload)
        self.assertEqual(link.calls.count(b"N"), 1)
        self.assertEqual(link.calls.count(b"Y"), 2)
        self.assertEqual(link.calls[-1], b"crc32 82000000 d01\r")

    @patch.object(ram_uart, "install")
    def test_mismatched_crc(self, install):
        link = FakeUart(True)
        with self.assertRaises(RuntimeError):
            ram_uart.receive(link, lambda _: None, link.payload)

    def test_refuses_unexpected_address(self):
        link = FakeUart()
        with self.assertRaises(ValueError):
            ram_uart.check_crc(link, 0, b"123")
        self.assertFalse(link.calls)
