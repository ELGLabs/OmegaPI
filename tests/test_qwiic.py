# SPDX-License-Identifier: AGPL-3.0-only
"""Qwiic conversion tests only use synthetic register maps."""

import struct
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, Mock, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from OmegaExpansion import Qwiic


class QwiicTests(unittest.TestCase):
    def test_pixels_and_signed_readings(self):
        bus = Mock()
        bus.readBytes.return_value = struct.pack(
            "<8H", 100, 101, 102, 103, 0xFFF, 0xFFC, 0, 1
        )
        pixels = Qwiic.grid(0x68, bus)
        self.assertEqual(pixels[:8], [25, 25.25, 25.5, 25.75, -0.25, -1, 0, 0.25])
        self.assertEqual(len(pixels), 64)
        self.assertEqual(bus.readBytes.call_args_list[-1], call(0x68, 0xF0, 16))
        bus.writeBytes.assert_not_called()

    def test_bme280_sample_and_restore(self):
        bus = Mock()
        trim = struct.pack(
            "<HhhH8hBB",
            27504,
            26435,
            -1000,
            36477,
            -10685,
            3024,
            2855,
            140,
            -7,
            15500,
            -14600,
            6000,
            0,
            75,
        )
        rh = struct.pack("<hBBBBb", 362, 0, 20, 0x2E, 3, 30)
        raw = (
            (415148 << 4).to_bytes(3, "big")
            + (519888 << 4).to_bytes(3, "big")
            + bytes([0x75, 0x30])
        )
        bus.readBytes.side_effect = lambda addr, reg, n: {
            0xD0: b"\x60",
            0xF3: b"\0",
            0xF2: b"\x02",
            0xF4: b"\0",
            0x88: trim,
            0xE1: rh,
            0xF7: raw,
        }[reg]
        bus.writeBytes.return_value = 0
        with patch.object(Qwiic.time, "sleep"):
            data = Qwiic.environmental(0x77, bus)
        self.assertAlmostEqual(data["celsius"], 25.08, 2)
        self.assertAlmostEqual(data["hPa"], 1006.53, 2)
        self.assertTrue(40 < data["humidity"] < 60)
        self.assertEqual(
            bus.writeBytes.call_args_list[-2:],
            [call(0x77, 0xF2, [2]), call(0x77, 0xF4, [0])],
        )

    def test_wrong_device_never_configured(self):
        bus = Mock()
        for fn in (Qwiic.grid, Qwiic.environmental):
            with self.assertRaises(ValueError):
                fn(0x5A, bus)
        bus.readBytes.assert_not_called()
        bus.readBytes.return_value = b"\x58"
        with self.assertRaises(ValueError):
            Qwiic.environmental(0x76, bus)
        bus.writeBytes.assert_not_called()
