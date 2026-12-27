import io
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from unittest.mock import patch

import ram_boot as boot
from kermit_omega import chk, frame, quote, verify_image


class Serial:
    def __init__(self, b):
        self.buf = b
        self.sent = []

    def read_to(self, rx, timeout):
        m = re.search(rx, self.buf)
        if not m:
            raise AssertionError((rx, self.buf[:100]))
        part, self.buf = self.buf[: m.end()], self.buf[m.end() :]
        return part

    def send(self, b):
        self.sent.append(b)

    def raw(self, baud=115200):
        pass


class BootTests(unittest.TestCase):
    def test_packet(self):
        raw = bytes(range(256))
        txt = quote(raw)
        self.assertNotIn(b"\r", txt)
        self.assertTrue(min(txt) >= 32)
        self.assertEqual(quote(b"#\x00\x1c\x7f"), b"###@#\\#?")
        pkt = frame(64, b"D", txt)
        self.assertEqual(pkt[0:4], b"\x01  D")
        self.assertEqual(pkt[6], chk(pkt[1:6]))
        self.assertEqual(pkt[-2], chk(pkt[1:-2]))
        self.assertEqual((pkt[4] - 32) * 95 + pkt[5] - 32, len(txt) + 1)

    def test_valid_and_corrupt(self):
        data = verify_image(boot.KERNEL)
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d) / boot.KERNEL.name
            (Path(d) / "SHA256SUMS").write_text(
                boot.KERNEL.with_name("SHA256SUMS").read_text()
            )
            tmp.write_bytes(data[:-4] + bytes(4))
            with self.assertRaises(ValueError):
                verify_image(tmp)

    def test_stock(self):
        s = Serial(b"Hold Reset button for more options\r\nLinux version 4.14.81\r\n")
        with self.assertRaises(RuntimeError):
            boot.watch(s, lambda x: None, io.StringIO(), b"")
        self.assertFalse(s.sent)

    def test_stop_before_selecting_boot_on_small_or_unknown_memory(self):
        menu = b"Please select option:\r\n   [ 1 ]: Start command line mode.\r\n"
        for banner in (
            b"DRAM:  64 MB\r\n",
            b"DRAM:  256 MiB\n",
            b"DRAM:  *** failed ***\n",
            b"DRAM:  128 MB\nSystem halted\r\n",
            b"",
        ):
            s = Serial(banner + menu)
            s.require_memory = True
            with (
                self.subTest(banner=banner),
                self.assertRaisesRegex(RuntimeError, "128 MiB"),
            ):
                boot.watch(s, lambda _: None, io.StringIO(), b"")
            self.assertFalse(s.sent)

    @patch.object(boot, "ram")
    def test_128_mib_bootloader_size_allows_trial(self, ram):
        for header in (b"DRAM:  128 MB\r\n", b"DRAM: 128 MiB\n"):
            s = Serial(header + b"U-Boot 1.1.3\r\nOmega2 # ")
            s.require_memory = True
            boot.watch(s, lambda _: None, io.StringIO(), b"")
        self.assertEqual(ram.call_count, 2)

    @patch.object(boot, "send_kermit", return_value=0)
    def test_board_transcript(self, _):
        s = Serial(
            b"Hold Reset button for more options\r\nPlease select option: \r\n   [ Enter ]: Boot Omega2.\r\n"
            b"   [ 1 ]: Start command line mode.\r\nOption [1] selected.\r\n"
            b"1: System Enter Boot Command Line Interface.\r\nU-Boot 1.1.3 (Oct 18 2016 - 17:29:05)\r\nOmega2 # "
            b"help loadb\r\nloadb [ off ] [ baud ]\r\n    - load binary file over serial line with offset\r\nOmega2 # "
            b"help bootm\r\nbootm [addr [arg ...]]\r\n    - boot application image stored in memory\r\nOmega2 # "
            b"loadb 82000000\r\n## Ready for binary (kermit) download to 0x82000000 at 115200 bps...\r\n"
            b"## Total Size      = 0x00000004 = 4 Bytes\r\n## Start Addr      = 0x82000000\r\nOmega2 # "
            b"Starting kernel ...\r\n[    0.00] Linux version 7.4.0-omegapi\r\n"
            b"Debian release 12.15\r\nArchitecture mipsel\r\nPID 1 executable /usr/sbin/init\r\n"
            b"Carrier /dev/mmcblk0p1 ext4 ro,noload\r\nOMEGAPI-CHECK-END\r\nroot@omegapi:~# "
        )
        log = []
        boot.watch(s, log.append, io.StringIO(), b"abcd")
        self.assertIn("DEBIAN-BOOT-OK", log)
        self.assertEqual(
            s.sent,
            [
                b"1",
                b"help loadb\r",
                b"help bootm\r",
                b"loadb 82000000\r",
                b"bootm 82000000\r",
                b"\r",
            ],
        )

    @patch("ram_uart.receive")
    def test_persistent_root_hands_off_before_login(self, receive):
        s = Serial(
            b"Unknown command 'loadb'\r\nOmega2 # "
            b"Starting kernel ...\r\nLinux version 7.4.0-omegapi\r\n"
            b"Debian release 12.15\r\nArchitecture mipsel\r\n"
            b"PID 1 executable /usr/sbin/init\r\n"
            b"Carrier /dev/mmcblk0p1 ext4 ro,noload (detached)\r\n"
            b"Debian ext4 persistent root\r\nOMEGAPI-CHECK-END\r\n"
            b"omegapi login: "
        )
        log = []
        boot.ram(s, log.append, io.StringIO(), b"abcd")
        receive.assert_called_once()
        self.assertIn("DEBIAN-BOOT-OK", log)
        self.assertEqual(s.sent, [b"help loadb\r", b"bootm 82000000\r"])
        self.assertEqual(s.buf, b"omegapi login: ")

    @patch("ram_uart.receive")
    def test_ram_with_login_releases_the_prompt(self, receive):
        s = Serial(
            b"Unknown command 'loadb'\r\nOmega2 # "
            b"Starting kernel ...\r\nLinux version 7.4.0-omegapi\r\n"
            b"Debian release 12.15\r\nArchitecture mipsel\r\n"
            b"PID 1 executable /usr/sbin/init\r\n"
            b"Carrier /dev/mmcblk0p1 ext4 ro,noload\r\n"
            b"Debian squashfs tmpfs upper\r\nOMEGAPI-LOGIN\r\nOMEGAPI-CHECK-END\r\n"
            b"omegapi login: "
        )
        log = []
        boot.ram(s, log.append, io.StringIO(), b"abcd")
        receive.assert_called_once()
        self.assertIn("DEBIAN-BOOT-OK", log)
        self.assertEqual(s.sent, [b"help loadb\r", b"bootm 82000000\r"])
        self.assertEqual(s.buf, b"omegapi login: ")

    def test_unexpected_cli(self):
        s = Serial(b"help loadb\r\nUnknown command\r\nOmega2 # ")
        with self.assertRaises(RuntimeError):
            boot.ram(s, lambda x: None, io.StringIO(), b"")
        self.assertEqual(s.sent, [b"help loadb\r"])

    @patch.object(boot, "send_kermit", return_value=0)
    def test_refuse_wrong_size(self, _):
        s = Serial(
            b"loadb - kermit\r\nOmega2 # bootm - boot application image\r\nOmega2 # "
            b"## Ready for binary (kermit) download to 0x82000000 at 115200 bps...\r\n"
            b"## Total Size = 0x00000004 = 4 Bytes\r\n## Start Addr = 0x82000000\r\nOmega2 # "
        )
        with self.assertRaises(RuntimeError):
            boot.ram(s, lambda x: None, io.StringIO(), b"1234567")
        self.assertFalse(any(cmd.startswith(b"bootm ") for cmd in s.sent))


if __name__ == "__main__":
    unittest.main()
