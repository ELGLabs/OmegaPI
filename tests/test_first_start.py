# SPDX-License-Identifier: GPL-2.0-only
"""Use temporary files, transcripts and a local pseudo-terminal only."""

import contextlib
import hashlib
import io
import os
import pty
import re
import subprocess
import sys
import tempfile
import termios
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import first_start as setup
import ram_boot
import serial_io


class FirstStartTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.file = self.folder / setup.BOOT

    def test_offline_check_never_opens_uart_or_downloads(self):
        with (
            patch.object(setup, "exclusive_uart") as uart,
            patch.object(setup, "fetch") as fetch,
            patch.object(setup, "devices") as devices,
            patch.object(setup, "prepare", return_value=b"verified") as verify,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            setup.main(["--check", "--downloads", str(self.folder)])
        uart.assert_not_called()
        fetch.assert_not_called()
        devices.assert_not_called()
        self.assertFalse(verify.call_args.kwargs["download"])

    def test_unfamiliar_zip_left_alone(self):
        self.file.write_bytes(b"wrong")
        with (
            patch.object(setup.subprocess, "run") as run,
            self.assertRaises(ValueError),
        ):
            setup.fetch(self.folder, setup.BOOT)
        run.assert_not_called()
        self.assertEqual(self.file.read_bytes(), b"wrong")

    def test_interrupted_download_never_looks_complete(self):
        with (
            patch.object(
                setup.subprocess,
                "run",
                side_effect=subprocess.CalledProcessError(1, "curl"),
            ),
            contextlib.redirect_stdout(io.StringIO()),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            setup.fetch(self.folder, setup.BOOT)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_content_and_name_must_match(self):
        name = setup.BOOT
        body = b"right"
        with patch.dict(
            setup.ARCHIVES, {name: (len(body), hashlib.sha256(body).hexdigest())}
        ):
            self.file.write_bytes(b"wrong")
            with self.assertRaises(ValueError):
                setup.check_archive(self.file, name)
            self.file.write_bytes(body)
            setup.check_archive(self.file, name)
            alias = self.file.with_suffix(".alias")
            alias.symlink_to(self.file)
            with self.assertRaises(ValueError):
                setup.check_archive(alias, name)

    def test_limit_and_duplicate_members(self):
        with warnings.catch_warnings(), zipfile.ZipFile(self.file, "w") as z:
            warnings.simplefilter("ignore", UserWarning)
            for name in ("kernel", "kernel", "oversize", "../x"):
                z.writestr(name, b"abc")
        with zipfile.ZipFile(self.file) as z:
            for request in ({"kernel": 10}, {"oversize": 2}, {"missing": 5}):
                with self.assertRaises(ValueError):
                    list(setup.members(z, request))
        self.assertEqual(list(self.folder.iterdir()), [self.file])

    def test_port_selection_and_cancel(self):
        p = Path("/dev/cu.usbserial-A")
        q = Path("/dev/cu.usbserial-B")
        self.assertEqual(setup.choose_port([p], None), p)
        self.assertEqual(setup.choose_port([p, q], q), q)
        with self.assertRaises(ValueError):
            setup.choose_port([], None)
        with self.assertRaises(ValueError):
            setup.choose_port([p], q)
        with (
            patch("builtins.input", return_value="q"),
            contextlib.redirect_stdout(io.StringIO()),
            patch.object(setup, "exclusive_uart") as uart,
        ):
            setup.start(p, self.folder, b"", True)
            uart.assert_not_called()

    def test_port_in_use_is_not_opened(self):
        p = Path("/dev/cu.usbserial-A")
        with (
            patch.object(Path, "is_char_device", return_value=True),
            patch.object(Path, "exists", return_value=True),
            patch.object(Path, "is_symlink", return_value=False),
            patch.object(
                setup.subprocess,
                "run",
                return_value=subprocess.CompletedProcess([], 0, "1\n", ""),
            ),
            patch("os.open") as op,
            self.assertRaisesRegex(ValueError, "in use"),
            setup.exclusive_uart(p),
        ):
            self.fail("busy port")
        op.assert_not_called()

    def test_direct_port_is_restored_after_failure(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        original = termios.tcgetattr(slave)
        with (
            patch.object(serial_io, "PORT", re.compile(re.escape(os.ttyname(slave)))),
            self.assertRaisesRegex(RuntimeError, "test failure"),
            serial_io.Link(lambda msg: None, fd=slave) as link,
        ):
            os.write(master, b"hello\nworld\n")
            self.assertEqual(link.read_to(rb"\n", 2), b"hello\n")
            self.assertEqual(link.read_to(rb"\n", 2), b"world\n")
            link.send(b"response")
            self.assertEqual(os.read(master, 8), b"response")
            raise RuntimeError("test failure")
        restored = termios.tcgetattr(slave)
        # Darwin sets PENDIN when the line discipline returns to canonical
        # input. It is cleared by the next read, independently of our settings.
        for attrs in (original, restored):
            attrs[3] &= ~getattr(termios, "PENDIN", 0)
        self.assertEqual(restored, original)

    def test_no_card_stops_before_uart_root_transfer(self):
        class Stub:
            require_card = True
            prefer_sd = True

            def __init__(self):
                self.responses = iter(
                    [
                        b"Unknown command 'loadb'\r\nOmega2 # ",
                        b"OMEGAPI-UART-RX 0 1024 500000\n",
                    ]
                )

            def read_to(self, *args):
                return next(self.responses)

            def send(self, *args):
                pass

        with (
            patch("ram_uart.read_sd", return_value=True) as read_sd,
            patch("uart_root.send_root") as send_root,
            self.assertRaisesRegex(RuntimeError, "microSD"),
        ):
            ram_boot.ram(Stub(), lambda msg: None, io.StringIO(), b"abcd")
        read_sd.assert_called_once()
        send_root.assert_not_called()
