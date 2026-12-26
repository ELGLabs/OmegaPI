# SPDX-License-Identifier: GPL-2.0-only
"""NMEA samples are synthetic and never read the user's position."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from serial_tools import parse_nmea


def record(text):
    value = 0
    for byte in text.encode("ascii"):
        value ^= byte
    return f"\u0024{text}*{value:02X}\r\n".encode("ascii")


class GPS(unittest.TestCase):
    def test_fix(self):
        data = parse_nmea(
            record("GPGGA,100203,1230.000,N,03415.000,W,1,08,1.0,150.4,M,,M,,")
        )
        self.assertEqual(
            data,
            {
                "signal": True,
                "latitude": 12.5,
                "longitude": -34.25,
                "utc": "100203",
                "altitude": 150.4,
                "satellites": 8,
            },
        )
        sample = parse_nmea(
            record("GNRMC,125400,A,1230.000,S,02000.000,E,0,0,160426,,,A")
        )
        self.assertEqual(sample["latitude"], -12.5)
        self.assertEqual(sample["longitude"], 20.0)

    def test_missing_fix_or_corrupt_message(self):
        self.assertEqual(
            parse_nmea(record("GPGGA,100000,,,,,0,00,99.9,,,,,,")), {"signal": False}
        )
        self.assertIsNone(parse_nmea(b"not a valid fix"))
        self.assertIsNone(
            parse_nmea(record("GPRMC,130000,A,1260.001,N,02720.000,E,,,010101"))
        )
        good = record("GPRMC,130000,A,1200.000,N,02720.000,E,,,010101")
        self.assertIsNone(parse_nmea(good.replace(b"1200.", b"1300.")))
