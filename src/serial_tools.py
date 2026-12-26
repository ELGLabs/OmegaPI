#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read one GPS fix or a bounded sample from an explicitly selected serial port."""

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from functools import reduce
from operator import xor

PORTS = {"dock": "/dev/ttyS1", "uart2": "/dev/ttyS2", "gps": "/dev/ttyACM0"}
BAUD = (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200, 230400)


def coordinate(text, direction, negative, limit):
    if not re.fullmatch(r"[0-9]{4,5}(?:\.[0-9]+)?", text):
        raise ValueError("Invalid GPS coordinate")
    degrees, minutes = divmod(float(text), 100)
    if minutes >= 60 or degrees + minutes / 60 > limit:
        raise ValueError("GPS fix out of range")
    return round((degrees + minutes / 60) * (-1 if direction == negative else 1), 7)


def parse_nmea(raw):
    """Decode checksum-verified RMC or GGA, including multi-GNSS talker IDs."""
    m = re.fullmatch(rb"\$([ -~]{1,100})\*([0-9a-fA-F]{2})", raw.strip())
    if not m or reduce(xor, m[1], 0) != int(m[2], 16):
        return None
    fields = m[1].decode("ascii").split(",")
    if not re.fullmatch(r"[A-Z]{2}(RMC|GGA)", fields[0]) or len(fields) < 10:
        return None
    rmc = fields[0].endswith("RMC")
    if (rmc and fields[2] != "A") or (
        not rmc and fields[6] not in ("1", "2", "3", "4", "5")
    ):
        return {"signal": False}
    start = 3 if rmc else 2
    lat, ns, lon, ew = fields[start : start + 4]
    if ns not in ("N", "S") or ew not in ("E", "W"):
        return None
    try:
        result = {
            "signal": True,
            "latitude": coordinate(lat, ns, "S", 90),
            "longitude": coordinate(lon, ew, "W", 180),
        }
        if not rmc and fields[7].isdigit():
            result["satellites"] = int(fields[7])
        if not rmc and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", fields[9]):
            result["altitude"] = float(fields[9])
        if re.fullmatch(r"\d{6}(?:\.\d+)?", fields[1]):
            result["utc"] = fields[1]
        return result
    except ValueError:
        return None


def read_sample(port, baud):
    import serial

    device = PORTS[port]
    if (
        port == "uart2"
        and Path("/sys/bus/platform/devices/omega-mux-uart2/mode").read_text().strip()
        != "uart"
    ):
        raise RuntimeError("Select UART mode before using ttyS2")
    if (
        subprocess.run(
            ["fuser", device], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ).returncode
        != 1
    ):
        raise RuntimeError("Serial port is busy or unavailable")
    with serial.Serial(device, baudrate=baud, timeout=0.45, exclusive=True) as stream:
        if port != "gps":
            return {"text": stream.read(4096).decode("utf-8", "replace")}
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            result = parse_nmea(stream.read_until(b"\n", 128))
            if result and result["signal"]:
                return result
    return {"signal": False}


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", choices=tuple(PORTS))
    parser.add_argument("--baud", type=int, choices=BAUD, default=9600)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(read_sample(args.port, args.baud), allow_nan=False))
    except (ValueError, OSError, RuntimeError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
