import base64
import binascii
import hashlib
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import upload
from delta import BLOCK, Delta, record


class Board:
    def __init__(self, previous, target, resume, retry):
        self.previous = previous
        self.image = bytearray(target[:resume])
        self.commands = []
        self.reply = None
        self.retry = retry
        self.target = target
        self.frames = []
        self.baud = []

    def shell(self, command, timeout=6):
        self.commands.append(command)
        if "wc -c" in command:
            return f"\n{len(self.image)}\r\n".encode()
        if "sha256sum -c" in command:
            data = self.image if "payload.part" in command else self.previous
            if hashlib.sha256(data).hexdigest() not in command:
                return b"\nFAIL\r\n"
        return b"\nOMEGA-OK\r\n"

    def raw(self, speed=115200):
        self.baud.append(speed)

    def read_to(self, pattern, timeout):
        if self.reply is None:
            return b"root@Omega-0000:/# "
        result, self.reply = self.reply, None
        return result

    def send(self, packet):
        if packet.startswith(b"(cd "):
            self.commands.append(packet.decode())
            speed = int(packet.split()[5])
            self.reply = f"OMEGA-RX {len(self.image)} {speed}\r\n".encode()
            return
        pos, crc = int(packet[:8], 16), int(packet[8:16], 16)
        if pos != len(self.image):
            raise AssertionError("wrong destination")
        body = packet[16:-1]
        self.frames.append(body)
        if body.startswith(b"@"):
            if self.retry:
                self.retry = False
                self.reply = f"RETRY {pos}\n".encode()
                return
            start = int(body[1:], 16)
            block = self.previous[start : start + min(BLOCK, len(self.target) - pos)]
        else:
            block = base64.b64decode(body, validate=True)
        if binascii.crc32(block) != crc:
            raise AssertionError("bad checksum")
        self.image.extend(block)
        self.reply = f"OK {len(self.image)}\n".encode()


class UploadTest(unittest.TestCase):
    def setUp(self):
        self.source = b"hsqs" + bytes(range(256)) * 110
        self.target = self.source[:BLOCK] + b"new" + self.source[BLOCK:]

    @patch("upload.time.sleep")
    def test_copy_retry_uses_literal(self, _):
        board = Board(self.source, self.target, 0, True)
        delta = Delta(self.source)
        upload.transfer(
            board, "rx", self.target, "/tmp/test", 500000, lambda _: None, delta
        )
        self.assertEqual(board.image, self.target)
        self.assertEqual(board.baud, [500000, 115200])
        self.assertEqual(board.frames[0], b"@00000000")
        self.assertFalse(board.frames[1].startswith(b"@"))
        self.assertTrue(
            any(delta.name in cmd and "rx " in cmd for cmd in board.commands)
        )

    @patch("upload.time.sleep")
    def test_resume_and_end(self, _):
        for pos in (BLOCK, len(self.target)):
            board = Board(self.source, self.target, pos, False)
            upload.transfer(
                board,
                "rx",
                self.target,
                "/tmp/test",
                115200,
                lambda _: None,
                Delta(self.source),
            )
            self.assertEqual(board.image, self.target)
            if pos == len(self.target):
                self.assertFalse(board.frames)

    def test_refuse_different_base_or_partial(self):
        for base, partial in ((b"hsqsX", 0), (self.source, BLOCK)):
            board = Board(base, self.target, partial, False)
            if partial:
                board.image[0] ^= 1
            with self.assertRaises(RuntimeError):
                upload.transfer(
                    board,
                    "rx",
                    self.target,
                    "/tmp/test",
                    115200,
                    lambda _: None,
                    Delta(self.source),
                )
            self.assertFalse(board.frames)

    def test_bounds_and_input(self):
        with self.assertRaises(ValueError):
            Delta(b"other")
        for pos, data in [(1, b"x"), (0, b""), (0, bytes(BLOCK + 1))]:
            with self.assertRaises(ValueError):
                record(pos, data)

    def test_receiver_handshake(self):
        upload.validate_receiver(b"echoed command\r\nOMEGA-RX 0 500000\r\n", 0, 500000)
        for header in [
            b"OMEGA-RX 0 61247488",
            b"OMEGA-RX 0 115200",
            b"OMEGA-RX 6 500000",
            b"",
        ]:
            with self.assertRaises(RuntimeError):
                upload.validate_receiver(header, 0, 500000)
